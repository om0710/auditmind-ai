import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Identity
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.identity import Base
from app.models.records import Money, Record


class Case(Base, Record):
    __tablename__ = "cases"
    number: Mapped[str]
    title: Mapped[str]
    severity: Mapped[str]
    status: Mapped[str] = mapped_column(default="open")
    record_ids: Mapped[list] = mapped_column(JSONB)
    investigation_id: Mapped[uuid.UUID | None]
    exposure: Mapped[Decimal | None] = mapped_column(Money)
    at_risk: Mapped[Decimal | None] = mapped_column(Money)
    version: Mapped[int] = mapped_column(default=1)


class AlertRow(Base, Record):
    __tablename__ = "alerts"
    case_id: Mapped[uuid.UUID]
    rule_id: Mapped[str]
    rule_version: Mapped[str]
    severity: Mapped[str]
    title: Mapped[str]
    observed: Mapped[str]
    expected: Mapped[str]
    amount: Mapped[Decimal] = mapped_column(Money)
    record_ids: Mapped[list] = mapped_column(JSONB)
    fingerprint: Mapped[str]


class AgentRun(Base, Record):
    __tablename__ = "agent_runs"
    case_id: Mapped[uuid.UUID | None]
    investigation_id: Mapped[uuid.UUID]
    position: Mapped[int]
    round: Mapped[int] = mapped_column(default=1)
    agent: Mapped[str]
    status: Mapped[str]
    summary: Mapped[str]
    result: Mapped[dict] = mapped_column(JSONB)
    tool_calls: Mapped[list] = mapped_column(JSONB)
    model: Mapped[str | None]
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    duration_ms: Mapped[int]


class Investigation(Base, Record):
    __tablename__ = "investigations"
    case_id: Mapped[uuid.UUID]
    started_by: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(default="queued")
    attempts: Mapped[int] = mapped_column(default=0)
    claimed_at: Mapped[datetime | None]
    resume: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class Approval(Base, Record):
    __tablename__ = "approvals"
    case_id: Mapped[uuid.UUID]
    investigation_id: Mapped[uuid.UUID]
    cycle: Mapped[int]
    level: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]
    comment: Mapped[str | None]


class CaseEvent(Base, Record):
    __tablename__ = "case_events"
    seq: Mapped[int] = mapped_column(Identity(always=True))
    investigation_id: Mapped[uuid.UUID]
    type: Mapped[str]
    data: Mapped[dict] = mapped_column(JSONB)
