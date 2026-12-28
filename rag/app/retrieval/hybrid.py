"""Hybrid retrieval: RRF fusion of dense (pgvector) + sparse (tsvector)."""

import logging
from collections import Counter

from app.config import get_settings
from app.ingestion.embeddings import EmbeddingUnavailable, embed_query, embedding_model_name

from .deps_store import get_store
from .reranker import rerank
from .stores.base import Passage

logger = logging.getLogger("rag.retrieval.hybrid")

RRF_K = 60
DENSE_WEIGHT = 0.6
SPARSE_WEIGHT = 0.4
MAX_PER_CHAPTER = 2


def hybrid_search(query_embedding: list[float], query_text: str, filters: dict | None = None) -> list[Passage]:
    settings = get_settings()
    store = get_store()
    k = settings.retrieval_candidates

    dense = store.search_dense(query_embedding, k, {**(filters or {}), "embedding_model": embedding_model_name()})
    sparse = store.search_sparse(query_text, k, filters)

    scores: dict[str, dict] = {}
    for rank, p in enumerate(dense, start=1):
        entry = scores.setdefault(p.chunk_id, {"passage": p, "rrf": 0.0})
        entry["rrf"] += DENSE_WEIGHT * (1.0 / (RRF_K + rank))

    for rank, p in enumerate(sparse, start=1):
        entry = scores.setdefault(p.chunk_id, {"passage": p, "rrf": 0.0})
        entry["rrf"] += SPARSE_WEIGHT * (1.0 / (RRF_K + rank))

    fused = sorted(scores.values(), key=lambda e: e["rrf"], reverse=True)
    for e in fused:
        e["passage"].score = e["rrf"]
    logger.info("hybrid: dense=%s sparse=%s fused=%s", len(dense), len(sparse), len(fused))
    return [e["passage"] for e in fused]


def _spread(passages: list[Passage]) -> list[Passage]:
    """At most two passages per chapter, so one long article cannot fill the whole answer."""
    seen, kept = Counter(), []
    for p in passages:
        key = (p.metadata.get("source"), p.metadata.get("chapter"))
        seen[key] += 1
        if seen[key] <= MAX_PER_CHAPTER:
            kept.append(p)
    return kept


def retrieve(query: str, names: list[str] = ()) -> list[Passage]:
    """The best passages for a question. Falls back to full-text search when it cannot be embedded.

    `names`: standard names of the herbs and Ayurvedic terms in the question. "मुलेठी" or "giloy" finds more once the name the
    texts use is searched as well.
    """
    query = " ".join([query, *names])
    try:
        embedding = embed_query(query)
    except EmbeddingUnavailable as exc:
        logger.warning("Question not embedded, using full-text search only: %s", exc)
        passages = get_store().search_sparse(query, get_settings().retrieval_candidates, {})
    else:
        passages = hybrid_search(embedding, query)
    return rerank(_spread(passages), query)
