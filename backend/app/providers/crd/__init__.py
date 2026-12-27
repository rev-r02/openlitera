"""CRD (レファレンス協同データベース) and Research Navi providers.

All record kinds share one endpoint (`/api/refsearch`) and one XML envelope;
the requested kind is chosen with ``type=reference|manual|collection|profile``.
Research Navi is the same API restricted to ``lib-id=1110001``.
"""

from __future__ import annotations

import time
from functools import partial
from typing import Any, ClassVar

import httpx

from app.core.errors import ProviderTimeout, ProviderUnavailable
from app.domain.models import (
    ProviderCapabilities,
    ProviderSearchResult,
    Record,
    SearchQuery,
)
from app.providers.base import SourceProvider
from app.providers.crd.parser import parse_response
from app.transport.executor import ParseExecutor
from app.transport.http import CircuitBreaker, CircuitBreakerOpen, HttpClient, RateLimiter

CRD_TYPES = frozenset({"reference", "manual", "collection", "profile"})

#: Provider-neutral filter -> CRD query parameter (everything else is CQL).
_FILTER_TO_PARAM = {
    "lib_group": "lib-group",
    "from": "crt-date_from",
    "until": "crt-date_to",
    "sort": "sort",
    "sort_order": "sort_order",
}

#: Parameters whose value CRD expects as ``YYYYMMDD``.
_DATE_PARAMS = frozenset({"crt-date_from", "crt-date_to"})

_NON_COMMERCIAL_WARNING = (
    "CRD — только некоммерческое использование; обязательна атрибуция библиотеки-источника."
)


def escape_cql(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def build_cql(query: SearchQuery) -> str:
    """Translate a provider-neutral query into CRD CQL."""

    clauses: list[str] = []
    text = query.q.strip()
    if text:
        clauses.append(f'anywhere="{escape_cql(text)}"')

    for value in query.filters.get("ndc", []):
        if value and value.strip():
            clauses.append(f'ndc="{escape_cql(value.strip())}"')
    return " and ".join(clauses)


def build_params(
    query: SearchQuery,
    *,
    crd_type: str = "reference",
    lib_id: str | None = None,
) -> dict[str, Any]:
    """Build CRD API parameters from a provider-neutral query."""

    params: dict[str, Any] = {
        "type": crd_type,
        "results_format": "xml",
    }

    cql = build_cql(query)
    if cql:
        params["query"] = cql

    if lib_id:
        params["lib-id"] = lib_id

    for name, param in _FILTER_TO_PARAM.items():
        for value in query.filters.get(name, []):
            if value and value.strip():
                cleaned = value.strip()
                if param in _DATE_PARAMS:
                    cleaned = cleaned.replace("-", "")
                params[param] = cleaned

    if query.sort:
        params.setdefault("sort", query.sort)

    page_size = min(query.page_size, 500)
    params["results_num"] = page_size
    params["results_get_position"] = (query.page - 1) * page_size + 1
    return params


class _CrdBase(SourceProvider):
    """Shared HTTP/parsing logic. Subclasses declare ``capabilities``."""

    capabilities: ClassVar[ProviderCapabilities]

    #: Restrict the search to one library (used by Research Navi).
    lib_id: ClassVar[str | None] = None
    #: Record kind used when the caller does not pass ``filters["crd_type"]``.
    default_type: ClassVar[str] = "reference"

    def __init__(
        self,
        http: HttpClient,
        executor: ParseExecutor,
        *,
        base_url: str,
        rate_limit: float = 5.0,
        breaker_failures: int = 5,
        breaker_reset_seconds: float = 30.0,
    ) -> None:
        self._http = http
        self._executor = executor
        self._base_url = base_url.rstrip("/")
        self._rate = RateLimiter(rate=rate_limit) if rate_limit > 0 else None
        self._breaker = CircuitBreaker(breaker_failures, breaker_reset_seconds)

    @property
    def provider_id(self) -> str:
        return self.capabilities.id

    def _requested_type(self, query: SearchQuery) -> str:
        requested = query.filters.get("crd_type", [self.default_type])[0]
        return requested if requested in CRD_TYPES else self.default_type

    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        started = time.perf_counter()
        if query.mode == "meetings":
            return ProviderSearchResult(
                provider=self.provider_id,
                total=0,
                page=query.page,
                page_size=query.page_size,
                elapsed_ms=0,
                warnings=["CRD не содержит парламентских стенограмм."],
            )

        # CRD requires at least one search condition; filters alone are not enough.
        if not build_cql(query):
            return ProviderSearchResult(
                provider=self.provider_id,
                total=0,
                page=query.page,
                page_size=query.page_size,
                elapsed_ms=0,
            )

        params = build_params(
            query,
            crd_type=self._requested_type(query),
            lib_id=self.lib_id,
        )
        page = await self._fetch(params)

        return ProviderSearchResult(
            provider=self.provider_id,
            total=page.total,
            page=query.page,
            page_size=query.page_size,
            records=page.records,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            warnings=[_NON_COMMERCIAL_WARNING, *page.warnings],
        )

    async def get_record(self, record_id: str) -> Record | None:
        """Fetch one record by ``reg-id`` (CRD identifier)."""

        identifier = record_id.removeprefix(f"{self.provider_id}:")
        if not identifier:
            return None

        query = SearchQuery(q=identifier, page=1, page_size=5)
        params = build_params(
            query,
            crd_type=self._requested_type(query),
            lib_id=self.lib_id,
        )
        page = await self._fetch(params)

        for record in page.records:
            if record.id == identifier:
                return record
        return None

    async def _fetch(self, params: dict[str, Any]):
        url = f"{self._base_url}/refsearch"
        if self._rate:
            await self._rate.acquire()
        try:
            response = await self._breaker.call(self._http.get, url, params=params)
        except CircuitBreakerOpen as exc:
            raise ProviderUnavailable(self.provider_id, str(exc)) from exc
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(self.provider_id, "CRD request timed out") from exc
        except httpx.TransportError as exc:
            raise ProviderUnavailable(
                self.provider_id, f"CRD transport error: {exc}", retryable=True
            ) from exc

        if response.status_code >= 400:
            raise ProviderUnavailable(
                self.provider_id,
                f"CRD responded with HTTP {response.status_code}",
                retryable=response.status_code in (429, 500, 502, 503, 504),
            )

        return await self._executor.run(
            partial(parse_response, provider_id=self.provider_id), response.content
        )

    async def aclose(self) -> None:
        return None


class CrdProvider(_CrdBase):
    """Reference cases (questions and answers from Japanese libraries)."""

    capabilities = ProviderCapabilities(
        id="crd",
        title="レファレンス協同データベース",
        description="Вопросы и ответы из практики библиотек Японии",
        domains=["reference", "library"],
        record_schemas=["crd"],
        max_page_size=500,
        default_page_size=20,
        supports_facets=False,
        supports_sort=True,
        supports_fulltext=False,
        supports_holdings=False,
        requires_auth=False,
        license_note="Некоммерческое использование; обязательна атрибуция библиотеки-источника.",
    )
    default_type = "reference"


class RnaviProvider(_CrdBase):
    """Research Navi: NDL's own manuals and collections."""

    capabilities = ProviderCapabilities(
        id="rnavi",
        title="Research Navi",
        description="Исследовательские руководства и коллекции Национальной парламентской библиотеки",
        domains=["reference", "library", "research"],
        record_schemas=["rnavi"],
        max_page_size=500,
        default_page_size=20,
        supports_facets=False,
        supports_sort=True,
        supports_fulltext=False,
        supports_holdings=False,
        requires_auth=False,
        license_note="Некоммерческое использование; обязательна атрибуция NDL.",
    )
    lib_id = "1110001"
    default_type = "manual"


__all__ = [
    "CRD_TYPES",
    "CrdProvider",
    "RnaviProvider",
    "build_cql",
    "build_params",
]
