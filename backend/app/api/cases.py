import asyncio
import json
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, require
from app.core.config import get_settings
from app.database.session import get_session, new_session, set_tenant
from app.models.cases import AgentRun, AlertRow, Approval, Case, CaseEvent, Investigation
from app.services import investigations, records

router = APIRouter(prefix="/api", tags=["cases"])
read = require("records:read")
run = require("investigations:run")
approve = require("approvals:decide")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CaseOut(Out):
    id: uuid.UUID
    number: str
    title: str
    severity: str
    status: str
    exposure: Decimal | None
    at_risk: Decimal | None
    version: int


class AlertOut(Out):
    id: uuid.UUID
    rule_id: str
    severity: str
    title: str
    observed: str
    expected: str


class RunOut(Out):
    id: uuid.UUID
    agent: str
    status: str
    round: int
    summary: str
    result: dict
    tool_calls: list
    model: str | None
    input_tokens: int
    output_tokens: int
    duration_ms: int
    created_at: datetime


class InvestigationOut(Out):
    id: uuid.UUID
    status: str


class ApprovalOut(Out):
    id: uuid.UUID
    level: str
    status: str
    comment: str | None
    decided_at: datetime | None


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject", "escalate", "request_evidence"]
    comment: str = Field("", max_length=1000)
    version: int


class CaseList(BaseModel):
    items: list[CaseOut]
    model_enabled: bool


class CaseDetail(BaseModel):
    case: CaseOut
    alerts: list[AlertOut]
    runs: list[RunOut]
    investigation: InvestigationOut | None
    approvals: list[ApprovalOut]
    model_enabled: bool


class MonitoringResult(BaseModel):
    alerts_found: int
    new_alerts: int
    cases_opened: int
    errors: list[str]


@router.post("/monitoring/run", response_model=MonitoringResult)
async def run_monitoring(p: Principal = Depends(run),
                         session: AsyncSession = Depends(get_session)):
    return await investigations.run_monitoring(session, p.tenant_id, p.user_id)


@router.get("/cases", response_model=CaseList)
async def list_cases(p: Principal = Depends(read), session: AsyncSession = Depends(get_session)):
    rows = await session.scalars(select(Case).where(Case.tenant_id == p.tenant_id)
                                 .order_by(Case.number).limit(500))
    return CaseList(items=[CaseOut.model_validate(c) for c in rows],
                    model_enabled=get_settings().llm_enabled)


@router.get("/cases/{case_id}", response_model=CaseDetail)
async def get_case(case_id: uuid.UUID, p: Principal = Depends(read),
                   session: AsyncSession = Depends(get_session)):
    case = await records.owned(session, Case, p.tenant_id, case_id)
    alerts = await session.scalars(select(AlertRow).where(
        AlertRow.tenant_id == p.tenant_id, AlertRow.case_id == case_id)
        .order_by(AlertRow.rule_id))
    runs = await session.scalars(select(AgentRun).where(
        AgentRun.tenant_id == p.tenant_id, AgentRun.case_id == case_id,
        AgentRun.investigation_id == case.investigation_id).order_by(AgentRun.position))
    investigation = await session.scalar(select(Investigation).where(
        Investigation.tenant_id == p.tenant_id, Investigation.id == case.investigation_id))
    approvals = await session.scalars(select(Approval).where(
        Approval.tenant_id == p.tenant_id, Approval.case_id == case_id)
        .order_by(Approval.created_at))
    return CaseDetail(
        investigation=investigation and InvestigationOut.model_validate(investigation),
        approvals=[ApprovalOut.model_validate(a) for a in approvals],
        case=CaseOut.model_validate(case), model_enabled=get_settings().llm_enabled,
        alerts=[AlertOut.model_validate(a) for a in alerts],
        runs=[RunOut.model_validate(r) for r in runs])


@router.post("/cases/{case_id}/investigate", response_model=InvestigationOut, status_code=202)
async def investigate_case(case_id: uuid.UUID, p: Principal = Depends(run),
                           session: AsyncSession = Depends(get_session)):
    case = await records.owned(session, Case, p.tenant_id, case_id)
    return await investigations.start(session, p.tenant_id, p.user_id, case)


@router.post("/approvals/{approval_id}/decision", status_code=204)
async def decide(approval_id: uuid.UUID, data: Decision, p: Principal = Depends(approve),
                 session: AsyncSession = Depends(get_session)):
    await investigations.decide(session, p.tenant_id, p.user_id, set(p.roles), approval_id,
                                data.decision, data.comment.strip(), data.version)


@router.get("/investigations/{investigation_id}/events", response_class=StreamingResponse)
async def events(investigation_id: uuid.UUID, after: int = 0,
                 last_event_id: int | None = Header(None), p: Principal = Depends(read),
                 session: AsyncSession = Depends(get_session)):
    """Server-sent events. Stored, so a reconnect with Last-Event-ID loses nothing. The
    stream ends once the investigation is no longer queued or running."""
    await records.owned(session, Investigation, p.tenant_id, investigation_id)

    async def stream():
        cursor = last_event_id or after
        for _ in range(600):  # about ten minutes, then the client reconnects
            async with new_session() as own:
                await set_tenant(own, p.tenant_id)
                status = await own.scalar(select(Investigation.status)
                                          .where(Investigation.id == investigation_id))
                rows = list(await own.scalars(select(CaseEvent).where(
                    CaseEvent.investigation_id == investigation_id, CaseEvent.seq > cursor)
                    .order_by(CaseEvent.seq)))
            for row in rows:
                cursor = row.seq
                yield f"id: {row.seq}\nevent: {row.type}\ndata: {json.dumps(row.data)}\n\n"
            if status not in ("queued", "running"):
                return
            yield ": waiting\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})
