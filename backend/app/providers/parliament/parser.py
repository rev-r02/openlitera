"""Parser for Kokkai / Teikoku meeting-record responses.

Both services share one wire format: ``<data>`` with ``numberOfRecords``,
``records/record/recordData/{speechRecord|meetingRecord}``. The JSON packing
mirrors the XML one, so a single normaliser handles both.

Parsing is synchronous and CPU-bound; providers dispatch it to the shared
thread pool.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from lxml import etree

from app.core.errors import ParseError
from app.domain.models import Availability, Record

_SPEECH_METADATA = {
    "imageKind": "image_kind",
    "session": "session",
    "nameOfHouse": "house",
    "nameOfMeeting": "meeting",
    "issue": "issue",
    "date": "date",
    "closing": "closing",
    "speechOrder": "speech_order",
    "speaker": "speaker",
    "speakerYomi": "speaker_yomi",
    "speakerGroup": "speaker_group",
    "speakerPosition": "speaker_position",
    "speakerRole": "speaker_role",
    "speakerElection": "speaker_election",
    "officeTerm": "office_term",
    "meetingURL": "meeting_url",
    "pdfURL": "pdf_url",
    "searchObject": "search_object",
}

_MEETING_METADATA = {
    "imageKind": "image_kind",
    "session": "session",
    "nameOfHouse": "house",
    "nameOfMeeting": "meeting",
    "issue": "issue",
    "date": "date",
    "closing": "closing",
    "meetingURL": "meeting_url",
    "pdfURL": "pdf_url",
    "searchObject": "search_object",
}

_SNIPPET_LIMIT = 280
_MAX_MEETING_CREATORS = 20


@dataclass(slots=True)
class ParliamentPage:
    total: int = 0
    returned: int = 0
    start: int = 1
    next_record_position: int | None = None
    records: list[Record] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def parse_response(
    payload: bytes,
    *,
    provider_id: str,
    speech_record_type: str = "parliament_speech",
    meeting_record_type: str = "parliament_meeting",
    include_text: bool = False,
) -> ParliamentPage:
    """Parse a ``speech``/``meeting_list``/``meeting`` response in JSON or XML.

    Search results carry only a ``description`` snippet; full texts are attached
    on explicit record fetches (``include_text=True``).
    """

    stripped = payload.lstrip()
    if not stripped:
        raise ParseError(provider_id, "empty response body")

    if stripped.startswith(b"{"):
        total, returned, start, next_pos, items = _parse_json(payload, provider_id)
    else:
        total, returned, start, next_pos, items = _parse_xml(payload, provider_id)

    page = ParliamentPage(
        total=total,
        returned=returned,
        start=start,
        next_record_position=next_pos,
    )
    for kind, data in items:
        try:
            if kind == "speech":
                page.records.append(
                    speech_to_record(
                        data,
                        provider_id=provider_id,
                        record_type=speech_record_type,
                        include_text=include_text,
                    )
                )
            else:
                page.records.append(
                    meeting_to_record(
                        data,
                        provider_id=provider_id,
                        record_type=meeting_record_type,
                        include_text=include_text,
                    )
                )
        except (TypeError, ValueError, AttributeError) as exc:
            raise ParseError(provider_id, f"malformed {kind} record: {exc}") from exc
    return page


# --------------------------------------------------------------------------- JSON


def _parse_json(
    payload: bytes, provider_id: str
) -> tuple[int, int, int, int | None, list[tuple[str, dict[str, Any]]]]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ParseError(provider_id, f"invalid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise ParseError(provider_id, "unexpected JSON root")

    message = data.get("message")
    if message:
        details = data.get("details") or []
        suffix = f" ({'; '.join(map(str, details))})" if details else ""
        raise ParseError(provider_id, f"{message}{suffix}")

    items: list[tuple[str, dict[str, Any]]] = []
    for kind, key in (("speech", "speechRecord"), ("meeting", "meetingRecord")):
        raw = data.get(key)
        if raw is None:
            continue
        if not isinstance(raw, list):
            raise ParseError(provider_id, f"{key} is not a list")
        items.extend((kind, item) for item in raw if isinstance(item, dict))

    return (
        _as_int(data.get("numberOfRecords")),
        _as_int(data.get("numberOfReturn")),
        _as_int(data.get("startRecord"), default=1),
        _optional_int(data.get("nextRecordPosition")),
        items,
    )


# ---------------------------------------------------------------------------- XML


def _parse_xml(
    payload: bytes, provider_id: str
) -> tuple[int, int, int, int | None, list[tuple[str, dict[str, Any]]]]:
    try:
        root = etree.fromstring(payload)
    except etree.XMLSyntaxError as exc:
        raise ParseError(provider_id, f"invalid XML: {exc}") from exc

    diagnostics = root.findall("./diagnostics/diagnostic")
    if diagnostics:
        messages: list[str] = []
        for node in diagnostics:
            message = (node.findtext("message") or "").strip()
            details = (node.findtext("details") or "").strip()
            messages.append(f"{message} {details}".strip())
        raise ParseError(provider_id, "; ".join(filter(None, messages)) or "diagnostic error")

    items: list[tuple[str, dict[str, Any]]] = []
    for node in root.findall("./records/record/recordData/*"):
        if node.tag not in ("speechRecord", "meetingRecord"):
            continue
        kind = "speech" if node.tag == "speechRecord" else "meeting"
        items.append((kind, _element_to_value(node)))

    return (
        _as_int(root.findtext("numberOfRecords")),
        _as_int(root.findtext("numberOfReturn")),
        _as_int(root.findtext("startRecord"), default=1),
        _optional_int(root.findtext("nextRecordPosition")),
        items,
    )


def _element_to_value(element: etree._Element) -> Any:
    children = list(element)
    if not children:
        return element.text or ""

    grouped: dict[str, Any] = {}
    for child in children:
        value = _element_to_value(child)
        if child.tag in grouped:
            existing = grouped[child.tag]
            if isinstance(existing, list):
                existing.append(value)
            else:
                grouped[child.tag] = [existing, value]
        else:
            grouped[child.tag] = value
    return grouped


# ---------------------------------------------------------------------- mapping


def speech_to_record(
    data: dict[str, Any],
    *,
    provider_id: str,
    record_type: str = "parliament_speech",
    include_text: bool = False,
) -> Record:
    speech_id = _text(data.get("speechID"))
    if not speech_id:
        raise ValueError("speechID is missing")

    text = _text(data.get("speech"))
    speaker = _text(data.get("speaker"))
    house = _text(data.get("nameOfHouse"))
    meeting = _text(data.get("nameOfMeeting"))
    issue = _text(data.get("issue"))
    date = _text(data.get("date"))

    title_parts = [part for part in (date, house, meeting, issue) if part]
    title = " ".join(title_parts) or f"Выступление {speech_id}"
    if speaker:
        title = f"{title} — {speaker}"

    metadata = _metadata(data, _SPEECH_METADATA)
    speech_url = _text(data.get("speechURL"))
    meeting_url = _text(data.get("meetingURL"))
    if speech_url:
        metadata.setdefault("speech_url", speech_url)
    if meeting_url:
        metadata.setdefault("meeting_url", meeting_url)

    return Record(
        id=speech_id,
        provider=provider_id,
        record_type=record_type,
        title=title,
        creators=[speaker] if speaker else [],
        issued=date,
        language="ja",
        subjects=[],
        material_type=_text(data.get("imageKind")) or "会議録",
        description=_snippet(text),
        text=text if include_text else None,
        identifiers=_identifiers(data),
        availability=Availability.ONLINE,
        source_url=speech_url or meeting_url,
        metadata=metadata,
        raw=None,
    )


def meeting_to_record(
    data: dict[str, Any],
    *,
    provider_id: str,
    record_type: str = "parliament_meeting",
    include_text: bool = False,
) -> Record:
    issue_id = _text(data.get("issueID"))
    if not issue_id:
        raise ValueError("issueID is missing")

    speeches = data.get("speechRecord") or []
    if not isinstance(speeches, list):
        speeches = [speeches]

    speakers: list[str] = []
    texts: list[str] = []
    for speech in speeches:
        if not isinstance(speech, dict):
            continue
        speaker = _text(speech.get("speaker"))
        if speaker and speaker not in speakers:
            speakers.append(speaker)
        body = _text(speech.get("speech"))
        if body:
            texts.append(body)

    text = "\n\n".join(texts) if texts else None
    house = _text(data.get("nameOfHouse"))
    meeting = _text(data.get("nameOfMeeting"))
    issue = _text(data.get("issue"))
    date = _text(data.get("date"))

    title_parts = [part for part in (date, house, meeting, issue) if part]
    title = " ".join(title_parts) or f"Заседание {issue_id}"

    metadata = _metadata(data, _MEETING_METADATA)
    metadata["speech_count"] = str(len(speeches))
    if speeches:
        first = speeches[0]
        if isinstance(first, dict):
            order = _text(first.get("speechOrder"))
            if order is not None:
                metadata.setdefault("first_speech_order", order)

    meeting_url = _text(data.get("meetingURL"))

    return Record(
        id=issue_id,
        provider=provider_id,
        record_type=record_type,
        title=title,
        creators=speakers[:_MAX_MEETING_CREATORS],
        issued=date,
        language="ja",
        material_type=_text(data.get("imageKind")) or "会議録",
        description=_snippet(text),
        text=text,
        identifiers=_identifiers(data),
        availability=Availability.ONLINE,
        source_url=meeting_url,
        metadata=metadata,
        raw=None,
    )


# ----------------------------------------------------------------------- helpers


def _metadata(data: dict[str, Any], mapping: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for source, target in mapping.items():
        value = _text(data.get(source))
        if value is not None:
            result[target] = value
    return result


def _identifiers(data: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key in ("speechID", "issueID"):
        value = _text(data.get(key))
        if value:
            result[key] = value
    return result


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        # XML parsers normalise CRLF to LF; do the same for JSON so both
        # packings produce identical records.
        normalised = value.replace("\r\n", "\n").replace("\r", "\n")
        stripped = normalised.strip()
        return stripped or None
    return None


def _as_int(value: Any, *, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _snippet(text: str | None, limit: int = _SNIPPET_LIMIT) -> str | None:
    if not text:
        return None
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[:limit].rstrip() + "…"
