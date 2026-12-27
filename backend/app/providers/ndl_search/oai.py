"""OAI-PMH клиент и парсер для NDL Search.

Поддерживаемые verb: Identify, ListRecords, ListSets, GetRecord.
Метаданные: oai_dc (DC-NDL v3 поля из oai_dc).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

from lxml import etree

logger = logging.getLogger(__name__)

NS = {"oai": "http://www.openarchives.org/OAI/2.0/"}


class _OaiRateLimiter:
    """Simple token-bucket rate limiter for OAI-PMH."""

    def __init__(self, rate: float = 5.0) -> None:
        self._rate = rate
        self._bucket: float = rate
        self._last_refill: float = 0.0

    async def acquire(self) -> None:
        import time
        now = time.monotonic()
        if self._last_refill:
            elapsed = now - self._last_refill
            self._bucket = min(self._rate, self._bucket + elapsed * self._rate)
        self._last_refill = now
        if self._bucket < 1.0:
            await asyncio.sleep((1.0 - self._bucket) / self._rate)
            self._bucket = 0.0
        else:
            self._bucket -= 1.0


# ── Данные ──


@dataclass
class IdentifyInfo:
    repository_name: str
    base_url: str
    protocol_version: str
    admin_email: str
    earliest_datestamp: str
    deleted_record: str
    granularity: str
    repository_identifier: str


@dataclass
class SetInfo:
    set_name: str
    set_spec: str
    set_description: str | None = None


@dataclass
class OaiRecord:
    identifier: str
    local_id: str
    datestamp: str
    set_specs: list[str]
    deleted: bool
    metadata: dict[str, list[str]] = field(default_factory=dict)
    metadata_prefix: str = "oai_dc"


@dataclass
class OaiPage:
    records: list[OaiRecord]
    resumption_token: str | None = None
    complete_list_size: int | None = None
    cursor: int | None = None


@dataclass
class OaiError:
    code: str
    message: str


# ── Парсеры ──


def _text(node: etree._Element | None) -> str | None:
    return node.text.strip() if node is not None and node.text else None


def _local_elements(parent: etree._Element, name: str) -> list[str]:
    """Извлекает тексты всех элементов с данным локальным именем в любом namespace."""
    result = []
    for child in parent:
        tag = child.tag
        # strip namespace: {uri}local
        if "}" in tag:
            tag = tag.split("}", 1)[1]
        if tag == name:
            t = child.text
            if t:
                result.append(t.strip())
    return result


def _extract_dc_metadata(rec_node: etree._Element) -> tuple[dict[str, list[str]], str]:
    """Извлекает DC-поля из <metadata>.

    Структура: <metadata> → <oai_dc:dc> → <dc:title/> и т.д.
    Спускаемся на один уровень внутрь payload-элемента.
    """
    meta_node = rec_node.find("oai:metadata", NS)
    if meta_node is None:
        return {}, "oai_dc"

    payload = meta_node[0] if len(meta_node) else None
    if payload is None:
        return {}, "oai_dc"

    prefix = payload.tag
    if "}" in prefix:
        prefix = prefix.split("}", 1)[1]

    fields = ("title", "creator", "publisher", "language", "date",
              "subject", "description", "type", "identifier")
    metadata = {name: _local_elements(payload, name) for name in fields}
    return metadata, prefix


def parse_oai_response(payload: bytes) -> OaiResponse:
    """Определяет verb по атрибуту <request verb="..."> и вызывает парсер.

    OAI-PMH отдаёт HTTP 200 даже при ошибке — код ошибки в <error code="...">.
    """
    root = etree.fromstring(payload)

    error_node = root.find("oai:error", NS)
    if error_node is not None:
        code = error_node.get("code", "unknown")
        msg = _text(error_node) or ""
        return OaiErrorResponse(OaiError(code, msg))

    request_node = root.find("oai:request", NS)
    verb = request_node.get("verb") if request_node is not None else None
    if verb is None:
        return OaiErrorResponse(OaiError("badRequest", "Cannot determine verb"))

    if verb == "Identify":
        return OaiIdentifyResponse(parse_identify(root))
    if verb in ("ListRecords", "ListIdentifiers"):
        return OaiListResponse(parse_list_records(root, verb))
    if verb == "ListSets":
        return OaiListSetsResponse(parse_list_sets(root))
    if verb == "GetRecord":
        return OaiGetRecordResponse(parse_get_record(root))
    if verb == "ListMetadataFormats":
        return OaiListFormatsResponse(parse_list_formats(root))
    return OaiErrorResponse(OaiError("badRequest", f"Unsupported verb: {verb}"))


def parse_identify(root: etree._Element) -> IdentifyInfo:
    identify = root.find("oai:Identify", NS)
    if identify is None:
        raise ValueError("Missing <Identify> element")
    return IdentifyInfo(
        repository_name=_text(identify.find("oai:repositoryName", NS)),
        base_url=_text(identify.find("oai:baseURL", NS)),
        protocol_version=_text(identify.find("oai:protocolVersion", NS)),
        admin_email=_text(identify.find("oai:adminEmail", NS)),
        earliest_datestamp=_text(identify.find("oai:earliestDatestamp", NS)),
        deleted_record=_text(identify.find("oai:deletedRecord", NS)),
        granularity=_text(identify.find("oai:granularity", NS)),
        repository_identifier=_text(identify.find("oai:repositoryIdentifier", NS)),
    )


def parse_list_records(root: etree._Element, verb: str = "ListRecords") -> OaiPage:
    verb_tag = f"oai:{verb}"
    list_node = root.find(verb_tag, NS)
    if list_node is None:
        raise ValueError(f"Missing <{verb}> element")
    records = []
    for rec in list_node.findall("oai:record", NS):
        header = rec.find("oai:header", NS)
        if header is None:
            continue
        ident = _text(header.find("oai:identifier", NS)) or ""
        datestamp = _text(header.find("oai:datestamp", NS)) or ""
        set_specs = [_text(s) for s in header.findall("oai:setSpec", NS) if _text(s)]
        deleted = header.get("status") == "deleted"

        metadata: dict[str, list[str]] = {}
        metadata_prefix = "oai_dc"
        if not deleted:
            metadata, metadata_prefix = _extract_dc_metadata(rec)

        # Extract local_id: remove prefix like "oai:ndlsearch.ndl.go.jp:"
        local_id = ident.split(":", 2)[-1] if ":" in ident else ident

        records.append(
            OaiRecord(
                identifier=ident,
                local_id=local_id,
                datestamp=datestamp,
                set_specs=set_specs,
                deleted=deleted,
                metadata=metadata,
                metadata_prefix=metadata_prefix,
            )
        )

    token_node = list_node.find("oai:resumptionToken", NS)
    token = _text(token_node) if token_node is not None else None
    complete_size = None
    cursor = None
    if token_node is not None and token_node.get("completeListSize"):
        complete_size = int(token_node.get("completeListSize"))
    if token_node is not None and token_node.get("cursor"):
        cursor = int(token_node.get("cursor"))

    return OaiPage(
        records=records,
        resumption_token=token,
        complete_list_size=complete_size,
        cursor=cursor,
    )


def parse_get_record(root: etree._Element) -> OaiRecord:
    """Parse <GetRecord> response — returns single record or raises."""
    get_record = root.find("oai:GetRecord", NS)
    if get_record is None:
        raise ValueError("Missing <GetRecord> element")
    rec_node = get_record.find("oai:record", NS)
    if rec_node is None:
        raise ValueError("Record not found")
    return _parse_record_node(rec_node)


def _parse_record_node(rec_node: etree._Element) -> OaiRecord:
    header = rec_node.find("oai:header", NS)
    ident = _text(header.find("oai:identifier", NS)) or ""
    datestamp = _text(header.find("oai:datestamp", NS)) or ""
    set_specs = [_text(s) for s in header.findall("oai:setSpec", NS) if _text(s)]
    deleted = header.get("status") == "deleted"

    metadata: dict[str, list[str]] = {}
    metadata_prefix = "oai_dc"
    if not deleted:
        metadata, metadata_prefix = _extract_dc_metadata(rec_node)

    local_id = ident.split(":", 2)[-1] if ":" in ident else ident
    return OaiRecord(
        identifier=ident,
        local_id=local_id,
        datestamp=datestamp,
        set_specs=set_specs,
        deleted=deleted,
        metadata=metadata,
        metadata_prefix=metadata_prefix,
    )


def parse_list_sets(root: etree._Element) -> list[SetInfo]:
    list_node = root.find("oai:ListSets", NS)
    if list_node is None:
        return []
    sets = []
    for set_node in list_node.findall("oai:set", NS):
        sets.append(
            SetInfo(
                set_name=_text(set_node.find("oai:setName", NS)),
                set_spec=_text(set_node.find("oai:setSpec", NS)),
                set_description=_text(set_node.find("oai:setDescription", NS)),
            )
        )
    return sets


def parse_list_formats(root: etree._Element) -> dict[str, str]:
    """Returns {metadata_prefix: schema_url}."""
    list_node = root.find("oai:ListMetadataFormats", NS)
    if list_node is None:
        return {}
    formats = {}
    for fmt in list_node.findall("oai:metadataFormat", NS):
        prefix = _text(fmt.find("oai:metadataPrefix", NS))
        schema = _text(fmt.find("oai:schema", NS))
        if prefix and schema:
            formats[prefix] = schema
    return formats


# ── Response types ──


class OaiResponse:
    """Base response."""

    def __init__(self, error: OaiError | None = None) -> None:
        self.error = error


class OaiErrorResponse(OaiResponse):
    def __init__(self, error: OaiError) -> None:
        super().__init__(error)


class OaiIdentifyResponse(OaiResponse):
    def __init__(self, data: IdentifyInfo) -> None:
        super().__init__()
        self.data = data


class OaiListResponse(OaiResponse):
    def __init__(self, data: OaiPage) -> None:
        super().__init__()
        self.data = data


class OaiGetRecordResponse(OaiResponse):
    def __init__(self, data: OaiRecord) -> None:
        super().__init__()
        self.data = data


class OaiListSetsResponse(OaiResponse):
    def __init__(self, data: list[SetInfo]) -> None:
        super().__init__()
        self.data = data


class OaiListFormatsResponse(OaiResponse):
    def __init__(self, data: dict[str, str]) -> None:
        super().__init__()
        self.data = data


# ── Клиент ──


def build_oai_params(
    verb: str,
    *,
    metadata_prefix: str = "oai_dc",
    from_: str | None = None,
    until: str | None = None,
    set_: str | None = None,
    identifier: str | None = None,
    resumption_token: str | None = None,
) -> dict[str, str]:
    """Собирает query-параметры OAI-PMH.

    Identify и ListSets не принимают metadataPrefix; resumptionToken — самодостаточен.
    """
    params: dict[str, str] = {"verb": verb}
    if resumption_token:
        params["resumptionToken"] = resumption_token
        return params

    if verb in ("GetRecord", "ListRecords", "ListIdentifiers", "ListMetadataFormats"):
        params["metadataPrefix"] = metadata_prefix
    if identifier:
        params["identifier"] = identifier
    if from_:
        params["from"] = from_
    if until:
        params["until"] = until
    if set_:
        params["set"] = set_
    return params


class OaiPmhClient:
    """HTTP-клиент для OAI-PMH endpoints.

    Использует shared HttpClient из transport/http.py.
    """

    def __init__(
        self,
        http: Any,
        base_url: str = "https://ndlsearch.ndl.go.jp/api/oaipmh",
        rate_limit: float = 5.0,
    ) -> None:
        self._http = http
        self._base_url = base_url
        self._limiter = _OaiRateLimiter(rate_limit) if rate_limit > 0 else None

    async def _fetch(self, params: dict[str, str]) -> OaiResponse:
        if self._limiter:
            await self._limiter.acquire()
        # resumptionToken содержит '/' и ',' — обязательна URL-кодировка.
        qs = urlencode(params)
        url = f"{self._base_url}?{qs}"
        response = await self._http.get(url)
        if response.status_code != 200:
            raise ValueError(f"HTTP {response.status_code}")
        resp = parse_oai_response(response.content)
        if resp.error:
            # noRecordsMatch — валидный пустой результат по спецификации OAI-PMH.
            if resp.error.code == "noRecordsMatch" and params["verb"] in (
                "ListRecords",
                "ListIdentifiers",
            ):
                return OaiListResponse(OaiPage(records=[]))
            raise ValueError(f"OAI-PMH error: {resp.error.code}: {resp.error.message}")
        return resp

    async def identify(self) -> IdentifyInfo:
        """Returns repository identification info."""
        resp = await self._fetch(build_oai_params("Identify"))
        if not isinstance(resp, OaiIdentifyResponse):
            raise ValueError("Expected Identify response")
        return resp.data

    async def list_records(
        self,
        from_: str,
        until: str | None = None,
        set_: str | None = None,
        metadata_prefix: str = "oai_dc",
        resumption_token: str | None = None,
    ) -> OaiPage:
        """Returns page of records with optional resumptionToken pagination."""
        params = build_oai_params(
            "ListRecords",
            metadata_prefix=metadata_prefix,
            from_=from_,
            until=until,
            set_=set_,
            resumption_token=resumption_token,
        )
        resp = await self._fetch(params)
        if not isinstance(resp, OaiListResponse):
            raise ValueError("Expected ListRecords response")
        return resp.data

    async def list_sets(self) -> list[SetInfo]:
        """Returns repository sets."""
        resp = await self._fetch(build_oai_params("ListSets"))
        if not isinstance(resp, OaiListSetsResponse):
            raise ValueError("Expected ListSets response")
        return resp.data

    async def get_record(
        self,
        identifier: str,
        metadata_prefix: str = "oai_dc",
    ) -> OaiRecord:
        """Returns a single record by OAI identifier."""
        params = build_oai_params(
            "GetRecord",
            metadata_prefix=metadata_prefix,
            identifier=identifier,
        )
        resp = await self._fetch(params)
        if not isinstance(resp, OaiGetRecordResponse):
            raise ValueError("Expected GetRecord response")
        return resp.data
