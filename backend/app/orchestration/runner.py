"""Claim queued investigations and drive the graph. A crashed run is picked up again."""

import asyncio
import logging
import uuid
from collections.abc import Callable

import psycopg
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from sqlalchemy import func, select, text, update

from app.agents.llm import LLM, get_llm
from app.core.config import get_settings
from app.database.session import new_session, set_tenant
from app.models.cases import Case, Investigation
from app.orchestration.graph import build
from app.orchestration.store import emit
from app.services import audit

log = logging.getLogger(__name__)
STALE_SECONDS = 60
HEARTBEAT_SECONDS = 10
MAX_ATTEMPTS = 3


async def _heartbeat(tenant: uuid.UUID, investigation: uuid.UUID) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT_SECONDS)
        async with new_session() as session:
            await set_tenant(session, tenant)
            await session.execute(update(Investigation).where(Investigation.id == investigation)
                                  .values(claimed_at=func.now()))
            await session.commit()


async def _set(tenant: uuid.UUID, investigation: uuid.UUID, status: str) -> None:
    async with new_session() as session:
        await set_tenant(session, tenant)
        row = await session.scalar(select(Investigation).where(Investigation.id == investigation))
        row.status = status
        if status in ("awaiting_review", "closed"):
            row.attempts = 0
        if status == "failed":
            case = await session.scalar(select(Case).where(Case.id == row.case_id))
            case.status, case.version = "failed", case.version + 1
            emit(session, tenant, investigation, "case.status", status="failed")
            await audit.record(session, tenant, "investigation.failed", None, "case", case.id)
        await session.commit()


async def _drive(tenant: uuid.UUID, investigation: uuid.UUID, llm_for: Callable) -> str | None:
    """Run until the graph pauses for a person or ends. Returns the new status."""
    async with new_session() as session:
        await set_tenant(session, tenant)
        row = await session.scalar(select(Investigation).where(Investigation.id == investigation))
        case_id, resume = row.case_id, row.resume
    url = get_settings().database_url.replace("+asyncpg", "")
    async with await psycopg.AsyncConnection.connect(
            url, autocommit=True, prepare_threshold=0, row_factory=dict_row) as connection:
        await connection.execute("SELECT set_config('app.tenant_id', %s, false)", (str(tenant),))
        locked = await (await connection.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS ok",
            (str(investigation),))).fetchone()
        if not locked["ok"]:
            return None  # another worker is running it; the lock ends with its connection
        graph = build(llm_for).compile(checkpointer=AsyncPostgresSaver(connection))
        config = {"configurable": {"thread_id": f"{tenant}:{investigation}"},
                  "recursion_limit": 80}
        snapshot = await graph.aget_state(config)
        if not snapshot.values:
            start = {"tenant_id": str(tenant), "case_id": str(case_id),
                     "investigation_id": str(investigation)}
        elif snapshot.interrupts:
            waiting = snapshot.interrupts[0].value["cycle"]
            if not resume or resume["cycle"] != waiting:
                return "awaiting_review"
            start = Command(resume=resume)
        else:
            start = None  # continue from the last checkpoint
        await graph.ainvoke(start, config, durability="sync")
        snapshot = await graph.aget_state(config)
        return "awaiting_review" if snapshot.interrupts else "closed"


async def process_next(llm_for: Callable[[], LLM | None] = get_llm,
                       stale_seconds: int = STALE_SECONDS) -> bool:
    """False when nothing is waiting."""
    async with new_session() as session:
        claimed = (await session.execute(text("SELECT * FROM claim_investigation(:s)"),
                                         {"s": stale_seconds})).first()
        await session.commit()
    if claimed is None:
        return False
    tenant, investigation = claimed.tenant_id, claimed.investigation_id
    beat = asyncio.create_task(_heartbeat(tenant, investigation))
    try:
        status = await _drive(tenant, investigation, llm_for)
        if status:
            await _set(tenant, investigation, status)
    except Exception:
        log.exception("Investigation %s failed", investigation)
        async with new_session() as session:
            await set_tenant(session, tenant)
            attempts = await session.scalar(select(Investigation.attempts)
                                            .where(Investigation.id == investigation))
        await _set(tenant, investigation, "queued" if attempts < MAX_ATTEMPTS else "failed")
    finally:
        beat.cancel()
    return True
