"""Харвестинг метаданных через OAI-PMH.

In-memory хранилище заданий, поддержка пагинации через resumptionToken,
отмена, повторный запуск.

Архитектура:
  HarvestService  →  OaiPmhClient  →  NDL Search OAI-PMH
      │
      └─ JobStore (InMemory) — задания, прогресс, записи

Задания живут в памяти процесса и держат собранные записи там же, поэтому
сервис ограничен: максимум заданий в хранилище, максимум одновременных
запусков, максимум записей на одно задание и удаление завершённых заданий
через TTL. Без этих границ один пользователь мог выесть память процесса и
уронить API для всех.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Protocol, TypeVar, runtime_checkable

from app.domain.models import ProviderCapabilities, Record
from app.providers.ndl_search.oai import (
    IdentifyInfo,
    OaiPage,
    OaiPmhClient,
    OaiRecord as OaiRawRecord,
    parse_list_sets,
    parse_oai_response,
    parse_oai_response as _parse_oai_response,
)

logger = logging.getLogger(__name__)


# ── Состояния заданий ──


class HarvestStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class HarvestLimit(Exception):
    """Задание не принято: исчерпан лимит сервера (число заданий или запусков)."""


class HarvestJob:
    """Описание задания харвестинга."""

    def __init__(
        self,
        job_id: str,
        provider_id: str = "ndl_search",
        from_: str | None = None,
        until: str | None = None,
        set_: str | None = None,
        metadata_prefix: str = "oai_dc",
    ) -> None:
        self.id = job_id
        self.provider_id = provider_id
        self.from_ = from_
        self.until_ = until
        self.set_ = set_
        self.metadata_prefix = metadata_prefix
        self.status = HarvestStatus.PENDING
        self.processed: int = 0
        self.total: int | None = None
        self.records: list[Record] = []
        self.deleted_ids: list[str] = []
        self.error: str | None = None
        # Запись остановили по лимиту harvest_max_records: выгрузка неполная.
        self.truncated: bool = False
        # Wall-clock (а не monotonic): метки переживают перезапуск процесса и
        # хранятся в SQLite, иначе TTL и порядок вытеснения ломаются.
        self.created_at: float = time.time()
        self.completed_at: float | None = None
        self._task: asyncio.Task | None = None


# ── Хранилище заданий ──


@runtime_checkable
class JobStore(Protocol):
    async def get_job(self, job_id: str) -> "HarvestJob | None": ...
    async def save_job(self, job: "HarvestJob") -> None: ...
    async def list_jobs(self) -> list["HarvestJob"]: ...
    async def delete(self, job_id: str) -> None: ...
    async def close(self) -> None: ...


_TERMINAL = frozenset(
    (HarvestStatus.COMPLETED, HarvestStatus.CANCELLED, HarvestStatus.FAILED)
)
_TERMINAL_VALUES = frozenset(status.value for status in _TERMINAL)


class InMemoryJobStore:
    """In-memory хранилище заданий (без Redis/PostgreSQL).

    Держит не больше ``max_jobs`` заданий: при переполнении сначала вытесняются
    самые старые завершённые (их выгрузка уже собрана или потеряна), и только
    если вытеснить нечего — новое задание отклоняется.
    """

    def __init__(self, max_jobs: int = 50) -> None:
        self._jobs: dict[str, HarvestJob] = {}
        self._lock = asyncio.Lock()
        self._max_jobs = max_jobs

    async def get_job(self, job_id: str) -> HarvestJob | None:
        async with self._lock:
            return self._jobs.get(job_id)

    async def save_job(self, job: HarvestJob) -> None:
        async with self._lock:
            self._jobs[job.id] = job

    async def list_jobs(self) -> list[HarvestJob]:
        async with self._lock:
            return list(self._jobs.values())

    async def delete(self, job_id: str) -> None:
        async with self._lock:
            self._jobs.pop(job_id, None)

    async def evict(self, keep_id: str | None = None) -> int:
        """Удаляет завершённые задания, кроме ``keep_id``. Возвращает число удалённых."""
        async with self._lock:
            stale = [
                job.id
                for job in self._jobs.values()
                if job.status in _TERMINAL and job.id != keep_id
            ]
            for job_id in stale:
                del self._jobs[job_id]
            return len(stale)

    async def close(self) -> None:
        async with self._lock:
            self._jobs.clear()

    async def reserve(self, job: HarvestJob) -> None:
        """Кладёт новое задание, освобождая место за счёт старых завершённых.

        Бросает ``HarvestLimit``, если все места заняты активными заданиями.
        """
        async with self._lock:
            if len(self._jobs) >= self._max_jobs:
                # Задания без completed_at не трогаем: они ещё в работе.
                finished = sorted(
                    (j for j in self._jobs.values() if j.status in _TERMINAL),
                    key=lambda j: j.completed_at or j.created_at,
                )
                while len(self._jobs) >= self._max_jobs and finished:
                    victim = finished.pop(0)
                    del self._jobs[victim.id]
                if len(self._jobs) >= self._max_jobs:
                    raise HarvestLimit(
                        f"Слишком много активных заданий (лимит {self._max_jobs}); "
                        "дождитесь завершения или отмените часть"
                    )
            self._jobs[job.id] = job


# ── Хранилище в SQLite ──

# Задание не успело завершиться, когда процесс остановили.
INTERRUPTED_ERROR = "Задание прервано перезапуском сервиса; запустите его заново"

JobT = TypeVar("JobT", bound="HarvestJob")


def _job_to_row(job: HarvestJob) -> tuple[str, float, float | None, str, str]:
    """Разворачивает задание в строку таблицы (данные — одним JSON-полем)."""
    return (
        job.id,
        job.created_at,
        job.completed_at,
        job.status.value,
        json.dumps(
            {
                "id": job.id,
                "provider_id": job.provider_id,
                "from_": job.from_,
                "until_": job.until_,
                "set_": job.set_,
                "metadata_prefix": job.metadata_prefix,
                "status": job.status.value,
                "processed": job.processed,
                "total": job.total,
                "records": [record.model_dump(mode="json") for record in job.records],
                "deleted_ids": job.deleted_ids,
                "error": job.error,
                "truncated": job.truncated,
                "created_at": job.created_at,
                "completed_at": job.completed_at,
            },
            ensure_ascii=False,
        ),
    )


def _job_from_row(raw: str) -> HarvestJob:
    data = json.loads(raw)
    job = HarvestJob(
        job_id=data["id"],
        provider_id=data["provider_id"],
        from_=data["from_"],
        until=data["until_"],
        set_=data["set_"],
        metadata_prefix=data["metadata_prefix"],
    )
    job.status = HarvestStatus(data["status"])
    job.processed = data["processed"]
    job.total = data["total"]
    job.records = [Record.model_validate(item) for item in data["records"]]
    job.deleted_ids = data["deleted_ids"]
    job.error = data["error"]
    job.truncated = data["truncated"]
    job.created_at = data["created_at"]
    job.completed_at = data["completed_at"]
    return job


class SqliteJobStore:
    """Хранилище заданий в SQLite-файле: переживает перезапуск контейнера.

    В отличие от ``InMemoryJobStore`` задания лежат на диске, поэтому список
    заданий, прогресс и собранные записи не пропадают после рестарта. Файл
    задаётся настройкой ``NDL_HARVEST_DB`` (в контейнере — каталог на хосте).

    Задания, не завершившиеся на момент остановки процесса, поднимаются как
    ``failed`` с пометкой о перезапуске: resumptionToken не сохраняется, так
    что продолжить прерванное выгрузку нельзя — только запустить заново.
    """

    def __init__(self, path: str, max_jobs: int = 50) -> None:
        self._path = path
        self._max_jobs = max_jobs
        self._lock = asyncio.Lock()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS harvest_jobs (
                    id           TEXT PRIMARY KEY,
                    created_at   REAL NOT NULL,
                    completed_at REAL,
                    status       TEXT NOT NULL,
                    data         TEXT NOT NULL
                )
                """
            )
        self._recover_interrupted()

    def _recover_interrupted(self) -> None:
        """Помечает прерванные задания как failed, чтобы их можно было повторить."""
        now = time.time()
        with self._conn:
            rows = self._conn.execute(
                "SELECT data FROM harvest_jobs WHERE status IN (?, ?)",
                (HarvestStatus.PENDING.value, HarvestStatus.RUNNING.value),
            ).fetchall()
            for (raw,) in rows:
                data = json.loads(raw)
                data["status"] = HarvestStatus.FAILED.value
                data["error"] = INTERRUPTED_ERROR
                data["completed_at"] = now
                self._conn.execute(
                    "UPDATE harvest_jobs SET status = ?, completed_at = ?, data = ? WHERE id = ?",
                    (data["status"], now, json.dumps(data, ensure_ascii=False), data["id"]),
                )

    async def _run(self, func: Callable[[], JobT]) -> JobT:
        """Выполняет запрос к БД в отдельном потоке: запись может быть объёмной."""
        async with self._lock:
            return await asyncio.to_thread(func)

    async def get_job(self, job_id: str) -> HarvestJob | None:
        def query() -> HarvestJob | None:
            row = self._conn.execute(
                "SELECT data FROM harvest_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            return _job_from_row(row["data"]) if row else None

        return await self._run(query)

    async def save_job(self, job: HarvestJob) -> None:
        def write() -> None:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO harvest_jobs (id, created_at, completed_at, status, data)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        created_at = excluded.created_at,
                        completed_at = excluded.completed_at,
                        status = excluded.status,
                        data = excluded.data
                    """,
                    _job_to_row(job),
                )

        await self._run(write)

    async def list_jobs(self) -> list[HarvestJob]:
        def query() -> list[HarvestJob]:
            rows = self._conn.execute(
                "SELECT data FROM harvest_jobs ORDER BY created_at"
            ).fetchall()
            return [_job_from_row(row["data"]) for row in rows]

        return await self._run(query)

    async def delete(self, job_id: str) -> None:
        def remove() -> None:
            with self._conn:
                self._conn.execute("DELETE FROM harvest_jobs WHERE id = ?", (job_id,))

        await self._run(remove)

    async def evict(self, keep_id: str | None = None) -> int:
        """Удаляет завершённые задания, кроме ``keep_id``. Возвращает число удалённых."""
        async with self._lock:
            return await asyncio.to_thread(self._evict_sync, keep_id)

    def _evict_sync(self, keep_id: str | None) -> int:
        stale = [
            row["id"]
            for row in self._conn.execute(
                "SELECT id FROM harvest_jobs WHERE status IN (?, ?, ?) AND id IS NOT ?",
                (
                    HarvestStatus.COMPLETED.value,
                    HarvestStatus.CANCELLED.value,
                    HarvestStatus.FAILED.value,
                    keep_id,
                ),
            )
        ]
        with self._conn:
            self._conn.executemany(
                "DELETE FROM harvest_jobs WHERE id = ?", [(job_id,) for job_id in stale]
            )
        return len(stale)

    async def reserve(self, job: HarvestJob) -> None:
        """Кладёт новое задание, освобождая место за счёт старых завершённых.

        Бросает ``HarvestLimit``, если все места заняты активными заданиями.
        """
        async with self._lock:
            await asyncio.to_thread(self._reserve_sync, job)

    def _reserve_sync(self, job: HarvestJob) -> None:
        rows = self._conn.execute(
            "SELECT id, status, created_at, completed_at FROM harvest_jobs"
        ).fetchall()
        victims: list[str] = []
        if len(rows) >= self._max_jobs:
            # Сначала вытесняем самые старые завершённые, активные не трогаем.
            finished = sorted(
                (row for row in rows if row["status"] in _TERMINAL_VALUES),
                key=lambda row: row["completed_at"] or row["created_at"],
            )
            need = len(rows) - self._max_jobs + 1
            victims = [row["id"] for row in finished[:need]]
            if len(victims) < need:
                raise HarvestLimit(
                    f"Слишком много активных заданий (лимит {self._max_jobs}); "
                    "дождитесь завершения или отмените часть"
                )
        with self._conn:
            if victims:
                self._conn.executemany(
                    "DELETE FROM harvest_jobs WHERE id = ?", [(job_id,) for job_id in victims]
                )
            self._conn.execute(
                """
                INSERT INTO harvest_jobs (id, created_at, completed_at, status, data)
                VALUES (?, ?, ?, ?, ?)
                """,
                _job_to_row(job),
            )

    async def close(self) -> None:
        async with self._lock:
            await asyncio.to_thread(self._conn.close)


# ── Парсинг OAI → Record ──


def _oai_to_record(oai: OaiRawRecord, provider_id: str) -> Record:
    """Нормализует OAI-PMH запись в общую модель Record."""
    metadata = oai.metadata
    title = metadata.get("title", [""])[0] if metadata.get("title") else oai.local_id
    creators = metadata.get("creator", [])
    publisher = metadata.get("publisher", [None])[0] if metadata.get("publisher") else None
    language = metadata.get("language", [None])[0] if metadata.get("language") else None
    subjects = metadata.get("subject", [])
    description = metadata.get("description", [None])[0] if metadata.get("description") else None
    identifiers = {}
    for ident in metadata.get("identifier", []):
        if ident and not ident.startswith("oai:"):
            identifiers["ndl_id"] = ident

    return Record(
        id=f"{provider_id}:oai:{oai.local_id}",
        provider=provider_id,
        title=title,
        creators=creators,
        publisher=publisher,
        language=language,
        subjects=subjects,
        description=description,
        identifiers=identifiers,
        record_type="bibliographic",
        metadata={
            "oai_identifier": oai.identifier,
            "oai_datestamp": oai.datestamp,
            "oai_set_specs": ";".join(oai.set_specs),
            "metadata_prefix": oai.metadata_prefix,
        },
    )


# ── Сервис ──


class HarvestService:
    """Управляет заданиями харвестинга OAI-PMH.

    Лимиты (все опциональны, по умолчанию — из настроек приложения):
      max_jobs      — сколько заданий хранить (старые завершённые вытесняются);
      max_concurrent — сколько заданий выполняться одновременно;
      max_records   — сколько записей собирает одно задание (защита памяти);
      job_ttl       — через сколько секунд после завершения задание удаляется.
    """

    def __init__(
        self,
        oai_client: OaiPmhClient,
        store: JobStore | None = None,
        concurrency: int = 2,
        *,
        max_jobs: int = 50,
        max_concurrent: int = 2,
        max_records: int = 10_000,
        job_ttl: int = 3600,
    ) -> None:
        self._oai_client = oai_client
        self._store = store or InMemoryJobStore(max_jobs=max_jobs)
        self._concurrency = concurrency
        self._max_concurrent = max_concurrent
        self._max_records = max_records
        self._job_ttl = job_ttl
        self._tasks: dict[str, asyncio.Task] = {}

    @property
    def store(self) -> JobStore:
        return self._store

    def _running_count(self) -> int:
        return sum(1 for task in self._tasks.values() if not task.done())

    async def _purge_expired(self) -> int:
        """Удаляет завершённые задания старше ``job_ttl``."""
        if self._job_ttl <= 0:
            return 0
        now = time.time()
        expired = [
            job.id
            for job in await self._store.list_jobs()
            if job.status in _TERMINAL
            and job.completed_at is not None
            and now - job.completed_at >= self._job_ttl
        ]
        for job_id in expired:
            await self._store.delete(job_id)
        return len(expired)

    async def identify(self) -> IdentifyInfo:
        """Возвращает информацию о репозитории."""
        return await self._oai_client.identify()

    async def list_sets(self) -> list[str]:
        """Возвращает список setSpec репозитория."""
        sets = await self._oai_client.list_sets()
        return [s.set_spec for s in sets]

    async def create_job(
        self,
        from_: str,
        until: str | None = None,
        set_: str | None = None,
        metadata_prefix: str = "oai_dc",
    ) -> str:
        """Создаёт новое задание. Возвращает job_id.

        Бросает ``HarvestLimit``, если хранилище заполнено активными заданиями.
        """
        import uuid

        await self._purge_expired()
        job_id = str(uuid.uuid4())[:12]
        job = HarvestJob(
            job_id=job_id,
            from_=from_,
            until=until,
            set_=set_,
            metadata_prefix=metadata_prefix,
        )
        reserve = getattr(self._store, "reserve", None)
        if reserve is None:
            await self._store.save_job(job)
        else:
            await reserve(job)
        return job_id

    async def get_job(self, job_id: str) -> HarvestJob | None:
        return await self._store.get_job(job_id)

    async def delete_job(self, job_id: str) -> None:
        """Удаляет задание из хранилища (откат создания, чистка)."""
        await self._store.delete(job_id)

    async def list_jobs(self) -> list[HarvestJob]:
        return await self._store.list_jobs()

    async def start(self, job_id: str) -> str:
        """Запускает задание в фоне. Возвращает job_id.

        Бросает ``HarvestLimit``, если уже выполняется максимум заданий.
        """
        job = await self._store.get_job(job_id)
        if job is None:
            raise ValueError(f"Job not found: {job_id}")
        if job.status in (HarvestStatus.COMPLETED, HarvestStatus.RUNNING):
            return job_id

        running = self._running_count()
        if running >= self._max_concurrent:
            raise HarvestLimit(
                f"Одновременно выполняется максимум {self._max_concurrent} заданий "
                f"(сейчас {running}); дождитесь завершения или отмените одно"
            )

        job.status = HarvestStatus.RUNNING
        await self._store.save_job(job)

        task = asyncio.create_task(self._run_job(job_id))
        self._tasks[job_id] = task
        return job_id

    async def cancel(self, job_id: str) -> bool:
        """Отменяет запущенное задание."""
        job = await self._store.get_job(job_id)
        if job is None or job.status != HarvestStatus.RUNNING:
            return False

        task = self._tasks.get(job_id)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        job.status = HarvestStatus.CANCELLED
        job.completed_at = time.time()
        await self._store.save_job(job)
        self._tasks.pop(job_id, None)
        return True

    async def retry(self, job_id: str) -> str:
        """Повторяет завершённое/отменённое/упавшее задание.

        Возвращает новый job_id.
        """
        job = await self._store.get_job(job_id)
        if job is None:
            raise ValueError(f"Job not found: {job_id}")
        if job.status not in (
            HarvestStatus.COMPLETED,
            HarvestStatus.CANCELLED,
            HarvestStatus.FAILED,
        ):
            raise ValueError(f"Cannot retry job with status: {job.status}")

        import uuid

        new_job_id = str(uuid.uuid4())[:12]
        new_job = HarvestJob(
            job_id=new_job_id,
            provider_id=job.provider_id,
            from_=job.from_,
            until=job.until_,
            set_=job.set_,
            metadata_prefix=job.metadata_prefix,
        )
        reserve = getattr(self._store, "reserve", None)
        if reserve is None:
            await self._store.save_job(new_job)
        else:
            await reserve(new_job)
        await self.start(new_job_id)
        return new_job_id

    async def aclose(self) -> None:
        """Отменяет запущенные задания и закрывает хранилище.

        Ждём отменённые задачи: они дописывают статус задания в хранилище, а
        закрывать его до этого нельзя.
        """
        for task in list(self._tasks.values()):
            if not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        self._tasks.clear()
        await self._store.close()

    # ── Внутренние ──

    async def _run_job(self, job_id: str) -> None:
        """Фоновая задача: fetch + parse + save records."""
        job = await self._store.get_job(job_id)
        if job is None:
            return

        try:
            page_num = 0
            token = None
            while True:
                page = await self._oai_client.list_records(
                    from_=job.from_ or "",
                    until=job.until_,
                    set_=job.set_,
                    metadata_prefix=job.metadata_prefix,
                    resumption_token=token,
                )

                if page.complete_list_size is not None:
                    job.total = page.complete_list_size

                for oai_rec in page.records:
                    # Лимит записей на задание: собранные записи лежат в памяти
                    # процесса, поэтому один пользователь не должен выесть её весь.
                    if self._max_records > 0 and len(job.records) >= self._max_records:
                        job.truncated = True
                        logger.warning(
                            "harvest %s: record limit %d reached, stopping",
                            job_id,
                            self._max_records,
                        )
                        break
                    if oai_rec.deleted:
                        job.deleted_ids.append(oai_rec.identifier)
                        job.processed += 1
                    else:
                        record = _oai_to_record(oai_rec, job.provider_id)
                        job.records.append(record)
                        job.processed += 1

                if job.truncated:
                    break

                page_num += 1
                logger.info(
                    "harvest %s: page %d, processed %d/%s",
                    job_id,
                    page_num,
                    job.processed,
                    job.total or "?",
                )

                # Check if cancelled
                current_job = await self._store.get_job(job_id)
                if current_job and current_job.status == HarvestStatus.CANCELLED:
                    break

                if page.resumption_token:
                    token = page.resumption_token
                else:
                    break

            job.status = HarvestStatus.COMPLETED
            job.completed_at = time.time()
        except asyncio.CancelledError:
            job.status = HarvestStatus.CANCELLED
            job.completed_at = time.time()
            raise
        except Exception as exc:
            logger.exception("harvest %s failed", job_id)
            job.status = HarvestStatus.FAILED
            job.error = str(exc)
            job.completed_at = time.time()
        finally:
            await self._store.save_job(job)
            self._tasks.pop(job_id, None)

    @staticmethod
    def capabilities() -> list[ProviderCapabilities]:
        return [
            ProviderCapabilities(
                id="ndl_oai",
                title="NDL Search OAI-PMH",
                description="Пакетный харвестинг метаданных NDL через OAI-PMH",
                domains=["bibliographic"],
                record_schemas=["oai_dc", "dcndl"],
                max_page_size=200,
                default_page_size=200,
                supports_facets=False,
                supports_sort=False,
                supports_fulltext=False,
                supports_holdings=False,
                requires_auth=False,
                license_note="Открытый доступ, NDL",
            ),
        ]
