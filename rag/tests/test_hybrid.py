"""Ranking: explaining texts and named classics must not be pushed out by the many journal articles."""

import pytest

from app.retrieval import hybrid
from app.retrieval.stores.base import Passage


class Store:
    """Ten articles rank above one classical page, whatever is asked."""

    everything = [Passage(f"a{i}", "article", {"source": "journals", "chapter": f"{i}"}, 0.0) for i in range(10)]
    page = Passage("c", "classic", {"source": "charaka_csne", "chapter": "1"}, 0.0)

    def __init__(self):
        self.filters = []

    def search_sparse(self, query, top_k, filters=None):
        self.filters.append(filters)
        return [self.page] if filters else [*self.everything, self.page]


@pytest.fixture
def store(monkeypatch):
    store = Store()

    def no_embedding(query):
        raise hybrid.EmbeddingUnavailable("no key")

    monkeypatch.setattr(hybrid, "get_store", lambda: store)
    monkeypatch.setattr(hybrid, "embed_query", no_embedding)
    return store


def test_the_page_that_explains_a_term_is_among_the_results(store):
    assert "c" in [p.chunk_id for p in hybrid.retrieve("What is ama?")]
    assert store.filters == [{}, {"without_source_types": hybrid.ARTICLES}]


@pytest.mark.parametrize(
    "question, corpus",
    [
        ("What does Charaka say about ama?", "charaka_csne"),
        ("चरक ने क्या कहा?", "charaka_csne"),
        ("How does Sushruta define health?", "sushruta_bhishagratna"),
        ("Susruta on health", "sushruta_bhishagratna"),
    ],
)
def test_a_named_classic_is_searched_by_itself(store, question, corpus):
    assert hybrid.retrieve(question)[0].chunk_id == "c"
    assert corpus in store.filters[1]["corpus_ids"]
