import asyncio

import pytest

from app.core.cache import InMemoryCache


@pytest.mark.asyncio
async def test_set_and_get() -> None:
    cache = InMemoryCache(max_entries=64)
    await cache.set("k", b"hello", ttl=30)
    assert await cache.get("k") == b"hello"
    assert await cache.get("missing") is None


@pytest.mark.asyncio
async def test_ttl_expiry() -> None:
    cache = InMemoryCache()
    await cache.set("k", b"value", ttl=1)
    assert await cache.get("k") == b"value"
    await asyncio.sleep(1.1)
    assert await cache.get("k") is None


@pytest.mark.asyncio
async def test_lru_eviction() -> None:
    cache = InMemoryCache(max_entries=2)
    await cache.set("a", b"1", ttl=60)
    await cache.set("b", b"2", ttl=60)
    await cache.set("c", b"3", ttl=60)
    assert await cache.get("a") is None
    assert await cache.get("b") == b"2"
    assert await cache.get("c") == b"3"


@pytest.mark.asyncio
async def test_set_with_zero_ttl_ignored() -> None:
    cache = InMemoryCache()
    await cache.set("k", b"nope", ttl=0)
    assert await cache.get("k") is None
