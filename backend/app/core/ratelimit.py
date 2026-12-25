"""Per-subject fixed-window rate limiter.

Default: in-process store (single replica). FEATURE_SHARED_RATE_LIMIT=true selects a Redis-backed store so that
several API replicas share one window. Redis is used only behind that flag; PostgreSQL remains the source of truth.
"""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Protocol

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import Principal


class RateStore(Protocol):
    def incr(self, key: str, window: int) -> int: ...

    def reset(self) -> None: ...


class InProcessStore:
    def __init__(self) -> None:
        self._windows: dict[str, tuple[int, int]] = defaultdict(lambda: (0, 0))

    def incr(self, key: str, window: int) -> int:
        window_start, count = self._windows[key]
        if window_start != window:
            window_start, count = window, 0
        count += 1
        self._windows[key] = (window_start, count)
        return count

    def reset(self) -> None:
        self._windows.clear()


class RedisStore:
    """INCR with an expiry of two windows. The client is any redis-py compatible object (injected in tests)."""

    def __init__(self, client) -> None:
        self._client = client

    def incr(self, key: str, window: int) -> int:
        redis_key = f"ratelimit:{key}:{window}"
        count = int(self._client.incr(redis_key))
        if count == 1:
            self._client.expire(redis_key, 120)
        return count

    def reset(self) -> None:
        return None


_default_store = InProcessStore()
_store: RateStore | None = None


def set_store(store: RateStore | None) -> None:
    """Override the store (tests). None restores selection from settings."""
    global _store
    _store = store


def _active_store() -> RateStore:
    if _store is not None:
        return _store
    settings = get_settings()
    if settings.features.shared_rate_limit:
        import redis

        return RedisStore(redis.Redis.from_url(settings.redis_url))
    return _default_store


def reset_rate_limits() -> None:
    _default_store.reset()
    if _store is not None:
        _store.reset()


def check_rate_limit(principal: Principal, bucket: str, now: float | None = None) -> None:
    limit = get_settings().rate_limit_per_minute
    window = int((now if now is not None else time.time()) // 60)
    count = _active_store().incr(f"{principal.subject}:{bucket}", window)
    if count > limit:
        raise AppError(429, "RATE_LIMITED", "Too many requests", "Rate limit exceeded; retry later.")
