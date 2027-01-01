import asyncio
import hmac
import logging

from fastapi import APIRouter, Request, Response
from neo4j import AsyncGraphDatabase
from sqlalchemy import text

from app.core import metrics
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.rate_limit import get_redis
from app.database.session import get_engine

router = APIRouter(prefix="/health", tags=["health"])
operations = APIRouter(tags=["operations"])
log = logging.getLogger(__name__)


async def _database() -> str:
    async with get_engine().connect() as connection:
        unsafe = await connection.scalar(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"))
        if unsafe:
            return "unsafe_role"  # row-level security would be silently ignored
        await connection.execute(text("SELECT 1 FROM roles LIMIT 1"))
    return "ok"


async def _redis() -> str:
    redis = get_redis()
    if redis is None:
        return "not_configured"
    await redis.ping()
    return "ok"


async def _neo4j() -> str:
    s = get_settings()
    if not s.neo4j_uri or not s.neo4j_password:
        return "not_configured"
    async with AsyncGraphDatabase.driver(
        s.neo4j_uri, auth=(s.neo4j_user, s.neo4j_password.get_secret_value())
    ) as driver:
        await driver.verify_connectivity()
    return "ok"


async def _check(name: str, probe) -> tuple[str, str]:
    try:
        return name, await asyncio.wait_for(probe(), timeout=3)
    except Exception:
        log.exception("Health check failed: %s", name)
        return name, "down"


@router.get("/live")
async def live():
    return {"status": "ok"}


@router.get("/ready")
async def ready(response: Response):
    checks = dict(await asyncio.gather(
        _check("database", _database), _check("redis", _redis), _check("neo4j", _neo4j)))
    # Only the database is required. Without Redis or Neo4j the API still serves requests, so
    # taking it out of service for them would turn a partial outage into a full one.
    healthy = checks["database"] == "ok"
    degraded = "down" in checks.values()
    response.status_code = 200 if healthy else 503
    status = "unavailable" if not healthy else "degraded" if degraded else "ok"
    return {"status": status, "checks": checks}


@operations.get("/metrics", include_in_schema=False)
async def scrape(request: Request):
    token = get_settings().metrics_token
    if token is None or not token.get_secret_value():
        raise ApiError(404, "Not found")
    given = request.headers.get("authorization", "")
    if not hmac.compare_digest(given.encode(), f"Bearer {token.get_secret_value()}".encode()):
        raise ApiError(401, "Not authenticated")
    async with get_engine().connect() as connection:
        queues = dict((await connection.execute(text("SELECT * FROM queue_depths()"))).all())
    return Response(metrics.render(queues), media_type="text/plain; version=0.0.4")
