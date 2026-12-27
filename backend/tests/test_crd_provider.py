"""Tests for the CRD / Research Navi providers."""

from pathlib import Path

import pytest

from app.core.errors import ParseError
from app.domain.models import SearchQuery
from app.providers.crd import CrdProvider, RnaviProvider, build_cql, build_params
from app.transport.executor import ParseExecutor

FIXTURES = Path(__file__).parent / "fixtures"


class _StubResponse:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code


class _StubHttp:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code
        self.calls: list[dict] = []

    async def get(self, url: str, params: dict | None = None, **kwargs) -> _StubResponse:
        self.calls.append({"url": url, "params": dict(params) if params else {}})
        return _StubResponse(self.content, self.status_code)


@pytest.fixture
def executor() -> ParseExecutor:
    pool = ParseExecutor(1)
    yield pool
    pool.shutdown()


def make_crd(http: _StubHttp, executor: ParseExecutor) -> CrdProvider:
    return CrdProvider(http=http, executor=executor, base_url="https://crd.test/api")


def make_rnavi(http: _StubHttp, executor: ParseExecutor) -> RnaviProvider:
    return RnaviProvider(http=http, executor=executor, base_url="https://crd.test/api")


@pytest.mark.asyncio
async def test_reference_search(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_reference.xml").read_bytes())
    provider = make_crd(http, executor)

    result = await provider.search(SearchQuery(q="桜", page=1, page_size=2))

    assert result.total == 4266
    assert len(result.records) == 2
    assert result.records[0].record_type == "reference_case"
    assert any("некоммерческое" in warning for warning in result.warnings)
    assert http.calls[0]["url"] == "https://crd.test/api/refsearch"
    assert http.calls[0]["params"]["type"] == "reference"
    assert http.calls[0]["params"]["query"] == 'anywhere="桜"'
    assert http.calls[0]["params"]["results_num"] == 2


@pytest.mark.asyncio
async def test_manual_type_from_filter(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_manual.xml").read_bytes())
    provider = make_crd(http, executor)

    result = await provider.search(
        SearchQuery(q="桜", filters={"crd_type": ["manual"]}, page_size=2)
    )

    assert result.records[0].record_type == "research_guide"
    assert http.calls[0]["params"]["type"] == "manual"


@pytest.mark.asyncio
async def test_invalid_type_falls_back_to_default(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_reference.xml").read_bytes())
    provider = make_crd(http, executor)

    await provider.search(SearchQuery(q="桜", filters={"crd_type": ["bogus"]}))

    assert http.calls[0]["params"]["type"] == "reference"


@pytest.mark.asyncio
async def test_pagination_maps_to_results_get_position(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_reference.xml").read_bytes())
    provider = make_crd(http, executor)

    await provider.search(SearchQuery(q="桜", page=3, page_size=20))

    assert http.calls[0]["params"]["results_num"] == 20
    assert http.calls[0]["params"]["results_get_position"] == 41


@pytest.mark.asyncio
async def test_page_size_capped_at_500(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_reference.xml").read_bytes())
    provider = make_crd(http, executor)

    await provider.search(SearchQuery(q="桜", page_size=100))
    assert http.calls[0]["params"]["results_num"] == 100


@pytest.mark.asyncio
async def test_empty_query_does_not_call_source(executor: ParseExecutor) -> None:
    http = _StubHttp(b"")
    provider = make_crd(http, executor)

    result = await provider.search(SearchQuery(q=""))

    assert result.total == 0
    assert http.calls == []


@pytest.mark.asyncio
async def test_meetings_mode_is_skipped(executor: ParseExecutor) -> None:
    http = _StubHttp(b"")
    provider = make_crd(http, executor)

    result = await provider.search(SearchQuery(q="桜", mode="meetings"))

    assert result.total == 0
    assert any("стенограмм" in warning for warning in result.warnings)
    assert http.calls == []


@pytest.mark.asyncio
async def test_crd_error_becomes_provider_error(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_error.xml").read_bytes())
    provider = make_crd(http, executor)

    with pytest.raises(ParseError) as excinfo:
        await provider.search(SearchQuery(q="桜"))
    assert "0101" in excinfo.value.message


@pytest.mark.asyncio
async def test_http_error_raises(executor: ParseExecutor) -> None:
    http = _StubHttp(b"", status_code=503)
    provider = make_crd(http, executor)

    from app.core.errors import ProviderUnavailable

    with pytest.raises(ProviderUnavailable):
        await provider.search(SearchQuery(q="桜"))


@pytest.mark.asyncio
async def test_get_record_by_reg_id(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_reference.xml").read_bytes())
    provider = make_crd(http, executor)

    record = await provider.get_record("出雲－０４３")

    assert record is not None
    assert record.id == "出雲－０４３"


@pytest.mark.asyncio
async def test_get_record_strips_prefix(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_reference.xml").read_bytes())
    provider = make_crd(http, executor)

    await provider.get_record("crd:出雲－０４３")
    assert http.calls[0]["params"]["query"] == 'anywhere="出雲－０４３"'


@pytest.mark.asyncio
async def test_rnavi_pins_lib_id(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_rnavi.xml").read_bytes())
    provider = make_rnavi(http, executor)

    result = await provider.search(SearchQuery(q="桜", page_size=1))

    assert result.records[0].provider == "rnavi"
    assert http.calls[0]["params"]["lib-id"] == "1110001"
    assert http.calls[0]["params"]["type"] == "manual"


@pytest.mark.asyncio
async def test_rnavi_collection_type(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "crd_collection.xml").read_bytes())
    provider = make_rnavi(http, executor)

    await provider.search(SearchQuery(q="桜", filters={"crd_type": ["collection"]}))

    assert http.calls[0]["params"]["type"] == "collection"
    assert http.calls[0]["params"]["lib-id"] == "1110001"


class TestBuildCql:
    def test_anywhere(self) -> None:
        assert build_cql(SearchQuery(q="桜")) == 'anywhere="桜"'

    def test_escapes_quotes(self) -> None:
        assert build_cql(SearchQuery(q='a"b')) == 'anywhere="a\\"b"'

    def test_ndc_filter(self) -> None:
        assert build_cql(SearchQuery(q="桜", filters={"ndc": ["627"]})) == (
            'anywhere="桜" and ndc="627"'
        )

    def test_no_conditions(self) -> None:
        assert build_cql(SearchQuery()) == ""


class TestBuildParams:
    def test_basic(self) -> None:
        params = build_params(SearchQuery(q="桜", page=1, page_size=20))
        assert params["type"] == "reference"
        assert params["results_format"] == "xml"
        assert params["results_num"] == 20
        assert params["results_get_position"] == 1

    def test_lib_id(self) -> None:
        params = build_params(SearchQuery(q="桜"), lib_id="1110001")
        assert params["lib-id"] == "1110001"

    def test_date_filters(self) -> None:
        params = build_params(
            SearchQuery(q="桜", filters={"from": ["2020-01-01"], "until": ["2020-12-31"]})
        )
        assert params["crt-date_from"] == "20200101"
        assert params["crt-date_to"] == "20201231"

    def test_lib_group(self) -> None:
        params = build_params(SearchQuery(q="桜", filters={"lib_group": ["public"]}))
        assert params["lib-group"] == "public"

    def test_sort(self) -> None:
        params = build_params(SearchQuery(q="桜", sort="access-num"))
        assert params["sort"] == "access-num"
