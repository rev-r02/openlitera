"""NDL Research API — application factory."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import include_api_routes
from app.core.cache import build_cache
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.providers.crd import CrdProvider, RnaviProvider
from app.providers.kokkai import KokkaiProvider
from app.providers.ndl_search import NdlSearchProvider
from app.providers.ndl_search.oai import OaiPmhClient
from app.providers.registry import ProviderRegistry, UnknownProvider
from app.providers.teikoku import TeikokuProvider
from app.services.harvest import HarvestService, SqliteJobStore
from app.services.search import SearchService
from app.services.thumbnails import ThumbnailService
from app.transport.executor import ParseExecutor
from app.transport.http import HttpClient

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    # Create shared resources
    http = HttpClient(
        timeout=settings.http_timeout,
        connect_timeout=settings.http_connect_timeout,
        max_retries=settings.http_retries,
        max_connections=settings.http_max_connections,
        rate_limit=settings.ndl_rate_limit,
        user_agent=settings.user_agent,
    )

    executor = ParseExecutor(settings.parse_workers)
    cache = build_cache(settings.redis_url, settings.cache_max_entries)

    # Register providers
    registry = ProviderRegistry()
    registry.register(
        NdlSearchProvider(
            http=http,
            executor=executor,
            base_url=settings.ndl_sru_url,
            max_records=settings.ndl_sru_max_records,
            breaker_failures=settings.breaker_failures,
            breaker_reset_seconds=settings.breaker_reset_seconds,
        )
    )
    registry.register(
        KokkaiProvider(
            http=http,
            executor=executor,
            base_url=settings.kokkai_api_url,
            max_records=settings.parliament_max_records,
            rate_limit=settings.parliament_rate_limit,
            breaker_failures=settings.breaker_failures,
            breaker_reset_seconds=settings.breaker_reset_seconds,
        )
    )
    registry.register(
        TeikokuProvider(
            http=http,
            executor=executor,
            base_url=settings.teikoku_api_url,
            max_records=settings.parliament_max_records,
            rate_limit=settings.parliament_rate_limit,
            breaker_failures=settings.breaker_failures,
            breaker_reset_seconds=settings.breaker_reset_seconds,
        )
    )
    registry.register(
        CrdProvider(
            http=http,
            executor=executor,
            base_url=settings.crd_api_url,
            rate_limit=settings.crd_rate_limit,
            breaker_failures=settings.breaker_failures,
            breaker_reset_seconds=settings.breaker_reset_seconds,
        )
    )
    registry.register(
        RnaviProvider(
            http=http,
            executor=executor,
            base_url=settings.crd_api_url,
            rate_limit=settings.crd_rate_limit,
            breaker_failures=settings.breaker_failures,
            breaker_reset_seconds=settings.breaker_reset_seconds,
        )
    )

    # Wire services
    search_service = SearchService(
        registry,
        provider_timeout=settings.provider_timeout,
        cross_timeout=settings.cross_search_timeout,
        cache=cache,
        ttl_search=settings.cache_ttl_search,
        ttl_record=settings.cache_ttl_record,
        ttl_degraded=settings.cache_ttl_degraded,
    )
    thumbnail_service = ThumbnailService(
        http,
        allowed_hosts=settings.thumbnail_allowed_hosts,
        referer=settings.thumbnail_referer,
        ttl=settings.thumbnail_ttl,
        max_bytes=settings.thumbnail_max_bytes,
    )

    # OAI-PMH harvesting
    oai_client = OaiPmhClient(
        http=http,
        base_url=settings.oai_base_url,
        rate_limit=settings.oai_rate_limit,
    )
    # Задания харвестинга: файл SQLite на диске (NDL_HARVEST_DB) — переживают
    # перезапуск; без настройки хранилище остаётся в памяти процесса.
    harvest_store = (
        SqliteJobStore(settings.harvest_db, max_jobs=settings.harvest_max_jobs)
        if settings.harvest_db
        else None
    )
    harvest_service = HarvestService(
        oai_client,
        store=harvest_store,
        max_jobs=settings.harvest_max_jobs,
        max_concurrent=settings.harvest_max_concurrent,
        max_records=settings.harvest_max_records,
        job_ttl=settings.harvest_job_ttl,
    )

    # Attach to app state
    app.state.http = http
    app.state.executor = executor
    app.state.registry = registry
    app.state.search_service = search_service
    app.state.thumbnail_service = thumbnail_service
    app.state.harvest_service = harvest_service

    logger.info("NDL Research API started with %d provider(s)", len(registry))

    yield

    await harvest_service.aclose()
    await http.aclose()
    await search_service.aclose()
    executor.shutdown()
    logger.info("NDL Research API stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.debug)

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    # Backpressure: при перегрузке отвечаем сразу, а не ставим запросы в бесконечную
    # очередь — иначе один знойный пользователь растягивает всех до таймаутов.
    # Добавляем до CORS: в Starlette первым добавленным оказывается внешний слой,
    # поэтому 503 тоже получит CORS-заголовки.
    limit = settings.max_concurrent_requests
    active = 0

    @app.middleware("http")
    async def concurrency_guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        nonlocal active
        if request.url.path.startswith("/health"):
            return await call_next(request)
        if active >= limit:
            return JSONResponse(
                status_code=503,
                content={"detail": "Сервер перегружен, повторите запрос чуть позже"},
                headers={"Retry-After": "1"},
            )
        active += 1
        try:
            return await call_next(request)
        finally:
            active -= 1

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Cache"],
    )

    @app.exception_handler(UnknownProvider)
    async def unknown_provider_handler(request: Request, exc: UnknownProvider) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    include_api_routes(app, prefix=settings.api_prefix)
    return app


app = create_app()
