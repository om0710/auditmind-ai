"""The agents on the seeded demo company. Labels are read by the test, never by the agents."""

import asyncio
import json
import sys
import uuid
from collections import Counter
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from tests.fake_llm import ScriptedLLM
from tests.helpers import new_email, register


async def seeded(make_client, auditor: bool = False):
    from app.database.session import new_session, set_tenant
    from app.demo.seed import seed_organization
    from app.models.records import Document
    from app.rag.pipeline import process

    email, second = new_email("agents"), new_email("auditor")
    users = {email: "audit_manager"} | ({second: "internal_auditor"} if auditor else {})
    tenant, data, ids, _ = await seed_organization(42, users)
    async with new_session() as session:
        await set_tenant(session, tenant)
        documents = await session.scalars(select(Document).where(
            Document.kind.in_(["contract", "policy"])))
        for document in list(documents):
            await process(session, document)
        await session.commit()
    client = make_client()
    client.headers["X-Test-User"] = email
    if auditor:
        other = make_client()
        other.headers["X-Test-User"] = second
        return client, tenant, data, other
    return client, tenant, data, ids


async def work(llm=None, **options) -> None:
    """Do what the worker does until the queue is empty."""
    from app.orchestration.runner import process_next

    while await process_next(lambda: llm, **options):
        pass


async def set_aside(tenant, case_id):
    """Test shortcut: drop an investigation that is waiting, so another can be started."""
    from app.database.session import new_session, set_tenant
    from app.models.cases import Investigation

    async with new_session() as session:
        await set_tenant(session, tenant)
        for row in await session.scalars(select(Investigation).where(
                Investigation.case_id == uuid.UUID(case_id),
                Investigation.status == "awaiting_review")):
            row.status = "closed"
        await session.commit()


async def investigate(client, tenant, case_id, llm):
    await set_aside(tenant, case_id)
    response = await client.post(f"/api/cases/{case_id}/investigate")
    assert response.status_code == 202, response.text
    await work(llm)
    return (await client.get(f"/api/cases/{case_id}")).json()


def findings_of(detail) -> list[dict]:
    runs = [r for r in detail["runs"] if r["agent"] == "investigation_verification"]
    return runs[-1]["result"]["data"]["findings"]


def open_approval(detail) -> dict:
    return next(a for a in detail["approvals"] if a["status"] == "pending")


async def test_demo_scenarios_end_to_end(make_client):
    client, tenant, data, ids = await seeded(make_client)
    first = (await client.post("/api/monitoring/run")).json()
    assert first["errors"] == [] and first["cases_opened"] > 0
    again = (await client.post("/api/monitoring/run")).json()
    assert again["new_alerts"] == 0 and again["cases_opened"] == 0

    cases = (await client.get("/api/cases")).json()["items"]
    details = {c["id"]: (await client.get(f"/api/cases/{c['id']}")).json() for c in cases}

    number = next(v["number"] for v in data.rows["invoices"] if v["key"] == "I001")
    abc = next(i for i, d in details.items()
               if any(a["rule_id"] == "PO_MISMATCH" and number in a["title"]
                      for a in d["alerts"]))
    assert {a["rule_id"] for a in details[abc]["alerts"]} >= {"PO_MISMATCH", "NO_APPROVAL"}

    # Without a model: figures are exact, nothing is declared supported.
    result = await investigate(client, tenant, abc, None)
    assert Decimal(result["case"]["exposure"]) == Decimal("200000.00")
    assert [r["agent"] for r in result["runs"]][-1] == "report_generation"
    assert not [r for r in result["runs"] if r["status"] == "failed"], result["runs"]
    assert result["case"]["status"] == "awaiting_review"
    assert open_approval(result)["level"] == "manager"  # a high-severity case
    assert {f["verdict"] for f in findings_of(result)} == {"inconclusive"}
    assert any(f["missing"] for f in findings_of(result))

    # With the scripted model: verified records allow "supported".
    result = await investigate(client, tenant, abc, ScriptedLLM())
    assert "supported" in {f["verdict"] for f in findings_of(result)}
    report = result["runs"][-1]["result"]["data"]
    assert report["narrative"] and "200,000.00" in report["narrative"][0]

    # A permitting clause stops "supported"; an invented quotation is thrown away.
    surcharge = next(v["number"] for v in data.rows["invoices"] if v["key"] == "I002")
    case = next(i for i, d in details.items()
                if any(surcharge in a["title"] for a in d["alerts"]))
    result = await investigate(client, tenant, case, ScriptedLLM())
    quoted = [e for f in findings_of(result) for e in f["evidence"]
              if e["relation"] == "contradicting"]
    assert quoted and quoted[0]["quote"] == "fuel surcharge of up to 12 percent"
    assert findings_of(result)[0]["verdict"] == "inconclusive"
    # Once the review accepts the clause, the finding stops counting towards exposure.
    before = Decimal(result["case"]["exposure"])
    result = await investigate(client, tenant, case, ScriptedLLM(verdict="contradicted"))
    assert findings_of(result)[0]["verdict"] == "contradicted"
    assert before > 0 and Decimal(result["case"]["exposure"]) < before
    result = await investigate(client, tenant, case, ScriptedLLM(invent_quote=True))
    assert not [e for f in findings_of(result) for e in f["evidence"] if e["quote"]]
    result = await investigate(client, tenant, case, ScriptedLLM(type_numbers=True))
    assert result["runs"][-1]["result"]["data"]["narrative"] is None

    other = await register(make_client())
    assert (await other.get("/api/cases")).json()["items"] == []
    assert (await other.get(f"/api/cases/{abc}")).status_code == 404
    assert (await other.post(f"/api/cases/{abc}/investigate")).status_code == 403  # no permission


async def test_human_decisions_follow_ups_and_resume(make_client):
    client, tenant, data, _ = await seeded(make_client)
    await client.post("/api/monitoring/run")
    number = next(v["number"] for v in data.rows["invoices"] if v["key"] == "I001")
    cases = (await client.get("/api/cases")).json()["items"]
    details = {c["id"]: (await client.get(f"/api/cases/{c['id']}")).json() for c in cases}
    abc = next(i for i, d in details.items()
               if any(number in a["title"] for a in d["alerts"]))

    # The reviewer keeps asking: one extra round, then it stops by itself.
    detail = await investigate(client, tenant, abc, ScriptedLLM(ask_again=True))
    ran = [(r["agent"], r["round"]) for r in detail["runs"]]
    assert ("policy_compliance", 2) in ran and ("policy_compliance", 3) not in ran
    assert ("contract_intelligence", 2) not in ran
    assert [n for a, n in ran if a == "investigation_verification"] == [1, 2]
    assert [a for a, _ in ran].count("report_generation") == 1
    stream = await client.get(f"/api/investigations/{detail['investigation']['id']}/events")
    assert "event: plan.created" in stream.text and "event: approval.requested" in stream.text
    assert (await client.post(f"/api/cases/{abc}/investigate")).status_code == 409

    async def decide(who, approval, decision, comment="", version=None):
        current = (await client.get(f"/api/cases/{abc}")).json()
        return await who.post(f"/api/approvals/{approval}/decision", json={
            "decision": decision, "comment": comment,
            "version": version or current["case"]["version"]})

    approval = open_approval(detail)["id"]
    other = await register(make_client())
    assert (await other.post(f"/api/approvals/{approval}/decision", json={
        "decision": "approve", "version": 1})).status_code in (403, 404)
    assert (await decide(client, approval, "approve", version=1)).status_code == 409
    assert (await decide(client, approval, "reject")).status_code == 422

    # Asking for evidence resumes the paused graph, then a new request is raised.
    response = await decide(client, approval, "request_evidence", "Look for a change order")
    assert response.status_code == 204, response.text
    assert (await decide(client, approval, "approve")).status_code == 409  # already decided
    await work(ScriptedLLM())
    detail = (await client.get(f"/api/cases/{abc}")).json()
    assert detail["case"]["status"] == "awaiting_review"
    assert ("contract_intelligence", 3) in [(r["agent"], r["round"]) for r in detail["runs"]]

    approval = open_approval(detail)["id"]
    assert (await decide(client, approval, "approve", "Reviewed")).status_code == 204
    await work()
    detail = (await client.get(f"/api/cases/{abc}")).json()
    assert detail["case"]["status"] == "approved"
    assert detail["investigation"]["status"] == "closed"
    assert (await client.post(f"/api/cases/{abc}/investigate")).status_code == 409
    logged = [e["action"] for e in (await client.get("/api/audit-logs")).json()["items"]]
    assert "case.approved" in logged and "case.evidence_requested" in logged


async def test_an_auditor_cannot_decide_a_high_severity_case_but_can_escalate(make_client):
    client, tenant, _, auditor = await seeded(make_client, auditor=True)
    await client.post("/api/monitoring/run")
    cases = (await client.get("/api/cases")).json()["items"]

    async def review(severity):
        case = next(c for c in cases if c["severity"] == severity)
        detail = await investigate(client, tenant, case["id"], None)
        approval = open_approval(detail)
        return case["id"], approval["level"], f"/api/approvals/{approval['id']}/decision", {
            "decision": "approve", "version": detail["case"]["version"]}

    _, level, url, body = await review("high")
    assert level == "manager"
    assert (await auditor.post(url, json=body)).status_code == 403
    assert (await auditor.post(url, json=body | {"decision": "escalate"})).status_code == 409

    case_id, level, url, body = await review("medium")
    assert level == "auditor"
    assert (await auditor.post(url, json=body | {"decision": "escalate"})).status_code == 204
    detail = (await client.get(f"/api/cases/{case_id}")).json()
    assert [(a["status"], a["level"]) for a in detail["approvals"]] == [
        ("escalated", "auditor"), ("pending", "manager")]
    url = f"/api/approvals/{open_approval(detail)['id']}/decision"
    body["version"] = detail["case"]["version"]
    assert (await auditor.post(url, json=body)).status_code == 403
    assert (await client.post(url, json=body)).status_code == 204
    await work()
    assert (await client.get(f"/api/cases/{case_id}")).json()["case"]["status"] == "approved"


KILLED_WORKER = """
import asyncio
from app.agents import specialists
from app.orchestration.runner import process_next

async def hang(ctx, tools):
    print("HANGING", flush=True)
    await asyncio.sleep(600)

specialists.financial_analysis = hang
asyncio.run(process_next(lambda: None))
"""


async def test_a_killed_worker_resumes_without_repeating_finished_steps(make_client):
    client, tenant, _, _ = await seeded(make_client)
    await client.post("/api/monitoring/run")
    case = (await client.get("/api/cases")).json()["items"][0]
    await work()  # the killed worker must find only this test's investigation
    started = await client.post(f"/api/cases/{case['id']}/investigate")

    worker = await asyncio.create_subprocess_exec(
        sys.executable, "-c", KILLED_WORKER, cwd=Path(__file__).resolve().parents[1],
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with asyncio.timeout(60):
            while b"HANGING" not in (line := await worker.stdout.readline()):
                assert line, "the worker exited early"
    finally:
        worker.kill()  # SIGKILL: no cleanup of any kind
        await worker.wait()

    await work(stale_seconds=0)
    detail = (await client.get(f"/api/cases/{case['id']}")).json()
    assert detail["case"]["status"] == "awaiting_review"
    events = (await client.get(
        f"/api/investigations/{started.json()['id']}/events")).text
    starts = Counter(json.loads(block.split("data: ")[1])["agent"]
                     for block in events.split("\n\n") if "event: agent.started" in block)
    assert starts.pop("financial_analysis") == 2  # interrupted, then run again
    assert set(starts.values()) == {1}, starts  # nothing finished was repeated
    ran = [(r["agent"], r["round"]) for r in detail["runs"]]
    assert len(ran) == len(set(ran))


async def test_checkpoints_are_invisible_without_the_owning_tenant(make_client):
    from sqlalchemy import text

    from app.database.session import new_session, set_tenant

    client, tenant, _, _ = await seeded(make_client)
    await client.post("/api/monitoring/run")
    case = (await client.get("/api/cases")).json()["items"][0]
    await investigate(client, tenant, case["id"], None)

    async def count(as_tenant):
        async with new_session() as session:
            if as_tenant:
                await set_tenant(session, as_tenant)
            return await session.scalar(text("SELECT count(*) FROM checkpoints"))

    assert await count(tenant) > 0
    assert await count(None) == 0 and await count(uuid.uuid4()) == 0
