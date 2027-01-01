"""A quotation counts only if code finds it in the cited chunk of the tenant's document."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.records import DocumentChunk

MIN_QUOTE = 12  # shorter strings match almost anything


@dataclass(frozen=True)
class Citation:
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    page: int | None
    locator: str
    quote: str


def _flat(text: str) -> str:
    return " ".join(text.split())


async def verify_quote(session: AsyncSession, tenant_id: uuid.UUID, chunk_id: uuid.UUID,
                       quote: str) -> Citation | None:
    """Return the citation, or None. Only whitespace differences are forgiven."""
    wanted = _flat(quote)
    if len(wanted) < MIN_QUOTE:
        return None
    chunk = await session.scalar(select(DocumentChunk).where(
        DocumentChunk.id == chunk_id, DocumentChunk.tenant_id == tenant_id))
    if chunk is None or wanted not in _flat(chunk.text):
        return None
    return Citation(chunk.document_id, chunk.id, chunk.page, chunk.locator, wanted)
