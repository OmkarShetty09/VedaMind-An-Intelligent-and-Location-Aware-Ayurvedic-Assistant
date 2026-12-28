"""Answers to identical prompts.

The key covers the complete prompt (question, earlier turns, passages, dosha, season, weather, medicines), so
an answer is only reused for exactly the same input, and a change to any of them cannot return a stale one.
Entries hold the answer and its token count, nothing about who asked.
"""

import hashlib
import json

import redis

from app.config import get_settings

_cache: redis.Redis | None = None


def _redis():
    global _cache
    if _cache is None:
        # Short timeouts: the cache saves time, so waiting for a broken one makes no sense.
        _cache = redis.Redis.from_url(
            get_settings().redis_url, decode_responses=True, socket_timeout=1, socket_connect_timeout=1
        )
    return _cache


def cache_key(messages: list[dict], model: str) -> str:
    blob = json.dumps([messages, model], sort_keys=True, ensure_ascii=False)
    return "rag:q:" + hashlib.sha256(blob.encode()).hexdigest()


def get_cached(key: str):
    try:
        value = _redis().get(key)
        return json.loads(value) if value else None
    except (redis.RedisError, json.JSONDecodeError):
        return None


def set_cached(key: str, payload: dict, ttl_hours: int) -> None:
    try:
        _redis().set(key, json.dumps(payload), ex=ttl_hours * 3600)
    except redis.RedisError:
        pass


def reset_cache() -> None:
    """Reset the singleton Redis connection (for test isolation)."""
    global _cache
    _cache = None
