"""Redis cache that degrades to per-process memory while Redis is unreachable.

The cache holds throttle counters and the short-lived consent flag. Without a fallback every request
fails with a 500 when Redis is down, because the throttles read the cache on each one. In fallback the
limits still apply, but per process instead of globally.
"""

import logging
import time

from django.core.cache.backends.locmem import LocMemCache
from django.core.cache.backends.redis import RedisCache
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

RETRY_AFTER_SECONDS = 10


class ResilientRedisCache(RedisCache):
    def __init__(self, server, params):
        super().__init__(server, dict(params))
        self._fallback = LocMemCache("redis-fallback", {**params, "OPTIONS": {}})

    # Django builds one cache object per thread, so the breaker is shared on the class.
    _retry_at = 0.0

    def _run(self, name, *args, **kwargs):
        cls = type(self)
        if time.monotonic() >= cls._retry_at:
            try:
                return getattr(super(), name)(*args, **kwargs)
            except RedisError as exc:
                # Skip Redis for a moment, so requests don't each wait for the connection timeout.
                cls._retry_at = time.monotonic() + RETRY_AFTER_SECONDS
                logger.error("Redis unavailable (%s); using in-process cache.", type(exc).__name__)
        return getattr(self._fallback, name)(*args, **kwargs)

    def add(self, *args, **kwargs):
        return self._run("add", *args, **kwargs)

    def get(self, *args, **kwargs):
        return self._run("get", *args, **kwargs)

    def set(self, *args, **kwargs):
        return self._run("set", *args, **kwargs)

    def touch(self, *args, **kwargs):
        return self._run("touch", *args, **kwargs)

    def delete(self, *args, **kwargs):
        return self._run("delete", *args, **kwargs)

    def get_many(self, *args, **kwargs):
        return self._run("get_many", *args, **kwargs)

    def set_many(self, *args, **kwargs):
        return self._run("set_many", *args, **kwargs)

    def delete_many(self, *args, **kwargs):
        return self._run("delete_many", *args, **kwargs)

    def has_key(self, *args, **kwargs):
        return self._run("has_key", *args, **kwargs)

    def incr(self, *args, **kwargs):
        return self._run("incr", *args, **kwargs)

    def clear(self):
        return self._run("clear")
