"""Process one stored document: extract, classify, chunk, embed, index."""

import asyncio
import logging

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.records import Document, DocumentChunk, DocumentPage
from app.rag import analyse, models
from app.rag.extract import ExtractionError, extract
from app.services import audit, storage

log = logging.getLogger(__name__)
LOW_CONFIDENCE = 70.0


async def process(session: AsyncSession, document: Document) -> None:
    """Replace the document's index. Safe to run again. The caller commits."""
    owner = {"tenant_id": document.tenant_id, "document_id": document.id}
    await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    await session.execute(delete(DocumentPage).where(DocumentPage.document_id == document.id))
    try:
        content = storage.path_for(document.storage_key).read_bytes()
        pages = await asyncio.to_thread(extract, content, document.content_type)
    except (ExtractionError, FileNotFoundError) as exc:
        document.status = "failed"
        document.note = str(exc)[:400] if isinstance(exc, ExtractionError) else "File is missing"
        return

    full_text = "\n".join(p.text for p in pages)
    title = analyse.title_of(full_text)
    context = f"{document.filename}: {title}"[:300]
    chunks = [(page, piece) for page in pages for piece in analyse.chunk(page.text)]
    vectors = await asyncio.to_thread(
        models.embed_passages, [f"{context}\n{piece.text}" for _, piece in chunks])

    session.add_all(DocumentPage(**owner, ordinal=n, page=p.number, locator=p.locator,
                                 text=p.text, method=p.method)
                    for n, p in enumerate(pages))
    session.add_all(DocumentChunk(
        **owner, ordinal=n, page=page.number, locator=page.locator, text=piece.text,
        context=context, char_start=piece.start, char_end=piece.end, embedding=vector)
        for n, ((page, piece), vector) in enumerate(zip(chunks, vectors, strict=True)))

    scores = [p.confidence for p in pages if p.confidence is not None]
    document.page_count = len(pages)
    document.ocr_confidence = round(sum(scores) / len(scores), 2) if scores else None
    document.detected_kind = analyse.classify(full_text)
    document.suspicious = analyse.is_suspicious(full_text)

    problems = []
    if document.ocr_confidence is not None and document.ocr_confidence < LOW_CONFIDENCE:
        problems.append("Low OCR confidence; check the text against the original")
    if document.detected_kind and document.kind not in ("other", document.detected_kind):
        problems.append(f"Uploaded as {document.kind} but looks like {document.detected_kind}")
    if document.suspicious:
        problems.append("Contains text that reads like instructions to an AI")
        await audit.record(session, document.tenant_id, "document.flagged", None, "document",
                           document.id, {"reason": "instruction-like text"})
    document.status = "needs_review" if problems else "ready"
    document.note = "; ".join(problems)[:400] or None
