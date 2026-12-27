"""Административные эндпоинты: харвестинг, кэш, состояние провайдеров.

Доступ: если в настройках задан ``NDL_ADMIN_TOKEN``, каждый запрос должен
принести его в заголовке ``X-Admin-Token`` (сравнение за постоянное время).
Пустой токен (по умолчанию, режим разработки) оставляет эндпоинты открытыми.
"""

import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from app.core.config import get_settings
from app.domain.models import ProviderStatus
from app.services.harvest import HarvestLimit, HarvestService, HarvestStatus


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """Проверяет токен администратора, если он сконфигурирован."""
    expected = get_settings().admin_token
    if not expected:
        return
    if not x_admin_token or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(
            status_code=401,
            detail="Требуется заголовок X-Admin-Token",
            headers={"WWW-Authenticate": "X-Admin-Token"},
        )


admin_router = APIRouter(tags=["admin"], dependencies=[Depends(require_admin)])


def get_harvest_service(request: Request) -> HarvestService:
    return request.app.state.harvest_service


def get_search_service(request: Request) -> HarvestService | None:
    """Вспомогательный метод для получения сервиса поиска."""
    return getattr(request.app.state, "search_service", None)


# ── Харвестинг ──


@admin_router.post("/harvest/jobs", response_model=dict)
async def create_harvest_job(
    from_: str = Query(..., description="Начальная дата YYYY-MM-DD"),
    until: str = Query(default="", description="Конечная дата YYYY-MM-DD"),
    set_: str = Query(default="", description="setSpec"),
    metadata_prefix: str = Query(default="oai_dc", description="oai_dc или dcndl"),
    start: bool = Query(default=True, description="Запустить сразу после создания"),
    service: HarvestService = Depends(get_harvest_service),
) -> dict:
    """Создаёт задание OAI-PMH харвестинга и по умолчанию запускает его."""
    try:
        job_id = await service.create_job(
            from_,
            until or None,
            set_ or None,
            metadata_prefix,
        )
        if start:
            try:
                await service.start(job_id)
            except HarvestLimit:
                # Не оставляем висящее pending-задание, если запуск отклонён.
                await service.delete_job(job_id)
                raise
    except HarvestLimit as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    job = await service.get_job(job_id)
    return {
        "job_id": job_id,
        "status": job.status.value if job else "pending",
    }


@admin_router.get("/harvest/jobs", response_model=list[dict])
async def list_harvest_jobs(
    service: HarvestService = Depends(get_harvest_service),
) -> list[dict]:
    """Список заданий харвестинга."""
    jobs = await service.list_jobs()
    return [
        {
            "job_id": j.id,
            "status": j.status.value,
            "provider_id": j.provider_id,
            "from": j.from_,
            "until": j.until_,
            "set": j.set_,
            "processed": j.processed,
            "total": j.total,
            "records_count": len(j.records),
            "deleted_count": len(j.deleted_ids),
            "error": j.error,
            "truncated": j.truncated,
        }
        for j in jobs
    ]


@admin_router.get("/harvest/jobs/{job_id}", response_model=dict)
async def get_harvest_job(
    job_id: str,
    service: HarvestService = Depends(get_harvest_service),
) -> dict:
    """Статус и прогресс задания."""
    job = await service.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    return {
        "job_id": job.id,
        "status": job.status.value,
        "provider_id": job.provider_id,
        "from": job.from_,
        "until": job.until_,
        "set": job.set_,
        "processed": job.processed,
        "total": job.total,
        "records_count": len(job.records),
        "deleted_count": len(job.deleted_ids),
        "error": job.error,
        "truncated": job.truncated,
        "records": [
            {
                "id": r.id,
                "title": r.title,
                "provider": r.provider,
                "record_type": r.record_type,
            }
            for r in job.records[:20]  # первые 20 записей
        ],
    }


@admin_router.post("/harvest/jobs/{job_id}/cancel")
async def cancel_harvest_job(
    job_id: str,
    service: HarvestService = Depends(get_harvest_service),
) -> dict:
    """Отменить задание."""
    ok = await service.cancel(job_id)
    if not ok:
        job = await service.get_job(job_id)
        status = job.status.value if job else "unknown"
        raise HTTPException(
            status_code=400,
            detail=f"Cannot cancel job (status={status})",
        )
    return {"job_id": job_id, "status": "cancelled"}


@admin_router.post("/harvest/jobs/{job_id}/retry")
async def retry_harvest_job(
    job_id: str,
    service: HarvestService = Depends(get_harvest_service),
) -> dict:
    """Повторить завершённое/отменённое/упавшее задание."""
    try:
        new_id = await service.retry(job_id)
    except HarvestLimit as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"job_id": new_id, "status": "running"}


# ── Прочее ──


@admin_router.get("/admin/providers", response_model=list[ProviderStatus])
async def admin_providers_status(
    request: Request,
) -> list[ProviderStatus]:
    """Состояние всех провайдеров."""
    svc = get_search_service(request)
    if svc is None:
        raise HTTPException(status_code=503, detail="Search service unavailable")

    statuses = []
    registry = svc.registry
    for caps in registry.capabilities():
        status = ProviderStatus(
            provider=caps.id,
            ok=True,
            total=None,
            elapsed_ms=0,
        )
        statuses.append(status)
    return statuses
