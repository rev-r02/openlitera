from __future__ import annotations

import asyncio
import hashlib
import logging
import time

from app.core.cache import CacheProtocol
from app.core.errors import ProviderError, ProviderTimeout
from app.domain.models import (
    FacetValue,
    ProviderSearchResult,
    ProviderStatus,
    Record,
    SearchQuery,
    SearchResponse,
)
from app.providers.base import SourceProvider
from app.providers.registry import ProviderRegistry
from app.transport.http import RateLimitExceeded
from app.services import dedup as dedup_module
from app.services import normalize as norm
from app.services import rank as rank_module

logger = logging.getLogger(__name__)

# Ключи filters, которые применяются локально к объединённой выдаче
# и не передаются внешним провайдерам.
_LOCAL_FILTER_KEYS = frozenset(("provider", "type", "availability", "year"))


def _cache_key(prefix: str, query: SearchQuery) -> str:
    data = query.model_dump(exclude={"filters"})
    data["filters"] = {k: sorted(v) for k, v in sorted(query.filters.items())}
    raw = hashlib.sha256(str(data).encode()).hexdigest()[:16]
    return f"{prefix}:{raw}"


class SearchService:
    """Fans a query out to every selected provider and merges the results.

    Failure of one source never fails the whole request: the response carries
    per-provider statuses so the UI can show a degraded-but-usable result.
    """

    def __init__(
        self,
        registry: ProviderRegistry,
        *,
        provider_timeout: float = 15.0,
        cross_timeout: float = 8.0,
        facet_limit: int = 20,
        cache: CacheProtocol | None = None,
        ttl_search: int = 300,
        ttl_record: int = 3600,
        ttl_degraded: int = 15,
    ) -> None:
        self._registry = registry
        self._timeout = provider_timeout
        self._cross_timeout = cross_timeout
        self._facet_limit = facet_limit
        self._cache = cache
        self._ttl_search = ttl_search
        self._ttl_record = ttl_record
        self._ttl_degraded = ttl_degraded
        # Одинаковые запросы, которые уже выполняются прямо сейчас. Кэш общий
        # для всех пользователей, поэтому одновременный промах по одному и
        # тому же ключу не должен гнать веер запросов к источникам дважды.
        self._inflight: dict[str, asyncio.Task[SearchResponse]] = {}

    @property
    def registry(self) -> ProviderRegistry:
        return self._registry

    async def search(self, query: SearchQuery) -> SearchResponse:
        started = time.perf_counter()
        if not query.q.strip() and not query.filters:
            return SearchResponse(
                query=query.q, page=query.page, page_size=query.page_size, total=0, took_ms=0
            )

        key = _cache_key("search", query)
        if self._cache:
            raw = await self._cache.get(key)
            if raw is not None:
                cached = SearchResponse.model_validate_json(raw)
                cached.cached = True
                cached.took_ms = int((time.perf_counter() - started) * 1000)
                return cached

        task = self._inflight.get(key)
        leader = task is None
        if task is None:
            task = asyncio.ensure_future(self._search_and_cache(key, query))
            self._inflight[key] = task
            task.add_done_callback(lambda done, k=key: self._forget(k, done))

        # shield: уход клиента-лидера не должен отменять общий запрос к источникам,
        # иначе присоединившиеся пользователи получат CancelledError.
        response = await asyncio.shield(task)
        if leader:
            return response
        # Присоединившийся запрос к источникам не ходил — данные из общего выполнения.
        return response.model_copy(
            update={"cached": True, "took_ms": int((time.perf_counter() - started) * 1000)}
        )

    async def _search_and_cache(self, key: str, query: SearchQuery) -> SearchResponse:
        started = time.perf_counter()
        providers = self._registry.select(query.providers)
        outcomes = await self._run_all(providers, query)
        response = self._merge(outcomes, query, started)

        if self._cache:
            # Ответ, где источник не ответил (таймаут, 429), нельзя держать в общем
            # кэше полный срок: иначе сбой у одного пользователя увидят все. Короткий
            # TTL защищает источник от шквала повторов, но быстро снимает «таймаут».
            healthy = all(status.ok for status in response.providers)
            ttl = self._ttl_search if healthy else min(self._ttl_search, self._ttl_degraded)
            await self._cache.set(key, response.model_dump_json().encode(), ttl)
        return response

    def _forget(self, key: str, task: asyncio.Task[SearchResponse]) -> None:
        if self._inflight.get(key) is task:
            del self._inflight[key]
        # Исключение могло не дойти до ожидающих (например, всех отменили) —
        # забираем его, чтобы не было «Task exception was never retrieved».
        if not task.cancelled():
            task.exception()

    def _merge(
        self,
        outcomes: list[_Outcome],
        query: SearchQuery,
        started: float,
    ) -> SearchResponse:
        records: list[Record] = []
        statuses: list[ProviderStatus] = []
        facets: dict[str, dict[str, FacetValue]] = {}
        warnings: list[str] = []
        total = 0

        for outcome in outcomes:
            statuses.append(outcome.status)
            if outcome.result is None:
                continue
            total += outcome.result.total
            records.extend(outcome.result.records)
            warnings.extend(outcome.result.warnings)
            for name, values in outcome.result.facets.items():
                bucket = facets.setdefault(name, {})
                for value in values:
                    existing = bucket.get(value.value)
                    if existing is None:
                        bucket[value.value] = value.model_copy()
                    else:
                        existing.count += value.count

        # Дедупликация и ранжирование объединённой выдачи.
        dedup_result = dedup_module.deduplicate(records)
        records = dedup_result.records
        total = max(total - dedup_result.duplicates_removed, len(records))
        if dedup_result.duplicates_removed:
            warnings.append(
                f"Объединено дубликатов: {dedup_result.duplicates_removed}"
            )

        records = rank_module.rank(records, query.q)

        # Локальные фасетные фильтры.
        records, local_filter_applied = _apply_local_filters(records, query.filters)

        # Синтетические фасеты по объединённой выдаче (до пагинации).
        synthetic = _synthetic_facets(records, self._facet_limit)
        for name, values in synthetic.items():
            bucket = facets.setdefault(name, {})
            for value in values:
                bucket[value.value] = value

        # Пагинация объединённой выдачи.
        page_size = query.page_size
        start = (query.page - 1) * page_size
        paged = records[start : start + page_size]

        # Санитайзинг HTML из источников (ТЗ §3.2.3). Обрабатываем только
        # отдаваемую страницу: ответ целиком уходит в кэш, поэтому стоимость
        # bleach платится один раз на ключ запроса, а попадания кэша остаются
        # бесплатными.
        for record in paged:
            norm.sanitize_record(record)

        merged_facets = {
            name: sorted(values.values(), key=lambda item: item.count, reverse=True)[
                : self._facet_limit
            ]
            for name, values in facets.items()
        }

        if local_filter_applied:
            warnings.append(
                f"Локальные фильтры: {', '.join(sorted(local_filter_applied))}"
            )
        if query.page > 1 and len(outcomes) > 1:
            warnings.append(
                "Кросс-поиск: пагинация независима по источникам"
            )

        return SearchResponse(
            query=query.q,
            page=query.page,
            page_size=page_size,
            total=total,
            took_ms=int((time.perf_counter() - started) * 1000),
            records=paged,
            facets=merged_facets,
            providers=statuses,
            warnings=_dedup(warnings),
        )

    async def get_record(self, provider_id: str, record_id: str) -> Record | None:
        key = f"record:{provider_id}:{record_id}"
        if self._cache:
            raw = await self._cache.get(key)
            if raw is not None:
                return Record.model_validate_json(raw)

        provider = self._registry.get(provider_id)
        try:
            async with asyncio.timeout(self._timeout):
                record = await provider.get_record(record_id)
        except TimeoutError as exc:
            logger.warning("get_record %s:%s timed out", provider_id, record_id)
            raise ProviderTimeout(provider_id, "record request timed out") from exc

        if record is not None:
            norm.sanitize_record(record)
            if self._cache:
                await self._cache.set(key, record.model_dump_json().encode(), self._ttl_record)
        return record

    async def aclose(self) -> None:
        pending = list(self._inflight.values())
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._inflight.clear()
        if self._cache:
            await self._cache.close()

    async def _run_all(
        self, providers: list[SourceProvider], query: SearchQuery
    ) -> list[_Outcome]:
        if not providers:
            return []

        # A cross-search must stay responsive: one slow source is cut off
        # earlier than a dedicated single-source search would be.
        timeout = self._cross_timeout if len(providers) > 1 else self._timeout
        async with asyncio.TaskGroup() as group:
            tasks = [
                group.create_task(self._run_one(provider, query, timeout))
                for provider in providers
            ]
        return [task.result() for task in tasks]

    async def _run_one(
        self, provider: SourceProvider, query: SearchQuery, timeout: float
    ) -> _Outcome:
        started = time.perf_counter()
        provider_id = provider.capabilities.id
        try:
            async with asyncio.timeout(timeout):
                result = await provider.search(query)
        except TimeoutError:
            logger.warning("provider %s timed out after %.1fs", provider_id, timeout)
            return _Outcome(
                None,
                ProviderStatus(
                    provider=provider_id,
                    ok=False,
                    elapsed_ms=int((time.perf_counter() - started) * 1000),
                    error="timeout",
                ),
            )
        except RateLimitExceeded as exc:
            # Перегрузка очереди у источника: источник здоров, но мы уже не
            # ставим запрос в очередь. Отдаём частичный ответ и не ждём таймаут.
            logger.warning("provider %s queue overflowed: %s", provider_id, exc)
            return _Outcome(
                None,
                ProviderStatus(
                    provider=provider_id,
                    ok=False,
                    elapsed_ms=int((time.perf_counter() - started) * 1000),
                    error="очередь к источнику переполнена",
                ),
            )
        except ProviderError as exc:
            logger.warning("provider %s failed: %s", provider_id, exc)
            return _Outcome(
                None,
                ProviderStatus(
                    provider=provider_id,
                    ok=False,
                    elapsed_ms=int((time.perf_counter() - started) * 1000),
                    error=exc.message,
                ),
            )
        except Exception as exc:  # noqa: BLE001 - one provider must not break the fan-out
            logger.exception("provider %s crashed", provider_id)
            return _Outcome(
                None,
                ProviderStatus(
                    provider=provider_id,
                    ok=False,
                    elapsed_ms=int((time.perf_counter() - started) * 1000),
                    error=f"unexpected error: {exc.__class__.__name__}",
                ),
            )

        return _Outcome(
            result,
            ProviderStatus(
                provider=provider_id,
                ok=True,
                total=result.total,
                elapsed_ms=result.elapsed_ms,
            ),
        )


def _dedup(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _apply_local_filters(
    records: list[Record], filters: dict[str, list[str]]
) -> tuple[list[Record], set[str]]:
    """Применяет локальные фасетные фильтры к объединённой выдаче.

    Поддерживает: provider, type (record_type/material_type), availability, year.
    Возвращает отфильтрованные записи и множество применённых ключей.
    """
    applied: set[str] = set()
    active = {key: values for key, values in filters.items() if key in _LOCAL_FILTER_KEYS and values}
    if not active:
        return records, applied

    result = records
    for key, values in active.items():
        wanted = {value.strip().lower() for value in values if value.strip()}
        if not wanted:
            continue
        applied.add(key)

        if key == "provider":
            result = [r for r in result if r.provider.lower() in wanted]
        elif key == "type":
            result = [
                r
                for r in result
                if (r.record_type or "").lower() in wanted
                or (r.material_type or "").lower() in wanted
            ]
        elif key == "availability":
            result = [r for r in result if r.availability.value.lower() in wanted]
        elif key == "year":
            filtered: list[Record] = []
            for record in result:
                year = norm.extract_year(record.issued)
                if year and year in wanted:
                    filtered.append(record)
            result = filtered

    return result, applied


def _synthetic_facets(
    records: list[Record], limit: int
) -> dict[str, list[FacetValue]]:
    """Строит фасеты по объединённой выдаче: provider, type, availability, year, language."""
    counters: dict[str, dict[str, int]] = {}

    def bump(name: str, value: str | None) -> None:
        if not value:
            return
        bucket = counters.setdefault(name, {})
        bucket[value] = bucket.get(value, 0) + 1

    for record in records:
        bump("provider", record.provider)
        bump("type", record.record_type)
        bump("availability", record.availability.value)
        bump("year", norm.extract_year(record.issued))
        bump("language", record.language)

    return {
        name: [
            FacetValue(value=value, label=value, count=count)
            for value, count in sorted(
                values.items(), key=lambda item: item[1], reverse=True
            )[:limit]
        ]
        for name, values in counters.items()
    }


class _Outcome:
    __slots__ = ("result", "status")

    def __init__(self, result: ProviderSearchResult | None, status: ProviderStatus) -> None:
        self.result = result
        self.status = status
