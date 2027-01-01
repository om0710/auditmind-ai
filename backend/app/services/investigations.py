"""Monitoring runs, queueing investigations and recording human decisions."""

import time
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import monitoring
from app.agents.contracts import Agent
from app.agents.data import Records, load
from app.core.errors import ApiError
from app.models.cases import AgentRun, AlertRow, Approval, Case, Investigation
from app.orchestration.graph import MAX_HUMAN_CYCLES
from app.orchestration.store import emit
from app.services import audit

RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def _closure(records: Records, ids) -> set[uuid.UUID]:
    found: set[uuid.UUID] = set()
    for record_id in ids:
        found |= records.linked(record_id)
    return found


async def run_monitoring(session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID) -> dict:
    """Raise alerts for anything new and open or extend cases. Safe to repeat."""
    started = time.perf_counter()
    records = await load(session, tenant_id)
    alerts, errors = monitoring.run_rules(records)
    known = set(await session.scalars(
        select(AlertRow.fingerprint).where(AlertRow.tenant_id == tenant_id)))
    fresh = [a for a in alerts if a.fingerprint not in known]
    cases = list(await session.scalars(select(Case).where(Case.tenant_id == tenant_id)))
    count = await session.scalar(
        select(func.count()).select_from(Case).where(Case.tenant_id == tenant_id))
    opened = 0
    for group in monitoring.clusters(records, fresh):
        keys = _closure(records, [i for a in group for i in a.record_ids])
        case = next((c for c in cases if c.status not in ("approved", "rejected")
                     and {uuid.UUID(i) for i in c.record_ids} & keys), None)
        top = max(group, key=lambda a: (RANK[a.severity], a.amount))
        if case is None:
            opened += 1
            case = Case(id=uuid.uuid4(), tenant_id=tenant_id, number=f"CASE-{count + opened:04}",
                        title=top.title[:300], severity=top.severity, record_ids=[])
            session.add(case)
            cases.append(case)
        else:
            case.version += 1  # a reviewer looking at the old version must reload
            if RANK[top.severity] > RANK[case.severity]:
                case.severity = top.severity
        case.record_ids = sorted({*case.record_ids, *map(str, keys)})
        await session.flush()
        session.add_all(AlertRow(
            tenant_id=tenant_id, case_id=case.id, rule_id=a.rule_id,
            rule_version=monitoring.VERSION, severity=a.severity, title=a.title[:300],
            observed=a.observed[:300], expected=a.expected[:300], amount=a.amount,
            record_ids=[str(i) for i in a.record_ids], fingerprint=a.fingerprint)
            for a in group)
    result = {"alerts_found": len(alerts), "new_alerts": len(fresh), "cases_opened": opened,
              "errors": errors}
    session.add(AgentRun(
        tenant_id=tenant_id, investigation_id=uuid.uuid4(), position=0, agent=Agent.MONITORING,
        status="partial" if errors else "ok", result=result, tool_calls=[],
        summary=f"{len(fresh)} new alert(s), {opened} case(s) opened.",
        duration_ms=round((time.perf_counter() - started) * 1000)))
    await audit.record(session, tenant_id, "monitoring.run", user_id, "monitoring", None,
                       {"new_alerts": len(fresh), "cases_opened": opened})
    await session.commit()
    return result



async def start(session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID,
                case: Case) -> Investigation:
    """Queue an investigation; a worker runs it."""
    if case.status in ("approved", "rejected"):
        raise ApiError(409, "This case is closed")
    row = Investigation(id=uuid.uuid4(), tenant_id=tenant_id, case_id=case.id,
                        started_by=user_id)
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "This case already has an investigation in progress") from None
    case.investigation_id, case.status = row.id, "investigating"
    case.version += 1
    emit(session, tenant_id, row.id, "case.status", status="investigating")
    await audit.record(session, tenant_id, "investigation.started", user_id, "case", case.id)
    await session.commit()
    return row


DECIDED = {"approve": "approved", "reject": "rejected", "escalate": "escalated",
           "request_evidence": "evidence_requested"}


async def decide(session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID,
                 roles: set[str], approval_id: uuid.UUID, decision: str, comment: str,
                 version: int) -> None:
    """Record a person's decision. Agents have no path to this function."""
    approval = await session.scalar(select(Approval).where(
        Approval.id == approval_id, Approval.tenant_id == tenant_id).with_for_update())
    if approval is None:
        raise ApiError(404, "Not found")
    if approval.status != "pending":
        raise ApiError(409, "This request has already been decided")
    case = await session.scalar(select(Case).where(Case.id == approval.case_id)
                                .with_for_update())
    if case.version != version:
        raise ApiError(409, "The case changed since you opened it. Reload and review again")
    if approval.level == "manager" and "audit_manager" not in roles:
        if decision != "escalate":
            raise ApiError(403, "Only an audit manager can decide this case")
    if decision in ("reject", "request_evidence") and len(comment) < 5:
        raise ApiError(422, "Give a reason")
    if decision == "escalate" and approval.level == "manager":
        raise ApiError(409, "Already with an audit manager")
    if decision == "request_evidence" and approval.cycle >= MAX_HUMAN_CYCLES:
        raise ApiError(409, "No further evidence rounds are allowed for this investigation")

    approval.status, approval.decided_by = DECIDED[decision], user_id
    approval.decided_at, approval.comment = func.now(), comment or None
    case.version += 1
    if decision == "escalate":  # the graph stays paused; a manager gets a new request
        session.add(Approval(
            tenant_id=tenant_id, case_id=case.id, investigation_id=approval.investigation_id,
            cycle=approval.cycle, level="manager"))
    else:
        row = await session.scalar(select(Investigation).where(
            Investigation.id == approval.investigation_id))
        row.resume = {"cycle": approval.cycle, "decision": decision, "comment": comment}
        row.status, row.attempts = "queued", 0
        if decision == "request_evidence":
            case.status = "investigating"
    emit(session, tenant_id, approval.investigation_id, "approval.decided", decision=decision)
    await audit.record(session, tenant_id, f"case.{DECIDED[decision]}", user_id, "case", case.id,
                       {"comment": comment[:200]})
    await session.commit()
