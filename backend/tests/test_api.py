import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def test_health_and_providers() -> None:
    with TestClient(create_app()) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        providers = client.get("/api/v1/providers")
        assert providers.status_code == 200
        payload = providers.json()
        assert len(payload) == 5
        ids = [item["id"] for item in payload]
        assert ids == ["ndl_search", "kokkai", "teikoku", "crd", "rnavi"]
        assert payload[0]["supports_facets"] is True
        assert payload[1]["supports_fulltext"] is True
        assert payload[2]["domains"] == ["parliament", "speeches", "history"]
        assert payload[3]["max_page_size"] == 500

        ready = client.get("/ready")
        assert ready.status_code == 200
        assert [item["provider"] for item in ready.json()["providers"]] == [
            "ndl_search",
            "kokkai",
            "teikoku",
            "crd",
            "rnavi",
        ]


def test_cors_preflight_allows_prototype_origin() -> None:
    with TestClient(create_app()) as client:
        response = client.options(
            "/api/v1/search",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_thumbnail_proxy_rejects_disallowed_host() -> None:
    with TestClient(create_app()) as client:
        response = client.get(
            "/api/v1/thumbnails", params={"url": "https://evil.example/cover.jpg"}
        )
        assert response.status_code == 400
        assert "not allowed" in response.json()["detail"]


def test_empty_query_returns_empty_page() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/search", params={"q": ""})
        assert response.status_code == 200
        payload = response.json()
        assert payload["total"] == 0
        assert payload["records"] == []


def test_admin_endpoints_require_token_when_configured(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("NDL_ADMIN_TOKEN", "secret")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            anonymous = client.get("/api/v1/harvest/jobs")
            assert anonymous.status_code == 401

            wrong = client.get(
                "/api/v1/harvest/jobs", headers={"X-Admin-Token": "nope"}
            )
            assert wrong.status_code == 401

            allowed = client.get(
                "/api/v1/harvest/jobs", headers={"X-Admin-Token": "secret"}
            )
            assert allowed.status_code == 200
    finally:
        monkeypatch.delenv("NDL_ADMIN_TOKEN", raising=False)
        get_settings.cache_clear()


def test_admin_endpoints_open_without_token(monkeypatch) -> None:
    # Режим разработки: токен не задан, админка доступна (как раньше).
    from app.core.config import get_settings

    monkeypatch.delenv("NDL_ADMIN_TOKEN", raising=False)
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            assert client.get("/api/v1/harvest/jobs").status_code == 200
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_api_returns_503_when_overloaded(monkeypatch) -> None:
    """Лимит одновременных запросов: сверх него отвечаем сразу, а не копить очередь."""
    import asyncio

    import httpx

    from app.core.config import get_settings
    from app.domain.models import ProviderCapabilities, ProviderSearchResult, SearchQuery
    from app.main import create_app
    from app.providers.base import SourceProvider
    from app.providers.registry import ProviderRegistry
    from app.services.search import SearchService

    class SlowProvider(SourceProvider):
        capabilities = ProviderCapabilities(id="slow", title="Slow", description="")

        async def search(self, query: SearchQuery) -> ProviderSearchResult:
            await asyncio.sleep(0.3)
            return ProviderSearchResult(
                provider="slow", total=0, page=1, page_size=20, records=[]
            )

        async def get_record(self, record_id: str):
            return None

    monkeypatch.setenv("NDL_MAX_CONCURRENT_REQUESTS", "1")
    get_settings.cache_clear()
    try:
        app = create_app()
        registry = ProviderRegistry()
        registry.register(SlowProvider())
        app.state.search_service = SearchService(registry)

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test", timeout=10
        ) as client:
            first, second = await asyncio.gather(
                client.get(
                    "/api/v1/search",
                    params={"q": "test"},
                    headers={"Origin": "http://localhost:5173"},
                ),
                client.get(
                    "/api/v1/search",
                    params={"q": "test"},
                    headers={"Origin": "http://localhost:5173"},
                ),
                return_exceptions=True,
            )
            results = [first, second]
            codes = sorted(r.status_code for r in results if isinstance(r, httpx.Response))
            assert codes == [200, 503]

            overloaded = next(
                r for r in results if isinstance(r, httpx.Response) and r.status_code == 503
            )
            assert overloaded.headers["retry-after"] == "1"
            # 503 отдаётся через тот же стек, что и обычные ответы: браузер видит
            # CORS-заголовки и не превращает перегрузку в сетевую ошибку.
            assert overloaded.headers.get("access-control-allow-origin")
    finally:
        monkeypatch.delenv("NDL_MAX_CONCURRENT_REQUESTS", raising=False)
        get_settings.cache_clear()
