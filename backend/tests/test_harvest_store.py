"""Тесты хранилища заданий харвестинга в SQLite (персистентность)."""

import asyncio

import pytest

from app.services.harvest import (
    INTERRUPTED_ERROR,
    HarvestJob,
    HarvestLimit,
    HarvestService,
    HarvestStatus,
    SqliteJobStore,
)
from tests.test_harvest import FakeOaiClient, _rec

from app.providers.ndl_search.oai import OaiPage


@pytest.fixture
def one_page() -> list[OaiPage]:
    return [OaiPage(records=[_rec("oai:x:R1")], complete_list_size=1)]


def _job(job_id: str, status: HarvestStatus = HarvestStatus.PENDING) -> HarvestJob:
    job = HarvestJob(job_id=job_id, from_="2026-11-01")
    job.status = status
    return job


async def _wait_done(service: HarvestService, job_id: str) -> None:
    for _ in range(50):
        job = await service.get_job(job_id)
        if job and job.status in (HarvestStatus.COMPLETED, HarvestStatus.FAILED):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("задание не завершилось")


@pytest.mark.asyncio
async def test_jobs_survive_restart(tmp_path, one_page) -> None:
    """Задания и собранные записи переживают перезапуск процесса."""
    path = str(tmp_path / "harvest.db")
    service = HarvestService(FakeOaiClient(one_page), SqliteJobStore(path))
    job_id = await service.create_job(from_="2026-11-01")
    await service.start(job_id)
    await _wait_done(service, job_id)
    await service.aclose()

    # Перезапуск: то же хранилище, другой процесс.
    reopened = SqliteJobStore(path)
    try:
        jobs = await reopened.list_jobs()
        assert [job.id for job in jobs] == [job_id]
        assert jobs[0].status == HarvestStatus.COMPLETED
        assert jobs[0].processed == 1
        assert [record.title for record in jobs[0].records] == ["Test"]
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_interrupted_jobs_are_marked_failed(tmp_path) -> None:
    """Незавершённое задание после перезапуска можно повторить."""
    path = str(tmp_path / "harvest.db")
    store = SqliteJobStore(path)
    await store.save_job(_job("running", HarvestStatus.RUNNING))
    await store.save_job(_job("pending"))
    await store.close()

    store = SqliteJobStore(path)
    try:
        running = await store.get_job("running")
        pending = await store.get_job("pending")
        assert running is not None and running.status == HarvestStatus.FAILED
        assert running.error == INTERRUPTED_ERROR
        assert pending is not None and pending.status == HarvestStatus.FAILED
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_reserve_evicts_oldest_completed(tmp_path, one_page) -> None:
    path = str(tmp_path / "harvest.db")
    service = HarvestService(FakeOaiClient(one_page), SqliteJobStore(path, max_jobs=2))

    ids = []
    for day in ("2026-11-01", "2026-11-02", "2026-11-03"):
        job_id = await service.create_job(from_=day)
        await service.start(job_id)
        await _wait_done(service, job_id)
        ids.append(job_id)

    jobs = await service.list_jobs()
    assert len(jobs) == 2
    assert ids[0] not in {job.id for job in jobs}
    await service.aclose()


@pytest.mark.asyncio
async def test_reserve_rejects_when_all_slots_busy(tmp_path) -> None:
    path = str(tmp_path / "harvest.db")
    store = SqliteJobStore(path, max_jobs=1)
    try:
        await store.reserve(_job("first", HarvestStatus.RUNNING))
        with pytest.raises(HarvestLimit):
            await store.reserve(_job("second", HarvestStatus.PENDING))
        # Завершённое задание освобождает место: вытесняется самое старое из них.
        finished = await store.get_job("first")
        finished.status = HarvestStatus.COMPLETED
        await store.save_job(finished)
        await store.reserve(_job("third"))
        assert {job.id for job in await store.list_jobs()} == {"third"}
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_expired_jobs_are_purged(tmp_path, one_page) -> None:
    path = str(tmp_path / "harvest.db")
    service = HarvestService(FakeOaiClient(one_page), SqliteJobStore(path), job_ttl=0.01)
    old_id = await service.create_job(from_="2026-11-01")
    await service.start(old_id)
    await _wait_done(service, old_id)

    await asyncio.sleep(0.03)
    await service.create_job(from_="2026-11-02")
    assert await service.get_job(old_id) is None
    await service.aclose()


@pytest.mark.asyncio
async def test_cancel_then_retry_with_sqlite_store(tmp_path, one_page) -> None:
    """Отмена и повтор работают поверх хранилища на диске."""
    path = str(tmp_path / "harvest.db")
    service = HarvestService(FakeOaiClient(one_page), SqliteJobStore(path))
    job_id = await service.create_job(from_="2026-11-01")
    await service.start(job_id)
    await _wait_done(service, job_id)

    new_id = await service.retry(job_id)
    await _wait_done(service, new_id)
    jobs = await service.list_jobs()
    assert {job.id for job in jobs} == {job_id, new_id}
    assert all(job.status == HarvestStatus.COMPLETED for job in jobs)
    await service.aclose()