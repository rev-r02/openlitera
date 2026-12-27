"""Cache backends.

The service layer stores JSON bytes, so the same code works with the
in-process LRU cache and with Redis. Redis is optional: when ``NDL_REDIS_URL``
is unset (or the client is not installed) the application falls back to memory.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from typing import Protocol, runtime_checkable

logger = logging.getLogger(__name__)


@runtime_checkable
class CacheProtocol(Protocol):
    async def get(self, key: str) -> bytes | None: ...

    async def set(self, key: str, value: bytes, ttl: int) -> None: ...

    async def close(self) -> None: ...


class InMemoryCache:
    """TTL + LRU cache bounded by entry count."""

    def __init__(self, max_entries: int = 512) -> None:
        self._max = max_entries
        self._data: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> bytes | None:
        async with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            expires, value = item
            if expires < time.monotonic():
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return value

    async def set(self, key: str, value: bytes, ttl: int) -> None:
        if ttl <= 0:
            return
        async with self._lock:
            self._data[key] = (time.monotonic() + ttl, value)
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)

    async def close(self) -> None:
        async with self._lock:
            self._data.clear()


class RedisCache:
    """Redis-backed cache. Requires the optional ``redis`` dependency."""

    def __init__(self, url: str, prefix: str = "ndl") -> None:
        try:
            import redis.asyncio as redis_asyncio
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise RuntimeError(
                "Redis cache requested but the 'redis' package is not installed"
            ) from exc
        self._client = redis_asyncio.from_url(url, decode_responses=False)
        self._prefix = prefix

    def _key(self, key: str) -> str:
        return f"{self._prefix}:{key}"

    async def get(self, key: str) -> bytes | None:
        return await self._client.get(self._key(key))

    async def set(self, key: str, value: bytes, ttl: int) -> None:
        if ttl <= 0:
            return
        await self._client.set(self._key(key), value, ex=ttl)

    async def close(self) -> None:
        await self._client.aclose()


def build_cache(redis_url: str | None, max_entries: int = 512) -> CacheProtocol:
    if redis_url:
        try:
            return RedisCache(redis_url)
        except Exception as exc:  # noqa: BLE001 - degrade gracefully
            logger.warning("Redis unavailable (%s), falling back to in-memory cache", exc)
    return InMemoryCache(max_entries=max_entries)
