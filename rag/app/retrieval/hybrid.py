"""Hybrid retrieval: RRF fusion of dense (pgvector) + sparse (tsvector)."""

import logging
import re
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
CLASSICS = {
    r"\bcharaka?\b|चरक|ಚರಕ": ["charaka_samhita", "charaka_csne"],
    r"\bsus?h?ruta?\b|सुश्रुत|ಸುಶ್ರುತ": ["sushruta_bhishagratna"],
}
NAMED_CLASSIC_WEIGHT = 1.0
ARTICLES = ["RESEARCH", "MODERN_MEDICINE"]
EXPLAINING_TEXT_WEIGHT = 0.5


def _second_vote(query: str) -> tuple[dict, float]:
    """(which part of the knowledge base is searched once more, how much that counts).

    There are far more journal articles than classical and reference texts, and a trial that mentions ama a dozen times
    would push out the page that says what ama is. So the texts that explain get a second vote, and a classic that the
    question names gets a full one: "What does Charaka say ..." should be answered from Charaka.
    """
    for name, corpora in CLASSICS.items():
        if re.search(name, query, re.I):
            return {"corpus_ids": corpora}, NAMED_CLASSIC_WEIGHT
    return {"without_source_types": ARTICLES}, EXPLAINING_TEXT_WEIGHT


def hybrid_search(query_embedding: list[float] | None, query_text: str) -> list[Passage]:
    """Search by meaning and by words, over everything and over a part of it, joined by reciprocal rank.

    Without an embedding only the words count.
    """
    store, k = get_store(), get_settings().retrieval_candidates
    scores: dict[str, dict] = {}
    for filters, vote in (({}, 1.0), _second_vote(query_text)):
        results = [(store.search_sparse(query_text, k, filters), SPARSE_WEIGHT)]
        if query_embedding is not None:
            by_meaning = {**filters, "embedding_model": embedding_model_name()}
            results.insert(0, (store.search_dense(query_embedding, k, by_meaning), DENSE_WEIGHT))
        for passages, weight in results:
            for rank, p in enumerate(passages, start=1):
                entry = scores.setdefault(p.chunk_id, {"passage": p, "rrf": 0.0})
                entry["rrf"] += vote * weight / (RRF_K + rank)
        logger.info("hybrid: %s found %s", filters or "everything", [len(p) for p, _ in results])
    fused = sorted(scores.values(), key=lambda e: e["rrf"], reverse=True)
    for e in fused:
        e["passage"].score = e["rrf"]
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
        embedding = None
    passages = hybrid_search(embedding, query)
    return rerank(_spread(passages), query)
