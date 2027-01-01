"""The knowledge graph: a rebuildable copy of one tenant's records in Neo4j.

PostgreSQL stays the source of truth. Before any read the tenant's records are fingerprinted,
and if they changed the tenant's graph is rebuilt in one transaction, so it cannot drift.
Neo4j Community has no per-tenant access control: every query in this file takes the tenant
from the server, and no other module talks to Neo4j.
"""

import uuid
from contextlib import asynccontextmanager

from neo4j import AsyncGraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import records as m
from app.models.cases import Case

MAX_HOPS = 3
MAX_NODES = 150
SOURCES = [m.Vendor, m.VendorBankAccount, m.Contract, m.Employee, m.Department, m.PurchaseOrder,
           m.Invoice, m.Payment, m.ExpenseClaim, m.TransactionApproval, Case]
# Traversals do not pass through these: nearly everything connects to them.
HUBS = ["Employee", "Department", "InvestigationCase"]


class GraphUnavailable(Exception):
    pass


@asynccontextmanager
async def _graph():
    settings = get_settings()
    if not settings.neo4j_uri or not settings.neo4j_password:
        raise GraphUnavailable("The knowledge graph is not configured.")
    try:
        async with AsyncGraphDatabase.driver(
            settings.neo4j_uri, connection_timeout=3, max_transaction_retry_time=5,
            auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
        ) as driver, driver.session() as session:
            yield session
    except (DriverError, Neo4jError, OSError) as exc:
        raise GraphUnavailable("The knowledge graph could not be reached.") from exc


async def _fingerprint(session: AsyncSession, tenant_id: uuid.UUID) -> str:
    parts = []
    for model in SOURCES:
        count, latest = (await session.execute(
            select(func.count(), func.max(model.updated_at))
            .where(model.tenant_id == tenant_id))).one()
        parts.append(f"{count}@{latest}")
    return "|".join(parts)


def _words(value: str) -> str:
    return " ".join(value.lower().split())


async def _project(session: AsyncSession, tenant_id: uuid.UUID) -> tuple[dict, dict]:
    """Nodes by label and edges by type, built only from stored records."""
    rows = {model: list(await session.scalars(
        select(model).where(model.tenant_id == tenant_id))) for model in SOURCES}
    nodes: dict[str, dict[str, dict]] = {}
    edges: dict[str, list[dict]] = {}
    keys: dict[str, str] = {}

    def key(record_id) -> str:
        return f"{tenant_id}:{record_id}"

    def node(kind: str, record_id, name: str) -> str:
        k = key(record_id)
        nodes.setdefault(kind, {})[k] = {
            "key": k, "pg_id": str(record_id), "tenant_id": str(tenant_id), "kind": kind,
            "name": name}
        keys[str(record_id)] = k
        return k

    def edge(type_: str, start: str | None, end: str | None) -> None:
        if start and end:
            edges.setdefault(type_, []).append({"a": start, "b": end})

    def ref(record_id) -> str | None:
        return keys.get(str(record_id)) if record_id else None

    def attribute(vendor: str, kind: str, value: str | None, shown: str) -> str | None:
        if not value:
            return None
        k = node(kind, uuid.uuid5(tenant_id, f"{kind}:{value}"), shown)
        edge("ASSOCIATED_WITH", vendor, k)
        return k

    for v in rows[m.Vendor]:
        k = node("Vendor", v.id, v.name)
        attribute(k, "TaxId", v.tax_id_hash, f"Tax ID •••• {v.tax_id_last4}")
        attribute(k, "Address", v.address and _words(v.address), v.address or "")
        attribute(k, "Phone", v.phone and "".join(c for c in v.phone if c.isdigit()),
                  v.phone or "")
        attribute(k, "Email", v.email and v.email.lower(), v.email or "")
    accounts = {}
    for a in rows[m.VendorBankAccount]:
        accounts[a.account_hash] = attribute(
            ref(a.vendor_id), "BankAccount", a.account_hash, f"Account •••• {a.account_last4}")
    for d in rows[m.Department]:
        node("Department", d.id, d.name)
    for e in rows[m.Employee]:
        edge("BELONGS_TO", node("Employee", e.id, e.full_name), ref(e.department_id))
    for c in rows[m.Contract]:
        edge("PARTY_TO", ref(c.vendor_id), node("Contract", c.id, f"Contract {c.number}"))
    for o in rows[m.PurchaseOrder]:
        k = node("PurchaseOrder", o.id, f"Purchase order {o.number}")
        edge("ORDERED_FROM", k, ref(o.vendor_id))
        edge("RAISED_BY", k, ref(o.department_id))
        edge("GOVERNED_BY", k, ref(o.contract_id))
    for i in rows[m.Invoice]:
        k = node("Invoice", i.id, f"Invoice {i.number}")
        edge("SUBMITTED", ref(i.vendor_id), k)
        edge("REFERENCES", k, ref(i.purchase_order_id))
    for p in rows[m.Payment]:
        k = node("Payment", p.id, f"Payment {p.reference}")
        edge("PAID_TO", k, ref(p.vendor_id))
        edge("REFERENCES", k, ref(p.invoice_id))
        if p.account_hash:
            paid_into = accounts.get(p.account_hash) or node(
                "BankAccount", uuid.uuid5(tenant_id, f"BankAccount:{p.account_hash}"),
                f"Account •••• {p.account_last4}")
            edge("PAID_INTO", k, paid_into)
    for c in rows[m.ExpenseClaim]:
        edge("CLAIMED", ref(c.employee_id), node("ExpenseClaim", c.id, f"Claim {c.number}"))
    for a in rows[m.TransactionApproval]:
        edge("APPROVED", ref(a.approver_id),
             ref(a.purchase_order_id or a.invoice_id or a.expense_claim_id))
    for case in rows[Case]:
        k = node("InvestigationCase", case.id, case.number)
        for record_id in case.record_ids:
            edge("INVESTIGATED_IN", ref(record_id), k)
    return nodes, edges


async def sync(session: AsyncSession, tenant_id: uuid.UUID) -> bool:
    """Bring the tenant's graph up to date. True when it had to be rebuilt."""
    fingerprint = await _fingerprint(session, tenant_id)
    tenant = str(tenant_id)
    async with _graph() as graph:
        found = await (await graph.run(
            "MATCH (s:GraphState {tenant_id: $tenant}) RETURN s.fingerprint AS f",
            tenant=tenant)).single()
        if found and found["f"] == fingerprint:
            return False
        nodes, edges = await _project(session, tenant_id)
        for label, field in (("Entity", "key"), ("GraphState", "tenant_id")):
            await (await graph.run(
                f"CREATE CONSTRAINT {label.lower()}_{field} IF NOT EXISTS "
                f"FOR (n:{label}) REQUIRE n.{field} IS UNIQUE")).consume()

        async def rebuild(tx):
            # Writing the state node first locks it, so two rebuilds cannot interleave.
            await tx.run("MERGE (s:GraphState {tenant_id: $tenant}) SET s.fingerprint = $f",
                         tenant=tenant, f=fingerprint)
            await tx.run("MATCH (n:Entity {tenant_id: $tenant}) DETACH DELETE n", tenant=tenant)
            # Labels and types come from the fixed names above, never from data.
            for label, items in nodes.items():
                await tx.run(f"UNWIND $rows AS row CREATE (n:Entity:{label}) SET n = row",
                             rows=list(items.values()))
            for type_, items in edges.items():
                await tx.run(
                    "UNWIND $rows AS row MATCH (a:Entity {key: row.a}), (b:Entity {key: row.b}) "
                    f"MERGE (a)-[:{type_}]->(b)", rows=items)

        await graph.execute_write(rebuild)
    return True


async def _query(graph, cypher: str, **parameters) -> list[dict]:
    return await (await graph.run(cypher, **parameters)).data()


async def vendor_signals(session: AsyncSession, tenant_id: uuid.UUID,
                         vendor_id: uuid.UUID) -> list[dict]:
    """Relationships worth a person's attention. Each carries the path that shows it."""
    await sync(session, tenant_id)
    values = {"key": f"{tenant_id}:{vendor_id}", "tenant": str(tenant_id)}
    async with _graph() as graph:
        shared = await _query(graph, """
            MATCH (v:Vendor {key: $key})-[:ASSOCIATED_WITH]->(a)<-[:ASSOCIATED_WITH]-(o:Vendor)
            WHERE o.tenant_id = $tenant AND o <> v
            RETURN v.name AS vendor, a.name AS through, o.pg_id AS other_id, o.name AS other
            ORDER BY other, through""", **values)
        diverted = await _query(graph, """
            MATCH (p:Payment)-[:PAID_TO]->(v:Vendor {key: $key}),
                  (p)-[:PAID_INTO]->(a)<-[:ASSOCIATED_WITH]-(o:Vendor)
            WHERE o.tenant_id = $tenant AND o <> v AND NOT (v)-[:ASSOCIATED_WITH]->(a)
            RETURN v.name AS vendor, a.name AS through, o.pg_id AS other_id, o.name AS other,
                   count(p) AS payments
            ORDER BY other""", **values)
        approvers = await _query(graph, """
            MATCH (v:Vendor {key: $key})-[:ASSOCIATED_WITH]->()<-[:ASSOCIATED_WITH]-(o:Vendor)
            WHERE o.tenant_id = $tenant AND o <> v
            MATCH (e:Employee)-[:APPROVED]->()-[:ORDERED_FROM]->(v)
            WHERE (e)-[:APPROVED]->()-[:ORDERED_FROM]->(o)
            RETURN DISTINCT v.name AS vendor, e.name AS through, o.pg_id AS other_id,
                   o.name AS other ORDER BY other, through""", **values)
    return (
        [{"type": "shared_attribute", "other_vendor_id": r["other_id"],
          "path": "{} and {} both use {}".format(
              *sorted((r["vendor"], r["other"])), r["through"])} for r in shared]
        + [{"type": "paid_to_other_vendors_account", "other_vendor_id": r["other_id"],
            "path": f"{r['payments']} payment(s) to {r['vendor']} went to {r['through']}, "
                    f"registered to {r['other']}"} for r in diverted]
        + [{"type": "same_approver", "other_vendor_id": r["other_id"],
            "path": f"{r['through']} approved orders for both {r['vendor']} and {r['other']}, "
                    "which share details"} for r in approvers])


async def neighbourhood(session: AsyncSession, tenant_id: uuid.UUID, record_id: uuid.UUID,
                        hops: int) -> dict:
    await sync(session, tenant_id)
    hops = max(1, min(int(hops), MAX_HOPS))  # an integer in a fixed range, safe to inline
    values = {"key": f"{tenant_id}:{record_id}", "tenant": str(tenant_id)}
    async with _graph() as graph:
        found = await _query(graph, f"""
            MATCH (s:Entity {{key: $key}})
            MATCH p = (s)-[*0..{hops}]-(n:Entity)
            WHERE all(x IN nodes(p) WHERE x.tenant_id = $tenant)
              AND all(x IN nodes(p)[1..-1] WHERE NOT x.kind IN $hubs)
            RETURN n.key AS key, n.pg_id AS id, n.kind AS kind, n.name AS name,
                   min(length(p)) AS depth
            ORDER BY depth, kind, name LIMIT $limit""",
            hubs=HUBS, limit=MAX_NODES + 1, **values)
        nodes = found[:MAX_NODES]
        edges = await _query(graph, """
            MATCH (a:Entity)-[r]->(b:Entity) WHERE a.key IN $keys AND b.key IN $keys
            RETURN a.pg_id AS source, type(r) AS type, b.pg_id AS target
            ORDER BY type, source, target""", keys=[n.pop("key") for n in nodes])
    return {"nodes": nodes, "edges": edges, "truncated": len(found) > MAX_NODES}
