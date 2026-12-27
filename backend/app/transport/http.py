import asyncio
import enum
import random
import time
from typing import Any

import httpx


class CircuitState(enum.Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreakerOpen(Exception):
    pass


class RateLimitExceeded(Exception):
    """Очередь ожидания у источника переполнена: запрос не ставим, отказываем сразу."""


class CircuitBreaker:
    """Per-source circuit breaker.

    Opens after ``failure_threshold`` consecutive failures and probes again
    after ``reset_seconds``. A successful probe closes the circuit.
    """

    def __init__(self, failure_threshold: int = 5, reset_seconds: float = 30.0) -> None:
        self._failure_threshold = failure_threshold
        self._reset_seconds = reset_seconds
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._last_failure_time = 0.0
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        if (
            self._state == CircuitState.OPEN
            and time.monotonic() - self._last_failure_time >= self._reset_seconds
        ):
            return CircuitState.HALF_OPEN
        return self._state

    async def call(self, func, *args: Any, **kwargs: Any) -> Any:
        async with self._lock:
            current = self.state
            if current == CircuitState.OPEN:
                raise CircuitBreakerOpen(
                    f"circuit open for {self._reset_seconds}s after {self._failures} failures"
                )
            if current == CircuitState.HALF_OPEN:
                self._state = CircuitState.HALF_OPEN

        try:
            result = await func(*args, **kwargs)
        except RateLimitExceeded:
            # Отказ собственной очереди — не сбой источника: предохранитель
            # не открываем, иначе перегрузка у нас же отключит здоровый источник.
            raise
        except Exception:
            await self._record_failure()
            raise
        await self._record_success()
        return result

    async def _record_success(self) -> None:
        async with self._lock:
            self._failures = 0
            self._state = CircuitState.CLOSED

    async def _record_failure(self) -> None:
        async with self._lock:
            self._failures += 1
            self._last_failure_time = time.monotonic()
            if self._failures >= self._failure_threshold:
                self._state = CircuitState.OPEN


class RateLimiter:
    """Token bucket shared by all requests to one source.

    Ожидание ограничено ``max_waiters``: если у источника уже стоит очередь
    длиннее, новые запросы сразу получают ``RateLimitExceeded``. Без этого при
    многих пользователях очередь растёт до таймаутов провайдеров, а каждый
    запрос держит корутину и соединение, ничего не получая.
    """

    def __init__(self, rate: float = 10.0, burst: int = 5, max_waiters: int = 25) -> None:
        self._rate = rate
        self._burst = burst
        self._max_waiters = max_waiters
        self._tokens = float(burst)
        self._last = time.monotonic()
        self._lock = asyncio.Lock()
        self._waiters = 0

    async def acquire(self) -> None:
        self._waiters += 1
        try:
            # Быстрая проверка без lock: если токенов нет и очередь уже длинная,
            # не встаём в неё. Гонка здесь безвредна — это лишь порог.
            if self._waiters > self._max_waiters and self._tokens < 1:
                raise RateLimitExceeded(
                    f"очередь к источнику переполнена ({self._waiters} > {self._max_waiters})"
                )
            async with self._lock:
                now = time.monotonic()
                self._tokens = min(self._burst, self._tokens + (now - self._last) * self._rate)
                self._last = now
                if self._tokens < 1:
                    await asyncio.sleep((1 - self._tokens) / self._rate)
                    self._tokens = 0
                else:
                    self._tokens -= 1
        finally:
            self._waiters -= 1


class HttpClient:
    """Async HTTP client with retries, jitter and an optional rate limiter."""

    RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})

    def __init__(
        self,
        timeout: float = 12.0,
        connect_timeout: float = 5.0,
        max_retries: int = 3,
        backoff: float = 0.35,
        max_connections: int = 32,
        rate_limit: float = 0.0,
        user_agent: str = "NDLResearch/0.1",
    ) -> None:
        self._max_retries = max_retries
        self._backoff = backoff
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=connect_timeout),
            limits=httpx.Limits(max_connections=max_connections),
            headers={"User-Agent": user_agent},
            # Редиректы запрещены явно (SSRF, ТЗ §3.2.3): allowlist хостов в
            # ThumbnailService проверяет только исходный URL, а разрешённый
            # источник может ответить 302 на внутренний адрес.
            follow_redirects=False,
        )
        self._rate_limiter = RateLimiter(rate=rate_limit) if rate_limit > 0 else None

    def _delay(self, attempt: int) -> float:
        base = self._backoff * (2**attempt)
        return base + random.uniform(0, base * 0.2)

    async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            if self._rate_limiter:
                await self._rate_limiter.acquire()
            try:
                response = await self._client.request(method, url, **kwargs)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(self._delay(attempt))
                    continue
                raise
            if response.status_code in self.RETRYABLE_STATUS and attempt < self._max_retries:
                await response.aread()
                await asyncio.sleep(self._delay(attempt))
                continue
            return response
        assert last_error is not None
        raise last_error

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return await self.request("GET", url, **kwargs)

    async def aclose(self) -> None:
        await self._client.aclose()
