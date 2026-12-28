"""The passage store and search, against a real PostgreSQL with pgvector.

Skipped without RAG_TEST_DATABASE_URL, which must name a database made for this: the passages table is dropped.
"""

import os

import psycopg
import pytest

from app.retrieval.relevance import coverage
from app.retrieval.stores.pgvector_store import PgVectorStore

DSN = os.environ.get("RAG_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DSN, reason="RAG_TEST_DATABASE_URL is not set")


def chunk(n, text, corpus="herbs", chapter="Neem"):
    return {
        "id": f"{corpus}:{n}",
        "content": text,
        "metadata": {"source": corpus, "corpus_id": corpus, "chapter": chapter, "embedding_model": "m", "topics": ["A.1"]},
    }


@pytest.fixture
def store():
    with psycopg.connect(DSN) as conn:
        conn.execute("DROP TABLE IF EXISTS rag_chunks")
    return PgVectorStore(DSN, embedding_dim=3)


def fill(store, texts, corpus="herbs", **kwargs):
    chunks = [chunk(i, t, corpus) for i, t in enumerate(texts)]
    return store.replace(chunks, [[1.0, 0.0, 0.1 * i] for i in range(len(texts))], corpus_id=corpus, **kwargs)


def contents(store):
    return {p.text for p in store.search_dense([1.0, 0.0, 0.0], 50, {})}


def test_replacing_one_corpus_removes_its_old_passages_only(store):
    fill(store, ["Neem is bitter.", "Neem cools the body."])
    fill(store, ["Agni digests food."], corpus="concepts")
    fill(store, ["Neem leaves are bitter."])
    assert contents(store) == {"Neem leaves are bitter.", "Agni digests food."}


def test_a_failed_replacement_changes_nothing(store):
    fill(store, ["Neem is bitter."])
    with pytest.raises(Exception):  # noqa: B017 - whatever the database raises for a vector of the wrong size
        store.replace([chunk(0, "New text."), chunk(1, "More.")], [[1.0, 0.0, 0.0], [1.0]], corpus_id="herbs")
    assert contents(store) == {"Neem is bitter."}


def test_a_run_that_would_remove_most_passages_is_refused(store):
    fill(store, [f"Passage number {n} about neem." for n in range(10)])
    with pytest.raises(RuntimeError):
        fill(store, ["Only one left."])
    assert store.count_chunks() == 10
    fill(store, ["Only one left."], allow_shrink=True)
    assert store.count_chunks() == 1


def test_text_search_finds_a_page_by_its_title(store):
    fill(store, ["A bitter tree used for the skin."])
    assert [p.text for p in store.search_sparse("neem", 5, {})] == ["A bitter tree used for the skin."]


def test_coverage_weighs_rare_words_more(store):
    fill(store, ["Neem is a bitter tree.", "Tulsi is a holy tree.", "Amla is a sour fruit."])
    passages = store.search_sparse("neem tree", 5, {})
    assert coverage("neem tree", passages, store) == 1.0
    assert coverage("capital of Australia", passages, store) == 0.0


def test_topics_are_stored_for_the_coverage_report(store):
    fill(store, ["Neem is bitter."])
    ((meta,),) = store.all_metadata()
    assert meta["topics"] == ["A.1"]




def test_a_search_can_be_limited_to_some_texts(store):
    fill(store, ["Ama is undigested food."], corpus="concepts")
    fill(store, ["A trial of ama."], corpus="journals")
    with psycopg.connect(DSN) as conn:
        conn.execute("UPDATE rag_chunks SET source_type = 'RESEARCH' WHERE corpus_id = 'journals'")
    assert [p.text for p in store.search_sparse("ama", 5, {"without_source_types": ["RESEARCH"]})] == ["Ama is undigested food."]
    assert [p.text for p in store.search_dense([1.0, 0.0, 0.0], 5, {"corpus_ids": ["journals"]})] == ["A trial of ama."]
