"""Embeddings already paid for, kept on disk.

A run that stops half way (the free Gemini tier has a daily limit) goes on where it stopped, and a
run after an edit only embeds what changed.
"""

import hashlib
import logging
import sqlite3
from array import array
from contextlib import closing
from pathlib import Path

from app.config import get_settings

from .embeddings import embed_texts, embedding_model_name

logger = logging.getLogger("rag.ingestion.embedding_cache")
SAVE_EVERY = 50


def embed_documents(texts: list[str], path: Path) -> list[list[float]]:
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = f"{embedding_model_name()}|{get_settings().embedding_dim}|"
    keys = [hashlib.sha256((prefix + text).encode()).hexdigest() for text in texts]
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS embeddings (key TEXT PRIMARY KEY, vector BLOB NOT NULL)")
        known = {key: array("f", blob).tolist() for key, blob in db.execute("SELECT key, vector FROM embeddings")}
        missing = list({key: text for key, text in zip(keys, texts, strict=True) if key not in known}.items())
        logger.info("Embeddings: %d saved earlier, %d to make", len(texts) - len(missing), len(missing))
        for start in range(0, len(missing), SAVE_EVERY):
            part = missing[start : start + SAVE_EVERY]
            vectors = embed_texts([text for _, text in part])
            new = {key: vector for (key, _), vector in zip(part, vectors, strict=True)}
            with db:
                db.executemany(
                    "INSERT INTO embeddings VALUES (?, ?)", [(k, array("f", v).tobytes()) for k, v in new.items()]
                )
            known |= new
            logger.info("Embedded %d of %d", start + len(part), len(missing))
    return [known[key] for key in keys]
