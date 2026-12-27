import asyncio

import pytest

from app.core.cache import InMemoryCache
from app.core.errors import ProviderUnavailable
from app.domain.models import ProviderCapabilities, ProviderSearchResult, Record, SearchQuery
from app.providers.base import SourceProvider
from app.providers.registry import ProviderRegistry
from app.services.search import SearchService


class CountingProvider(SourceProvider):
    capabilities = ProviderCapabilities(id="counting", title="Counting", description="")

    def __init__(self) -> None:
        self.search_calls = 0
        self.record_calls = 0

    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        self.search_calls += 1
        record = Record(id="counting:1", provider="counting", title="Title")
        return ProviderSearchResult(
            provider="counting",
            total=1,
            page=query.page,
            page_size=query.page_size,
            records=[record],
        )

    async def get_record(self, record_id: str) -> Record | None:
        self.record_calls += 1
        if record_id != "1":
            return None
        return Record(id="counting:1", provider="counting", title="Title")


@pytest.mark.asyncio
async def test_search_is_cached() -> None:
    provider = CountingProvider()
    registry = ProviderRegistry()
    registry.register(provider)
    service = SearchService(registry, cache=InMemoryCache(), ttl_search=60)

    first = await service.search(SearchQuery(q="test"))
    second = await service.search(SearchQuery(q="test"))

    assert first.cached is False
    assert second.cached is True
    assert provider.search_calls == 1
    assert second.records[0].id == "counting:1"


@pytest.mark.asyncio
async def test_record_is_cached() -> None:
    provider = CountingProvider()
    registry = ProviderRegistry()
    registry.register(provider)
    service = SearchService(registry, cache=InMemoryCache(), ttl_record=60)

    first = await service.get_record("counting", "1")
    second = await service.get_record("counting", "1")

    assert first is not None and second is not None
    assert provider.record_calls == 1


@pytest.mark.asyncio
async def test_missing_record_not_cached() -> None:
    provider = CountingProvider()
    registry = ProviderRegistry()
    registry.register(provider)
    service = SearchService(registry, cache=InMemoryCache(), ttl_record=60)

    assert await service.get_record("counting", "404") is None
    assert await service.get_record("counting", "404") is None
    assert provider.record_calls == 2


@pytest.mark.asyncio
async def test_different_queries_are_separate_cache_entries() -> None:
    provider = CountingProvider()
    registry = ProviderRegistry()
    registry.register(provider)
    service = SearchService(registry, cache=InMemoryCache())

    await service.search(SearchQuery(q="one"))
    await service.search(SearchQuery(q="two"))

    assert provider.search_calls == 2


class RecordingCache(InMemoryCache):
    """Запоминает TTL, с которым ответ кладётся в кэш."""

    def __init__(self) -> None:
        super().__init__()
        self.ttls: list[int] = []

    async def set(self, key: str, value: bytes, ttl: int) -> None:
        self.ttls.append(ttl)
        await super().set(key, value, ttl)


class FailingProvider(CountingProvider):
    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        self.search_calls += 1
        raise ProviderUnavailable("counting", "SRU responded with HTTP 429", retryable=True)


class SlowProvider(CountingProvider):
    """Держит ответ, пока тест не откроет gate."""

    def __init__(self, gate: asyncio.Event) -> None:
        super().__init__()
        self._gate = gate
        self.started = asyncio.Event()

    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        self.search_calls += 1
        self.started.set()
        await self._gate.wait()
        return ProviderSearchResult(
            provider="counting",
            total=1,
            page=query.page,
            page_size=query.page_size,
            records=[Record(id="counting:1", provider="counting", title="Title")],
        )


@pytest.mark.asyncio
async def test_healthy_response_cached_for_full_ttl() -> None:
    cache = RecordingCache()
    registry = ProviderRegistry()
    registry.register(CountingProvider())
    service = SearchService(registry, cache=cache, ttl_search=60, ttl_degraded=5)

    await service.search(SearchQuery(q="test"))

    assert cache.ttls == [60]


@pytest.mark.asyncio
async def test_degraded_response_cached_for_short_ttl() -> None:
    # Кэш общий для всех пользователей: таймаут одного источника не должен
    # висеть у всех полные 5 минут.
    cache = RecordingCache()
    registry = ProviderRegistry()
    registry.register(FailingProvider())
    service = SearchService(registry, cache=cache, ttl_search=60, ttl_degraded=5)

    first = await service.search(SearchQuery(q="test"))
    second = await service.search(SearchQuery(q="test"))

    assert cache.ttls == [5]
    assert first.providers[0].ok is False
    assert second.cached is True


@pytest.mark.asyncio
async def test_degraded_ttl_is_capped_by_search_ttl() -> None:
    cache = RecordingCache()
    registry = ProviderRegistry()
    registry.register(FailingProvider())
    service = SearchService(registry, cache=cache, ttl_search=3, ttl_degraded=60)

    await service.search(SearchQuery(q="test"))

    assert cache.ttls == [3]


@pytest.mark.asyncio
async def test_concurrent_identical_searches_share_one_fan_out() -> None:
    gate = asyncio.Event()
    provider = SlowProvider(gate)
    registry = ProviderRegistry()
    registry.register(provider)
    service = SearchService(registry, cache=InMemoryCache(), ttl_search=60)

    tasks = [asyncio.create_task(service.search(SearchQuery(q="same"))) for _ in range(5)]
    await provider.started.wait()
    await asyncio.sleep(0.01)  # остальные успевают присоединиться к общему запросу
    gate.set()
    results = await asyncio.gather(*tasks)

    assert provider.search_calls == 1
    assert sum(1 for item in results if item.cached) == 4
    assert all(item.records[0].id == "counting:1" for item in results)


@pytest.mark.asyncio
async def test_cancelled_leader_does_not_break_followers() -> None:
    gate = asyncio.Event()
    provider = SlowProvider(gate)
    registry = ProviderRegistry()
    registry.register(provider)
    service = SearchService(registry, cache=InMemoryCache(), ttl_search=60)

    leader = asyncio.create_task(service.search(SearchQuery(q="same")))
    await provider.started.wait()
    follower = asyncio.create_task(service.search(SearchQuery(q="same")))
    await asyncio.sleep(0.01)

    leader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leader

    gate.set()
    result = await follower

    assert provider.search_calls == 1
    assert result.cached is True
    assert result.records[0].id == "counting:1"


@pytest.mark.asyncio
async def test_sequential_searches_after_single_flight_use_cache() -> None:
    gate = asyncio.Event()
    gate.set()
    provider = SlowProvider(gate)
    registry = ProviderRegistry()
    registry.register(provider)
    service = SearchService(registry, cache=InMemoryCache(), ttl_search=60)

    await asyncio.gather(*(service.search(SearchQuery(q="same")) for _ in range(3)))
    later = await service.search(SearchQuery(q="same"))

    assert provider.search_calls == 1
    assert later.cached is True
    assert service._inflight == {}


@pytest.mark.asyncio
async def test_aclose_cancels_inflight_searches() -> None:
    gate = asyncio.Event()
    provider = SlowProvider(gate)
    registry = ProviderRegistry()
    registry.register(provider)
    service = SearchService(registry, cache=InMemoryCache(), ttl_search=60)

    task = asyncio.create_task(service.search(SearchQuery(q="same")))
    await provider.started.wait()

    await service.aclose()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert service._inflight == {}
