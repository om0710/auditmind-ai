"""Local embedding and reranking models. Downloaded once, then used offline."""

from functools import lru_cache

from app.core.config import get_settings

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"


@lru_cache
def _embedder():
    from fastembed import TextEmbedding

    return TextEmbedding(EMBEDDING_MODEL, cache_dir=get_settings().model_cache_dir)


@lru_cache
def _reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(RERANK_MODEL, cache_dir=get_settings().model_cache_dir)


def embed_passages(texts: list[str]) -> list[list[float]]:
    return [v.tolist() for v in _embedder().embed(texts, batch_size=16)]


def embed_query(text: str) -> list[float]:
    return next(iter(_embedder().query_embed(text))).tolist()


def rerank(query: str, passages: list[str]) -> list[float]:
    return [float(score) for score in _reranker().rerank(query, passages, batch_size=16)]
