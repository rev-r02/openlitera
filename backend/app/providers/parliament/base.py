"""Shared adapter for the Kokkai and Teikoku meeting-record APIs.

Both services expose the same three endpoints (``speech``, ``meeting_list``,
``meeting``) with identical parameters and payloads; only the base path and a
couple of optional filters differ. Keeping one adapter guarantees the two
sources stay in sync.
"""

from __future__ import annotations

import json
import time
from functools import partial
from typing import Any, ClassVar

import httpx
from lxml import etree

from app.core.errors import ProviderError, ProviderTimeout, ProviderUnavailable
from app.domain.models import ProviderCapabilities, ProviderSearchResult, Record, SearchQuery
from app.providers.base import SourceProvider
from app.providers.parliament.parser import ParliamentPage, parse_response
from app.transport.executor import ParseExecutor
from app.transport.http import CircuitBreaker, CircuitBreakerOpen, HttpClient, RateLimiter

#: Provider-neutral filter name -> Kokkai/Teikoku query parameter.
_FILTER_TO_PARAM: dict[str, str] = {
    "house": "nameOfHouse",
    "meeting": "nameOfMeeting",
    "speaker": "speaker",
    "speaker_position": "speakerPosition",
    "speaker_group": "speakerGroup",
    "speaker_role": "speakerRole",
    "speaker_election": "speakerElection",
    "session_from": "sessionFrom",
    "session_to": "sessionTo",
    "issue_from": "issueFrom",
    "issue_to": "issueTo",
    "from": "from",
    "until": "until",
    "closing": "closing",
    "search_range": "searchRange",
    "supplement_and_appendix": "supplementAndAppendix",
    "contents_and_index": "contentsAndIndex",
}

#: Filters only one of the two services understands.
_KOKKAI_ONLY = frozenset({"speaker_role", "closing"})
_TEIKOKU_ONLY = frozenset({"speaker_election"})

_MAX_CONDITION_BYTES = 2000
_COPYRIGHT_WARNING = (
    "Авторские права на тексты выступлений принадлежат выступавшим. "
    "Массовая выгрузка не рекомендуется."
)
_EMPTY_WARNING = (
    "Ничего не найдено. Попробуйте расширить диапазон дат или убрать часть фильтров."
)


def build_params(
    query: SearchQuery,
    *,
    max_records: int = 100,
    supports_speaker_role: bool = True,
    supports_speaker_election: bool = False,
) -> dict[str, Any]:
    """Translate a provider-neutral query into Kokkai/Teikoku parameters."""

    params: dict[str, Any] = {"recordPacking": "json"}

    text = query.q.strip()
    if text:
        params["any"] = text

    for name, values in query.filters.items():
        param = _FILTER_TO_PARAM.get(name)
        if param is None:
            continue
        if name in _KOKKAI_ONLY and not supports_speaker_role:
            continue
        if name in _TEIKOKU_ONLY and not supports_speaker_election:
            continue

        cleaned = [value.strip() for value in values if value and value.strip()]
        if not cleaned:
            continue
        # ``nameOfMeeting`` treats space-separated words as OR; other
        # parameters are single-valued, so the first value wins.
        params[param] = " ".join(cleaned) if param == "nameOfMeeting" else cleaned[0]

    page_size = min(query.page_size, max_records)
    params["maximumRecords"] = page_size
    params["startRecord"] = (query.page - 1) * page_size + 1
    return params


def conditions_size(params: dict[str, Any]) -> int:
    """Byte length of the search conditions (pagination excluded)."""

    return sum(
        len(str(value).encode("utf-8"))
        for key, value in params.items()
        if key not in {"recordPacking", "maximumRecords", "startRecord"}
    )


class ParliamentProvider(SourceProvider):
    """Base class for Kokkai/Teikoku. Subclasses only declare identity."""

    capabilities: ClassVar[ProviderCapabilities]

    speech_record_type: ClassVar[str] = "parliament_speech"
    meeting_record_type: ClassVar[str] = "parliament_meeting"
    supports_speaker_role: ClassVar[bool] = True
    supports_speaker_election: ClassVar[bool] = False

    def __init__(
        self,
        http: HttpClient,
        executor: ParseExecutor,
        *,
        base_url: str,
        max_records: int = 100,
        rate_limit: float = 3.0,
        breaker_failures: int = 5,
        breaker_reset_seconds: float = 30.0,
    ) -> None:
        self._http = http
        self._executor = executor
        self._base_url = base_url.rstrip("/")
        self._max_records = max_records
        self._rate = RateLimiter(rate=rate_limit) if rate_limit > 0 else None
        self._breaker = CircuitBreaker(breaker_failures, breaker_reset_seconds)

    @property
    def provider_id(self) -> str:
        return self.capabilities.id

    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        started = time.perf_counter()
        if not query.q.strip() and not query.filters:
            return ProviderSearchResult(
                provider=self.provider_id,
                total=0,
                page=query.page,
                page_size=query.page_size,
                elapsed_ms=0,
            )

        mode = "meetings" if query.mode == "meetings" else "records"
        params = build_params(
            query,
            max_records=self._max_records,
            supports_speaker_role=self.supports_speaker_role,
            supports_speaker_election=self.supports_speaker_election,
        )
        if conditions_size(params) > _MAX_CONDITION_BYTES:
            raise ProviderError(
                self.provider_id,
                f"условия поиска превышают {_MAX_CONDITION_BYTES} байт; сократите запрос",
            )

        endpoint = "meeting_list" if mode == "meetings" else "speech"
        page = await self._fetch(endpoint, params)

        warnings: list[str] = []
        if page.records:
            warnings.append(_COPYRIGHT_WARNING)
        elif page.total == 0 and (query.q.strip() or query.filters):
            warnings.append(_EMPTY_WARNING)
        warnings.extend(page.warnings)

        return ProviderSearchResult(
            provider=self.provider_id,
            total=page.total,
            page=query.page,
            page_size=query.page_size,
            records=page.records,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            warnings=warnings,
        )

    async def get_record(self, record_id: str) -> Record | None:
        """Fetch a speech by ``speechID`` or a full meeting by ``issueID``."""

        identifier = record_id.removeprefix(f"{self.provider_id}:")
        if not identifier:
            return None

        if _is_speech_id(identifier):
            page = await self._fetch(
                "speech", {"speechID": identifier, "recordPacking": "json"}, include_text=True
            )
        else:
            page = await self._fetch(
                "meeting", {"issueID": identifier, "recordPacking": "json"}, include_text=True
            )

        for record in page.records:
            if record.id == identifier:
                return record
        return page.records[0] if page.records else None

    async def _fetch(
        self, endpoint: str, params: dict[str, Any], *, include_text: bool = False
    ) -> ParliamentPage:
        url = f"{self._base_url}/{endpoint}"
        if self._rate:
            await self._rate.acquire()
        try:
            response = await self._breaker.call(self._http.get, url, params=params)
        except CircuitBreakerOpen as exc:
            raise ProviderUnavailable(self.provider_id, str(exc)) from exc
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(self.provider_id, f"{endpoint} request timed out") from exc
        except httpx.TransportError as exc:
            raise ProviderUnavailable(
                self.provider_id, f"{endpoint} transport error: {exc}", retryable=True
            ) from exc

        if response.status_code >= 400:
            message = _error_message(response.content)
            if response.status_code in (400, 404):
                raise ProviderError(
                    self.provider_id,
                    f"{endpoint}: HTTP {response.status_code}{': ' + message if message else ''}",
                )
            raise ProviderUnavailable(
                self.provider_id,
                f"{endpoint}: HTTP {response.status_code}{': ' + message if message else ''}",
                retryable=response.status_code in (429, 500, 502, 503, 504),
            )

        parser = partial(
            parse_response,
            provider_id=self.provider_id,
            speech_record_type=self.speech_record_type,
            meeting_record_type=self.meeting_record_type,
            include_text=include_text,
        )
        return await self._executor.run(parser, response.content)

    async def aclose(self) -> None:
        return None


def _is_speech_id(identifier: str) -> bool:
    head, _, tail = identifier.rpartition("_")
    return bool(head) and tail.isdigit()


def _error_message(payload: bytes) -> str:
    """Extract the human-readable part of a 400 payload (JSON or XML)."""

    stripped = payload.lstrip()
    if not stripped:
        return ""
    if stripped.startswith(b"{"):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return ""
        if not isinstance(data, dict):
            return ""
        message = str(data.get("message") or "").strip()
        details = data.get("details") or []
        if isinstance(details, str):
            details = [details]
        suffix = "; ".join(str(item).strip() for item in details if str(item).strip())
        return f"{message} {suffix}".strip()
    try:
        root = etree.fromstring(payload)
    except etree.XMLSyntaxError:
        return ""
    messages: list[str] = []
    for node in root.findall("./diagnostics/diagnostic"):
        message = (node.findtext("message") or "").strip()
        details = (node.findtext("details") or "").strip()
        messages.append(f"{message} {details}".strip())
    return "; ".join(filter(None, messages))
