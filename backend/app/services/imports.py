"""CSV and XLSX import. Each row is validated and saved on its own; bad rows are reported."""

import csv
import io

import openpyxl
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import records as m
from app.schemas import records as s
from app.services import records
from app.services.documents import check_zip

MAX_ROWS = 2000
COLUMNS = {
    "vendors": ["code", "name", "category", "address", "phone", "email", "tax_id",
                "bank_account", "ifsc"],
    "purchase_orders": ["number", "vendor_code", "department", "ordered_on", "description",
                        "quantity", "unit_price", "tax_amount"],
    "invoices": ["number", "vendor_code", "po_number", "issued_on", "subtotal", "tax_amount",
                 "total"],
    "payments": ["reference", "vendor_code", "invoice_number", "paid_on", "amount",
                 "bank_account"],
}


def read_rows(filename: str, content: bytes) -> list[dict[str, str]]:
    if filename.lower().endswith(".csv"):
        try:
            table = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
        except (UnicodeDecodeError, csv.Error):
            raise ApiError(415, "CSV must be UTF-8 text") from None
    elif filename.lower().endswith(".xlsx"):
        check_zip(content, "xl/workbook.xml")
        try:
            sheet = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            table = []
            for row in sheet.active.iter_rows(values_only=True):
                table.append(["" if v is None else
                              v.date().isoformat() if hasattr(v, "date") else str(v)
                              for v in row])
                if len(table) > MAX_ROWS + 1:
                    break
        except Exception:
            raise ApiError(415, "Workbook could not be read") from None
    else:
        raise ApiError(415, "Import needs a CSV or XLSX file")
    if len(table) < 2:
        raise ApiError(422, "The file has no data rows")
    if len(table) > MAX_ROWS + 1:
        raise ApiError(413, f"At most {MAX_ROWS} rows per import")
    header = [h.strip().lower() for h in table[0]]
    return [{h: v.strip() for h, v in zip(header, row, strict=False)}
            for row in table[1:] if any(v.strip() for v in row)]


async def _one(session, model, tenant_id, column, value: str, label: str):
    found = list(await session.scalars(
        select(model).where(model.tenant_id == tenant_id, column == value).limit(2)))
    if len(found) != 1:
        problem = "not found" if not found else "is ambiguous"
        raise ApiError(422, f"{label} '{value}' {problem}")
    return found[0]


async def _import_row(session: AsyncSession, tenant_id, actor_id, kind: str, row: dict) -> None:
    data = {k: v for k, v in row.items() if k in COLUMNS[kind] and v != ""}
    if kind == "vendors":
        await records.create_vendor(session, tenant_id, actor_id, s.VendorIn(**data))
        return
    vendor = await _one(session, m.Vendor, tenant_id, m.Vendor.code,
                        data.pop("vendor_code", ""), "Vendor")
    if kind == "purchase_orders":
        department = await _one(session, m.Department, tenant_id, m.Department.name,
                                data.pop("department", ""), "Department")
        line = {k: data.pop(k, None) for k in ("description", "quantity", "unit_price")}
        await records.create_purchase_order(session, tenant_id, actor_id, s.PurchaseOrderIn(
            vendor_id=vendor.id, department_id=department.id, lines=[line], **data))
    elif kind == "invoices":
        if number := data.pop("po_number", None):
            order = await _one(session, m.PurchaseOrder, tenant_id, m.PurchaseOrder.number,
                               number, "Purchase order")
            data["purchase_order_id"] = order.id
        await records.create_invoice(session, tenant_id, actor_id,
                                     s.InvoiceIn(vendor_id=vendor.id, **data))
    else:
        if number := data.pop("invoice_number", None):
            matches = list(await session.scalars(select(m.Invoice).where(
                m.Invoice.tenant_id == tenant_id, m.Invoice.vendor_id == vendor.id,
                m.Invoice.number == number).limit(2)))
            if len(matches) != 1:
                raise ApiError(422, f"Invoice '{number}' not found or ambiguous")
            data["invoice_id"] = matches[0].id
        await records.create_payment(session, tenant_id, actor_id,
                                     s.PaymentIn(vendor_id=vendor.id, **data))


async def run_import(session: AsyncSession, tenant_id, actor_id, kind: str,
                     filename: str, content: bytes) -> s.ImportResult:
    if kind not in COLUMNS:
        raise ApiError(422, "Unknown record type")
    rows = read_rows(filename, content)
    created, errors = 0, []
    for number, row in enumerate(rows, start=2):
        try:
            async with session.begin_nested():
                await _import_row(session, tenant_id, actor_id, kind, row)
            created += 1
        except ValidationError as exc:
            errors.append({"row": number, "message": "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())})
        except ApiError as exc:
            errors.append({"row": number, "message": exc.detail or exc.title})
    await session.commit()
    return s.ImportResult(created=created, failed=len(errors), errors=errors[:100])
