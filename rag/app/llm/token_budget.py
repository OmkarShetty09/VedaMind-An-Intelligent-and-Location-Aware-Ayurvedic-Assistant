"""Token budgeting: per-request context cap + per-user daily cap via Redis."""

import redis

from app.config import get_settings

_cache: redis.Redis | None = None


def _redis():
    global _cache
    if _cache is None:
        _cache = redis.Redis.from_url(
            get_settings().redis_url, decode_responses=True, socket_timeout=1, socket_connect_timeout=1
        )
    return _cache


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def enforce_context_budget(assembled: list[dict], max_tokens: int) -> list[dict]:
    """Drop lowest-priority passages first, never mid-shloka (chunks are atomic)."""
    budget = max_tokens
    kept: list[dict] = []
    for item in assembled:  # items arrive relevance-ordered
        cost = estimate_tokens(item["content"])
        if cost > budget:
            break
        kept.append(item)
        budget -= cost
    return kept


def within_daily_budget(user_ref: str) -> bool:
    """False once a user has spent their tokens for the day. Without Redis nobody is limited here;
    the backend's requests-per-hour limit still applies."""
    try:
        return int(_redis().get(f"rag:budget:{user_ref}") or 0) < get_settings().daily_token_budget
    except redis.RedisError:
        return True


def record_usage(user_ref: str, tokens: int) -> None:
    key = f"rag:budget:{user_ref}"
    try:
        with _redis().pipeline() as pipe:
            pipe.incrby(key, tokens)
            pipe.expire(key, 86400, nx=True)
            pipe.execute()
    except redis.RedisError:
        pass


def reset_cache() -> None:
    """Reset the singleton Redis connection (for test isolation)."""
    global _cache
    _cache = None
