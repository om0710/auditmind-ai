"""The investigation as a LangGraph.

validate -> monitor -> supervisor -> specialists (parallel) -> join -> evidence -> financial
-> verify -> (supervisor again, or) report -> request_review -> human_review
-> (close, or supervisor again)

State holds only plain JSON so checkpoints stay readable and small. Each node opens its own
database session, and every write is safe to repeat, because a node interrupted by a crash
runs again. The graph never decides a case: only a person does.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.agents import specialists as sp
from app.agents.contracts import Agent, AgentResult, Calculation, Finding
from app.agents.data import load
from app.agents.llm import LLM
from app.agents.monitoring import Alert
from app.agents.tools import Toolbox
from app.core.config import get_settings
from app.database.session import new_session, set_tenant
from app.models.cases import AgentRun, AlertRow, Approval, Case
from app.orchestration.store import emit

log = logging.getLogger(__name__)
MAX_VERIFY_ROUNDS = 2
MAX_HUMAN_CYCLES = 3

SPECIALISTS: dict[Agent, tuple[Callable, int]] = {
    Agent.INVOICE: (sp.invoice_intelligence, 180),
    Agent.CONTRACT: (sp.contract_intelligence, 180),
    Agent.POLICY: (sp.policy_compliance, 180),
    Agent.VENDOR: (sp.vendor_intelligence, 180),
}
I, C, P, V = Agent.INVOICE, Agent.CONTRACT, Agent.POLICY, Agent.VENDOR  # noqa: E741
ROUTES: dict[str, set[Agent]] = {
    "PO_MISMATCH": {I, C, P, V}, "DUP_INVOICE": {I, V}, "DUP_PAYMENT": {I, V},
    "NO_APPROVAL": {P}, "OVER_THRESHOLD": {P}, "SPLIT_PURCHASE": {P, V},
    "NO_REFERENCE": {I, P}, "AMOUNT_OUTLIER": {V, I}, "SHARED_ACCOUNT": {V, C},
    "QTY_MISMATCH": {I, P}, "PRICE_ABOVE_CONTRACT": {C, I}, "EXPENSE_LIMIT": {P},
    "DUP_EXPENSE": {P},
}
ORDER = [Agent.MONITORING, I, C, P, V, Agent.EVIDENCE, Agent.FINANCIAL, Agent.VERIFICATION,
         Agent.REPORT]


def plan_for(rule_ids: set[str]) -> list[str]:
    """Rules first and deterministic: the same case always gets the same plan."""
    wanted = set().union(*(ROUTES.get(r, {I, P}) for r in rule_ids)) if rule_ids else {I, P}
    return [a for a in SPECIALISTS if a in wanted]


def collect(old: list, new: list | None) -> list:
    """Parallel branches append; None empties the list."""
    return [] if new is None else old + new


class State(TypedDict, total=False):
    tenant_id: str
    case_id: str
    investigation_id: str
    findings: list[dict]
    outputs: Annotated[list[dict], collect]  # one per specialist, merged by join
    plan: list[str]
    follow_ups: list[dict]
    round: int  # which pass over the specialists this is
    verify_rounds: int  # passes since the last human request
    human_cycles: int
    calculations: list[dict]
    exposure: str
    at_risk: str
    decision: dict | None
    tokens: Annotated[int, lambda a, b: a + b]


def _ids(state: State) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    return (uuid.UUID(state["tenant_id"]), uuid.UUID(state["case_id"]),
            uuid.UUID(state["investigation_id"]))


async def _context(session, state: State, llm: LLM | None) -> sp.Context:
    tenant, case_id, _ = _ids(state)
    case = await session.scalar(select(Case).where(Case.id == case_id))
    rows = await session.scalars(select(AlertRow).where(AlertRow.case_id == case_id)
                                 .order_by(AlertRow.rule_id, AlertRow.fingerprint))
    alerts = [Alert(a.rule_id, a.severity, [uuid.UUID(i) for i in a.record_ids], a.title,
                    a.observed, a.expected, a.amount) for a in rows]
    ctx = sp.Context(await load(session, tenant), alerts,
                     {uuid.UUID(i) for i in case.record_ids}, llm,
                     findings=[Finding(**f) for f in state.get("findings", [])],
                     calculations=[Calculation(**c) for c in state.get("calculations", [])])
    ctx.exposure = sp.Decimal(state.get("exposure", "0"))
    ctx.at_risk = sp.Decimal(state.get("at_risk", "0"))
    return ctx


async def _run_agent(state: State, agent: Agent, function: Callable, seconds: int,
                     llm: LLM | None, question: str = ""):
    """Run one agent, record it once, and return (context, result, tokens used)."""
    tenant, case_id, investigation = _ids(state)
    number = state.get("round", 1)
    over_budget = state.get("tokens", 0) >= get_settings().llm_token_budget
    if over_budget:
        llm = None
    async with new_session() as session:
        await set_tenant(session, tenant)
        emit(session, tenant, investigation, "agent.started", agent=agent, round=number)
        await session.commit()
        ctx = await _context(session, state, llm)
        ctx.question = question
        tools = Toolbox(session, tenant, agent, ctx.records)
        usage = getattr(llm, "usage", None)
        before = (usage.input_tokens, usage.output_tokens) if usage else (0, 0)
        started = time.perf_counter()
        try:
            result = await asyncio.wait_for(function(ctx, tools), seconds)
        except Exception as exc:  # noqa: BLE001 - the gap is recorded and the graph goes on
            log.exception("Agent %s failed", agent)
            await session.rollback()
            result = AgentResult(agent=agent, status="failed", summary="This agent failed.",
                                 errors=[type(exc).__name__])
        if over_budget:
            result.errors.append("Token budget reached; the investigation is incomplete.")
        after = (usage.input_tokens, usage.output_tokens) if usage else (0, 0)
        spent = (after[0] - before[0], after[1] - before[1])
        await session.execute(insert(AgentRun).values(
            id=uuid.uuid5(investigation, f"{agent}:{number}"), tenant_id=tenant,
            case_id=case_id, investigation_id=investigation, round=number,
            position=number * 100 + ORDER.index(agent), agent=agent, status=result.status,
            summary=result.summary[:600],
            result=result.model_dump(mode="json", exclude={"findings"}), tool_calls=tools.calls,
            model=llm.model if llm and any(spent) else None, input_tokens=spent[0],
            output_tokens=spent[1],
            duration_ms=round((time.perf_counter() - started) * 1000))
            .on_conflict_do_nothing())
        emit(session, tenant, investigation,
             "agent.failed" if result.status == "failed" else "agent.completed",
             agent=agent, round=number, status=result.status, summary=result.summary)
        await session.commit()
    return ctx, result, sum(spent)


def _unique(items: list, key: Callable) -> list:
    return list({key(x): x for x in items}.values())


def _dump(findings: list[Finding]) -> list[dict]:
    for f in findings:
        f.evidence = _unique(f.evidence, lambda e: (e.kind, e.source_id, e.relation, e.quote))
        f.missing = _unique(f.missing, lambda m: m.what)
        f.alternatives = list(dict.fromkeys(f.alternatives))
    return [f.model_dump(mode="json") for f in findings]


def build(llm_for: Callable[[], LLM | None]) -> StateGraph:
    """`llm_for` returns a fresh client per node, so parallel token counts do not mix."""

    async def validate(state: State):
        tenant, case_id, _ = _ids(state)
        async with new_session() as session:
            await set_tenant(session, tenant)
            if not await session.scalar(select(AlertRow.id).where(AlertRow.case_id == case_id)):
                raise ValueError("The case has no alerts to investigate")
        return {"round": 1, "verify_rounds": 0, "human_cycles": 0, "follow_ups": []}

    async def monitor(state: State):
        """Seed findings from the alerts that opened the case."""
        async with new_session() as session:
            await set_tenant(session, _ids(state)[0])
            ctx = await _context(session, state, None)
        sp.seed_findings(ctx)
        return {"findings": _dump(ctx.findings)}

    async def supervisor(state: State):
        tenant, case_id, investigation = _ids(state)
        follow_ups = state.get("follow_ups", [])
        if follow_ups:
            plan = [a for a in SPECIALISTS if a in {f["agent"] for f in follow_ups}]
        else:
            async with new_session() as session:
                await set_tenant(session, tenant)
                rules = set(await session.scalars(
                    select(AlertRow.rule_id).where(AlertRow.case_id == case_id)))
            plan = plan_for(rules)
        async with new_session() as session:
            await set_tenant(session, tenant)
            emit(session, tenant, investigation, "plan.created", agents=plan,
                 round=state.get("round", 1))
            await session.commit()
        return {"plan": plan, "outputs": None}

    def dispatch(state: State):
        return [Send(agent, state) for agent in state["plan"]] or "join"

    def specialist(agent: Agent):
        function, seconds = SPECIALISTS[agent]

        async def node(state: State):
            question = " ".join(f["question"] for f in state.get("follow_ups", [])
                                if f["agent"] == agent)[:600]
            before = {f["id"]: f for f in state["findings"]}
            ctx, _, tokens = await _run_agent(state, agent, function, seconds, llm_for(),
                                              question)
            changed = [f for f in _dump(ctx.findings) if f != before.get(f["id"])]
            return {"outputs": [{"agent": agent, "findings": changed}], "tokens": tokens}

        return node

    async def join(state: State):
        findings = {f["id"]: Finding(**f) for f in state["findings"]}
        seen = {(f.type, tuple(f.record_ids)): f for f in findings.values()}
        for output in sorted(state.get("outputs", []), key=lambda o: o["agent"]):
            for raw in output["findings"]:
                update = Finding(**raw)
                current = findings.get(str(update.id)) or findings.get(update.id) \
                    or seen.get((update.type, tuple(update.record_ids)))
                if current is None:
                    findings[str(update.id)] = seen[update.type, tuple(update.record_ids)] = update
                else:
                    current.evidence += update.evidence
                    current.alternatives += update.alternatives
        return {"findings": _dump(list(findings.values())), "outputs": None}

    async def evidence(state: State):
        ctx, _, _ = await _run_agent(state, Agent.EVIDENCE, sp.evidence_collection, 60, None)
        return {"findings": _dump(ctx.findings)}

    async def financial(state: State):
        ctx, _, _ = await _run_agent(state, Agent.FINANCIAL, sp.financial_analysis, 60, None)
        return {"calculations": [c.model_dump(mode="json") for c in ctx.calculations],
                "exposure": str(ctx.exposure), "at_risk": str(ctx.at_risk)}

    async def verify(state: State):
        ctx, result, tokens = await _run_agent(state, Agent.VERIFICATION, sp.verification, 180,
                                               llm_for())
        rounds = state.get("verify_rounds", 0) + 1
        asked = result.data.get("follow_ups", [])
        more = asked if rounds < MAX_VERIFY_ROUNDS else []
        if asked and not more:
            for finding in ctx.findings:
                if finding.verdict == "inconclusive":
                    finding.reasons.append("Follow-up questions remain after the last round; "
                                           "a person needs to check.")
        tenant, _, investigation = _ids(state)
        async with new_session() as session:
            await set_tenant(session, tenant)
            for f in ctx.findings:
                emit(session, tenant, investigation, "finding.verdict", finding=str(f.id),
                     verdict=f.verdict)
            await session.commit()
        return {"findings": _dump(ctx.findings), "follow_ups": more, "verify_rounds": rounds,
                "round": state.get("round", 1) + bool(more), "tokens": tokens,
                "calculations": [c.model_dump(mode="json") for c in ctx.calculations],
                "exposure": str(ctx.exposure), "at_risk": str(ctx.at_risk)}

    def after_verify(state: State):
        return "supervisor" if state["follow_ups"] else "report"

    async def report(state: State):
        _, _, tokens = await _run_agent(state, Agent.REPORT, sp.report_generation, 180,
                                        llm_for())
        tenant, _, investigation = _ids(state)
        async with new_session() as session:
            await set_tenant(session, tenant)
            emit(session, tenant, investigation, "report.ready", round=state.get("round", 1))
            await session.commit()
        return {"tokens": tokens}

    async def request_review(state: State):
        """Everything with a side effect happens here, before the graph pauses."""
        tenant, case_id, investigation = _ids(state)
        cycle = state.get("human_cycles", 0)
        async with new_session() as session:
            await set_tenant(session, tenant)
            case = await session.scalar(select(Case).where(Case.id == case_id).with_for_update())
            level = "manager" if case.severity in ("high", "critical") else "auditor"
            created = await session.execute(insert(Approval).values(
                id=uuid.uuid5(investigation, f"approval:{cycle}"), tenant_id=tenant,
                case_id=case_id, investigation_id=investigation, cycle=cycle, level=level)
                .on_conflict_do_nothing())
            if created.rowcount:
                case.status, case.version = "awaiting_review", case.version + 1
                case.exposure = sp.Decimal(state["exposure"])
                case.at_risk = sp.Decimal(state["at_risk"])
                emit(session, tenant, investigation, "approval.requested", level=level)
            await session.commit()
        return {}

    async def human_review(state: State):
        # Nothing may happen before interrupt(): this node runs again when resumed.
        decision = interrupt({"cycle": state.get("human_cycles", 0)})
        if decision["decision"] != "request_evidence":
            return {"decision": decision}
        question = decision["comment"]
        return {"decision": decision, "human_cycles": state.get("human_cycles", 0) + 1,
                "verify_rounds": 0, "round": state.get("round", 1) + 1,
                "follow_ups": [{"agent": a, "question": question} for a in SPECIALISTS]}

    def after_review(state: State):
        return "supervisor" if state["decision"]["decision"] == "request_evidence" else "close"

    async def close(state: State):
        tenant, case_id, investigation = _ids(state)
        status = {"approve": "approved", "reject": "rejected"}[state["decision"]["decision"]]
        async with new_session() as session:
            await set_tenant(session, tenant)
            case = await session.scalar(select(Case).where(Case.id == case_id).with_for_update())
            if case.status != status:
                case.status, case.version = status, case.version + 1
                emit(session, tenant, investigation, "case.status", status=status)
            await session.commit()
        return {}

    graph = StateGraph(State)
    for name, node in (("validate", validate), ("monitor", monitor),
                       ("supervisor", supervisor), ("join", join), ("evidence", evidence),
                       ("financial", financial), ("verify", verify), ("report", report),
                       ("request_review", request_review), ("human_review", human_review),
                       ("close", close)):
        graph.add_node(name, node)
    for agent in SPECIALISTS:
        graph.add_node(agent, specialist(agent))
        graph.add_edge(agent, "join")
    graph.add_edge(START, "validate")
    graph.add_edge("validate", "monitor")
    graph.add_edge("monitor", "supervisor")
    graph.add_conditional_edges("supervisor", dispatch, [*SPECIALISTS, "join"])
    graph.add_edge("join", "evidence")
    graph.add_edge("evidence", "financial")
    graph.add_edge("financial", "verify")
    graph.add_conditional_edges("verify", after_verify, ["supervisor", "report"])
    graph.add_edge("report", "request_review")
    graph.add_edge("request_review", "human_review")
    graph.add_conditional_edges("human_review", after_review, ["supervisor", "close"])
    graph.add_edge("close", END)
    return graph
