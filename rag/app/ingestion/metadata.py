"""Text helpers for stored chunks."""

import hashlib


def content_hash(text: str) -> str:
    """SHA-256 hash of chunk content for deduplication."""
    return hashlib.sha256(text.encode()).hexdigest()


def searchable_text(chunk: dict) -> str:
    """What a chunk is searched by: its chapter title and its text.

    A page about Bhujangasana says "hold this posture for five breaths" without repeating the name.
    """
    chapter = chunk.get("metadata", {}).get("chapter", "")
    return f"{chapter}\n{chunk['content']}" if chapter and chapter != "introduction" else chunk["content"]
