"""NDL Search SRU adapter."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.errors import ProviderTimeout, ProviderUnavailable
from app.domain.models import (
    ProviderCapabilities,
    ProviderSearchResult,
    Record,
    SearchQuery,
)
from app.providers.base import SourceProvider
from app.providers.ndl_search.parser import parse_sru_response
from app.transport.executor import ParseExecutor
from app.transport.http import CircuitBreaker, CircuitBreakerOpen, HttpClient

_FILTER_TO_CQL = {
    "title": "title",
    "creator": "creator",
    "subject": "subject",
    "ndc": "ndc",
    "dpid": "dpid",
    "isbn": "isbn",
    "issn": "issn",
    # SRU NDL Search называет тип материала ``mediatype``; ``materialType``
    # источник отвергает диагностикой "illegal query syntax".
    "material_type": "mediatype",
    "repository": "dpid",
}


def escape_cql(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def build_cql(query: SearchQuery) -> str:
    """Translate the provider-neutral query into NDL Search CQL.

    Kept deliberately small: unsupported filters are ignored by the caller,
    while the core ``anywhere`` search stays stable.
    """

    clauses: list[str] = []
    text = query.q.strip()
    if text:
        clauses.append(f'anywhere="{escape_cql(text)}"')

    for name, values in query.filters.items():
        cql_field = _FILTER_TO_CQL.get(name)
        if not cql_field:
            continue
        for value in values:
            if value:
                clauses.append(f'{cql_field}="{escape_cql(value)}"')

    return " and ".join(clauses)


def build_params(
    query: SearchQuery, *, max_page_size: int = 500, max_records: int | None = None
) -> dict[str, Any]:
    page_size = min(query.page_size, max_page_size)
    start = (query.page - 1) * page_size + 1
    if max_records is not None:
        page_size = min(page_size, max(0, max_records - start + 1))
    params: dict[str, Any] = {
        "operation": "searchRetrieve",
        "version": "1.2",
        "query": build_cql(query),
        "recordSchema": query.record_schema,
        "recordPacking": "xml",
        "maximumRecords": page_size,
        "startRecord": start,
    }
    if query.sort:
        params["sortBy"] = query.sort
    return params


class NdlSearchProvider(SourceProvider):
    capabilities = ProviderCapabilities(
        id="ndl_search",
        title="NDL Search",
        description="Каталог и цифровые коллекции Национальной парламентской библиотеки Японии",
        domains=["catalog", "digital", "articles"],
        record_schemas=["dcndl", "dcndl_v3", "dc"],
        max_page_size=500,
        default_page_size=20,
        supports_facets=True,
        supports_sort=True,
        supports_fulltext=False,
        supports_holdings=True,
        requires_auth=False,
        license_note="Метаданные NDL Search; условия использования — на сайте источника.",
    )

    def __init__(
        self,
        http: HttpClient,
        executor: ParseExecutor,
        *,
        base_url: str,
        max_records: int = 500,
        breaker_failures: int = 5,
        breaker_reset_seconds: float = 30.0,
    ) -> None:
        self._http = http
        self._executor = executor
        self._base_url = base_url
        self._max_records = max_records
        self._breaker = CircuitBreaker(breaker_failures, breaker_reset_seconds)

    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        started = time.perf_counter()
        if query.mode == "meetings":
            return ProviderSearchResult(
                provider=self.capabilities.id,
                total=0,
                page=query.page,
                page_size=query.page_size,
                elapsed_ms=0,
                warnings=["NDL Search не содержит парламентских стенограмм."],
            )

        cql = build_cql(query)
        if not cql:
            return ProviderSearchResult(
                provider=self.capabilities.id,
                total=0,
                page=query.page,
                page_size=query.page_size,
                elapsed_ms=0,
                warnings=["NDL Search не поддерживает поиск только по этим фильтрам."],
            )

        params = build_params(
            query,
            max_page_size=self.capabilities.max_page_size,
            max_records=self._max_records,
        )
        if params["maximumRecords"] <= 0:
            return ProviderSearchResult(
                provider=self.capabilities.id,
                total=0,
                page=query.page,
                page_size=query.page_size,
                warnings=[
                    f"Доступны только первые {self._max_records} записей. "
                    "Уточните запрос или используйте фасеты."
                ],
            )
        try:
            response = await self._breaker.call(self._http.get, self._base_url, params=params)
        except CircuitBreakerOpen as exc:
            raise ProviderUnavailable(self.capabilities.id, str(exc)) from exc
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(self.capabilities.id, "SRU request timed out") from exc
        except httpx.TransportError as exc:
            raise ProviderUnavailable(
                self.capabilities.id, f"SRU transport error: {exc}", retryable=True
            ) from exc

        if response.status_code >= 400:
            raise ProviderUnavailable(
                self.capabilities.id,
                f"SRU responded with HTTP {response.status_code}",
                retryable=response.status_code in (429, 500, 502, 503, 504),
            )

        page = await self._executor.run(
            parse_sru_response, response.content, self.capabilities.id
        )

        warnings: list[str] = []
        if page.total > self._max_records:
            warnings.append(
                f"Доступны первые {self._max_records} из {page.total} записей; уточните запрос."
            )
        if page.diagnostics:
            warnings.extend(page.diagnostics[:3])

        return ProviderSearchResult(
            provider=self.capabilities.id,
            total=page.total,
            page=query.page,
            page_size=query.page_size,
            records=page.records,
            facets=page.facets,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            warnings=warnings,
        )

    async def get_record(self, record_id: str) -> Record | None:
        """Fetch one record by NDLBibID or NDL Search dpid."""
        identifier = record_id.removeprefix(f"{self.capabilities.id}:")
        query = SearchQuery(q=identifier, page=1, page_size=5)
        result = await self.search(query)
        for record in result.records:
            if _record_matches(record, identifier):
                return record
        return None

    async def aclose(self) -> None:
        return None


def _record_matches(record: Record, identifier: str) -> bool:
    if record.identifiers.get("NDLBibID") == identifier:
        return True
    if record.id.endswith(f":{identifier}"):
        return True
    if record.source_url:
        dpid = record.source_url.split("/books/", 1)[-1].split("#", 1)[0]
        if dpid == identifier:
            return True
    return False
