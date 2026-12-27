"""API-тесты M6: цитирование и экспорт через HTTP-слой."""

from fastapi.testclient import TestClient

from app.domain.models import Record
from app.main import create_app


class FakeSearchService:
    """Подменяет SearchService: отдаёт фиксированную запись без сети."""

    def __init__(self, record: Record | None) -> None:
        self._record = record

    async def get_record(self, provider_id: str, record_id: str) -> Record | None:
        return self._record


def _record() -> Record:
    return Record(
        id="ndl_search:1",
        provider="ndl_search",
        title="吾輩は猫である",
        creators=["夏目漱石"],
        publisher="岩波書店",
        issued="1906",
        source_url="https://ndlsearch.ndl.go.jp/books/R100000002-I000000000000",
    )


def test_cite_endpoint_returns_citation() -> None:
    app = create_app()
    with TestClient(app) as client:
        app.state.search_service = FakeSearchService(_record())
        response = client.get(
            "/api/v1/providers/ndl_search/records/1/cite", params={"style": "apa"}
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["style"] == "apa"
    assert "夏目漱石" in payload["citation"]


def test_cite_endpoint_rejects_unknown_style() -> None:
    app = create_app()
    with TestClient(app) as client:
        app.state.search_service = FakeSearchService(_record())
        response = client.get(
            "/api/v1/providers/ndl_search/records/1/cite", params={"style": "vancouver"}
        )
    assert response.status_code == 400


def test_cite_endpoint_404_for_missing_record() -> None:
    app = create_app()
    with TestClient(app) as client:
        app.state.search_service = FakeSearchService(None)
        response = client.get("/api/v1/providers/ndl_search/records/1/cite")
    assert response.status_code == 404


def test_export_endpoint_json() -> None:
    app = create_app()
    with TestClient(app) as client:
        app.state.search_service = FakeSearchService(_record())
        response = client.get(
            "/api/v1/providers/ndl_search/records/1/export", params={"format": "json"}
        )
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert "ndl_search-1.json" in response.headers["content-disposition"]
    assert response.json()["title"] == "吾輩は猫である"


def test_export_endpoint_handles_non_ascii_record_id() -> None:
    """Японский record_id не должен ломать Content-Disposition."""
    record = _record()
    record.id = "出雲－０４３"
    app = create_app()
    with TestClient(app) as client:
        app.state.search_service = FakeSearchService(record)
        response = client.get(
            "/api/v1/providers/crd/records/%E5%87%BA%E9%9B%B2%EF%BC%8D%EF%BC%90%EF%BC%94%EF%BC%93/export",
            params={"format": "bibtex"},
        )
    assert response.status_code == 200
    disposition = response.headers["content-disposition"]
    assert "filename*=UTF-8''" in disposition
    # ASCII-fallback не пустой
    assert 'filename="' in disposition


def test_export_endpoint_bibtex() -> None:
    app = create_app()
    with TestClient(app) as client:
        app.state.search_service = FakeSearchService(_record())
        response = client.get(
            "/api/v1/providers/ndl_search/records/1/export", params={"format": "bibtex"}
        )
    assert response.status_code == 200
    assert response.text.startswith("@book{")


def test_export_endpoint_rejects_unknown_format() -> None:
    app = create_app()
    with TestClient(app) as client:
        app.state.search_service = FakeSearchService(_record())
        response = client.get(
            "/api/v1/providers/ndl_search/records/1/export", params={"format": "yaml"}
        )
    assert response.status_code == 400


def test_export_endpoint_404_for_missing_record() -> None:
    app = create_app()
    with TestClient(app) as client:
        app.state.search_service = FakeSearchService(None)
        response = client.get("/api/v1/providers/ndl_search/records/1/export")
    assert response.status_code == 404
