"""Is anything we found actually about the question?

The fused rank score cannot tell: the best of fifty irrelevant passages still ranks first. Two signals can.
Word overlap, weighted so that "ashwagandha" counts for more than "good", works without an AI key. Similarity
of meaning catches questions in other words or another language.
"""

from app.config import get_settings

from .stores.base import Passage, VectorStore


def coverage(query: str, passages: list[Passage], store: VectorStore) -> float:
    """Share (0 to 1) of the question's weighted words that the best single passage contains."""
    weights = store.term_weights(query)
    total = sum(weights.values())
    if not total or not passages:
        return 0.0
    found = store.terms_in([p.chunk_id for p in passages], list(weights))
    return max((sum(weights[t] for t in terms) for terms in found.values()), default=0.0) / total


def is_relevant(query: str, passages: list[Passage], store: VectorStore) -> bool:
    settings = get_settings()
    if max((p.similarity or 0.0 for p in passages), default=0.0) >= settings.min_similarity:
        return True
    return coverage(query, passages, store) >= settings.min_word_coverage
