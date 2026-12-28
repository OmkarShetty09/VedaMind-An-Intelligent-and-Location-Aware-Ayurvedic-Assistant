from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class Passage:
    chunk_id: str
    text: str
    metadata: dict
    score: float
    similarity: float | None = None  # cosine similarity to the question, when it was found by meaning


class VectorStore(ABC):
    """Storage contract. pgvector is the v1 default; Milvus is the v2 adapter."""

    @abstractmethod
    def search_dense(self, embedding: list[float], top_k: int, filters: dict | None = None) -> list[Passage]:
        ...

    @abstractmethod
    def search_sparse(self, query: str, top_k: int, filters: dict | None = None) -> list[Passage]:
        ...

    @abstractmethod
    def upsert(self, chunks: list[dict], embeddings: list[list[float]]) -> int:
        ...

    def replace(self, chunks, embeddings, *, corpus_id: str | None = None, allow_shrink: bool = False) -> int:
        """Make `chunks` the whole content of the store, or of one corpus. Stores without deletes only add."""
        return self.upsert(chunks, embeddings)

    def term_weights(self, query: str) -> dict[str, float]:
        """{stem: rarity} for the words of a question; rare words say more about its topic."""
        return {}

    def terms_in(self, chunk_ids: list[str], terms: list[str]) -> dict[str, set[str]]:
        """Which of `terms` each chunk contains."""
        return {}

    def count_chunks(self) -> int:
        return 0

    def count_by_source(self) -> list[tuple[str, int]]:
        return []

    def count_empty(self) -> int:
        return 0

    def count_duplicate_hashes(self) -> int:
        return 0

    def source_types_in_use(self) -> list[str]:
        return []

    def close(self):
        return None
