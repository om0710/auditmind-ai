"""Sessions carry the tenant; every new transaction sets it for row-level security."""

import uuid
from collections.abc import AsyncIterator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings

_engine = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_SET_TENANT = text("SELECT set_config('app.tenant_id', :tenant, true)")


@event.listens_for(Session, "after_begin")
def _apply_tenant(session, transaction, connection) -> None:
    if tenant := session.info.get("tenant_id"):
        connection.execute(_SET_TENANT, {"tenant": tenant})


def get_engine():
    global _engine, _sessionmaker
    if _engine is None:
        _engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def new_session() -> AsyncSession:
    get_engine()
    assert _sessionmaker is not None  # noqa: S101
    return _sessionmaker()


async def set_tenant(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    session.info["tenant_id"] = str(tenant_id)
    if session.in_transaction():
        await session.execute(_SET_TENANT, {"tenant": str(tenant_id)})


async def get_session() -> AsyncIterator[AsyncSession]:
    async with new_session() as session:
        yield session


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = _sessionmaker = None
