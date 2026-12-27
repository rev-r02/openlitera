"""Tests for the Kokkai/Teikoku parliament providers and the params builder."""

from pathlib import Path

import pytest

from app.core.errors import ProviderError
from app.domain.models import SearchQuery
from app.providers.kokkai import KokkaiProvider
from app.providers.parliament.base import build_params, conditions_size
from app.providers.teikoku import TeikokuProvider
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


def make_kokkai(http: _StubHttp, executor: ParseExecutor) -> KokkaiProvider:
    return KokkaiProvider(
        http=http,
        executor=executor,
        base_url="https://kokkai.ndl.go.jp/api",
    )


def make_teikoku(http: _StubHttp, executor: ParseExecutor) -> TeikokuProvider:
    return TeikokuProvider(
        http=http,
        executor=executor,
        base_url="https://teikokugikai-i.ndl.go.jp/api/emp",
    )


@pytest.mark.asyncio
async def test_kokkai_speech_search(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "kokkai_speech.json").read_bytes())
    provider = make_kokkai(http, executor)

    result = await provider.search(SearchQuery(q="桜", page=1, page_size=10))

    assert result.total == 67197
    assert len(result.records) == 3
    assert result.records[0].record_type == "parliament_speech"
    assert result.records[0].provider == "kokkai"
    assert any("Авторские права" in warning for warning in result.warnings)
    assert http.calls[0]["url"] == "https://kokkai.ndl.go.jp/api/speech"
    assert http.calls[0]["params"]["any"] == "桜"
    assert http.calls[0]["params"]["recordPacking"] == "json"


@pytest.mark.asyncio
async def test_kokkai_meetings_mode(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "kokkai_meeting_list.json").read_bytes())
    provider = make_kokkai(http, executor)

    result = await provider.search(SearchQuery(q="桜", mode="meetings", page_size=50))

    assert result.total == 17580
    assert result.records[0].record_type == "parliament_meeting"
    assert http.calls[0]["url"] == "https://kokkai.ndl.go.jp/api/meeting_list"
    # meeting_list accepts up to 100 records per request
    assert http.calls[0]["params"]["maximumRecords"] == 50


@pytest.mark.asyncio
async def test_kokkai_get_speech_by_id(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "kokkai_speech.json").read_bytes())
    provider = make_kokkai(http, executor)

    record = await provider.get_record("122205367X00320261106_090")

    assert record is not None
    assert record.id == "122205367X00320261106_090"
    assert http.calls[0]["url"].endswith("/speech")
    assert http.calls[0]["params"]["speechID"] == "122205367X00320261106_090"


@pytest.mark.asyncio
async def test_kokkai_get_meeting_by_issue_id(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "kokkai_meeting.json").read_bytes())
    provider = make_kokkai(http, executor)

    record = await provider.get_record("122215254X00120261005")

    assert record is not None
    assert record.id == "122215254X00120261005"
    assert record.text
    assert http.calls[0]["url"].endswith("/meeting")
    assert http.calls[0]["params"]["issueID"] == "122215254X00120261005"


@pytest.mark.asyncio
async def test_get_record_strips_provider_prefix(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "kokkai_speech.json").read_bytes())
    provider = make_kokkai(http, executor)

    await provider.get_record("kokkai:122205367X00320261106_090")
    assert http.calls[0]["params"]["speechID"] == "122205367X00320261106_090"


@pytest.mark.asyncio
async def test_empty_query_does_not_call_source(executor: ParseExecutor) -> None:
    http = _StubHttp(b"")
    provider = make_kokkai(http, executor)

    result = await provider.search(SearchQuery(q=""))

    assert result.total == 0
    assert http.calls == []


@pytest.mark.asyncio
async def test_too_long_conditions_raise(executor: ParseExecutor) -> None:
    http = _StubHttp(b"")
    provider = make_kokkai(http, executor)

    with pytest.raises(ProviderError) as excinfo:
        await provider.search(SearchQuery(q="x" * 2500))
    assert "2000" in excinfo.value.message
    assert http.calls == []


@pytest.mark.asyncio
async def test_teikoku_speech_search(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "teikoku_speech.json").read_bytes())
    provider = make_teikoku(http, executor)

    result = await provider.search(SearchQuery(q="憲政"))

    assert result.total == 11082
    assert result.records[0].provider == "teikoku"
    assert result.records[0].record_type == "imperial_speech"
    assert http.calls[0]["url"] == "https://teikokugikai-i.ndl.go.jp/api/emp/speech"


@pytest.mark.asyncio
async def test_teikoku_rejects_kokkai_only_filter(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "teikoku_speech.json").read_bytes())
    provider = make_teikoku(http, executor)

    await provider.search(SearchQuery(q="憲政", filters={"speaker_role": ["証人"]}))

    assert "speakerRole" not in http.calls[0]["params"]


@pytest.mark.asyncio
async def test_kokkai_rejects_teikoku_only_filter(executor: ParseExecutor) -> None:
    http = _StubHttp((FIXTURES / "kokkai_speech.json").read_bytes())
    provider = make_kokkai(http, executor)

    await provider.search(SearchQuery(q="桜", filters={"speaker_election": ["公爵議員"]}))

    assert "speakerElection" not in http.calls[0]["params"]


@pytest.mark.asyncio
async def test_http_400_surfaces_api_message(executor: ParseExecutor) -> None:
    http = _StubHttp(
        '{"message":"(19007)検索条件を指定してください。"}'.encode(),
        status_code=400,
    )
    provider = make_kokkai(http, executor)

    with pytest.raises(ProviderError) as excinfo:
        await provider.search(SearchQuery(q="桜"))
    assert "19007" in excinfo.value.message
    assert excinfo.value.retryable is False


class TestBuildParams:
    def test_basic(self) -> None:
        params = build_params(SearchQuery(q="桜", page=1, page_size=20))
        assert params["any"] == "桜"
        assert params["maximumRecords"] == 20
        assert params["startRecord"] == 1
        assert params["recordPacking"] == "json"

    def test_pagination(self) -> None:
        params = build_params(SearchQuery(q="test", page=3, page_size=10))
        assert params["startRecord"] == 21
        assert params["maximumRecords"] == 10

    def test_max_records_cap(self) -> None:
        params = build_params(SearchQuery(q="test", page=1, page_size=100), max_records=30)
        assert params["maximumRecords"] == 30

    def test_filters_mapped(self) -> None:
        params = build_params(
            SearchQuery(
                q="桜",
                filters={"house": ["衆議院"], "speaker": ["佐藤"], "from": ["2020-01-01"]},
            )
        )
        assert params["nameOfHouse"] == "衆議院"
        assert params["speaker"] == "佐藤"
        assert params["from"] == "2020-01-01"

    def test_meeting_filter_joins_values_with_space(self) -> None:
        params = build_params(
            SearchQuery(q="", filters={"meeting": ["予算", "委員会"]})
        )
        assert params["nameOfMeeting"] == "予算 委員会"

    def test_unknown_filter_ignored(self) -> None:
        params = build_params(SearchQuery(q="test", filters={"ndc": ["913"]}))
        assert "ndc" not in params

    def test_meetings_mode_keeps_up_to_100(self) -> None:
        params = build_params(SearchQuery(q="test", page=1, page_size=100))
        assert params["maximumRecords"] == 100

    def test_conditions_size_excludes_pagination(self) -> None:
        params = build_params(SearchQuery(q="桜", page=1, page_size=20))
        expected = len("桜".encode())
        assert conditions_size(params) == expected
