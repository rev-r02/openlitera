from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Every field can be overridden with ``NDL_*`` env vars."""

    model_config = SettingsConfigDict(
        env_prefix="NDL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "NDL Research API"
    api_prefix: str = "/api/v1"
    debug: bool = False

    # Transport
    http_timeout: float = 10.0
    http_connect_timeout: float = 5.0
    http_retries: int = 2
    http_backoff: float = 0.3
    http_max_connections: int = 32
    provider_timeout: float = 25.0
    cross_search_timeout: float = 8.0

    # Circuit breaker
    breaker_failures: int = 5
    breaker_reset_seconds: float = 30.0

    # CPU-bound parsing
    parse_workers: int = 4

    # Backpressure: сколько запросов API обрабатывать одновременно. Сверх этого
    # ответ отдаётся сразу (503 + Retry-After), а не копит корутины до таймаутов.
    max_concurrent_requests: int = 64

    # Provider limits
    ndl_sru_url: str = "https://ndlsearch.ndl.go.jp/api/sru"
    ndl_sru_max_records: int = 500
    ndl_search_page_size: int = 20
    ndl_rate_limit: float = 5.0

    # Parliament sources
    kokkai_api_url: str = "https://kokkai.ndl.go.jp/api"
    teikoku_api_url: str = "https://teikokugikai-i.ndl.go.jp/api/emp"
    parliament_rate_limit: float = 3.0
    parliament_max_records: int = 100

    # Reference sources
    crd_api_url: str = "https://crd.ndl.go.jp/api"
    crd_rate_limit: float = 5.0

    # OAI-PMH harvesting
    oai_base_url: str = "https://ndlsearch.ndl.go.jp/api/oaipmh"
    oai_rate_limit: float = 5.0
    oai_max_page_size: int = 200
    # Задания живут в памяти процесса: границы не дают одному пользователю
    # выесть память и уронить API для остальных.
    harvest_max_jobs: int = 50
    harvest_max_concurrent: int = 2
    harvest_max_records: int = 10_000
    harvest_job_ttl: int = 3600
    # Путь к файлу SQLite с заданиями харвестинга. Задан — задания переживают
    # перезапуск (в проде файл лежит на хосте); не задан — хранилище в памяти.
    harvest_db: str | None = None
    # Пустая строка — админские эндпоинты открыты (режим разработки).
    admin_token: str = ""

    # Cache
    cache_ttl_search: int = 300
    cache_ttl_record: int = 3600
    cache_ttl_capabilities: int = 3600
    # Ответ с упавшим источником живёт в общем кэше недолго, чтобы сбой не залипал.
    cache_ttl_degraded: int = 15
    cache_max_entries: int = 512
    redis_url: str | None = None

    # Thumbnails
    thumbnail_ttl: int = 604800
    thumbnail_max_bytes: int = 64 * 1024 * 1024
    thumbnail_allowed_hosts: list[str] = ["ndlsearch.ndl.go.jp", "dl.ndl.go.jp"]
    thumbnail_referer: str = "https://ndlsearch.ndl.go.jp/"

    # HTTP
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    user_agent: str = "NDLResearch/0.1 (+https://openlitera.ru)"


@lru_cache
def get_settings() -> Settings:
    return Settings()
