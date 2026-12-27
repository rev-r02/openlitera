"""Интеграционные тесты M5: кросс-поиск с дедупликацией, фасетами, фильтрами."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from app.domain.models import (
    ProviderCapabilities,
    ProviderSearchResult,
    Record,
    SearchQuery,
    SearchResponse,
)
from app.providers.base import SourceProvider
from app.providers.registry import ProviderRegistry
from app.services.search import SearchService


class _FakeSource:
    """Провайдер, возвращающий заданные записи."""

    capabilities = ProviderCapabilities(
        id="fake",
        title="Fake",
        description="test provider",
        max_page_size=50,
    )

    def __init__(self, records: list[Record], *, delay: float = 0.0) -> None:
        self._records = records
        self._delay = delay

    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        if self._delay:
            await asyncio.sleep(self._delay)
        return ProviderSearchResult(
            provider=self.capabilities.id,
            total=len(self._records),
            page=query.page,
            page_size=query.page_size,
            records=self._records,
        )

    async def get_record(self, record_id: str) -> Record | None:
        return None


def _make_record(
    provider: str,
    record_id: str,
    *,
    title: str = "Title",
    creators: list[str] | None = None,
    issued: str | None = None,
    identifiers: dict[str, str] | None = None,
    record_type: str = "bibliographic",
    availability: str = "online",
) -> Record:
    return Record(
        id=f"{provider}:{record_id}",
        provider=provider,
        title=title,
        creators=creators or [],
        issued=issued,
        identifiers=identifiers or {},
        record_type=record_type,
        availability=availability,
    )


@pytest.mark.asyncio
async def test_cross_search_deduplication() -> None:
    """Два провайдера возвращают одну запись — остаётся одна."""
    rec = _make_record("ndl_search", "1", title="猫の本", identifiers={"isbn": "9784000000000"})
    rec2 = _make_record("crd", "2", title="猫の本", identifiers={"isbn": "9784000000000"})

    registry = ProviderRegistry()
    registry.register(_FakeSource([rec]))

    class SecondSource(_FakeSource):
        capabilities = ProviderCapabilities(id="crd", title="CRD", description="")

    registry.register(SecondSource([rec2]))

    response = await SearchService(registry).search(SearchQuery(q="猫"))

    assert len(response.records) == 1
    assert "Объединено дубликатов: 1" in response.warnings


@pytest.mark.asyncio
async def test_cross_search_ranking() -> None:
    """Записи с совпадением в заголовке идут выше."""
    rec_exact = _make_record("ndl_search", "exact", title="猫の本")
    rec_partial = _make_record("ndl_search", "partial", title="犬の本")

    registry = ProviderRegistry()
    registry.register(_FakeSource([rec_exact, rec_partial]))

    response = await SearchService(registry).search(SearchQuery(q="猫"))

    assert response.records[0].title == "猫の本"
    assert response.records[0].score is not None
    assert response.records[0].score > response.records[1].score


@pytest.mark.asyncio
async def test_cross_search_facets() -> None:
    """Синтетические фасеты строятся по объединённой выдаче."""
    registry = ProviderRegistry()
    registry.register(
        _FakeSource(
            [
                _make_record("ndl_search", "1", title="猫", record_type="bibliographic", issued="2024"),
                _make_record("ndl_search", "2", title="犬", record_type="reference_case", issued="2023"),
            ]
        )
    )

    response = await SearchService(registry).search(SearchQuery(q="test"))

    assert "provider" in response.facets
    assert "type" in response.facets
    assert "year" in response.facets
    # Провайдер должен быть в фасете
    provider_values = {f.value for f in response.facets["provider"]}
    assert "ndl_search" in provider_values


@pytest.mark.asyncio
async def test_cross_search_local_filter_by_type() -> None:
    """Фильтр по типу удаляет нецелевые записи."""
    registry = ProviderRegistry()
    registry.register(
        _FakeSource(
            [
                _make_record("ndl_search", "1", record_type="bibliographic"),
                _make_record("ndl_search", "2", record_type="reference_case"),
            ]
        )
    )

    response = await SearchService(registry).search(
        SearchQuery(q="test", filters={"type": ["bibliographic"]})
    )

    assert len(response.records) == 1
    assert response.records[0].record_type == "bibliographic"
    assert any("Локальные фильтры" in w for w in response.warnings)


@pytest.mark.asyncio
async def test_cross_search_pagination() -> None:
    """Результат кросс-поиска ограничен page_size."""
    registry = ProviderRegistry()
    registry.register(
        _FakeSource(
            [
                _make_record("ndl_search", str(i), title=f"Title {i}")
                for i in range(50)
            ]
        )
    )

    response = await SearchService(registry).search(
        SearchQuery(q="test", page_size=10)
    )

    assert len(response.records) == 10
    assert response.page_size == 10


@pytest.mark.asyncio
async def test_cross_search_pagination_page2() -> None:
    """Вторая страница возвращает следующие записи."""
    registry = ProviderRegistry()
    registry.register(
        _FakeSource(
            [
                _make_record("ndl_search", str(i), title=f"Title {i}")
                for i in range(50)
            ]
        )
    )

    resp1 = await SearchService(registry).search(SearchQuery(q="test", page=1, page_size=10))
    resp2 = await SearchService(registry).search(SearchQuery(q="test", page=2, page_size=10))

    assert len(resp1.records) == 10
    assert len(resp2.records) == 10
    # На второй странице не должно быть записей из первой
    ids_page1 = {r.id for r in resp1.records}
    ids_page2 = {r.id for r in resp2.records}
    assert ids_page1.isdisjoint(ids_page2)


@pytest.mark.asyncio
async def test_cross_search_warning_on_multi_page() -> None:
    """Предупреждение о независимой пагинации при кросс-поиске."""
    registry = ProviderRegistry()
    registry.register(_FakeSource([_make_record("ndl_search", "1")]))

    class SecondSource(_FakeSource):
        capabilities = ProviderCapabilities(id="second", title="Second", description="")

    registry.register(SecondSource([_make_record("second", "2")]))

    response = await SearchService(registry).search(
        SearchQuery(q="test", page=2, page_size=20)
    )

    assert any("пагинация" in w.lower() for w in response.warnings)
