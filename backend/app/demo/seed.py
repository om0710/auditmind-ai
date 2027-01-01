"""Create the demo organization: python -m app.demo.seed [--seed 42]"""

import argparse
import asyncio
import json
import os
import secrets
import uuid
from pathlib import Path

from sqlalchemy import text

from app.core import crypto, security
from app.database.session import dispose_engine, new_session, set_tenant
from app.demo import render
from app.demo.generator import COMPANY, MARK, Dataset, generate
from app.models import records as m
from app.models.identity import Organization, User, UserRole
from app.services import audit, documents

# Labels and local logins are written here (the repository root by default).
ROOT = Path(os.environ.get("SEED_OUTPUT_DIR") or Path(__file__).resolve().parents[3])
ACCOUNTS = {"bpc.admin@example.com": "org_admin", "bpc.manager@example.com": "audit_manager",
            "bpc.auditor@example.com": "internal_auditor"}


async def load(session, tenant_id: uuid.UUID, data: Dataset, uploader: uuid.UUID) -> dict:
    """Insert the dataset for one tenant and return key -> record ID."""
    ids: dict[str, uuid.UUID] = {}

    def new(key: str) -> uuid.UUID:
        ids[key] = uuid.uuid5(tenant_id, key)
        return ids[key]

    async def add(objects: list) -> None:
        session.add_all(objects)
        await session.flush()

    files = [(d["filename"], render.RENDERERS[d["format"]](d["lines"]), d["kind"], d["key"])
             for d in data.documents]
    files.append(("payment-register.xlsx", render.payment_register(data.rows["payments"]),
                  "payment_register", "register"))
    files.append(("vendor-master.csv", render.vendor_master(data.rows["vendors"]),
                  "vendor_master", "vendor-master"))
    for filename, content, kind, key in files:
        document, _ = await documents.store(session, tenant_id, uploader, filename, content, kind)
        ids[f"doc:{key}"] = document.id

    rows = data.rows
    await add([m.Department(id=new(r["key"]), tenant_id=tenant_id, name=r["name"])
               for r in rows["departments"]])
    await add([m.ApprovalLimit(tenant_id=tenant_id, title=r["title"], max_amount=r["max_amount"])
               for r in rows["approval_limits"]])
    await add([m.Employee(id=new(r["key"]), tenant_id=tenant_id, code=r["code"],
                          full_name=r["full_name"], title=r["title"],
                          department_id=ids[r["department"]]) for r in rows["employees"]])
    vendors, accounts = [], []
    for r in rows["vendors"]:
        vendor = m.Vendor(id=new(r["key"]), tenant_id=tenant_id,
                          **{k: r[k] for k in ("code", "name", "category", "address", "phone",
                                               "email")})
        vendor.tax_id_encrypted, vendor.tax_id_hash, vendor.tax_id_last4 = \
            crypto.protect(r["tax_id"])
        vendors.append(vendor)
        cipher, digest, last4 = crypto.protect(r["bank_account"])
        accounts.append(m.VendorBankAccount(
            tenant_id=tenant_id, vendor_id=vendor.id, account_encrypted=cipher,
            account_hash=digest, account_last4=last4, ifsc=r["ifsc"]))
    await add(vendors)
    await add(accounts)
    await add([m.Contract(id=new(r["key"]), tenant_id=tenant_id, vendor_id=ids[r["vendor"]],
                          number=r["number"], title=r["title"], starts_on=r["starts_on"],
                          ends_on=r["ends_on"], document_id=ids[f"doc:{r['document']}"])
               for r in rows["contracts"]])
    await add([m.Policy(id=new(r["key"]), tenant_id=tenant_id, code=r["code"], title=r["title"],
                        version=r["version"], effective_from=r["effective_from"],
                        document_id=ids[f"doc:{r['document']}"]) for r in rows["policies"]])

    header = ("number", "ordered_on", "subtotal", "tax_amount", "total")
    await add([m.PurchaseOrder(
        id=new(r["key"]), tenant_id=tenant_id, vendor_id=ids[r["vendor"]],
        department_id=ids[r["department"]],
        contract_id=ids[r["contract"]] if r["contract"] else None,
        **{k: r[k] for k in header}) for r in rows["purchase_orders"]])
    await add([m.PoLine(id=new(f"{r['key']}/{n}"), tenant_id=tenant_id,
                        purchase_order_id=ids[r["key"]], line_no=n, description=d, quantity=q,
                        unit_price=price)
               for r in rows["purchase_orders"] for n, (d, q, price) in enumerate(r["lines"], 1)])
    await add([m.GoodsReceipt(tenant_id=tenant_id, po_line_id=ids[f"{r['po']}/{r['line_no']}"],
                              quantity=r["quantity"], received_on=r["received_on"])
               for r in rows["goods_receipts"]])
    await add([m.Invoice(
        id=new(r["key"]), tenant_id=tenant_id, number=r["number"],
        number_normalised=crypto.normalise(r["number"]), vendor_id=ids[r["vendor"]],
        purchase_order_id=ids[r["po"]] if r["po"] else None,
        document_id=ids[f"doc:{r['document']}"],
        **{k: r[k] for k in ("issued_on", "subtotal", "tax_amount", "total")})
        for r in rows["invoices"]])
    await add([m.InvoiceLine(tenant_id=tenant_id, invoice_id=ids[r["key"]], line_no=n,
                             description=d, quantity=q, unit_price=price)
               for r in rows["invoices"] for n, (d, q, price) in enumerate(r["lines"], 1)])

    payments = []
    for r in rows["payments"]:
        _, digest, last4 = crypto.protect(r["bank_account"])
        payments.append(m.Payment(
            id=new(r["key"]), tenant_id=tenant_id, reference=r["reference"],
            vendor_id=ids[r["vendor"]], invoice_id=ids[r["invoice"]] if r["invoice"] else None,
            paid_on=r["paid_on"], amount=r["amount"], account_hash=digest, account_last4=last4))
    await add(payments)
    claims = [m.ExpenseClaim(
        id=new(r["key"]), tenant_id=tenant_id, employee_id=ids[r["employee"]],
        **{k: r[k] for k in ("number", "category", "description", "spent_on", "amount")})
        for r in rows["expense_claims"]]
    await add(claims)
    await add([m.Transaction(tenant_id=tenant_id, kind="payment", reference=p.reference,
                             occurred_on=p.paid_on, amount=p.amount, vendor_id=p.vendor_id,
                             payment_id=p.id) for p in payments]
              + [m.Transaction(tenant_id=tenant_id, kind="expense", reference=c.number,
                               occurred_on=c.spent_on, amount=c.amount, expense_claim_id=c.id)
                 for c in claims])
    await add([m.TransactionApproval(
        tenant_id=tenant_id, approver_id=ids[r["approver"]], purchase_order_id=ids[r["po"]],
        approved_on=r["approved_on"], approved_amount=r["approved_amount"])
        for r in rows["approvals"]])
    return ids


def write_labels(data: Dataset, ids: dict, path: Path) -> None:
    """Ground truth for evaluation. Kept outside the database so no agent can read it."""
    scenarios = [s | {"record_ids": [str(ids[k]) for k in s["record_keys"]]}
                 for s in data.scenarios]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"notice": MARK, "seed": data.seed, "scenarios": scenarios},
                               indent=2, default=str) + "\n")


async def seed_organization(seed: int, emails: dict[str, str] = ACCOUNTS):
    """Create the organization, users and records in one transaction."""
    data = generate(seed)
    tenant_id = uuid.uuid4()
    passwords = {email: f"demo-{secrets.token_hex(8)}" for email in emails}
    async with new_session() as session:
        for email in emails:
            found = await session.execute(text("SELECT 1 FROM auth_find_user(:e)"), {"e": email})
            if found.first():
                raise SystemExit(f"{email} already exists: the demo company is already seeded.")
        await set_tenant(session, tenant_id)
        session.add(Organization(id=tenant_id, name=COMPANY, is_demo=True))
        await session.flush()
        users = [User(id=uuid.uuid4(), tenant_id=tenant_id, email=email,
                      full_name=f"Demo {role.replace('_', ' ').title()}",
                      password_hash=security.hash_password(passwords[email]))
                 for email, role in emails.items()]
        session.add_all(users)
        await session.flush()
        session.add_all(UserRole(tenant_id=tenant_id, user_id=u.id, role=emails[u.email])
                        for u in users)
        ids = await load(session, tenant_id, data, users[0].id)
        await audit.record(session, tenant_id, "demo.seeded", None, "organization", tenant_id,
                           {"seed": seed})
        await session.commit()
    return tenant_id, data, ids, passwords


async def main(seed: int) -> None:
    _, data, ids, passwords = await seed_organization(seed)
    await dispose_engine()
    write_labels(data, ids, ROOT / "data" / "evaluation" / f"labels-seed{seed}.json")
    accounts = ROOT / ".local" / "demo-company-accounts.txt"
    accounts.parent.mkdir(exist_ok=True)
    accounts.touch(mode=0o600)
    accounts.write_text("Local demo accounts for the seeded company.\n" + "".join(
        f"{email}  {password}\n" for email, password in passwords.items()))
    counts = {name: len(rows) for name, rows in data.rows.items()}
    print(f"Seeded {COMPANY}: {counts}, documents={len(data.documents) + 2}, "
          f"scenarios={len(data.scenarios)}\nLogins: {accounts}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    asyncio.run(main(parser.parse_args().seed))
