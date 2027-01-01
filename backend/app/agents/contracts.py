"""Typed contracts shared by the agents."""

import uuid
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["low", "medium", "high", "critical"]
Relation = Literal["verified", "supporting", "contradicting", "missing", "unverified_claim"]
Verdict = Literal["supported", "contradicted", "inconclusive"]


class Agent(StrEnum):
    MONITORING = "transaction_monitoring"
    INVOICE = "invoice_intelligence"
    CONTRACT = "contract_intelligence"
    POLICY = "policy_compliance"
    VENDOR = "vendor_intelligence"
    EVIDENCE = "evidence_collection"
    FINANCIAL = "financial_analysis"
    VERIFICATION = "investigation_verification"
    REPORT = "report_generation"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceRef(Model):
    kind: Literal["record", "document_chunk", "calculation", "graph_path"]
    source_id: str
    relation: Relation
    label: str
    page: int | None = None
    quote: str | None = None
    document_id: str | None = None


class MissingItem(Model):
    what: str
    searched: list[str]


class Finding(Model):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    type: str
    title: str
    rationale: str
    severity: Severity
    raised_by: Agent
    record_ids: list[uuid.UUID]
    evidence: list[EvidenceRef] = []
    missing: list[MissingItem] = []
    verdict: Verdict = "inconclusive"
    strength: Literal["strong", "moderate", "weak"] = "weak"
    reasons: list[str] = []
    alternatives: list[str] = []


class Calculation(Model):
    id: str
    name: str
    formula: str
    inputs: dict[str, Decimal]
    result: Decimal
    currency: str = "INR"


class AgentResult(Model):
    agent: Agent
    status: Literal["ok", "partial", "failed", "not_applicable"]
    summary: str
    data: dict = {}
    findings: list[Finding] = []
    missing: list[MissingItem] = []
    errors: list[str] = []
