"""Creation rules for business records. Callers own the transaction."""

import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.errors import ApiError
from app.models import records as m
from app.schemas import records as s
from app.services import audit

CENT = Decimal("0.01")


async def _flush(session: AsyncSession, what: str) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        if "unique" in str(exc.orig).lower():
            raise ApiError(409, f"{what} already exists") from None
        raise ApiError(422, f"Invalid {what.lower()}", "A referenced record or value is invalid.") \
            from None


async def owned(session: AsyncSession, model, tenant_id: uuid.UUID, row_id: uuid.UUID):
    """Fetch one of the tenant's rows. Another tenant's row looks exactly like a missing one."""
    row = await session.scalar(
        select(model).where(model.id == row_id, model.tenant_id == tenant_id))
    if row is None:
        raise ApiError(404, f"{model.__name__} not found")
    return row


async def _done(session, tenant_id, actor_id, kind: str, row) -> None:
    await audit.record(session, tenant_id, f"{kind}.created", actor_id, kind, row.id)


async def create_vendor(session: AsyncSession, tenant_id: uuid.UUID, actor_id: uuid.UUID,
                        data: s.VendorIn) -> m.Vendor:
    vendor = m.Vendor(id=uuid.uuid4(), tenant_id=tenant_id,
                      **data.model_dump(exclude={"tax_id", "bank_account", "ifsc"}))
    if data.tax_id:
        vendor.tax_id_encrypted, vendor.tax_id_hash, vendor.tax_id_last4 = \
            crypto.protect(data.tax_id)
    session.add(vendor)
    await _flush(session, "Vendor")
    if data.bank_account:
        cipher, digest, last4 = crypto.protect(data.bank_account)
        session.add(m.VendorBankAccount(
            tenant_id=tenant_id, vendor_id=vendor.id, account_encrypted=cipher,
            account_hash=digest, account_last4=last4, ifsc=data.ifsc))
    await _done(session, tenant_id, actor_id, "vendor", vendor)
    return vendor


def _lines(model, parent: str, parent_id: uuid.UUID, tenant_id: uuid.UUID, lines):
    return [model(tenant_id=tenant_id, line_no=n, **{parent: parent_id}, **line.model_dump())
            for n, line in enumerate(lines, 1)]


async def create_purchase_order(session, tenant_id, actor_id, data: s.PurchaseOrderIn):
    await owned(session, m.Vendor, tenant_id, data.vendor_id)
    await owned(session, m.Department, tenant_id, data.department_id)
    if data.contract_id:
        contract = await owned(session, m.Contract, tenant_id, data.contract_id)
        if contract.vendor_id != data.vendor_id:
            raise ApiError(422, "Contract belongs to a different vendor")
    subtotal = sum(((line.quantity * line.unit_price).quantize(CENT, ROUND_HALF_UP)
                    for line in data.lines), Decimal(0))
    order = m.PurchaseOrder(
        id=uuid.uuid4(), tenant_id=tenant_id, subtotal=subtotal,
        total=subtotal + data.tax_amount, **data.model_dump(exclude={"lines"}))
    session.add(order)
    await _flush(session, "Purchase order")
    session.add_all(_lines(m.PoLine, "purchase_order_id", order.id, tenant_id, data.lines))
    await _done(session, tenant_id, actor_id, "purchase_order", order)
    return order


async def create_invoice(session, tenant_id, actor_id, data: s.InvoiceIn):
    await owned(session, m.Vendor, tenant_id, data.vendor_id)
    if data.purchase_order_id:
        await owned(session, m.PurchaseOrder, tenant_id, data.purchase_order_id)
    if data.document_id:
        await owned(session, m.Document, tenant_id, data.document_id)
    invoice = m.Invoice(id=uuid.uuid4(), tenant_id=tenant_id,
                        number_normalised=crypto.normalise(data.number),
                        **data.model_dump(exclude={"lines"}))
    session.add(invoice)
    await _flush(session, "Invoice")
    session.add_all(_lines(m.InvoiceLine, "invoice_id", invoice.id, tenant_id, data.lines))
    await _done(session, tenant_id, actor_id, "invoice", invoice)
    return invoice


async def create_payment(session, tenant_id, actor_id, data: s.PaymentIn):
    await owned(session, m.Vendor, tenant_id, data.vendor_id)
    if data.invoice_id:
        invoice = await owned(session, m.Invoice, tenant_id, data.invoice_id)
        if invoice.vendor_id != data.vendor_id:
            raise ApiError(422, "Invoice belongs to a different vendor")
    payment = m.Payment(id=uuid.uuid4(), tenant_id=tenant_id,
                        **data.model_dump(exclude={"bank_account"}))
    if data.bank_account:
        _, payment.account_hash, payment.account_last4 = crypto.protect(data.bank_account)
    session.add(payment)
    await _flush(session, "Payment")
    session.add(m.Transaction(
        tenant_id=tenant_id, kind="payment", reference=data.reference, occurred_on=data.paid_on,
        amount=data.amount, vendor_id=data.vendor_id, payment_id=payment.id))
    await _done(session, tenant_id, actor_id, "payment", payment)
    return payment


async def create_transaction(session, tenant_id, actor_id, data: s.TransactionIn):
    if data.vendor_id:
        await owned(session, m.Vendor, tenant_id, data.vendor_id)
    row = m.Transaction(id=uuid.uuid4(), tenant_id=tenant_id, kind="manual", **data.model_dump())
    session.add(row)
    await _flush(session, "Transaction")
    await _done(session, tenant_id, actor_id, "transaction", row)
    return row
