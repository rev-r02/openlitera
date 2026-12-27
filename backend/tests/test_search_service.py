import asyncio

import pytest

from app.domain.models import (
    ProviderCapabilities,
    ProviderSearchResult,
    Record,
    SearchQuery,
)
from app.providers.base import SourceProvider
from app.providers.registry import ProviderRegistry, UnknownProvider
from app.services.search import SearchService


class FakeProvider(SourceProvider):
    capabilities = ProviderCapabilities(
        id="fake",
        title="Fake",
        description="test provider",
        max_page_size=50,
    )

    def __init__(self, records: list[Record], *, delay: float = 0.0, fail: bool = False) -> None:
        self._records = records
        self._delay = delay
        self._fail = fail

    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._fail:
            raise RuntimeError("boom")
        return ProviderSearchResult(
            provider=self.capabilities.id,
            total=len(self._records),
            page=query.page,
            page_size=query.page_size,
            records=self._records,
        )

    async def get_record(self, record_id: str) -> Record | None:
        return next((record for record in self._records if record.id.endswith(record_id)), None)


def make_record(provider: str, record_id: str) -> Record:
    return Record(id=f"{provider}:{record_id}", provider=provider, title=f"Title {record_id}")


@pytest.mark.asyncio
async def test_merges_providers_and_reports_statuses() -> None:
    registry = ProviderRegistry()
    registry.register(FakeProvider([make_record("fake", "1")]))

    class SecondProvider(FakeProvider):
        capabilities = ProviderCapabilities(id="second", title="Second", description="")

    registry.register(SecondProvider([make_record("second", "2")]))

    response = await SearchService(registry).search(SearchQuery(q="test"))

    assert response.total == 2
    assert {record.id for record in response.records} == {"fake:1", "second:2"}
    assert {status.provider for status in response.providers} == {"fake", "second"}
    assert all(status.ok for status in response.providers)


@pytest.mark.asyncio
async def test_one_failing_provider_does_not_break_others() -> None:
    registry = ProviderRegistry()
    registry.register(FakeProvider([make_record("fake", "1")], fail=True))

    class Healthy(FakeProvider):
        capabilities = ProviderCapabilities(id="healthy", title="Healthy", description="")

    registry.register(Healthy([make_record("healthy", "2")]))

    response = await SearchService(registry).search(SearchQuery(q="test"))

    assert response.total == 1
    assert [record.id for record in response.records] == ["healthy:2"]
    statuses = {status.provider: status for status in response.providers}
    assert statuses["fake"].ok is False
    assert "unexpected error" in (statuses["fake"].error or "")


@pytest.mark.asyncio
async def test_provider_timeout_is_isolated() -> None:
    registry = ProviderRegistry()
    registry.register(FakeProvider([make_record("fake", "1")], delay=0.2))

    response = await SearchService(registry, provider_timeout=0.05).search(SearchQuery(q="test"))

    assert response.total == 0
    assert response.providers[0].ok is False
    assert response.providers[0].error == "timeout"


@pytest.mark.asyncio
async def test_cross_search_uses_shorter_timeout() -> None:
    registry = ProviderRegistry()
    registry.register(FakeProvider([make_record("fake", "1")], delay=0.2))

    class SecondProvider(FakeProvider):
        capabilities = ProviderCapabilities(id="second", title="Second", description="")

    registry.register(SecondProvider([make_record("second", "2")], delay=0.2))

    service = SearchService(registry, provider_timeout=5.0, cross_timeout=0.05)
    response = await service.search(SearchQuery(q="test"))

    assert response.total == 0
    assert all(status.error == "timeout" for status in response.providers)


@pytest.mark.asyncio
async def test_single_source_keeps_long_timeout() -> None:
    registry = ProviderRegistry()
    registry.register(FakeProvider([make_record("fake", "1")], delay=0.2))

    service = SearchService(registry, provider_timeout=5.0, cross_timeout=0.05)
    response = await service.search(SearchQuery(q="test"))

    assert response.total == 1
    assert response.providers[0].ok is True


def test_unknown_provider_raises() -> None:
    with pytest.raises(UnknownProvider):
        ProviderRegistry().get("missing")
