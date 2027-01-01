"""One tenant's records, loaded once and indexed. Read only.

Loading everything is simple and fast at this project's size (thousands of rows). A larger
deployment would query by time window and vendor instead.
"""

import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import records as m

TABLES = [m.Vendor, m.VendorBankAccount, m.Contract, m.Policy, m.Employee, m.ApprovalLimit,
          m.PurchaseOrder, m.PoLine, m.GoodsReceipt, m.Invoice, m.InvoiceLine, m.Payment,
          m.TransactionApproval, m.ExpenseClaim]


def _group(rows, key: str) -> dict:
    grouped = defaultdict(list)
    for row in rows:
        grouped[getattr(row, key)].append(row)
    return grouped


class Records:
    def __init__(self, tables: dict, chunks, pages):
        self.tables = tables
        self.vendors = {v.id: v for v in tables[m.Vendor]}
        self.accounts = tables[m.VendorBankAccount]
        self.contracts = {c.id: c for c in tables[m.Contract]}
        self.policies = tables[m.Policy]
        self.employees = {e.id: e for e in tables[m.Employee]}
        self.limits = {x.title: x.max_amount for x in tables[m.ApprovalLimit]}
        self.orders = {o.id: o for o in tables[m.PurchaseOrder]}
        self.invoices = {i.id: i for i in tables[m.Invoice]}
        self.payments = {p.id: p for p in tables[m.Payment]}
        self.claims = {c.id: c for c in tables[m.ExpenseClaim]}
        self.po_lines = _group(tables[m.PoLine], "purchase_order_id")
        self.invoice_lines = _group(tables[m.InvoiceLine], "invoice_id")
        self.receipts = _group(tables[m.GoodsReceipt], "po_line_id")
        self.invoices_by_order = _group(tables[m.Invoice], "purchase_order_id")
        self.payments_by_invoice = _group(tables[m.Payment], "invoice_id")
        approvals = tables[m.TransactionApproval]
        self.approvals = {}
        for row in approvals:
            target = row.purchase_order_id or row.invoice_id or row.expense_claim_id
            self.approvals.setdefault(target, []).append(row)
        self.chunks = _group(chunks, "document_id")
        self.pages = _group(pages, "document_id")

    def number(self, record_id: uuid.UUID) -> str:
        """A readable name for any record."""
        for table, field, label in ((self.orders, "number", "Purchase order"),
                                    (self.invoices, "number", "Invoice"),
                                    (self.payments, "reference", "Payment"),
                                    (self.claims, "number", "Expense claim"),
                                    (self.vendors, "name", "Vendor")):
            if record_id in table:
                return f"{label} {getattr(table[record_id], field)}"
        return str(record_id)

    def vendor_of(self, record_id: uuid.UUID) -> uuid.UUID | None:
        if record_id in self.vendors:
            return record_id
        for table in (self.orders, self.invoices, self.payments):
            if record_id in table:
                return table[record_id].vendor_id
        return None

    def linked(self, record_id: uuid.UUID) -> set[uuid.UUID]:
        """The purchase chain a record belongs to: order, its invoices and their payments."""
        found = {record_id}
        payment = self.payments.get(record_id)
        if payment and payment.invoice_id:
            found.add(payment.invoice_id)
        for row_id in list(found):
            invoice = self.invoices.get(row_id)
            if invoice and invoice.purchase_order_id:
                found.add(invoice.purchase_order_id)
        for row_id in list(found):
            found |= {i.id for i in self.invoices_by_order.get(row_id, [])}
        for row_id in list(found):
            found |= {p.id for p in self.payments_by_invoice.get(row_id, [])}
        return found

    def paid(self, invoice_id: uuid.UUID) -> Decimal:
        return sum((p.amount for p in self.payments_by_invoice.get(invoice_id, [])), Decimal(0))

    def vendor_history(self, vendor_id: uuid.UUID) -> dict:
        vendor = self.vendors[vendor_id]
        hashes = {a.account_hash for a in self.accounts if a.vendor_id == vendor_id}
        shared = [{"attribute": "bank account", "vendor": str(a.vendor_id),
                   "vendor_name": self.vendors[a.vendor_id].name,
                   "last4": a.account_last4}
                  for a in self.accounts if a.account_hash in hashes and a.vendor_id != vendor_id]
        shared += [{"attribute": "tax ID", "vendor": str(v.id), "vendor_name": v.name}
                   for v in self.vendors.values()
                   if vendor.tax_id_hash and v.id != vendor_id
                   and v.tax_id_hash == vendor.tax_id_hash]
        amounts = sorted(p.amount for p in self.payments.values() if p.vendor_id == vendor_id)
        return {
            "name": vendor.name, "payments": len(amounts),
            "total_paid": str(sum(amounts, Decimal(0))),
            "largest_payment": str(amounts[-1]) if amounts else "0",
            "orders": sum(o.vendor_id == vendor_id for o in self.orders.values()),
            "shared_attributes": shared}


async def load(session: AsyncSession, tenant_id: uuid.UUID) -> Records:
    async def rows(model):
        return list(await session.scalars(select(model).where(model.tenant_id == tenant_id)))

    tables = {model: await rows(model) for model in TABLES}
    chunks = sorted(await rows(m.DocumentChunk), key=lambda c: c.ordinal)
    pages = sorted(await rows(m.DocumentPage), key=lambda p: p.ordinal)
    return Records(tables, chunks, pages)
