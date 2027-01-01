"""Hybrid retrieval: meaning (vectors) plus exact words (full text), fused, then reranked."""

import asyncio
import uuid
from dataclasses import dataclass

from sqlalchemy import cast, func, or_, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Text

from app.models.records import Contract, Document, DocumentChunk, Invoice
from app.rag import models

CANDIDATES = 30
RERANK_TOP = 20
RRF_K = 60
MODES = ("vector", "text", "hybrid", "hybrid_rerank")


@dataclass
class Hit:
    chunk: DocumentChunk
    document: Document
    score: float


async def search(session: AsyncSession, tenant_id: uuid.UUID, query: str, limit: int = 5,
                 kind: str | None = None, document_id: uuid.UUID | None = None,
                 vendor_id: uuid.UUID | None = None, mode: str = "hybrid_rerank") -> list[Hit]:
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode}")
    C = DocumentChunk
    base = (select(C.id).join(Document, Document.id == C.document_id)
            .where(C.tenant_id == tenant_id))
    if kind:
        base = base.where(Document.kind == kind)
    if document_id:
        base = base.where(Document.id == document_id)
    if vendor_id:
        base = base.where(or_(*(
            Document.id.in_(select(model.document_id).where(
                model.tenant_id == tenant_id, model.vendor_id == vendor_id,
                model.document_id.is_not(None)))
            for model in (Contract, Invoice))))

    rankings: list[list[uuid.UUID]] = []
    if mode != "text":
        vector = await asyncio.to_thread(models.embed_query, query)
        rankings.append(list(await session.scalars(
            base.order_by(C.embedding.cosine_distance(vector), C.id).limit(CANDIDATES))))
    if mode != "vector":
        # Any word may match; plain AND would miss most natural-language questions.
        words = cast(func.replace(cast(func.plainto_tsquery("english", query), Text), "&", "|"),
                     TSQUERY)
        rankings.append(list(await session.scalars(
            base.where(C.search.op("@@")(words))
            .order_by(func.ts_rank_cd(C.search, words).desc(), C.id).limit(CANDIDATES))))

    fused: dict[uuid.UUID, float] = {}
    for ranking in rankings:
        for position, chunk_id in enumerate(ranking, 1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1 / (RRF_K + position)
    top = sorted(fused, key=lambda i: (-fused[i], str(i)))[
        :RERANK_TOP if mode == "hybrid_rerank" else limit]
    if not top:
        return []
    rows = await session.execute(
        select(C, Document).join(Document, Document.id == C.document_id)
        .where(C.tenant_id == tenant_id, C.id.in_(top)))
    hits = {chunk.id: Hit(chunk, document, fused[chunk.id]) for chunk, document in rows}
    ordered = [hits[i] for i in top]
    if mode == "hybrid_rerank":
        scores = await asyncio.to_thread(
            models.rerank, query, [f"{h.chunk.context}\n{h.chunk.text}" for h in ordered])
        for hit, score in zip(ordered, scores, strict=True):
            hit.score = score
        ordered.sort(key=lambda h: -h.score)
    return ordered[:limit]
