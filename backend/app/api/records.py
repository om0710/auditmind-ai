import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, require
from app.core.config import get_settings
from app.core.errors import ApiError
from app.database.session import get_session
from app.models import records as m
from app.rag import search as retrieval
from app.schemas import records as s
from app.services import audit, documents, imports, records, storage
from app.services.paging import paginate

router = APIRouter(prefix="/api", tags=["records"])
read = require("records:read")
write = require("records:write")
upload = require("documents:upload")
Limit = Query(50, ge=1, le=200)


def _scoped(model, principal: Principal, **filters):
    query = select(model).where(model.tenant_id == principal.tenant_id)
    for column, value in filters.items():
        if value is not None:
            query = query.where(getattr(model, column) == value)
    return query


async def _read_upload(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_bytes
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise ApiError(413, "File is too large")
    return content


# --- vendors -----------------------------------------------------------------------------

@router.get("/vendors", response_model=s.Page[s.VendorOut])
async def list_vendors(limit: int = Limit, cursor: str | None = None,
                       q: str | None = Query(None, max_length=100),
                       p: Principal = Depends(read),
                       session: AsyncSession = Depends(get_session)):
    query = _scoped(m.Vendor, p)
    if q:
        query = query.where(m.Vendor.name.icontains(q, autoescape=True))
    return await paginate(session, query, m.Vendor, m.Vendor.name, limit, cursor)


@router.post("/vendors", response_model=s.VendorOut, status_code=201)
async def create_vendor(data: s.VendorIn, p: Principal = Depends(write),
                        session: AsyncSession = Depends(get_session)):
    vendor = await records.create_vendor(session, p.tenant_id, p.user_id, data)
    await session.commit()
    return vendor


@router.get("/vendors/{vendor_id}", response_model=s.VendorDetail)
async def get_vendor(vendor_id: uuid.UUID, p: Principal = Depends(read),
                     session: AsyncSession = Depends(get_session)):
    vendor = await records.owned(session, m.Vendor, p.tenant_id, vendor_id)

    async def total(expression, model):
        return await session.scalar(select(expression).where(
            model.tenant_id == p.tenant_id, model.vendor_id == vendor_id))

    accounts = list(await session.scalars(_scoped(m.VendorBankAccount, p, vendor_id=vendor_id)))
    return s.VendorDetail(
        **s.VendorOut.model_validate(vendor).model_dump(),
        bank_accounts=[s.BankAccountOut.model_validate(a) for a in accounts],
        purchase_order_count=await total(func.count(), m.PurchaseOrder),
        invoice_count=await total(func.count(), m.Invoice),
        invoiced_total=await total(func.coalesce(func.sum(m.Invoice.total), 0), m.Invoice),
        paid_total=await total(func.coalesce(func.sum(m.Payment.amount), 0), m.Payment),
    )


@router.patch("/vendors/{vendor_id}", response_model=s.VendorOut)
async def update_vendor(vendor_id: uuid.UUID, data: s.VendorPatch, p: Principal = Depends(write),
                        session: AsyncSession = Depends(get_session)):
    vendor = await records.owned(session, m.Vendor, p.tenant_id, vendor_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items()
               if getattr(vendor, k) != v}
    if {"name", "status"} & {k for k, v in changes.items() if v is None}:
        raise ApiError(422, "Name and status cannot be empty")
    if changes:
        before = {k: getattr(vendor, k) for k in changes}
        for key, value in changes.items():
            setattr(vendor, key, value)
        await audit.record(session, p.tenant_id, "vendor.updated", p.user_id, "vendor",
                           vendor.id, {"before": before, "after": changes})
        await session.commit()
    return vendor


# --- purchase orders, invoices, payments, transactions ------------------------------------

async def _with_lines(session, p, model, line_model, parent: str, row_id, schema, detail):
    row = await records.owned(session, model, p.tenant_id, row_id)
    lines = await session.scalars(
        _scoped(line_model, p, **{parent: row_id}).order_by(line_model.line_no))
    return detail(**schema.model_validate(row).model_dump(),
                  lines=[s.LineOut.model_validate(line) for line in lines])


@router.get("/purchase-orders", response_model=s.Page[s.PurchaseOrderOut])
async def list_orders(limit: int = Limit, cursor: str | None = None,
                      vendor_id: uuid.UUID | None = None, number: str | None = None,
                      p: Principal = Depends(read), session: AsyncSession = Depends(get_session)):
    query = _scoped(m.PurchaseOrder, p, vendor_id=vendor_id, number=number)
    return await paginate(session, query, m.PurchaseOrder, m.PurchaseOrder.ordered_on, limit,
                          cursor, descending=True)


@router.get("/purchase-orders/{row_id}", response_model=s.PurchaseOrderDetail)
async def get_order(row_id: uuid.UUID, p: Principal = Depends(read),
                    session: AsyncSession = Depends(get_session)):
    return await _with_lines(session, p, m.PurchaseOrder, m.PoLine, "purchase_order_id", row_id,
                             s.PurchaseOrderOut, s.PurchaseOrderDetail)


@router.post("/purchase-orders", response_model=s.PurchaseOrderOut, status_code=201)
async def create_order(data: s.PurchaseOrderIn, p: Principal = Depends(write),
                       session: AsyncSession = Depends(get_session)):
    row = await records.create_purchase_order(session, p.tenant_id, p.user_id, data)
    await session.commit()
    return row


@router.get("/invoices", response_model=s.Page[s.InvoiceOut])
async def list_invoices(limit: int = Limit, cursor: str | None = None,
                        vendor_id: uuid.UUID | None = None, number: str | None = None,
                        p: Principal = Depends(read),
                        session: AsyncSession = Depends(get_session)):
    query = _scoped(m.Invoice, p, vendor_id=vendor_id, number=number)
    return await paginate(session, query, m.Invoice, m.Invoice.issued_on, limit, cursor,
                          descending=True)


@router.get("/invoices/{row_id}", response_model=s.InvoiceDetail)
async def get_invoice(row_id: uuid.UUID, p: Principal = Depends(read),
                      session: AsyncSession = Depends(get_session)):
    return await _with_lines(session, p, m.Invoice, m.InvoiceLine, "invoice_id", row_id,
                             s.InvoiceOut, s.InvoiceDetail)


@router.post("/invoices", response_model=s.InvoiceOut, status_code=201)
async def create_invoice(data: s.InvoiceIn, p: Principal = Depends(write),
                         session: AsyncSession = Depends(get_session)):
    row = await records.create_invoice(session, p.tenant_id, p.user_id, data)
    await session.commit()
    return row


@router.get("/payments", response_model=s.Page[s.PaymentOut])
async def list_payments(limit: int = Limit, cursor: str | None = None,
                        vendor_id: uuid.UUID | None = None, invoice_id: uuid.UUID | None = None,
                        p: Principal = Depends(read),
                        session: AsyncSession = Depends(get_session)):
    query = _scoped(m.Payment, p, vendor_id=vendor_id, invoice_id=invoice_id)
    return await paginate(session, query, m.Payment, m.Payment.paid_on, limit, cursor,
                          descending=True)


@router.post("/payments", response_model=s.PaymentOut, status_code=201)
async def create_payment(data: s.PaymentIn, p: Principal = Depends(write),
                         session: AsyncSession = Depends(get_session)):
    """Records a payment that already happened elsewhere. It does not move money."""
    row = await records.create_payment(session, p.tenant_id, p.user_id, data)
    await session.commit()
    return row


@router.get("/transactions", response_model=s.Page[s.TransactionOut])
async def list_transactions(limit: int = Limit, cursor: str | None = None,
                            vendor_id: uuid.UUID | None = None, kind: str | None = None,
                            date_from: date | None = None, date_to: date | None = None,
                            p: Principal = Depends(read),
                            session: AsyncSession = Depends(get_session)):
    query = _scoped(m.Transaction, p, vendor_id=vendor_id, kind=kind)
    if date_from:
        query = query.where(m.Transaction.occurred_on >= date_from)
    if date_to:
        query = query.where(m.Transaction.occurred_on <= date_to)
    return await paginate(session, query, m.Transaction, m.Transaction.occurred_on, limit,
                          cursor, descending=True)


@router.get("/transactions/{row_id}", response_model=s.TransactionOut)
async def get_transaction(row_id: uuid.UUID, p: Principal = Depends(read),
                          session: AsyncSession = Depends(get_session)):
    return await records.owned(session, m.Transaction, p.tenant_id, row_id)


@router.post("/transactions", response_model=s.TransactionOut, status_code=201)
async def create_transaction(data: s.TransactionIn, p: Principal = Depends(write),
                             session: AsyncSession = Depends(get_session)):
    row = await records.create_transaction(session, p.tenant_id, p.user_id, data)
    await session.commit()
    return row


@router.get("/departments", response_model=list[s.NamedOut])
async def list_departments(p: Principal = Depends(read),
                           session: AsyncSession = Depends(get_session)):
    return list(await session.scalars(_scoped(m.Department, p).order_by(m.Department.name)))


# --- imports, documents, overview ---------------------------------------------------------

@router.post("/imports", response_model=s.ImportResult)
async def import_records(record_type: str = Form(), file: UploadFile = File(),
                         p: Principal = Depends(write),
                         session: AsyncSession = Depends(get_session)):
    return await imports.run_import(session, p.tenant_id, p.user_id, record_type,
                                    file.filename or "", await _read_upload(file))


@router.post("/documents/upload", response_model=s.UploadOut, status_code=202)
async def upload_document(kind: str = Form(), file: UploadFile = File(),
                          p: Principal = Depends(upload),
                          session: AsyncSession = Depends(get_session)):
    document, duplicate = await documents.store(
        session, p.tenant_id, p.user_id, file.filename or "", await _read_upload(file), kind)
    await session.commit()
    await session.refresh(document)
    return s.UploadOut(**s.DocumentOut.model_validate(document).model_dump(), duplicate=duplicate)


@router.get("/documents", response_model=s.Page[s.DocumentOut])
async def list_documents(limit: int = Limit, cursor: str | None = None, kind: str | None = None,
                         p: Principal = Depends(read),
                         session: AsyncSession = Depends(get_session)):
    return await paginate(session, _scoped(m.Document, p, kind=kind), m.Document,
                          m.Document.created_at, limit, cursor,
                          descending=True)


@router.get("/documents/{row_id}", response_model=s.DocumentOut)
async def get_document(row_id: uuid.UUID, p: Principal = Depends(read),
                       session: AsyncSession = Depends(get_session)):
    return await records.owned(session, m.Document, p.tenant_id, row_id)


@router.get("/documents/{row_id}/status", response_model=s.DocumentStatus)
async def document_status(row_id: uuid.UUID, p: Principal = Depends(read),
                          session: AsyncSession = Depends(get_session)):
    document = await records.owned(session, m.Document, p.tenant_id, row_id)
    note = "Waiting for the document worker." if document.status == "uploaded" \
        else document.note or ""
    return s.DocumentStatus(id=document.id, status=document.status, note=note)


@router.get("/documents/{row_id}/content", response_model=s.DocumentContent)
async def document_content(row_id: uuid.UUID, p: Principal = Depends(read),
                           session: AsyncSession = Depends(get_session)):
    document = await records.owned(session, m.Document, p.tenant_id, row_id)

    async def ordered(model):
        return list(await session.scalars(
            _scoped(model, p, document_id=row_id).order_by(model.ordinal)))

    return s.DocumentContent(
        document=s.DocumentOut.model_validate(document),
        pages=[s.PageOut.model_validate(x) for x in await ordered(m.DocumentPage)],
        chunks=[s.ChunkOut.model_validate(x) for x in await ordered(m.DocumentChunk)])


@router.post("/documents/{row_id}/reprocess", response_model=s.DocumentStatus, status_code=202)
async def reprocess_document(row_id: uuid.UUID, p: Principal = Depends(upload),
                             session: AsyncSession = Depends(get_session)):
    document = await records.owned(session, m.Document, p.tenant_id, row_id)
    if document.status != "extracting":
        document.status, document.attempts, document.note = "uploaded", 0, None
        await audit.record(session, p.tenant_id, "document.reprocess", p.user_id, "document",
                           document.id)
        await session.commit()
    return s.DocumentStatus(id=document.id, status=document.status,
                            note="Waiting for the document worker.")


@router.post("/search", response_model=list[s.SearchHit])
async def search_documents(data: s.SearchIn, p: Principal = Depends(read),
                           session: AsyncSession = Depends(get_session)):
    hits = await retrieval.search(session, p.tenant_id, data.query, data.limit, data.kind,
                                  vendor_id=data.vendor_id,
                                  mode=get_settings().search_mode)
    return [s.SearchHit(
        chunk_id=h.chunk.id, document_id=h.document.id, filename=h.document.filename,
        kind=h.document.kind, page=h.chunk.page, locator=h.chunk.locator, text=h.chunk.text,
        suspicious=h.document.suspicious) for h in hits]


@router.get("/documents/{row_id}/file")
async def download_document(row_id: uuid.UUID, p: Principal = Depends(read),
                            session: AsyncSession = Depends(get_session)):
    document = await records.owned(session, m.Document, p.tenant_id, row_id)
    path = storage.path_for(document.storage_key)
    if not path.is_file():
        raise ApiError(404, "The stored file is missing")
    await audit.record(session, p.tenant_id, "document.downloaded", p.user_id, "document",
                       document.id)
    await session.commit()
    # Always an attachment: uploaded files are never rendered inside our origin.
    return FileResponse(path, media_type=document.content_type, filename=document.filename,
                        content_disposition_type="attachment")


@router.get("/dashboard/overview", response_model=s.Overview)
async def overview(p: Principal = Depends(read), session: AsyncSession = Depends(get_session)):
    async def value(expression, model):
        return await session.scalar(
            select(expression).select_from(model).where(model.tenant_id == p.tenant_id))

    counted = {"vendors": m.Vendor, "purchase_orders": m.PurchaseOrder, "invoices": m.Invoice,
               "payments": m.Payment, "transactions": m.Transaction, "documents": m.Document}
    return s.Overview(
        **{name: await value(func.count(), model) for name, model in counted.items()},
        paid_total=await value(func.coalesce(func.sum(m.Payment.amount), 0), m.Payment))
