import uuid
from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import Computed, Numeric, String
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.models.identity import Base, Timestamps

Money = Numeric(18, 2)
Quantity = Numeric(14, 3)


class Record(Timestamps):
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID]


class Document(Base, Record):
    __tablename__ = "documents"
    kind: Mapped[str] = mapped_column(String(30))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="uploaded")
    uploaded_by: Mapped[uuid.UUID | None]
    detected_kind: Mapped[str | None]
    page_count: Mapped[int | None]
    ocr_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    suspicious: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    claimed_at: Mapped[datetime | None]


class DocumentPage(Base, Record):
    __tablename__ = "document_pages"
    document_id: Mapped[uuid.UUID]
    ordinal: Mapped[int]
    page: Mapped[int | None]
    locator: Mapped[str]
    text: Mapped[str]
    method: Mapped[str]


class DocumentChunk(Base, Record):
    __tablename__ = "document_chunks"
    document_id: Mapped[uuid.UUID]
    ordinal: Mapped[int]
    page: Mapped[int | None]
    locator: Mapped[str]
    text: Mapped[str]
    context: Mapped[str]
    char_start: Mapped[int]
    char_end: Mapped[int]
    embedding: Mapped[list[float]] = mapped_column(Vector(384), deferred=True)
    search: Mapped[str] = mapped_column(TSVECTOR, Computed("''", persisted=True), deferred=True)


class Department(Base, Record):
    __tablename__ = "departments"
    name: Mapped[str]


class Employee(Base, Record):
    __tablename__ = "employees"
    code: Mapped[str]
    full_name: Mapped[str]
    title: Mapped[str]
    department_id: Mapped[uuid.UUID]


class ApprovalLimit(Base, Record):
    __tablename__ = "approval_limits"
    title: Mapped[str]
    max_amount: Mapped[Decimal | None] = mapped_column(Money)


class Vendor(Base, Record):
    __tablename__ = "vendors"
    code: Mapped[str]
    name: Mapped[str]
    category: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="active")
    address: Mapped[str | None]
    phone: Mapped[str | None]
    email: Mapped[str | None]
    tax_id_encrypted: Mapped[str | None]
    tax_id_hash: Mapped[str | None]
    tax_id_last4: Mapped[str | None]


class VendorBankAccount(Base, Record):
    __tablename__ = "vendor_bank_accounts"
    vendor_id: Mapped[uuid.UUID]
    account_encrypted: Mapped[str]
    account_hash: Mapped[str]
    account_last4: Mapped[str]
    ifsc: Mapped[str | None]


class Contract(Base, Record):
    __tablename__ = "contracts"
    vendor_id: Mapped[uuid.UUID]
    number: Mapped[str]
    title: Mapped[str]
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    document_id: Mapped[uuid.UUID | None]


class Policy(Base, Record):
    __tablename__ = "policies"
    code: Mapped[str]
    title: Mapped[str]
    version: Mapped[str]
    effective_from: Mapped[date]
    document_id: Mapped[uuid.UUID | None]


class PurchaseOrder(Base, Record):
    __tablename__ = "purchase_orders"
    number: Mapped[str]
    vendor_id: Mapped[uuid.UUID]
    department_id: Mapped[uuid.UUID]
    contract_id: Mapped[uuid.UUID | None]
    ordered_on: Mapped[date]
    subtotal: Mapped[Decimal] = mapped_column(Money)
    tax_amount: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(default="INR")


class PoLine(Base, Record):
    __tablename__ = "po_lines"
    purchase_order_id: Mapped[uuid.UUID]
    line_no: Mapped[int]
    description: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    unit_price: Mapped[Decimal] = mapped_column(Money)


class GoodsReceipt(Base, Record):
    __tablename__ = "goods_receipts"
    po_line_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    received_on: Mapped[date]


class Invoice(Base, Record):
    __tablename__ = "invoices"
    number: Mapped[str]
    number_normalised: Mapped[str]
    vendor_id: Mapped[uuid.UUID]
    purchase_order_id: Mapped[uuid.UUID | None]
    document_id: Mapped[uuid.UUID | None]
    issued_on: Mapped[date]
    subtotal: Mapped[Decimal] = mapped_column(Money)
    tax_amount: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(default="INR")


class InvoiceLine(Base, Record):
    __tablename__ = "invoice_lines"
    invoice_id: Mapped[uuid.UUID]
    line_no: Mapped[int]
    description: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    unit_price: Mapped[Decimal] = mapped_column(Money)


class Payment(Base, Record):
    __tablename__ = "payments"
    reference: Mapped[str]
    vendor_id: Mapped[uuid.UUID]
    invoice_id: Mapped[uuid.UUID | None]
    paid_on: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(default="INR")
    account_hash: Mapped[str | None]
    account_last4: Mapped[str | None]


class ExpenseClaim(Base, Record):
    __tablename__ = "expense_claims"
    number: Mapped[str]
    employee_id: Mapped[uuid.UUID]
    category: Mapped[str]
    description: Mapped[str]
    spent_on: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(default="INR")


class Transaction(Base, Record):
    __tablename__ = "transactions"
    kind: Mapped[str]
    reference: Mapped[str]
    occurred_on: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(default="INR")
    vendor_id: Mapped[uuid.UUID | None]
    payment_id: Mapped[uuid.UUID | None]
    expense_claim_id: Mapped[uuid.UUID | None]


class TransactionApproval(Base, Record):
    __tablename__ = "transaction_approvals"
    approver_id: Mapped[uuid.UUID]
    purchase_order_id: Mapped[uuid.UUID | None]
    invoice_id: Mapped[uuid.UUID | None]
    expense_claim_id: Mapped[uuid.UUID | None]
    approved_on: Mapped[date]
    approved_amount: Mapped[Decimal] = mapped_column(Money)
