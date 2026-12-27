"""Тесты HarvestService: задания, прогресс, cancel/retry."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from app.providers.ndl_search.oai import OaiPage, OaiRecord
from app.services.harvest import (
    HarvestService,
    HarvestStatus,
    InMemoryJobStore,
    _oai_to_record,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _rec(ident: str, *, deleted: bool = False) -> OaiRecord:
    return OaiRecord(
        identifier=ident,
        local_id=ident.split(":", 2)[-1],
        datestamp="2026-11-20T15:49:07Z",
        set_specs=["book"],
        deleted=deleted,
        metadata={}
        if deleted
        else {"title": ["Test"], "creator": ["Author"]},
    )


class FakeOaiClient:
    """Возвращает страницы записей, эмулируя resumptionToken-пагинацию."""

    def __init__(self, pages: list[OaiPage]) -> None:
        self._pages = pages
        self.calls = 0

    async def list_records(
        self,
        from_: str,
        until: str | None = None,
        set_: str | None = None,
        metadata_prefix: str = "oai_dc",
        resumption_token: str | None = None,
    ) -> OaiPage:
        idx = int(resumption_token) if resumption_token else 0
        self.calls += 1
        page = self._pages[idx]
        # Переупаковываем токен как индекс следующей страницы
        if idx + 1 < len(self._pages):
            return OaiPage(
                records=page.records,
                resumption_token=str(idx + 1),
                complete_list_size=page.complete_list_size,
                cursor=page.cursor,
            )
        return OaiPage(
            records=page.records,
            resumption_token=None,
            complete_list_size=page.complete_list_size,
            cursor=page.cursor,
        )

    async def identify(self) -> Any:
        raise NotImplementedError

    async def list_sets(self) -> list[Any]:
        return []

    async def get_record(self, identifier: str, metadata_prefix: str = "oai_dc") -> Any:
        raise NotImplementedError


def _make_service(pages: list[OaiPage]) -> HarvestService:
    return HarvestService(FakeOaiClient(pages), InMemoryJobStore())


@pytest.mark.asyncio
async def test_create_job_is_pending() -> None:
    service = _make_service([])
    job_id = await service.create_job(from_="2026-11-20")
    job = await service.get_job(job_id)
    assert job is not None
    assert job.status == HarvestStatus.PENDING
    assert job.from_ == "2026-11-20"


@pytest.mark.asyncio
async def test_harvest_paginates_and_completes() -> None:
    pages = [
        OaiPage(records=[_rec("oai:ndlsearch.ndl.go.jp:R1"), _rec("oai:ndlsearch.ndl.go.jp:R2")], complete_list_size=3),
        OaiPage(records=[_rec("oai:ndlsearch.ndl.go.jp:R3")], complete_list_size=3),
    ]
    service = _make_service(pages)
    job_id = await service.create_job(from_="2026-11-20")
    await service.start(job_id)

    # Ждём завершения фоновой задачи
    job = await service.get_job(job_id)
    for _ in range(50):
        if job and job.status in (HarvestStatus.COMPLETED, HarvestStatus.FAILED):
            break
        await asyncio.sleep(0.01)
        job = await service.get_job(job_id)

    assert job is not None
    assert job.status == HarvestStatus.COMPLETED
    assert job.total == 3
    assert job.processed == 3
    assert len(job.records) == 3


@pytest.mark.asyncio
async def test_deleted_records_collected() -> None:
    pages = [
        OaiPage(
            records=[_rec("oai:ndlsearch.ndl.go.jp:R1"), _rec("oai:ndlsearch.ndl.go.jp:R2", deleted=True)],
            complete_list_size=2,
        )
    ]
    service = _make_service(pages)
    job_id = await service.create_job(from_="2026-11-20")
    await service.start(job_id)

    job = await service.get_job(job_id)
    for _ in range(50):
        if job and job.status == HarvestStatus.COMPLETED:
            break
        await asyncio.sleep(0.01)
        job = await service.get_job(job_id)

    assert job.deleted_ids == ["oai:ndlsearch.ndl.go.jp:R2"]
    assert len(job.records) == 1


@pytest.mark.asyncio
async def test_record_normalization() -> None:
    oai = _rec("oai:ndlsearch.ndl.go.jp:R100000002-I027020250")
    record = _oai_to_record(oai, "ndl_search")
    assert record.id == "ndl_search:oai:R100000002-I027020250"
    assert record.provider == "ndl_search"
    assert record.title == "Test"
    assert record.creators == ["Author"]
    assert record.metadata["oai_identifier"] == "oai:ndlsearch.ndl.go.jp:R100000002-I027020250"
    assert record.metadata["oai_set_specs"] == "book"


@pytest.mark.asyncio
async def test_cancel_stops_job() -> None:
    # Медленный клиент: страницы с задержкой, чтобы успеть отменить
    class SlowClient(FakeOaiClient):
        async def list_records(self, *args: Any, **kwargs: Any) -> OaiPage:
            await asyncio.sleep(0.05)
            return await super().list_records(*args, **kwargs)

    pages = [OaiPage(records=[_rec("oai:x:R1")], complete_list_size=100)] * 20
    client = SlowClient(pages)
    service = HarvestService(client, InMemoryJobStore())
    job_id = await service.create_job(from_="2026-11-20")
    await service.start(job_id)
    await asyncio.sleep(0.08)
    cancelled = await service.cancel(job_id)

    assert cancelled is True
    job = await service.get_job(job_id)
    assert job.status == HarvestStatus.CANCELLED


@pytest.mark.asyncio
async def test_cancel_pending_job_fails() -> None:
    service = _make_service([])
    job_id = await service.create_job(from_="2026-11-20")
    assert await service.cancel(job_id) is False


@pytest.mark.asyncio
async def test_retry_creates_new_completed_job() -> None:
    pages = [OaiPage(records=[_rec("oai:x:R1")], complete_list_size=1)]
    service = _make_service(pages)
    job_id = await service.create_job(from_="2026-11-20")
    await service.start(job_id)

    job = await service.get_job(job_id)
    for _ in range(50):
        if job and job.status == HarvestStatus.COMPLETED:
            break
        await asyncio.sleep(0.01)
        job = await service.get_job(job_id)

    new_id = await service.retry(job_id)
    assert new_id != job_id
    # Старое задание остаётся завершённым — идемпотентно
    old = await service.get_job(job_id)
    assert old.status == HarvestStatus.COMPLETED


@pytest.mark.asyncio
async def test_retry_running_job_fails() -> None:
    class HangingClient(FakeOaiClient):
        async def list_records(self, *args: Any, **kwargs: Any) -> OaiPage:
            await asyncio.sleep(10)
            return OaiPage(records=[])

    service = HarvestService(HangingClient([]), InMemoryJobStore())
    job_id = await service.create_job(from_="2026-11-20")
    await service.start(job_id)
    await asyncio.sleep(0.01)

    with pytest.raises(ValueError):
        await service.retry(job_id)

    await service.aclose()


@pytest.mark.asyncio
async def test_error_marks_job_failed() -> None:
    class BrokenClient(FakeOaiClient):
        async def list_records(self, *args: Any, **kwargs: Any) -> OaiPage:
            raise ValueError("OAI-PMH error: badArgument")

    service = HarvestService(BrokenClient([]), InMemoryJobStore())
    job_id = await service.create_job(from_="2026-11-20")
    await service.start(job_id)

    job = await service.get_job(job_id)
    for _ in range(50):
        if job and job.status in (HarvestStatus.FAILED, HarvestStatus.COMPLETED):
            break
        await asyncio.sleep(0.01)
        job = await service.get_job(job_id)

    assert job.status == HarvestStatus.FAILED
    assert "badArgument" in job.error


@pytest.mark.asyncio
async def test_list_jobs_returns_all() -> None:
    service = _make_service([])
    id1 = await service.create_job(from_="2026-11-01")
    id2 = await service.create_job(from_="2026-11-02")
    jobs = await service.list_jobs()
    assert {j.id for j in jobs} == {id1, id2}


# ── Лимиты многопользовательского режима ──


@pytest.mark.asyncio
async def test_max_records_truncates_job() -> None:
    # Лимит 4 при 5 доступных записях: задание должно остановиться на 4-й,
    # а не выборкивать всё, даже если источник отдаёт их пачками.
    pages = [
        OaiPage(
            records=[_rec("oai:x:R1"), _rec("oai:x:R2"), _rec("oai:x:R3")],
            complete_list_size=100,
        ),
        OaiPage(
            records=[_rec("oai:x:R4"), _rec("oai:x:R5")],
            complete_list_size=100,
        ),
    ]
    service = HarvestService(FakeOaiClient(pages), InMemoryJobStore(), max_records=4)
    job_id = await service.create_job(from_="2026-11-20")
    await service.start(job_id)

    job = await service.get_job(job_id)
    for _ in range(50):
        if job and job.status in (HarvestStatus.COMPLETED, HarvestStatus.FAILED):
            break
        await asyncio.sleep(0.01)
        job = await service.get_job(job_id)

    assert job.status == HarvestStatus.COMPLETED
    assert job.truncated is True
    assert len(job.records) == 4
    assert job.processed == 4


@pytest.mark.asyncio
async def test_max_concurrent_rejects_start() -> None:
    from app.services.harvest import HarvestLimit

    class HangingClient(FakeOaiClient):
        async def list_records(self, *args: Any, **kwargs: Any) -> OaiPage:
            await asyncio.sleep(10)
            return OaiPage(records=[])

    service = HarvestService(HangingClient([]), InMemoryJobStore(), max_concurrent=1)
    first = await service.create_job(from_="2026-11-20")
    await service.start(first)

    second = await service.create_job(from_="2026-11-21")
    with pytest.raises(HarvestLimit):
        await service.start(second)

    await service.aclose()


@pytest.mark.asyncio
async def test_store_rejects_new_job_when_all_active() -> None:
    from app.services.harvest import HarvestLimit

    class HangingClient(FakeOaiClient):
        async def list_records(self, *args: Any, **kwargs: Any) -> OaiPage:
            await asyncio.sleep(10)
            return OaiPage(records=[])

    service = HarvestService(
        HangingClient([]), InMemoryJobStore(max_jobs=1), max_concurrent=2
    )
    first = await service.create_job(from_="2026-11-20")
    await service.start(first)

    with pytest.raises(HarvestLimit):
        await service.create_job(from_="2026-11-21")

    await service.aclose()


@pytest.mark.asyncio
async def test_store_evicts_oldest_completed_jobs() -> None:
    pages = [OaiPage(records=[_rec("oai:x:R1")], complete_list_size=1)]
    store = InMemoryJobStore(max_jobs=2)
    service = HarvestService(FakeOaiClient(pages), store)

    ids = []
    for day in ("2026-11-01", "2026-11-02", "2026-11-03"):
        job_id = await service.create_job(from_=day)
        await service.start(job_id)
        job = await service.get_job(job_id)
        for _ in range(50):
            if job and job.status == HarvestStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)
            job = await service.get_job(job_id)
        ids.append(job_id)

    jobs = await service.list_jobs()
    assert len(jobs) == 2
    # Вытеснено самое старое завершённое задание.
    assert ids[0] not in {j.id for j in jobs}
    assert {ids[1], ids[2]} == {j.id for j in jobs}


@pytest.mark.asyncio
async def test_expired_jobs_are_purged_on_create() -> None:
    pages = [OaiPage(records=[_rec("oai:x:R1")], complete_list_size=1)]
    service = HarvestService(FakeOaiClient(pages), InMemoryJobStore(), job_ttl=0.01)

    old_id = await service.create_job(from_="2026-11-01")
    await service.start(old_id)
    job = await service.get_job(old_id)
    for _ in range(50):
        if job and job.status == HarvestStatus.COMPLETED:
            break
        await asyncio.sleep(0.01)
        job = await service.get_job(old_id)

    await asyncio.sleep(0.03)
    await service.create_job(from_="2026-11-02")

    assert await service.get_job(old_id) is None


@pytest.mark.asyncio
async def test_delete_job_removes_it() -> None:
    service = _make_service([])
    job_id = await service.create_job(from_="2026-11-20")
    await service.delete_job(job_id)
    assert await service.get_job(job_id) is None
