"""End-to-end API tests for the parliament module with stubbed upstreams."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.kokkai import KokkaiProvider
from app.providers.ndl_search import NdlSearchProvider
from app.providers.registry import ProviderRegistry
from app.providers.teikoku import TeikokuProvider
from app.services.search import SearchService

FIXTURES = Path(__file__).parent / "fixtures"


class _StubResponse:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code


class _RoutedHttp:
    """Returns a fixture based on the request URL suffix."""

    def __init__(self, routes: dict[str, tuple[bytes, int]]) -> None:
        self._routes = routes
        self.calls: list[str] = []

    async def get(self, url: str, params: dict | None = None, **kwargs) -> _StubResponse:
        self.calls.append(url)
        for suffix, (content, status) in self._routes.items():
            if url.endswith(suffix):
                return _StubResponse(content, status)
        raise AssertionError(f"unexpected URL: {url}")


def _routes(*, teikoku_status: int = 200) -> dict[str, tuple[bytes, int]]:
    return {
        "/api/sru": ((FIXTURES / "sru_xml.xml").read_bytes(), 200),
        "/api/speech": ((FIXTURES / "kokkai_speech.json").read_bytes(), 200),
        "/api/emp/speech": ((FIXTURES / "teikoku_speech.json").read_bytes(), teikoku_status),
    }


def _install(app, http: _RoutedHttp) -> None:
    executor = app.state.executor
    registry = ProviderRegistry()
    registry.register(
        NdlSearchProvider(http=http, executor=executor, base_url="https://ndl.test/api/sru")
    )
    registry.register(
        KokkaiProvider(http=http, executor=executor, base_url="https://kokkai.test/api")
    )
    registry.register(
        TeikokuProvider(
            http=http, executor=executor, base_url="https://teikoku.test/api/emp"
        )
    )
    app.state.registry = registry
    app.state.search_service = SearchService(registry, provider_timeout=5)


def test_cross_search_merges_three_sources() -> None:
    app = create_app()
    with TestClient(app) as client:
        _install(app, _RoutedHttp(_routes()))

        response = client.get("/api/v1/search", params={"q": "桜", "page_size": 5})

        assert response.status_code == 200
        payload = response.json()
        statuses = {item["provider"]: item for item in payload["providers"]}
        assert set(statuses) == {"ndl_search", "kokkai", "teikoku"}
        assert all(item["ok"] for item in statuses.values())
        assert payload["total"] == statuses["ndl_search"]["total"] + 67197 + 11082

        types = {record["record_type"] for record in payload["records"]}
        assert {"bibliographic", "parliament_speech"} <= types
        assert any("Авторские права" in warning for warning in payload["warnings"])


def test_provider_filter_limits_fanout() -> None:
    app = create_app()
    with TestClient(app) as client:
        _install(app, _RoutedHttp(_routes()))

        response = client.get(
            "/api/v1/search", params={"q": "桜", "providers": "kokkai", "page_size": 3}
        )

        payload = response.json()
        assert [item["provider"] for item in payload["providers"]] == ["kokkai"]
        assert payload["total"] == 67197


def test_meetings_mode_returns_meeting_records() -> None:
    app = create_app()
    with TestClient(app) as client:
        _install(
            app,
            _RoutedHttp(
                {
                    "/api/meeting_list": (
                        (FIXTURES / "kokkai_meeting_list.json").read_bytes(),
                        200,
                    )
                }
            ),
        )

        response = client.get(
            "/api/v1/search",
            params={"q": "桜", "providers": "kokkai", "mode": "meetings"},
        )

        payload = response.json()
        assert payload["records"][0]["record_type"] == "parliament_meeting"
        assert payload["records"][0]["id"] == "122215254X00120261005"


def test_one_failing_source_does_not_break_search() -> None:
    app = create_app()
    with TestClient(app) as client:
        _install(app, _RoutedHttp(_routes(teikoku_status=503)))

        response = client.get("/api/v1/search", params={"q": "桜", "page_size": 3})

        assert response.status_code == 200
        statuses = {item["provider"]: item for item in response.json()["providers"]}
        assert statuses["teikoku"]["ok"] is False
        assert statuses["kokkai"]["ok"] is True
        assert statuses["ndl_search"]["ok"] is True


def test_record_endpoint_returns_speech() -> None:
    app = create_app()
    with TestClient(app) as client:
        _install(app, _RoutedHttp(_routes()))

        response = client.get("/api/v1/providers/kokkai/records/122205367X00320261106_090")

        assert response.status_code == 200
        payload = response.json()
        assert payload["id"] == "122205367X00320261106_090"
        assert payload["record_type"] == "parliament_speech"
        assert payload["text"]


def test_unknown_provider_returns_error() -> None:
    app = create_app()
    with TestClient(app) as client:
        _install(app, _RoutedHttp(_routes()))

        response = client.get("/api/v1/search", params={"q": "桜", "providers": "nope"})

        assert response.status_code == 400
        assert "Unknown provider" in response.json()["detail"]
