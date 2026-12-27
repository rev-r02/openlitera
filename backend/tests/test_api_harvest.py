"""API-тесты админских эндпоинтов харвестинга."""

from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.ndl_search.oai import OaiPage, OaiRecord
from app.services.harvest import HarvestService, InMemoryJobStore


class FakeOaiClient:
    async def list_records(self, *args, **kwargs):
        return OaiPage(records=[], resumption_token=None, complete_list_size=0)

    async def identify(self):
        raise NotImplementedError

    async def list_sets(self):
        return []

    async def get_record(self, identifier, metadata_prefix="oai_dc"):
        raise NotImplementedError


def _client() -> TestClient:
    app = create_app()
    app.state.harvest_service = HarvestService(FakeOaiClient(), InMemoryJobStore())
    return TestClient(app)


def test_create_job_returns_id() -> None:
    client = _client()
    with client:
        response = client.post(
            "/api/v1/harvest/jobs",
            params={"from_": "2026-11-20", "until": "2026-11-21", "set_": "iss-ndl-opac"},
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] in ("pending", "running", "completed")
    assert payload["job_id"]


def test_create_job_without_start_is_pending() -> None:
    client = _client()
    with client:
        response = client.post(
            "/api/v1/harvest/jobs",
            params={"from_": "2026-11-20", "start": False},
        )
    assert response.status_code == 200
    assert response.json()["status"] == "pending"


def test_list_jobs_after_create() -> None:
    client = _client()
    with client:
        created = client.post(
            "/api/v1/harvest/jobs", params={"from_": "2026-11-20", "start": False}
        )
        job_id = created.json()["job_id"]
        response = client.get("/api/v1/harvest/jobs")
    assert response.status_code == 200
    jobs = response.json()
    assert len(jobs) == 1
    assert jobs[0]["job_id"] == job_id
    assert jobs[0]["status"] == "pending"


def test_get_job_404() -> None:
    client = _client()
    with client:
        response = client.get("/api/v1/harvest/jobs/nonexistent")
    assert response.status_code == 404


def test_get_job_details() -> None:
    client = _client()
    with client:
        created = client.post("/api/v1/harvest/jobs", params={"from_": "2026-11-20", "start": False})
        job_id = created.json()["job_id"]
        response = client.get(f"/api/v1/harvest/jobs/{job_id}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["job_id"] == job_id
    assert payload["from"] == "2026-11-20"
    assert payload["records"] == []


def test_cancel_pending_job_returns_400() -> None:
    """Отменить можно только running-задание."""
    client = _client()
    with client:
        created = client.post("/api/v1/harvest/jobs", params={"from_": "2026-11-20", "start": False})
        job_id = created.json()["job_id"]
        response = client.post(f"/api/v1/harvest/jobs/{job_id}/cancel")
    assert response.status_code == 400


def test_retry_pending_job_returns_400() -> None:
    client = _client()
    with client:
        created = client.post("/api/v1/harvest/jobs", params={"from_": "2026-11-20", "start": False})
        job_id = created.json()["job_id"]
        response = client.post(f"/api/v1/harvest/jobs/{job_id}/retry")
    assert response.status_code == 400
