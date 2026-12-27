from pathlib import Path

import pytest

from app.domain.models import SearchQuery
from app.providers.ndl_search.sru import NdlSearchProvider
from app.transport.executor import ParseExecutor

FIXTURES = Path(__file__).parent / "fixtures"


class _StubResponse:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code


class _StubHttp:
    def __init__(self, content: bytes) -> None:
        self.content = content
        self.calls: list[dict] = []

    async def get(self, url: str, params: dict | None = None, **kwargs) -> _StubResponse:
        self.calls.append({"url": url, "params": params or {}})
        return _StubResponse(self.content)


@pytest.fixture
def executor() -> ParseExecutor:
    pool = ParseExecutor(1)
    yield pool
    pool.shutdown()


@pytest.mark.asyncio
async def test_get_record_by_bib_id(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "sru_xml.xml").read_bytes())
    provider = NdlSearchProvider(
        http=http,
        executor=executor,
        base_url="https://example.test/sru",
    )

    record = await provider.get_record("028071794")

    assert record is not None
    assert record.id == "ndl_search:028071794"
    assert http.calls[0]["params"]["query"] == 'anywhere="028071794"'


@pytest.mark.asyncio
async def test_get_record_strips_provider_prefix(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "sru_xml.xml").read_bytes())
    provider = NdlSearchProvider(
        http=http,
        executor=executor,
        base_url="https://example.test/sru",
    )

    record = await provider.get_record("ndl_search:028071794")
    assert record is not None
    assert record.id == "ndl_search:028071794"


@pytest.mark.asyncio
async def test_get_record_returns_none_for_unknown(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "sru_xml.xml").read_bytes())
    provider = NdlSearchProvider(
        http=http,
        executor=executor,
        base_url="https://example.test/sru",
    )

    assert await provider.get_record("999999999") is None


@pytest.mark.asyncio
async def test_page_beyond_500_does_not_call_source(executor: ParseExecutor) -> None:
    http = _StubHttp(b"")
    provider = NdlSearchProvider(
        http=http,
        executor=executor,
        base_url="https://example.test/sru",
        max_records=500,
    )

    result = await provider.search(SearchQuery(q="test", page=26, page_size=20))

    assert result.total == 0
    assert result.warnings
    assert http.calls == []


@pytest.mark.asyncio
async def test_meetings_mode_is_skipped(executor: ParseExecutor) -> None:
    http = _StubHttp(b"")
    provider = NdlSearchProvider(
        http=http,
        executor=executor,
        base_url="https://example.test/sru",
    )

    result = await provider.search(SearchQuery(q="test", mode="meetings"))

    assert result.total == 0
    assert result.records == []
    assert any("стенограмм" in warning for warning in result.warnings)
    assert http.calls == []
