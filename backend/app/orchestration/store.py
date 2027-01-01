"""Small database helpers shared by the graph, the runner and the API."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cases import CaseEvent


def emit(session: AsyncSession, tenant_id: uuid.UUID, investigation_id: uuid.UUID, type_: str,
         **data) -> None:
    """A progress event, committed together with the change it describes."""
    session.add(CaseEvent(tenant_id=tenant_id, investigation_id=investigation_id, type=type_,
                          data=data))
