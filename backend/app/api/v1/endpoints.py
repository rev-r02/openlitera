import json
import re
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from app.core.errors import ProviderError
from app.domain.models import ProviderCapabilities, SearchQuery, SearchResponse
from app.services import citation as citation_module
from app.services import export as export_module
from app.services.search import SearchService
from app.services.thumbnails import (
    ThumbnailNotAllowed,
    ThumbnailService,
    ThumbnailUnavailable,
)

search_router = APIRouter(tags=["search"])


def get_search_service(request: Request) -> SearchService:
    return request.app.state.search_service


def get_thumbnail_service(request: Request) -> ThumbnailService:
    return request.app.state.thumbnail_service


@search_router.get("/search", response_model=SearchResponse)
async def search(
    response: Response,
    q: str = Query(default="", description="Поисковый запрос"),
    page: int = Query(default=1, ge=1, description="Номер страницы"),
    page_size: int = Query(default=20, ge=1, le=100, description="Записей на странице"),
    sort: str | None = Query(default=None, description="Сортировка (CQL sortBy)"),
    filters: str | None = Query(
        default=None, description='Фильтры JSON вида {"ndc":["913"]}'
    ),
    providers: str | None = Query(default=None, description="CSV ID провайдеров"),
    record_schema: str = Query(default="dcndl", description="Схема метаданных"),
    mode: str = Query(default="records", description="режим: records или meetings"),
    service: SearchService = Depends(get_search_service),
) -> SearchResponse:
    filter_dict: dict[str, list[str]] = {}
    if filters:
        try:
            parsed = json.loads(filters)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid filters JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise HTTPException(status_code=400, detail="filters must be a JSON object")
        filter_dict = {
            str(key): [str(item) for item in value] if isinstance(value, list) else [str(value)]
            for key, value in parsed.items()
        }

    provider_ids = [item.strip() for item in providers.split(",") if item.strip()] if providers else None

    query = SearchQuery(
        q=q,
        page=page,
        page_size=page_size,
        sort=sort,
        filters=filter_dict,
        providers=provider_ids,
        record_schema=record_schema,
        mode=mode,
    )
    result = await service.search(query)
    response.headers["X-Cache"] = "HIT" if result.cached else "MISS"
    return result


@search_router.get("/providers", response_model=list[ProviderCapabilities])
async def providers(
    service: SearchService = Depends(get_search_service),
) -> list[ProviderCapabilities]:
    return service.registry.capabilities()


@search_router.get("/providers/{provider_id}/records/{record_id}")
async def get_record(
    provider_id: str,
    record_id: str,
    service: SearchService = Depends(get_search_service),
):
    try:
        record = await service.get_record(provider_id, record_id)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=exc.message) from exc
    if record is None:
        return JSONResponse(status_code=404, content={"detail": "Record not found"})
    return record


@search_router.get("/providers/{provider_id}/records/{record_id}/cite")
async def cite_record(
    provider_id: str,
    record_id: str,
    style: str = Query(default="apa", description="Стиль: apa, mla, chicago, sist02"),
    service: SearchService = Depends(get_search_service),
) -> dict[str, str]:
    try:
        record = await service.get_record(provider_id, record_id)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=exc.message) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")

    try:
        text = citation_module.cite(record, style)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"style": style.lower(), "citation": text}


@search_router.get("/providers/{provider_id}/records/{record_id}/export")
async def export_record(
    provider_id: str,
    record_id: str,
    format: str = Query(
        default="json", description="Формат: json, csv, bibtex, ris, dcndl"
    ),
    service: SearchService = Depends(get_search_service),
) -> Response:
    try:
        record = await service.get_record(provider_id, record_id)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=exc.message) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")

    try:
        body, media_type = export_module.export_record(record, format)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    extension = format.lower()
    ascii_name = _ascii_filename(f"{provider_id}-{record_id}.{extension}")
    utf8_name = urllib.parse.quote(f"{provider_id}-{record_id}.{extension}")
    return Response(
        content=body,
        media_type=media_type,
        headers={
            # RFC 5987: ASCII-fallback + UTF-8 имя для не-ASCII идентификаторов.
            "Content-Disposition": (
                f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{utf8_name}"
            ),
            "Cache-Control": "public, max-age=3600",
        },
    )


def _ascii_filename(name: str) -> str:
    """Оставляет в имени файла только безопасные ASCII-символы."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    return cleaned.strip("_") or "record"


@search_router.get("/thumbnails", response_class=Response)
async def thumbnail(
    url: str = Query(..., description="URL обложки на разрешённом хосте"),
    service: ThumbnailService = Depends(get_thumbnail_service),
) -> Response:
    try:
        content, media_type = await service.fetch(url)
    except ThumbnailNotAllowed as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ThumbnailUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return Response(
        content=content,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=604800, immutable"},
    )
