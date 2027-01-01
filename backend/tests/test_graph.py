"""The graph is a tenant-scoped copy of the records. Needs a running Neo4j; skipped without."""

import os
import uuid
from pathlib import Path

import pytest
from neo4j import AsyncGraphDatabase

from tests.helpers import register
from tests.test_investigations import investigate, seeded


def _from_env_file(name: str) -> str:
    path = Path(__file__).resolve().parents[2] / ".env"
    lines = path.read_text().splitlines() if path.exists() else []
    return next((x.split("=", 1)[1] for x in lines if x.startswith(f"{name}=")), "")


@pytest.fixture
async def graph(database, monkeypatch):
    """Point the app at Neo4j for one test and remove that test's nodes afterwards."""
    from app.core.config import get_settings

    uri = os.environ.get("TEST_NEO4J_URI") or _from_env_file("NEO4J_URI")
    password = os.environ.get("TEST_NEO4J_PASSWORD") or _from_env_file("NEO4J_PASSWORD")
    if not uri or not password:
        pytest.skip("Neo4j is not configured")
    driver = AsyncGraphDatabase.driver(uri, auth=("neo4j", password), connection_timeout=2)
    try:
        await driver.verify_connectivity()
    except Exception:
        await driver.close()
        pytest.skip("Neo4j is not running (make graph-db)")
    monkeypatch.setenv("NEO4J_URI", uri)
    monkeypatch.setenv("NEO4J_PASSWORD", password)
    get_settings.cache_clear()
    tenants: list[str] = []
    yield tenants
    for tenant in tenants:
        for label in ("Entity", "GraphState"):
            await driver.execute_query(
                f"MATCH (n:{label} {{tenant_id: $t}}) DETACH DELETE n", t=tenant)
    await driver.close()
    monkeypatch.undo()
    get_settings.cache_clear()


async def test_graph_signals_rebuild_and_isolation(make_client, graph):
    client, tenant, data, _ = await seeded(make_client)
    graph.append(str(tenant))
    await client.post("/api/monitoring/run")
    cases = (await client.get("/api/cases")).json()["items"]
    shared = next(c for c in cases if "share a bank account" in c["title"])
    detail = await investigate(client, tenant, shared["id"], None)

    vendor_run = next(r for r in detail["runs"] if r["agent"] == "vendor_intelligence")
    assert vendor_run["status"] != "failed" and not vendor_run["result"]["errors"]
    signals = vendor_run["result"]["data"]["graph_signals"]
    assert any(s["type"] == "shared_attribute" for s in signals), signals
    findings = detail["runs"]
    paths = [e for r in findings if r["agent"] == "investigation_verification"
             for f in r["result"]["data"]["findings"] for e in f["evidence"]
             if e["kind"] == "graph_path"]
    assert paths and "both use Account" in paths[0]["label"]
    assert len({p["label"] for p in paths}) == len(paths)  # each link listed once

    vendor = signals[0]["other_vendor_id"]
    url = f"/api/vendors/{vendor}/graph"
    one = (await client.get(f"{url}?hops=1")).json()
    two = (await client.get(f"{url}?hops=2")).json()
    assert len(two["nodes"]) > len(one["nodes"]) > 1 and two["edges"]
    ids = {n["id"] for n in two["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in two["edges"])
    assert sum(n["kind"] == "Vendor" for n in two["nodes"]) >= 2  # the account links them
    assert (await client.get(f"{url}?hops=4")).status_code == 422

    # A second read reuses the graph; a changed record rebuilds it.
    from app.database.session import new_session, set_tenant
    from app.knowledge_graph import repository

    async def sync():
        async with new_session() as session:
            await set_tenant(session, tenant)
            return await repository.sync(session, tenant)

    await sync()
    assert await sync() is False
    renamed = await client.patch(f"/api/vendors/{vendor}", json={"name": "Renamed Vendor"})
    assert renamed.status_code == 200, renamed.text
    assert await sync() is True
    after = (await client.get(f"{url}?hops=2")).json()
    assert "Renamed Vendor" in [n["name"] for n in after["nodes"]]
    assert len(after["nodes"]) == len(two["nodes"])  # rebuilt, not duplicated

    other = await register(make_client())
    assert (await other.get(url)).status_code == 404
    # Even asked directly with another tenant, the repository returns nothing.
    stranger = uuid.uuid4()
    graph.append(str(stranger))
    async with new_session() as session:
        await set_tenant(session, stranger)
        found = await repository.neighbourhood(session, stranger, uuid.UUID(vendor), 3)
    assert found["nodes"] == []


async def test_missing_graph_is_reported_not_hidden(make_client):
    client, tenant, data, _ = await seeded(make_client)  # NEO4J_URI is empty in tests
    await client.post("/api/monitoring/run")
    cases = (await client.get("/api/cases")).json()["items"]
    shared = next(c for c in cases if "share a bank account" in c["title"])
    detail = await investigate(client, tenant, shared["id"], None)
    run = next(r for r in detail["runs"] if r["agent"] == "vendor_intelligence")
    assert run["status"] == "partial" and "not configured" in run["result"]["errors"][0]
    vendor = run["result"]["data"]["vendors"][0]["shared_attributes"][0]["vendor"]
    assert (await client.get(f"/api/vendors/{vendor}/graph")).status_code == 503


async def test_diverted_payment_and_common_approver(make_client, graph):
    from datetime import date
    from decimal import Decimal

    from sqlalchemy import select

    from app.database.session import new_session, set_tenant
    from app.knowledge_graph import repository
    from app.models import records as m

    client, tenant, data, _ = await seeded(make_client)
    graph.append(str(tenant))
    async with new_session() as session:
        await set_tenant(session, tenant)
        accounts = list(await session.scalars(select(m.VendorBankAccount)))
        by_hash: dict[str, list] = {}
        for account in accounts:
            by_hash.setdefault(account.account_hash, []).append(account)
        first, second = next(v for v in by_hash.values() if len(v) == 2)
        payer, owner = [a for a in accounts if len(by_hash[a.account_hash]) == 1][:2]
        # A payment to one vendor that went into an account registered to another.
        session.add(m.Payment(
            tenant_id=tenant, reference="DIVERTED-1", vendor_id=payer.vendor_id,
            paid_on=date(2026, 8, 1), amount=Decimal("1000.00"),
            account_hash=owner.account_hash, account_last4=owner.account_last4))
        # One person approving orders for two vendors that share an account.
        approver = await session.scalar(select(m.Employee.id).limit(1))
        for vendor_id in (first.vendor_id, second.vendor_id):
            order = await session.scalar(select(m.PurchaseOrder).limit(1)
                                         .where(m.PurchaseOrder.vendor_id == vendor_id))
            if order is None:
                department = await session.scalar(select(m.Department.id).limit(1))
                order = m.PurchaseOrder(
                    id=uuid.uuid4(), tenant_id=tenant, number=f"PO-G-{vendor_id.hex[:6]}",
                    vendor_id=vendor_id, department_id=department, ordered_on=date(2026, 8, 1),
                    subtotal=Decimal("1.00"), tax_amount=Decimal("0"), total=Decimal("1.00"))
                session.add(order)
                await session.flush()
            session.add(m.TransactionApproval(
                tenant_id=tenant, approver_id=approver, purchase_order_id=order.id,
                approved_on=date(2026, 8, 1), approved_amount=order.total))
        await session.commit()
        await set_tenant(session, tenant)
        diverted = await repository.vendor_signals(session, tenant, payer.vendor_id)
        common = await repository.vendor_signals(session, tenant, first.vendor_id)

    hit = next(s for s in diverted if s["type"] == "paid_to_other_vendors_account")
    assert hit["other_vendor_id"] == str(owner.vendor_id)
    assert hit["path"].startswith("1 payment(s)")
    assert {s["type"] for s in common} >= {"shared_attribute", "same_approver"}, common
