"""Append-only audit log. Each row hashes the previous row of the same tenant."""

import hashlib
import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import AuditLog

GENESIS = "0" * 64


def _digest(row: AuditLog) -> str:
    body = json.dumps(
        [
            row.prev_hash,
            str(row.tenant_id),
            str(row.actor_user_id) if row.actor_user_id else None,
            row.action,
            row.target_type,
            row.target_id,
            row.details,
            row.created_at.astimezone(UTC).isoformat(),
        ],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode()).hexdigest()


async def record(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    action: str,
    actor_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: object | None = None,
    details: dict | None = None,
) -> None:
    """Add an entry inside the caller's transaction, so it commits or rolls back with it."""
    # Serialise writers per tenant so two requests cannot chain onto the same row.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"audit:{tenant_id}"}
    )
    previous = await session.scalar(
        select(AuditLog.hash)
        .where(AuditLog.tenant_id == tenant_id)
        .order_by(AuditLog.seq.desc())
        .limit(1)
    )
    row = AuditLog(
        tenant_id=tenant_id,
        actor_user_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=None if target_id is None else str(target_id),
        details=details or {},
        created_at=datetime.now(UTC),
        prev_hash=previous or GENESIS,
    )
    row.hash = _digest(row)
    session.add(row)
    await session.flush()


async def verify_chain(session: AsyncSession, tenant_id: uuid.UUID) -> tuple[int, int | None]:
    """Return (rows checked, seq of the first broken row or None)."""
    previous, checked = GENESIS, 0
    result = await session.stream_scalars(
        select(AuditLog).where(AuditLog.tenant_id == tenant_id).order_by(AuditLog.seq)
    )
    async for row in result:
        checked += 1
        if row.prev_hash != previous or row.hash != _digest(row):
            return checked, row.seq
        previous = row.hash
    return checked, None
