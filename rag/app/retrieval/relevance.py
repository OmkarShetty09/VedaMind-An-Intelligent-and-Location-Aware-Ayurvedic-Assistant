"""Is anything we found actually about the question?

The fused rank score cannot tell: the best of fifty irrelevant passages still ranks first. Two signals can.
Word overlap, weighted so that "ashwagandha" counts for more than "good", works without an AI key. Similarity
of meaning catches questions in other words or another language.
"""

from app.config import get_settings

from .stores.base import Passage, VectorStore


# Stems of words that only ask, in English, Hindi and Hinglish. They say nothing about the topic but are rare in the
# texts, so without this "tell me about neem" would count as mostly unanswered.
_ASKING = frozenset(
    "tell explain describ say pleas know mean defin call question answer want give show someth anyth would could "
    "kya hai hain hota hoti hote kaise kyu kyun ke ka ki ko se mein me bata batao क्या है हैं के का की को से में कैसे क्यों होता होती "
    "ಏನು ಎಂದರೇನು ಹೇಗೆ ಏಕೆ".split()
)


def coverage(query: str, passages: list[Passage], store: VectorStore) -> float:
    """Share (0 to 1) of the question's weighted words that the best single passage contains."""
    weights = {term: w for term, w in store.term_weights(query).items() if term not in _ASKING}
    total = sum(weights.values())
    if not total or not passages:
        return 0.0
    found = store.terms_in([p.chunk_id for p in passages], list(weights))
    return max((sum(weights[t] for t in terms) for terms in found.values()), default=0.0) / total


def is_relevant(query: str, passages: list[Passage], store: VectorStore, names: list[str] = ()) -> bool:
    """`names`: standard names of the herbs and Ayurvedic terms in the question, whatever language they were written in."""
    settings = get_settings()
    if max((p.similarity or 0.0 for p in passages), default=0.0) >= settings.min_similarity:
        return True
    return any(
        coverage(text, passages, store) >= settings.min_word_coverage for text in (query, " ".join(names)) if text
    )
