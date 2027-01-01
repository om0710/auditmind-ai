"""Tests run against a real PostgreSQL, so row-level security is actually exercised.

By default a throwaway cluster is created with initdb and removed afterwards. Set
TEST_PG_ADMIN_URL (a superuser URL ending in /postgres) to use an existing server.
"""

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND = Path(__file__).resolve().parents[1]
DATABASE = "auditmind_test"
OWNER_PASSWORD = "owner-test-only"  # exists only inside the test database
APP_PASSWORD = "app-test-only"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def admin_url():
    if url := os.environ.get("TEST_PG_ADMIN_URL"):
        yield url
        return
    if not shutil.which("initdb"):
        pytest.fail("PostgreSQL tools not found and TEST_PG_ADMIN_URL is not set")
    root = Path(tempfile.mkdtemp(prefix="auditmind-pg-"))
    data, port = root / "data", _free_port()
    # macOS: without a valid locale the server refuses to start.
    env = os.environ | {"LC_ALL": "en_US.UTF-8"}
    quiet = {"check": True, "capture_output": True, "env": env}
    options = f"-p {port} -c listen_addresses=127.0.0.1 -c unix_socket_directories=''"
    try:
        subprocess.run(["initdb", "-D", data, "-U", "admin", "--auth=trust"], **quiet)
        subprocess.run(["pg_ctl", "-D", data, "-o", options, "-l", root / "log", "-w", "start"],
                       check=True, stdout=subprocess.DEVNULL, env=env)
        yield f"postgresql+asyncpg://admin@127.0.0.1:{port}/postgres"
    finally:
        if (data / "postmaster.pid").exists():
            subprocess.run(["pg_ctl", "-D", data, "-m", "fast", "-w", "stop"], **quiet)
        shutil.rmtree(root, ignore_errors=True)


async def _run(url, *statements: str) -> None:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        for statement in statements:
            await connection.execute(text(statement))
    await engine.dispose()


def alembic(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, check=True,
                   capture_output=True)


@pytest.fixture(scope="session")
def database(admin_url):
    base = make_url(admin_url)
    asyncio.run(_run(
        base,
        f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)",
        "DROP ROLE IF EXISTS auditmind_owner",
        "DROP ROLE IF EXISTS auditmind_app",
        # The owner is deliberately not a superuser, so forced RLS applies to it too.
        f"CREATE ROLE auditmind_owner LOGIN PASSWORD '{OWNER_PASSWORD}' NOSUPERUSER",
        f"CREATE ROLE auditmind_app LOGIN PASSWORD '{APP_PASSWORD}' NOSUPERUSER NOBYPASSRLS",
        f"CREATE DATABASE {DATABASE} OWNER auditmind_owner",
    ))
    urls = {
        name: base.set(username=f"auditmind_{name}", password=password, database=DATABASE)
        .render_as_string(hide_password=False)
        for name, password in (("owner", OWNER_PASSWORD), ("app", APP_PASSWORD))
    }
    files = tempfile.mkdtemp(prefix="auditmind-files-")
    os.environ.update(
        DATABASE_URL=urls["app"],
        MIGRATION_DATABASE_URL=urls["owner"],
        DATA_ENCRYPTION_KEY=uuid.uuid4().hex + uuid.uuid4().hex,
        STORAGE_DIR=files,
        MODEL_CACHE_DIR=str(BACKEND.parent / ".local" / "models"),
        REDIS_URL="",
        NEO4J_URI="",
    )
    # A superuser creates the extension; the migration's IF NOT EXISTS then does nothing.
    asyncio.run(_run(base.set(database=DATABASE), "CREATE EXTENSION vector"))
    alembic("upgrade", "head")
    yield urls
    shutil.rmtree(files, ignore_errors=True)


@pytest.fixture(scope="session")
async def app(database):
    from fastapi import Depends, Request

    from app.api.deps import check_origin, current_principal, principal_for
    from app.core.errors import ApiError
    from app.database.session import dispose_engine, get_session
    from app.main import create_app

    async def test_principal(request: Request, session=Depends(get_session)):
        """Tests pick who is acting with a header. The real app has one fixed user."""
        check_origin(request)
        if email := request.headers.get("x-test-user"):
            return await principal_for(session, email)
        raise ApiError(401, "No test user")

    application = create_app()
    application.dependency_overrides[current_principal] = test_principal
    yield application
    await dispose_engine()


@pytest.fixture(autouse=True)
def fresh_limits(database):
    from app.core.rate_limit import reset_memory_limits

    reset_memory_limits()


@pytest.fixture
async def make_client(app):
    clients = []

    def make() -> httpx.AsyncClient:
        clients.append(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"))
        return clients[-1]

    yield make
    for client in clients:
        await client.aclose()
