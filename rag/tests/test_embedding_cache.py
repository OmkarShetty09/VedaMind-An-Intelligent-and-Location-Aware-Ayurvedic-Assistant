import pytest

from app.ingestion import embedding_cache
from app.ingestion.embeddings import EmbeddingUnavailable


def test_a_run_stopped_by_the_daily_limit_goes_on_where_it_stopped(monkeypatch, tmp_path):
    asked, quota = [], 100

    def embed(texts):
        if len(asked) + len(texts) > quota:
            raise EmbeddingUnavailable("rate limited")
        asked.extend(texts)
        return [[float(len(t)), 0.5] for t in texts]

    monkeypatch.setattr(embedding_cache, "embed_texts", embed)
    texts = [f"passage {n}" for n in range(130)]
    path = tmp_path / "new" / "embeddings.sqlite3"
    with pytest.raises(EmbeddingUnavailable):
        embedding_cache.embed_documents(texts, path)
    quota = 1000
    vectors = embedding_cache.embed_documents([*texts, texts[0]], path)
    assert len(asked) == len(set(asked)) == 130  # nothing was paid for twice
    assert vectors == [[float(len(t)), 0.5] for t in [*texts, texts[0]]]

    embedding_cache.embed_documents(["edited", *texts[1:]], path)
    assert asked[130:] == ["edited"]


def test_another_model_does_not_reuse_the_vectors(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(embedding_cache, "embed_texts", lambda texts: asked.extend(texts) or [[1.0]] * len(texts))
    for model in ("one", "two"):
        monkeypatch.setattr(embedding_cache, "embedding_model_name", lambda model=model: model)
        embedding_cache.embed_documents(["agni"], tmp_path / "e.sqlite3")
    assert asked == ["agni", "agni"]
