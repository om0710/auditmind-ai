"""Dashboard, approvals queue, timeline and evidence views use real rows and stay scoped."""

from decimal import Decimal

from tests.helpers import add_user, register
from tests.test_investigations import investigate, seeded


async def test_insight_views(make_client):
    client, tenant, data, _ = await seeded(make_client)
    before = (await client.get("/api/dashboard/risk")).json()
    assert before["open_cases"] == 0 and before["exposure"] is None  # no data, not zero

    await client.post("/api/monitoring/run")
    cases = (await client.get("/api/cases")).json()["items"]
    number = next(v["number"] for v in data.rows["invoices"] if v["key"] == "I001")
    details = [(await client.get(f"/api/cases/{c['id']}")).json() for c in cases]
    abc = next(d for d in details if any(number in a["title"] for a in d["alerts"]))["case"]
    await investigate(client, tenant, abc["id"], None)

    after = (await client.get("/api/dashboard/risk")).json()
    assert after["open_cases"] == len(cases) == sum(b["count"] for b in after["by_severity"])
    assert Decimal(after["exposure"]) == Decimal("200000") and after["investigated"] == 1
    assert after["pending_approvals"] == 1 and after["by_vendor"] and after["by_department"]
    queue = (await client.get("/api/approvals")).json()
    assert [q["case"]["id"] for q in queue] == [abc["id"]]

    moments = (await client.get(f"/api/cases/{abc['id']}/timeline")).json()
    assert [m["on"] for m in moments] == sorted(m["on"] for m in moments)
    assert {"ordered", "invoiced", "paid"} <= {m["kind"] for m in moments}
    invoice = next(m for m in moments if m["kind"] == "invoiced")
    view = (await client.get(f"/api/record-views/{invoice['record_id']}")).json()
    assert view["kind"] == "Invoice" and view["lines"]
    assert {"label": "Total", "value": "800000.00", "money": True} in view["facts"]
    found = (await client.get(f"/api/vendors/{view['vendor_id']}/cases")).json()
    assert abc["id"] in [c["id"] for c in found]

    other = await register(make_client())
    for url in (f"/api/record-views/{invoice['record_id']}", f"/api/cases/{abc['id']}/timeline",
                f"/api/vendors/{view['vendor_id']}/cases"):
        assert (await other.get(url)).status_code == 404, url
    assert (await other.get("/api/approvals")).status_code == 403  # admins do not decide
    assert (await other.get("/api/dashboard/risk")).json()["open_cases"] == 0
    reviewer, _ = await add_user(other, make_client(), "read_only_reviewer")
    assert (await reviewer.get("/api/approvals")).status_code == 403
