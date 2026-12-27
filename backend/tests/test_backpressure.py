"""Тесты backpressure: очередь к источнику, предохранитель, лимит запросов API."""

import asyncio
import time

import pytest

from app.transport.http import (
    CircuitBreaker,
    CircuitState,
    RateLimitExceeded,
    RateLimiter,
)


@pytest.mark.asyncio
async def test_rate_limiter_rejects_when_queue_is_full() -> None:
    # burst=1: второй запрос не может взять токен сразу и встаёт в очередь,
    # а очередь с max_waiters=0 не разрешает даже одного ждущего.
    limiter = RateLimiter(rate=1.0, burst=1, max_waiters=0)
    await limiter.acquire()

    started = time.monotonic()
    with pytest.raises(RateLimitExceeded):
        await limiter.acquire()

    # Отказ мгновенный: очередь не превращается в ожидание.
    assert time.monotonic() - started < 0.1


@pytest.mark.asyncio
async def test_rate_limiter_waits_while_queue_is_short() -> None:
    limiter = RateLimiter(rate=10.0, burst=1, max_waiters=5)
    await limiter.acquire()
    await limiter.acquire()  # ждём восполнения токена, но не отказываем

    assert limiter._waiters == 0


@pytest.mark.asyncio
async def test_circuit_breaker_ignores_queue_overflow() -> None:
    breaker = CircuitBreaker(failure_threshold=2, reset_seconds=30.0)

    async def overflow() -> None:
        raise RateLimitExceeded("очередь переполнена")

    for _ in range(5):
        with pytest.raises(RateLimitExceeded):
            await breaker.call(overflow)

    # Перегрузка у нас же — не сбой источника: источник остаётся включённым.
    assert breaker.state == CircuitState.CLOSED


@pytest.mark.asyncio
async def test_circuit_breaker_still_opens_on_real_failures() -> None:
    breaker = CircuitBreaker(failure_threshold=2, reset_seconds=30.0)

    async def boom() -> None:
        raise RuntimeError("boom")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            await breaker.call(boom)

    assert breaker.state == CircuitState.OPEN


@pytest.mark.asyncio
async def test_search_reports_overloaded_provider() -> None:
    from app.domain.models import ProviderCapabilities, SearchQuery
    from app.providers.base import SourceProvider
    from app.providers.registry import ProviderRegistry
    from app.services.search import SearchService

    class OverloadedProvider(SourceProvider):
        capabilities = ProviderCapabilities(id="busy", title="Busy", description="")

        async def search(self, query):
            raise RateLimitExceeded("очередь переполнена")

        async def get_record(self, record_id):
            return None

    registry = ProviderRegistry()
    registry.register(OverloadedProvider())

    response = await SearchService(registry).search(SearchQuery(q="test"))

    assert response.providers[0].ok is False
    assert "переполнена" in (response.providers[0].error or "")
    # Веерный вызов не падает целиком: ответ остаётся валидным.
    assert response.records == []
