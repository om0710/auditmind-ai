"""Upload validation by content, not by the client's claims. No malware scanner yet."""

import hashlib
import io
import re
import uuid
import zipfile
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.models.records import Document
from app.services import audit, storage

KINDS = ("invoice", "purchase_order", "contract", "policy", "payment_register",
         "vendor_master", "other")
TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
}
SIGNATURES = {"pdf": b"%PDF-", "png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff",
              "jpeg": b"\xff\xd8\xff", "docx": b"PK\x03\x04", "xlsx": b"PK\x03\x04"}
MAX_UNZIPPED = 100 * 1024 * 1024


def clean_filename(name: str) -> str:
    base = PurePosixPath(name.replace("\\", "/")).name
    return re.sub(r"[^\w .()-]", "_", base)[:255] or "file"


def check_zip(content: bytes, required: str | None = None) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile:
        raise ApiError(415, "File is damaged or not a valid Office document") from None
    if len(entries) > 2000 or sum(e.file_size for e in entries) > MAX_UNZIPPED:
        raise ApiError(413, "File expands to an unsafe size")
    names = {e.filename for e in entries}
    if required and required not in names:
        raise ApiError(415, "File contents do not match the extension")
    if any(n.endswith("vbaProject.bin") for n in names):
        raise ApiError(415, "Files with macros are not accepted")


def validate(filename: str, content: bytes) -> str:
    """Return the content type, or reject the file."""
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in TYPES:
        raise ApiError(415, "Unsupported file type", "Use PDF, DOCX, XLSX, CSV, PNG or JPG.")
    if not content:
        raise ApiError(422, "File is empty")
    if len(content) > get_settings().max_upload_bytes:
        raise ApiError(413, "File is too large")
    if extension == "csv":
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ApiError(415, "CSV must be UTF-8 text") from None
        if b"\x00" in content:
            raise ApiError(415, "CSV must be UTF-8 text")
    elif not content.startswith(SIGNATURES[extension]):
        raise ApiError(415, "File contents do not match the extension")
    if extension == "docx":
        check_zip(content, "word/document.xml")
    if extension == "xlsx":
        check_zip(content, "xl/workbook.xml")
    return TYPES[extension]


async def store(session: AsyncSession, tenant_id: uuid.UUID, actor_id: uuid.UUID | None,
                filename: str, content: bytes, kind: str) -> tuple[Document, bool]:
    """Return (document, was already present). The caller commits."""
    if kind not in KINDS:
        raise ApiError(422, "Unknown document kind")
    name = clean_filename(filename)
    content_type = validate(name, content)
    digest = hashlib.sha256(content).hexdigest()
    existing = await session.scalar(select(Document).where(
        Document.tenant_id == tenant_id, Document.sha256 == digest))
    if existing:
        return existing, True
    document = Document(
        id=uuid.uuid4(), tenant_id=tenant_id, kind=kind, filename=name,
        content_type=content_type, size_bytes=len(content), sha256=digest,
        storage_key=storage.save(tenant_id, content), uploaded_by=actor_id)
    session.add(document)
    await session.flush()
    await audit.record(session, tenant_id, "document.uploaded", actor_id, "document",
                       document.id, {"kind": kind})
    return document, False
