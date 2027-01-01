"""Load test on a temporary, throwaway system: python -m app.evaluation.load

Creates its own PostgreSQL server, demo data, API process and workers, and removes them all.
It never touches the development database. --hold keeps the API running for manual checks.
"""

import argparse
import asyncio
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
API_PORT, PG_PORT = 8799, 54399
BASE = f"http://127.0.0.1:{API_PORT}"
EMAIL = "load.manager@example.com"
CONCURRENCY = (1, 10, 50)
SECONDS = 10
PATHS = ["/api/dashboard/risk", "/api/cases", "/api/vendors?limit=50", "/api/invoices?limit=50",
         "/api/me"]
WORKERS = 3


async def admin(url: str, *statements: str) -> None:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        for statement in statements:
            await connection.execute(text(statement))
    await engine.dispose()


def quiet(*command, **options) -> None:
    subprocess.run(command,  check=True, stdout=subprocess.DEVNULL,  # noqa: S603
                   stderr=subprocess.DEVNULL, **options)


async def prepare(data_dir: Path) -> str:
    """Create roles, schema and the demo company. Returns the manager's password."""
    server = f"postgresql+asyncpg://admin@127.0.0.1:{PG_PORT}"
    await admin(f"{server}/postgres",
                "CREATE ROLE auditmind_owner LOGIN NOSUPERUSER",
                "CREATE ROLE auditmind_app LOGIN NOSUPERUSER NOBYPASSRLS",
                "CREATE DATABASE auditmind OWNER auditmind_owner")
    await admin(f"{server}/auditmind", "CREATE EXTENSION vector")
    host = f"127.0.0.1:{PG_PORT}/auditmind"
    os.environ.update(
        DATABASE_URL=f"postgresql+asyncpg://auditmind_app@{host}",
        MIGRATION_DATABASE_URL=f"postgresql+asyncpg://auditmind_owner@{host}",
        JWT_SECRET=uuid.uuid4().hex * 2, DATA_ENCRYPTION_KEY=uuid.uuid4().hex * 2,
        STORAGE_DIR=str(data_dir / "files"), SEED_OUTPUT_DIR=str(data_dir),
        MODEL_CACHE_DIR=str(ROOT / ".local" / "models"), LLM_ENABLED="false",
        COOKIE_SECURE="false", REDIS_URL="", NEO4J_URI="",
        API_RATE_PER_MINUTE="100000000",  # this measures capacity, not the limiter
        ALLOWED_ORIGINS='["http://localhost:3100"]')
    quiet(sys.executable, "-m", "alembic", "upgrade", "head", cwd=BACKEND)

    from app.database.session import dispose_engine, new_session, set_tenant
    from app.demo.seed import seed_organization
    from app.models.records import Document
    from app.rag.pipeline import process

    tenant, _, _, passwords = await seed_organization(42, {EMAIL: "audit_manager"})
    async with new_session() as session:
        await set_tenant(session, tenant)
        for document in list(await session.scalars(
                select(Document).where(Document.kind.in_(["contract", "policy"])))):
            await process(session, document)
        await session.commit()
    await dispose_engine()
    os.environ["LOCAL_USER_EMAIL"] = EMAIL  # the API has no sign-in; it acts as this user
    return passwords[EMAIL]


async def hammer(client: httpx.AsyncClient, concurrency: int) -> dict:
    times, errors = [], 0
    deadline = time.perf_counter() + SECONDS

    async def user(number: int) -> None:
        nonlocal errors
        turn = number
        while time.perf_counter() < deadline:
            started = time.perf_counter()
            try:
                ok = (await client.get(PATHS[turn % len(PATHS)])).status_code == 200
            except httpx.HTTPError:
                ok = False
            times.append((time.perf_counter() - started) * 1000)
            errors += not ok
            turn += 1

    await asyncio.gather(*(user(n) for n in range(concurrency)))
    ordered = sorted(times)
    at = lambda q: round(ordered[min(len(ordered) - 1, int(q * len(ordered)))])  # noqa: E731
    return {"concurrent_users": concurrency, "requests": len(times), "errors": errors,
            "per_second": round(len(times) / SECONDS, 1),
            "median_ms": round(statistics.median(ordered)), "p95_ms": at(0.95), "p99_ms": at(0.99)}


async def investigate_all(client: httpx.AsyncClient) -> dict:
    (await client.post("/api/monitoring/run")).raise_for_status()
    cases = (await client.get("/api/cases?limit=100")).json()["items"]
    for case in cases:
        (await client.post(f"/api/cases/{case['id']}/investigate")).raise_for_status()
    started = time.perf_counter()
    workers = [subprocess.Popen(  # noqa: S603 - our own fixed command
        [sys.executable, "-m", "app.workers.investigations", "--once"], cwd=BACKEND,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(WORKERS)]
    codes = await asyncio.gather(*(asyncio.to_thread(w.wait, 600) for w in workers))
    seconds = time.perf_counter() - started
    waiting, duplicated = 0, 0
    for case in cases:
        detail = (await client.get(f"/api/cases/{case['id']}")).json()
        steps = [(r["agent"], r.get("round")) for r in detail["runs"]]
        waiting += detail["case"]["status"] == "awaiting_review"
        duplicated += len(detail["approvals"]) != 1 or len(steps) != len(set(steps))
    return {"workers": WORKERS, "worker_exit_codes": codes, "cases": len(cases),
            "awaiting_review": waiting, "cases_with_duplicated_work": duplicated,
            "seconds_including_worker_start": round(seconds, 1)}


async def measure(password: str) -> dict:
    limits = httpx.Limits(max_connections=100)
    async with httpx.AsyncClient(base_url=BASE, timeout=30, limits=limits) as client:
        investigations = await investigate_all(client)
        reads = [await hammer(client, c) for c in CONCURRENCY]
    return {"investigations": investigations, "reads": reads}


def wait_for_api() -> None:
    for _ in range(60):
        try:
            if httpx.get(f"{BASE}/health/ready", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise SystemExit("API did not start")


def main(hold: bool) -> None:
    root = Path(tempfile.mkdtemp(prefix="auditmind-load-"))
    env = os.environ | {"LC_ALL": "en_US.UTF-8"}
    options = f"-p {PG_PORT} -c listen_addresses=127.0.0.1 -c unix_socket_directories=''"
    api = None
    try:
        quiet("initdb", "-D", root / "pg", "-U", "admin", "--auth=trust", env=env)
        quiet("pg_ctl", "-D", root / "pg", "-o", options, "-l", root / "pg.log", "-w", "start",
              env=env)
        password = asyncio.run(prepare(root))
        api = subprocess.Popen(  # noqa: S603 - our own fixed command
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(API_PORT),
             "--no-access-log", "--no-proxy-headers"], cwd=BACKEND, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)
        wait_for_api()
        if hold:
            (root / "login.txt").write_text(f"{EMAIL}\n{password}\n")
            print(f"API on {BASE}; login in {root / 'login.txt'}; Ctrl-C to remove everything",
                  flush=True)
            api.wait()
            return
        report = {
            "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "limits": "One laptop with 8 GB of memory, which also ran the load generator and "
                      "other programs. One API process, one organization with demo data, no "
                      "model, no Neo4j, no Redis. Not a capacity figure for a server.",
            "seconds_per_level": SECONDS, "paths": PATHS} | asyncio.run(measure(password))
        path = ROOT / "data" / "evaluation" / "reports" / "load.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    finally:
        if api and api.poll() is None:
            api.terminate()
            api.wait(20)
        if (root / "pg" / "postmaster.pid").exists():
            quiet("pg_ctl", "-D", root / "pg", "-m", "fast", "-w", "stop", env=env)
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    import signal

    def stop(*_) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    parser = argparse.ArgumentParser()
    parser.add_argument("--hold", action="store_true", help="keep the API up for manual checks")
    main(parser.parse_args().hold)
