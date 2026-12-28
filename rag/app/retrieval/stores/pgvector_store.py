"""Postgres + pgvector dense and tsvector sparse in one table we own."""

import logging
import re

import psycopg
from psycopg.types.json import Jsonb

from app.ingestion.metadata import content_hash

from .base import Passage, VectorStore

logger = logging.getLogger("rag.retrieval.pgvector")

# Chapter titles count as much as the text: a page names its subject there and then says "it".
_SEARCH_TEXT = "to_tsvector('english', COALESCE(NULLIF(metadata->>'chapter', 'introduction'), '') || ' ' || content)"


class PgVectorStore(VectorStore):
    """Postgres + pgvector dense and tsvector sparse in one table we own."""

    def __init__(self, dsn: str, embedding_dim: int = 768):
        self._dsn = dsn
        self._embedding_dim = embedding_dim
        self._ensure_table()

    def _connect(self):
        return psycopg.connect(self._dsn, connect_timeout=5, options="-c statement_timeout=15000")

    def _ensure_table(self):
        with self._connect() as conn:
            conn.autocommit = True
            try:
                conn.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            except psycopg.errors.InsufficientPrivilege as exc:
                raise RuntimeError(
                    "The pgvector extension is not enabled in this database and the configured user may not "
                    "create it. Run as the postgres superuser:  psql -U postgres -d vedamind -c "
                    '"CREATE EXTENSION IF NOT EXISTS vector;"'
                ) from exc
            except (psycopg.errors.UndefinedFile, psycopg.errors.FeatureNotSupported) as exc:
                raise RuntimeError("pgvector is not installed on this PostgreSQL server (see README).") from exc
            conn.execute(f"""
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                    embedding vector({self._embedding_dim}) NOT NULL,
                    fts tsvector GENERATED ALWAYS AS ({_SEARCH_TEXT}) STORED,
                    corpus_id TEXT,
                    source_type TEXT,
                    content_hash TEXT,
                    chunk_index INTEGER,
                    rights_status TEXT
                );
            """)
            self._upgrade_search_column(conn)
            conn.execute("CREATE INDEX IF NOT EXISTS rag_chunks_fts ON rag_chunks USING GIN (fts);")
            conn.execute("CREATE INDEX IF NOT EXISTS rag_chunks_hnsw ON rag_chunks USING hnsw (embedding vector_cosine_ops);")
            conn.execute("CREATE INDEX IF NOT EXISTS rag_chunks_corpus ON rag_chunks (corpus_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS rag_chunks_source_type ON rag_chunks (source_type);")

    @staticmethod
    def _upgrade_search_column(conn):
        """Tables from before chapter titles were searchable: rebuild the generated column (and its index)."""
        definition = conn.execute(
            "SELECT generation_expression FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = 'rag_chunks' AND column_name = 'fts'"
        ).fetchone()
        if definition and "chapter" not in (definition[0] or ""):
            conn.execute(
                "ALTER TABLE rag_chunks DROP COLUMN fts, "
                f"ADD COLUMN fts tsvector GENERATED ALWAYS AS ({_SEARCH_TEXT}) STORED"
            )

    def search_dense(self, embedding, top_k, filters=None) -> list[Passage]:
        vec = "[" + ",".join(f"{v:.6f}" for v in embedding) + "]"
        where, params = _where_clause(filters)
        sql = f"""
            SELECT id, content, metadata, 1 - (embedding <=> %s::vector) AS score
            FROM rag_chunks {where}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """
        with self._connect() as conn:
            rows = conn.execute(sql, (vec, *params, vec, top_k)).fetchall()
        return [Passage(chunk_id=r[0], text=r[1], metadata=dict(r[2]), score=float(r[3]), similarity=float(r[3])) for r in rows]

    def search_sparse(self, query, top_k, filters=None) -> list[Passage]:
        terms = _keyword_query(query)
        if not terms:
            return []
        where, params = _where_clause(filters)
        cond = "fts @@ q"
        if where:
            cond += " AND " + where[len("WHERE "):]
        sql = f"""
            SELECT id, content, metadata, ts_rank(fts, q) AS score
            FROM rag_chunks, websearch_to_tsquery('english', %s) AS q
            WHERE {cond}
            ORDER BY score DESC
            LIMIT %s
        """
        with self._connect() as conn:
            rows = conn.execute(sql, (terms, *params, top_k)).fetchall()
        return [Passage(chunk_id=r[0], text=r[1], metadata=dict(r[2]), score=float(r[3] or 0.0)) for r in rows]

    def term_weights(self, query) -> dict[str, float]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT term, ln(1 + total::float / (1 + (SELECT COUNT(*) FROM rag_chunks WHERE fts @@ quote_literal(term)::tsquery)))
                FROM unnest(tsvector_to_array(to_tsvector('english', %s))) AS term,
                     (SELECT COUNT(*) AS total FROM rag_chunks) AS size
                """,
                (query,),
            ).fetchall()
        return {term: float(weight) for term, weight in rows}

    def terms_in(self, chunk_ids, terms) -> dict[str, set[str]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, ARRAY(SELECT unnest(tsvector_to_array(fts)) INTERSECT SELECT unnest(%s::text[])) "
                "FROM rag_chunks WHERE id = ANY(%s)",
                (terms, chunk_ids),
            ).fetchall()
        return {row[0]: set(row[1]) for row in rows}

    def replace(self, chunks, embeddings, *, corpus_id=None, allow_shrink=False) -> int:
        """Everything or nothing: new passages, updates and deletions commit together."""
        ids = [c["id"] for c in chunks]
        scope, params = ("corpus_id = %s", [corpus_id]) if corpus_id else ("TRUE", [])
        with self._connect() as conn:
            # Two runs at once would each delete what the other had just added.
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('rag_chunks'))")
            before = conn.execute(f"SELECT COUNT(*) FROM rag_chunks WHERE {scope}", params).fetchone()[0]
            removed = conn.execute(f"DELETE FROM rag_chunks WHERE {scope} AND id <> ALL(%s)", [*params, ids]).rowcount
            if removed * 2 > before and not allow_shrink:
                raise RuntimeError(
                    f"This would remove {removed} of {before} stored passages, so nothing was changed. "
                    "Check the source files, or run again with --allow-shrink."
                )
            n = self._write(conn, chunks, embeddings)
        logger.info("Stored %s chunks, removed %s", n, removed)
        return n

    def upsert(self, chunks, embeddings) -> int:
        with self._connect() as conn:
            return self._write(conn, chunks, embeddings)

    @staticmethod
    def _write(conn, chunks, embeddings) -> int:
        n = 0
        for chunk, emb in zip(chunks, embeddings):
            vec = "[" + ",".join(f"{v:.6f}" for v in emb) + "]"
            meta = chunk.get("metadata", {})
            digest = content_hash(chunk["content"])
            conn.execute(
                """
                INSERT INTO rag_chunks (id, content, metadata, embedding, corpus_id, source_type,
                                        content_hash, chunk_index, rights_status)
                VALUES (%s, %s, %s, %s::vector, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE
                SET content = EXCLUDED.content,
                    metadata = EXCLUDED.metadata,
                    embedding = EXCLUDED.embedding,
                    corpus_id = EXCLUDED.corpus_id,
                    source_type = EXCLUDED.source_type,
                    content_hash = EXCLUDED.content_hash,
                    chunk_index = EXCLUDED.chunk_index,
                    rights_status = EXCLUDED.rights_status
                """,
                (
                    chunk["id"],
                    chunk["content"],
                    Jsonb(meta),
                    vec,
                    meta.get("corpus_id"),
                    meta.get("source_type"),
                    digest,
                    meta.get("chunk_index"),
                    meta.get("rights_status"),
                ),
            )
            n += 1
        return n

    def count_chunks(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM rag_chunks").fetchone()
            return row[0] if row else 0

    def count_by_source(self) -> list[tuple[str, int]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT COALESCE(corpus_id, 'unknown'), COUNT(*) FROM rag_chunks GROUP BY corpus_id ORDER BY corpus_id"
            ).fetchall()
            return [(r[0], r[1]) for r in rows]

    def all_metadata(self) -> list[tuple[dict]]:
        with self._connect() as conn:
            return conn.execute("SELECT metadata FROM rag_chunks").fetchall()

    def count_empty(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM rag_chunks WHERE content IS NULL OR TRIM(content) = ''").fetchone()
            return row[0] if row else 0

    def count_duplicate_hashes(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM (SELECT content_hash FROM rag_chunks WHERE content_hash IS NOT NULL "
                "GROUP BY content_hash HAVING COUNT(*) > 1) sub"
            ).fetchone()
            return row[0] if row else 0

    def source_types_in_use(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT source_type FROM rag_chunks WHERE source_type IS NOT NULL ORDER BY source_type"
            ).fetchall()
            return [r[0] for r in rows]


def _keyword_query(query: str) -> str:
    """'what helps vata in winter?' -> 'what or helps or vata or in or winter'.

    plainto_tsquery ANDs every word, so a natural-language question only matches chunks that
    contain all of its words (usually none). OR-ing the words and letting ts_rank order the hits
    keeps sparse retrieval useful; websearch_to_tsquery drops the stop words and never raises
    on user input.
    """
    words = re.findall(r"[^\W_]+", query.lower())
    return " or ".join(w for w in words if w != "or")


def _where_clause(filters: dict | None) -> tuple[str, list]:
    if not filters:
        return "", []
    conds = []
    params = []
    if filters.get("source"):
        conds.append("metadata->>'source' = %s")
        params.append(filters["source"])
    if filters.get("evidence_level"):
        conds.append("metadata->>'evidence_level' = %s")
        params.append(filters["evidence_level"])
    if filters.get("corpus_id"):
        conds.append("corpus_id = %s")
        params.append(filters["corpus_id"])
    if filters.get("corpus_ids"):
        conds.append("corpus_id = ANY(%s)")
        params.append(list(filters["corpus_ids"]))
    if filters.get("without_source_types"):
        conds.append("COALESCE(source_type, '') <> ALL(%s)")
        params.append(list(filters["without_source_types"]))
    if filters.get("embedding_model"):
        # Vectors of two models are not comparable. Rows from before the model was recorded are kept.
        conds.append("COALESCE(metadata->>'embedding_model', %s) = %s")
        params += [filters["embedding_model"]] * 2
    if filters.get("source_type"):
        conds.append("source_type = %s")
        params.append(filters["source_type"])
    clause = "WHERE " + " AND ".join(conds) if conds else ""
    return clause, params
