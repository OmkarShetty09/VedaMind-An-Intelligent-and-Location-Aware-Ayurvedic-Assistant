"""Embedding generation + query embedding. Supports OpenAI and Gemini providers."""

import logging
import time

import httpx

from app.config import get_settings, usable_key

logger = logging.getLogger("rag.ingestion.embeddings")



class EmbeddingUnavailable(Exception):
    pass


class EmbeddingDimensionError(Exception):
    pass


def _validate_dimensions(embeddings: list[list[float]], expected_dim: int, batch_start: int):
    for i, emb in enumerate(embeddings):
        if len(emb) != expected_dim:
            raise EmbeddingDimensionError(
                f"Embedding at index {batch_start + i} has {len(emb)} dimensions, expected {expected_dim}"
            )


def _patience(task: str, attempts: int) -> tuple[int, float]:
    """(attempts, timeout). Someone is waiting on a question, and full-text search still works without it."""
    return (1, 8.0) if task == "query" else (attempts, 120.0)


def _embed_openai(texts: list[str], model: str, dim: int, task: str = "document") -> list[list[float]]:
    settings = get_settings()
    if not settings.openai_api_key:
        raise EmbeddingUnavailable("OPENAI_API_KEY not configured")
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    out: list[list[float]] = []
    batch = 100
    for start in range(0, len(texts), batch):
        chunk = texts[start : start + batch]
        attempts, timeout = _patience(task, 3)
        for attempt in range(attempts):
            try:
                resp = httpx.post(
                    settings.openai_embeddings_url,
                    json={"model": model, "input": chunk, "dimensions": dim},
                    headers=headers,
                    timeout=timeout,
                )
                resp.raise_for_status()
                data = resp.json()["data"]
                batch_embeddings = [item["embedding"] for item in sorted(data, key=lambda d: d["index"])]
                _validate_dimensions(batch_embeddings, dim, start)
                out.extend(batch_embeddings)
                break
            except httpx.HTTPError as exc:
                if attempt == attempts - 1:
                    raise EmbeddingUnavailable(f"embedding failed after {attempts} attempts: {exc}") from exc
                logger.warning("Embedding retry %s/%s: %s", attempt + 1, attempts, exc)
    return out


def _gemini_request(model: str, text: str, dim: int, task: str) -> dict:
    req = {"model": f"models/{model}", "content": {"parts": [{"text": text}]}, "outputDimensionality": dim}
    if model == "gemini-embedding-001":
        # Asymmetric retrieval embeddings; gemini-embedding-2 rejects taskType and needs none.
        req["taskType"] = "RETRIEVAL_QUERY" if task == "query" else "RETRIEVAL_DOCUMENT"
    return req


def _embed_gemini(texts: list[str], model: str, dim: int, task: str = "document") -> list[list[float]]:
    settings = get_settings()
    if not usable_key(settings.gemini_api_key):
        raise EmbeddingUnavailable("GEMINI_API_KEY not configured")

    out: list[list[float]] = []
    batch = 10
    for start in range(0, len(texts), batch):
        chunk = texts[start : start + batch]
        success = False
        attempts, timeout = _patience(task, 5)
        for attempt in range(attempts):
            try:
                resp = httpx.post(
                    f"{settings.gemini_api_base}/{model}:batchEmbedContents",
                    json={"requests": [_gemini_request(model, t, dim, task) for t in chunk]},
                    headers={"x-goog-api-key": settings.gemini_api_key},
                    timeout=timeout,
                )
                if resp.status_code == 429 and task != "query":
                    wait = min(2 ** attempt * 5, 60)
                    logger.warning("Gemini rate limited, waiting %ss (attempt %s/5)", wait, attempt + 1)
                    time.sleep(wait)
                    continue
                if 400 <= resp.status_code < 500:
                    # Bad key / unknown model / bad request: retrying cannot help, and every chat turn waits on this.
                    raise EmbeddingUnavailable(f"gemini embeddings http {resp.status_code}: {resp.text[:300]}")
                resp.raise_for_status()
                batch_embeddings = [item["values"] for item in resp.json()["embeddings"]]
                _validate_dimensions(batch_embeddings, dim, start)
                out.extend(batch_embeddings)
                success = True
                break
            except httpx.HTTPError as exc:
                if attempt == attempts - 1:
                    raise EmbeddingUnavailable(f"embedding failed after {attempts} attempts: {exc}") from exc
                logger.warning("Embedding retry %s/%s: %s", attempt + 1, attempts, exc)
                time.sleep(2 ** attempt)
        if not success:
            raise EmbeddingUnavailable(f"embedding batch starting at {start} failed after 5 attempts (rate limited)")
        if start + batch < len(texts):
            time.sleep(2)
    return out


def embed_texts(texts: list[str], task: str = "document") -> list[list[float]]:
    settings = get_settings()
    if not any(t.strip() for t in texts):
        raise EmbeddingUnavailable("All texts are empty")

    if usable_key(settings.gemini_api_key):
        return _embed_gemini(texts, settings.gemini_embedding_model, settings.embedding_dim, task)
    if usable_key(settings.openai_api_key):
        return _embed_openai(texts, settings.embedding_model, settings.embedding_dim, task)
    raise EmbeddingUnavailable("No valid embedding API key configured (set GEMINI_API_KEY or OPENAI_API_KEY)")


def embedding_model_name() -> str:
    """The model embed_texts() will actually use - recorded in the index manifest."""
    settings = get_settings()
    if usable_key(settings.gemini_api_key):
        return settings.gemini_embedding_model
    return settings.embedding_model


def embed_query(text: str) -> list[float]:
    return embed_texts([text], task="query")[0]
