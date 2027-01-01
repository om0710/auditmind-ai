"""Read-only views for the dashboard, approvals queue, timeline and evidence viewer.

Every figure is counted or summed from stored rows. Nothing here is estimated.
"""

import uuid
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.data import Records, load
from app.api.cases import CaseOut
from app.api.deps import Principal, require
from app.core.errors import ApiError
from app.database.session import get_session
from app.knowledge_graph import repository as graph
from app.models import records as m
from app.models.cases import AgentRun, AlertRow, Approval, Case
from app.services import records

router = APIRouter(prefix="/api", tags=["insights"])
read = require("records:read")
SEVERITIES = ["critical", "high", "medium", "low"]
DECIDED = ("approved", "rejected")


class Bar(BaseModel):
    label: str
    count: int
    amount: Decimal | None = None
    id: uuid.UUID | None = None


class AgentStat(BaseModel):
    agent: str
    runs: int
    failed: int
    average_ms: int
    tokens: int


class Risk(BaseModel):
    open_cases: int
    pending_approvals: int
    exposure: Decimal | None
    at_risk: Decimal | None
    investigated: int
    by_severity: list[Bar]
    by_status: list[Bar]
    by_rule: list[Bar]
    by_vendor: list[Bar]
    by_department: list[Bar]
    paid_by_month: list[Bar]
    agents: list[AgentStat]


class PendingApproval(BaseModel):
    id: uuid.UUID
    level: str
    created_at: datetime
    case: CaseOut


class Moment(BaseModel):
    on: date
    kind: str
    label: str
    amount: Decimal | None = None
    record_id: uuid.UUID | None = None


class Fact(BaseModel):
    label: str
    value: str
    money: bool = False


class Line(BaseModel):
    description: str
    quantity: Decimal
    unit_price: Decimal


class RecordView(BaseModel):
    kind: str
    title: str
    facts: list[Fact]
    lines: list[Line] = []
    vendor_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None


async def _all(session: AsyncSession, model, tenant_id: uuid.UUID) -> list:
    return list(await session.scalars(select(model).where(model.tenant_id == tenant_id)))


def _departments(data: Records, names: dict, record_ids: set[uuid.UUID]) -> set[str]:
    chain = set().union(*(data.linked(i) for i in record_ids)) if record_ids else set()
    return {names[data.orders[i].department_id] for i in chain if i in data.orders}


@router.get("/dashboard/risk", response_model=Risk)
async def risk(p: Principal = Depends(read), session: AsyncSession = Depends(get_session)):
    cases = await _all(session, Case, p.tenant_id)
    live = [c for c in cases if c.status not in DECIDED]
    measured = [c for c in cases if c.exposure is not None and c.status != "rejected"]
    data = await load(session, p.tenant_id)
    names = {d.id: d.name for d in await _all(session, m.Department, p.tenant_id)}

    vendors, departments = defaultdict(list), Counter()
    for case in live:
        ids = {uuid.UUID(i) for i in case.record_ids}
        for vendor in {data.vendor_of(i) for i in ids} - {None}:
            vendors[vendor].append(case)
        departments.update(_departments(data, names, ids))
    months = defaultdict(list)
    for payment in data.payments.values():
        months[payment.paid_on.strftime("%Y-%m")].append(payment.amount)

    stats = (await session.execute(select(
        AgentRun.agent, func.count(), func.count().filter(AgentRun.status == "failed"),
        func.avg(AgentRun.duration_ms), func.sum(AgentRun.input_tokens + AgentRun.output_tokens))
        .where(AgentRun.tenant_id == p.tenant_id).group_by(AgentRun.agent)
        .order_by(AgentRun.agent))).all()
    rules = (await session.execute(select(AlertRow.rule_id, func.count())
             .where(AlertRow.tenant_id == p.tenant_id).group_by(AlertRow.rule_id)
             .order_by(func.count().desc(), AlertRow.rule_id))).all()
    severity = Counter(c.severity for c in live)
    status = Counter(c.status for c in cases)
    return Risk(
        open_cases=len(live),
        pending_approvals=await session.scalar(select(func.count()).select_from(Approval).where(
            Approval.tenant_id == p.tenant_id, Approval.status == "pending")),
        # None, not zero, until an investigation has produced a figure.
        exposure=sum((c.exposure for c in measured), Decimal(0)) if measured else None,
        at_risk=sum((c.at_risk or 0 for c in measured), Decimal(0)) if measured else None,
        investigated=len(measured),
        by_severity=[Bar(label=s, count=severity[s]) for s in SEVERITIES if severity[s]],
        by_status=[Bar(label=s, count=n) for s, n in status.most_common()],
        by_rule=[Bar(label=r, count=n) for r, n in rules],
        by_vendor=[Bar(label=data.vendors[v].name, id=v, count=len(found))
                   for v, found in sorted(vendors.items(), key=lambda x: (
                       -len(x[1]), data.vendors[x[0]].name))[:8]],
        by_department=[Bar(label=d, count=n) for d, n in departments.most_common()],
        paid_by_month=[Bar(label=k, count=len(v), amount=sum(v, Decimal(0)))
                       for k, v in sorted(months.items())[-12:]],
        agents=[AgentStat(agent=a, runs=n, failed=f, average_ms=round(ms), tokens=t)
                for a, n, f, ms, t in stats])


@router.get("/approvals", response_model=list[PendingApproval])
async def pending_approvals(p: Principal = Depends(require("approvals:decide")),
                            session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Approval, Case).join(
        Case, (Case.id == Approval.case_id) & (Case.tenant_id == Approval.tenant_id))
        .where(Approval.tenant_id == p.tenant_id, Approval.status == "pending")
        .order_by(Approval.created_at))).all()
    return [PendingApproval(id=a.id, level=a.level, created_at=a.created_at,
                            case=CaseOut.model_validate(c)) for a, c in rows]


@router.get("/cases/{case_id}/timeline", response_model=list[Moment])
async def timeline(case_id: uuid.UUID, p: Principal = Depends(read),
                   session: AsyncSession = Depends(get_session)):
    case = await records.owned(session, Case, p.tenant_id, case_id)
    data = await load(session, p.tenant_id)
    chain = set().union(*(data.linked(uuid.UUID(i)) for i in case.record_ids))
    moments = []

    def add(on, kind, record_id, amount, label=None):
        moments.append(Moment(on=on, kind=kind, record_id=record_id, amount=amount,
                              label=label or data.number(record_id)))

    for i in chain:
        if order := data.orders.get(i):
            add(order.ordered_on, "ordered", i, order.total)
            for line in data.po_lines.get(i, []):
                for receipt in data.receipts.get(line.id, []):
                    add(receipt.received_on, "received", i, None,
                        f"{receipt.quantity.normalize():f} × {line.description}")
        if invoice := data.invoices.get(i):
            add(invoice.issued_on, "invoiced", i, invoice.total)
        if payment := data.payments.get(i):
            add(payment.paid_on, "paid", i, payment.amount)
        if claim := data.claims.get(i):
            add(claim.spent_on, "claimed", i, claim.amount)
        for approval in data.approvals.get(i, []):
            add(approval.approved_on, "approved", i, approval.approved_amount)
    order_of = ["ordered", "approved", "received", "invoiced", "claimed", "paid"]
    return sorted(moments, key=lambda x: (x.on, order_of.index(x.kind), x.label))


@router.get("/record-views/{record_id}", response_model=RecordView)
async def record_view(record_id: uuid.UUID, p: Principal = Depends(read),
                      session: AsyncSession = Depends(get_session)):
    """One record of any kind, for reading evidence in place."""
    data = await load(session, p.tenant_id)  # tenant-filtered, so others' IDs are 404

    def facts(*pairs) -> list[Fact]:
        return [Fact(label=k, value="—" if v is None else str(v), money=k in MONEY)
                for k, v in pairs]

    def vendor(i):
        return data.vendors[i].name

    def lines(rows) -> list[Line]:
        return [Line(description=x.description, quantity=x.quantity, unit_price=x.unit_price)
                for x in sorted(rows, key=lambda x: x.line_no)]

    title = data.number(record_id)
    if o := data.orders.get(record_id):
        return RecordView(kind="Purchase order", title=title, vendor_id=o.vendor_id, facts=facts(
            ("Vendor", vendor(o.vendor_id)), ("Ordered on", o.ordered_on),
            ("Subtotal", o.subtotal), ("Tax", o.tax_amount), ("Total", o.total),
            ("Approvals on record", len(data.approvals.get(o.id, [])))),
            lines=lines(data.po_lines.get(o.id, [])))
    if i := data.invoices.get(record_id):
        order = data.orders.get(i.purchase_order_id)
        return RecordView(
            kind="Invoice", title=title, vendor_id=i.vendor_id, document_id=i.document_id,
            facts=facts(("Vendor", vendor(i.vendor_id)), ("Issued on", i.issued_on),
                        ("Purchase order", order and order.number), ("Subtotal", i.subtotal),
                        ("Tax", i.tax_amount), ("Total", i.total), ("Paid", data.paid(i.id))),
            lines=lines(data.invoice_lines.get(i.id, [])))
    if x := data.payments.get(record_id):
        invoice = data.invoices.get(x.invoice_id)
        return RecordView(kind="Payment", title=title, vendor_id=x.vendor_id, facts=facts(
            ("Vendor", vendor(x.vendor_id)), ("Paid on", x.paid_on), ("Amount", x.amount),
            ("Invoice", invoice and invoice.number),
            ("Paid to account", x.account_last4 and f"•••• {x.account_last4}")))
    if c := data.claims.get(record_id):
        employee = data.employees.get(c.employee_id)
        return RecordView(kind="Expense claim", title=title, facts=facts(
            ("Employee", employee and employee.full_name), ("Category", c.category),
            ("Description", c.description), ("Spent on", c.spent_on), ("Amount", c.amount)))
    if v := data.vendors.get(record_id):
        return RecordView(kind="Vendor", title=title, vendor_id=v.id, facts=facts(
            ("Code", v.code), ("Category", v.category), ("Status", v.status),
            ("Tax ID", v.tax_id_last4 and f"•••• {v.tax_id_last4}")))
    raise ApiError(404, "Not found")


MONEY = {"Subtotal", "Tax", "Total", "Paid", "Amount"}


@router.get("/vendors/{vendor_id}/cases", response_model=list[CaseOut])
async def vendor_cases(vendor_id: uuid.UUID, p: Principal = Depends(read),
                       session: AsyncSession = Depends(get_session)):
    await records.owned(session, m.Vendor, p.tenant_id, vendor_id)
    data = await load(session, p.tenant_id)
    cases = sorted(await _all(session, Case, p.tenant_id), key=lambda c: c.number)
    return [CaseOut.model_validate(c) for c in cases
            if vendor_id in {data.vendor_of(uuid.UUID(i)) for i in c.record_ids}]


class GraphNode(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    depth: int


class GraphEdge(BaseModel):
    source: uuid.UUID
    type: str
    target: uuid.UUID


class VendorGraph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool


@router.get("/vendors/{vendor_id}/graph", response_model=VendorGraph)
async def vendor_graph(vendor_id: uuid.UUID, hops: int = Query(2, ge=1, le=graph.MAX_HOPS),
                       p: Principal = Depends(read),
                       session: AsyncSession = Depends(get_session)):
    await records.owned(session, m.Vendor, p.tenant_id, vendor_id)
    try:
        return await graph.neighbourhood(session, p.tenant_id, vendor_id, hops)
    except graph.GraphUnavailable as exc:
        raise ApiError(503, str(exc)) from None
