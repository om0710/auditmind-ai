import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.schemas.identity import Strict

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Amount = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2)]
Positive = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]
Qty = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class VendorIn(Strict):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    name: Short
    category: Annotated[str, StringConstraints(max_length=100)] | None = None
    address: Annotated[str, StringConstraints(max_length=400)] | None = None
    phone: Annotated[str, StringConstraints(max_length=30)] | None = None
    email: EmailStr | None = None
    tax_id: Annotated[str, StringConstraints(min_length=4, max_length=30)] | None = None
    bank_account: Annotated[str, StringConstraints(min_length=6, max_length=34)] | None = None
    ifsc: Annotated[str, StringConstraints(max_length=11)] | None = None


class VendorPatch(Strict):
    name: Short | None = None
    category: Annotated[str, StringConstraints(max_length=100)] | None = None
    status: Annotated[str, StringConstraints(pattern="^(active|inactive)$")] | None = None
    address: Annotated[str, StringConstraints(max_length=400)] | None = None
    phone: Annotated[str, StringConstraints(max_length=30)] | None = None
    email: EmailStr | None = None


class VendorOut(Out):
    code: str
    name: str
    category: str | None
    status: str
    address: str | None
    phone: str | None
    email: str | None
    tax_id_last4: str | None


class BankAccountOut(Out):
    account_last4: str
    ifsc: str | None


class VendorDetail(VendorOut):
    bank_accounts: list[BankAccountOut]
    purchase_order_count: int
    invoice_count: int
    invoiced_total: Decimal
    paid_total: Decimal


class LineIn(Strict):
    description: Text
    quantity: Qty
    unit_price: Amount


class LineOut(Out):
    line_no: int
    description: str
    quantity: Decimal
    unit_price: Decimal


class PurchaseOrderIn(Strict):
    number: Code
    vendor_id: uuid.UUID
    department_id: uuid.UUID
    contract_id: uuid.UUID | None = None
    ordered_on: date
    tax_amount: Amount
    lines: list[LineIn] = Field(min_length=1, max_length=200)


class PurchaseOrderOut(Out):
    number: str
    vendor_id: uuid.UUID
    department_id: uuid.UUID
    contract_id: uuid.UUID | None
    ordered_on: date
    subtotal: Decimal
    tax_amount: Decimal
    total: Decimal
    currency: str


class PurchaseOrderDetail(PurchaseOrderOut):
    lines: list[LineOut]


class InvoiceIn(Strict):
    """Amounts are recorded as printed, even when they do not add up."""

    number: Code
    vendor_id: uuid.UUID
    purchase_order_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    issued_on: date
    subtotal: Amount
    tax_amount: Amount
    total: Amount
    lines: list[LineIn] = Field(default_factory=list, max_length=200)


class InvoiceOut(Out):
    number: str
    vendor_id: uuid.UUID
    purchase_order_id: uuid.UUID | None
    document_id: uuid.UUID | None
    issued_on: date
    subtotal: Decimal
    tax_amount: Decimal
    total: Decimal
    currency: str


class InvoiceDetail(InvoiceOut):
    lines: list[LineOut]


class PaymentIn(Strict):
    reference: Code
    vendor_id: uuid.UUID
    invoice_id: uuid.UUID | None = None
    paid_on: date
    amount: Positive
    bank_account: Annotated[str, StringConstraints(min_length=6, max_length=34)] | None = None


class PaymentOut(Out):
    reference: str
    vendor_id: uuid.UUID
    invoice_id: uuid.UUID | None
    paid_on: date
    amount: Decimal
    currency: str
    account_last4: str | None


class TransactionIn(Strict):
    reference: Code
    occurred_on: date
    amount: Positive
    vendor_id: uuid.UUID | None = None


class TransactionOut(Out):
    kind: str
    reference: str
    occurred_on: date
    amount: Decimal
    currency: str
    vendor_id: uuid.UUID | None
    payment_id: uuid.UUID | None
    expense_claim_id: uuid.UUID | None


class NamedOut(Out):
    name: str


class DocumentOut(Out):
    kind: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    status: str
    created_at: datetime
    page_count: int | None
    ocr_confidence: Decimal | None
    suspicious: bool
    note: str | None


class UploadOut(DocumentOut):
    duplicate: bool = False


class DocumentStatus(BaseModel):
    id: uuid.UUID
    status: str
    note: str


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    page: int | None
    locator: str
    method: str
    text: str


class ChunkOut(Out):
    page: int | None
    locator: str
    text: str
    char_start: int
    char_end: int


class DocumentContent(BaseModel):
    document: DocumentOut
    pages: list[PageOut]
    chunks: list[ChunkOut]


class SearchIn(Strict):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]
    kind: str | None = None
    vendor_id: uuid.UUID | None = None
    limit: int = Field(8, ge=1, le=20)


class SearchHit(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    kind: str
    page: int | None
    locator: str
    text: str
    suspicious: bool


class ImportResult(BaseModel):
    created: int
    failed: int
    errors: list[dict]


class Overview(BaseModel):
    vendors: int
    purchase_orders: int
    invoices: int
    payments: int
    transactions: int
    documents: int
    paid_total: Decimal
