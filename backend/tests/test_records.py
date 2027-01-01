import io
import uuid

import openpyxl
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from tests.helpers import add_user, new_email, register

PDF = b"%PDF-1.4\n% test file\n"


async def vendor(account, code="V1", **extra) -> str:
    response = await account.post("/api/vendors", json={"code": code, "name": f"Vendor {code}",
                                                        **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def invoice(account, vendor_id, number="INV-1", total="118.00") -> str:
    response = await account.post("/api/invoices", json={
        "number": number, "vendor_id": vendor_id, "issued_on": "2026-06-01",
        "subtotal": "100.00", "tax_amount": "18.00", "total": total})
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_vendor_crud_masks_and_encrypts_sensitive_numbers(make_client, database):
    admin = await register(make_client())
    vendor_id = await vendor(admin, bank_account="DEMO123456789", tax_id="00DEMO0001F1Z1")
    detail = (await admin.get(f"/api/vendors/{vendor_id}")).json()
    assert detail["bank_accounts"][0]["account_last4"] == "6789"
    assert "DEMO123456789" not in str(detail) and "00DEMO0001F1Z1" not in str(detail)
    changed = await admin.patch(f"/api/vendors/{vendor_id}", json={"status": "inactive"})
    assert changed.json()["status"] == "inactive"
    assert (await admin.patch(f"/api/vendors/{vendor_id}", json={"name": None})).status_code == 422
    assert (await admin.post("/api/vendors", json={"code": "V1", "name": "x"})).status_code == 409

    engine = create_async_engine(database["owner"])
    async with engine.begin() as c:
        await c.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                        {"t": (await admin.get("/api/me")).json()["organization_id"]})
        # The owner is filtered too (forced RLS), so this reads only this tenant.
        stored = (await c.execute(text("SELECT account_encrypted FROM vendor_bank_accounts"))).all()
    await engine.dispose()
    assert len(stored) == 1 and "DEMO123456789" not in stored[0][0]


async def test_payment_posts_a_transaction_and_duplicate_invoices_are_storable(make_client):
    admin = await register(make_client())
    vendor_id = await vendor(admin)
    first = await invoice(admin, vendor_id)
    await invoice(admin, vendor_id)  # same number again: must be kept so it can be detected
    paid = await admin.post("/api/payments", json={
        "reference": "UTR1", "vendor_id": vendor_id, "invoice_id": first,
        "paid_on": "2026-06-30", "amount": "118.00"})
    assert paid.status_code == 201
    transactions = (await admin.get("/api/transactions")).json()["items"]
    assert [(t["kind"], t["amount"]) for t in transactions] == [("payment", "118.00")]
    detail = (await admin.get(f"/api/vendors/{vendor_id}")).json()
    assert (detail["invoice_count"], detail["invoiced_total"], detail["paid_total"]) == \
        (2, "236.00", "118.00")


async def test_references_cannot_cross_vendors_or_tenants(make_client):
    a, b = await register(make_client()), await register(make_client())
    a_vendor, a_other, b_vendor = await vendor(a), await vendor(a, "V2"), await vendor(b)
    a_invoice = await invoice(a, a_vendor)
    wrong_vendor = await a.post("/api/payments", json={
        "reference": "U", "vendor_id": a_other, "invoice_id": a_invoice,
        "paid_on": "2026-06-30", "amount": "1.00"})
    assert wrong_vendor.status_code == 422
    for url in (f"/api/vendors/{a_vendor}", f"/api/invoices/{a_invoice}"):
        assert (await b.get(url)).status_code == 404
    stolen = await b.post("/api/payments", json={
        "reference": "U", "vendor_id": b_vendor, "invoice_id": a_invoice,
        "paid_on": "2026-06-30", "amount": "1.00"})
    assert stolen.status_code == 404
    assert (await b.get("/api/invoices")).json()["items"] == []


async def test_database_refuses_to_change_financial_records(make_client, database):
    admin = await register(make_client())
    await invoice(admin, await vendor(admin))
    org = (await admin.get("/api/me")).json()["organization_id"]
    engine = create_async_engine(database["app"])
    for statement in ("UPDATE invoices SET total = 0", "DELETE FROM invoices",
                      "DELETE FROM vendors", "UPDATE payments SET amount = 1"):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with engine.begin() as c:
                await c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
                await c.execute(text(statement))
    await engine.dispose()


async def test_record_permissions_follow_roles(make_client):
    admin = await register(make_client())
    reviewer, _ = await add_user(admin, make_client(), "read_only_reviewer")
    assert (await reviewer.get("/api/vendors")).status_code == 200
    assert (await reviewer.post("/api/vendors", json={"code": "A", "name": "B"})).status_code == 403
    upload = await reviewer.post("/api/documents/upload", data={"kind": "other"},
                                 files={"file": ("a.pdf", PDF)})
    assert upload.status_code == 403


async def test_pagination_visits_every_row_once_even_with_equal_sort_values(make_client):
    admin = await register(make_client())
    vendor_id = await vendor(admin)
    created = {await invoice(admin, vendor_id, f"N{i}") for i in range(7)}  # same issue date
    seen, cursor = [], ""
    while True:
        page = (await admin.get(f"/api/invoices?limit=3{cursor}")).json()
        seen += [i["id"] for i in page["items"]]
        if not page["next_cursor"]:
            break
        cursor = f"&cursor={page['next_cursor']}"
    assert len(seen) == 7 and set(seen) == created
    assert (await admin.get("/api/invoices?cursor=garbage")).status_code == 422


async def test_upload_is_checked_by_content_and_deduplicated(make_client):
    a, b = await register(make_client()), await register(make_client())

    async def send(who, name, content, kind="other"):
        return await who.post("/api/documents/upload", data={"kind": kind},
                              files={"file": (name, content)})

    first = await send(a, "../../etc/evil name.pdf", PDF)
    assert first.status_code == 202 and first.json()["filename"] == "evil name.pdf"
    assert (await send(a, "copy.pdf", PDF)).json()["duplicate"] is True
    assert (await send(b, "copy.pdf", PDF)).json()["duplicate"] is False  # per tenant
    for name, content, code in (("x.pdf", b"MZ\x90 not a pdf", 415), ("x.exe", PDF, 415),
                                ("x.docx", b"PK\x03\x04broken", 415), ("x.pdf", b"", 422),
                                ("x.csv", b"a,\x00b", 415)):
        assert (await send(a, name, content)).status_code == code, name
    assert (await send(a, "y.pdf", PDF + b"z", "nonsense")).status_code == 422

    document = first.json()["id"]
    download = await a.get(f"/api/documents/{document}/file")
    assert download.content == PDF
    assert download.headers["content-disposition"].startswith("attachment")
    for suffix in ("", "/status", "/file"):
        assert (await b.get(f"/api/documents/{document}{suffix}")).status_code == 404


async def test_oversized_upload_is_rejected(make_client, monkeypatch):
    from app.core.config import get_settings

    admin = await register(make_client())
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 10)
    response = await admin.post("/api/documents/upload", data={"kind": "other"},
                                files={"file": ("big.pdf", PDF)})
    assert response.status_code == 413


async def test_import_saves_good_rows_and_reports_bad_ones(make_client):
    admin = await register(make_client())
    await vendor(admin)

    async def send(kind, name, content):
        response = await admin.post("/api/imports", data={"record_type": kind},
                                    files={"file": (name, content)})
        assert response.status_code == 200, response.text
        return response.json()

    result = await send("invoices", "i.csv", (
        b"number,vendor_code,issued_on,subtotal,tax_amount,total\n"
        b"A1,V1,2026-06-01,100,18,118\n"
        b"A2,NOPE,2026-06-01,100,18,118\n"
        b"A3,V1,not-a-date,100,18,118\n"
        b"A4,V1,2026-06-02,10,1.8,11.8\n"))
    assert (result["created"], result["failed"]) == (2, 2)
    assert [e["row"] for e in result["errors"]] == [3, 4]

    book = openpyxl.Workbook()
    book.active.append(["code", "name"])
    book.active.append(["X9", "From workbook"])
    book.active.append(["V1", "Duplicate code"])
    out = io.BytesIO()
    book.save(out)
    result = await send("vendors", "v.xlsx", out.getvalue())
    assert (result["created"], result["failed"]) == (1, 1)
    assert (await admin.get("/api/dashboard/overview")).json()["invoices"] == 2


async def test_seeding_loads_every_record_into_one_demo_tenant(make_client):
    from app.demo.seed import seed_organization

    email = new_email("seed")
    tenant_id, data, ids, _ = await seed_organization(42, {email: "org_admin"})
    client = make_client()
    headers = {"X-Test-User": email}
    me = (await client.get("/api/me", headers=headers)).json()
    assert me["is_demo"] and uuid.UUID(me["organization_id"]) == tenant_id
    overview = (await client.get("/api/dashboard/overview", headers=headers)).json()
    assert {k: overview[k] for k in ("vendors", "purchase_orders", "invoices", "payments",
                                     "documents", "transactions")} == {
        "vendors": 50, "purchase_orders": 150, "invoices": 200, "payments": 200,
        "documents": 247, "transactions": 203}
    other = await register(make_client())
    assert (await other.get("/api/vendors")).json()["items"] == []
