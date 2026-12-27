"""Экспорт нормализованных записей в обменные форматы.

Поддерживаются: JSON, CSV, BibTeX, RIS, DC-NDL XML.
Форматтер получает одну запись и возвращает текст.
"""

from __future__ import annotations

import csv
import io
import json
import re
from xml.sax.saxutils import escape

from app.domain.models import Record

FORMATS = ("json", "csv", "bibtex", "ris", "dcndl")

_CSV_COLUMNS = (
    "id",
    "provider",
    "record_type",
    "title",
    "title_transcription",
    "creators",
    "publisher",
    "issued",
    "language",
    "material_type",
    "subjects",
    "description",
    "identifiers",
    "availability",
    "source_url",
)


def export_record(record: Record, fmt: str = "json") -> tuple[str, str]:
    """Экспортирует запись в выбранный формат.

    Returns:
        (текст, media_type)

    Raises:
        ValueError: Если формат неизвестен.
    """
    fmt = (fmt or "json").lower().strip()
    if fmt not in FORMATS:
        raise ValueError(f"Unknown export format: {fmt}")

    if fmt == "json":
        return _to_json(record), "application/json"
    if fmt == "csv":
        return _to_csv([record]), "text/csv; charset=utf-8"
    if fmt == "bibtex":
        return _to_bibtex(record), "application/x-bibtex; charset=utf-8"
    if fmt == "ris":
        return _to_ris(record), "application/x-research-info-systems; charset=utf-8"
    return _to_dcndl(record), "application/xml; charset=utf-8"


def export_records(records: list[Record], fmt: str = "json") -> tuple[str, str]:
    """Экспортирует несколько записей (для CSV и JSON — массив)."""
    fmt = (fmt or "json").lower().strip()
    if fmt not in FORMATS:
        raise ValueError(f"Unknown export format: {fmt}")

    if fmt == "json":
        payload = [record.model_dump(mode="json", exclude={"raw"}) for record in records]
        return json.dumps(payload, ensure_ascii=False, indent=2), "application/json"
    if fmt == "csv":
        return _to_csv(records), "text/csv; charset=utf-8"
    if fmt == "bibtex":
        return "\n\n".join(_to_bibtex(record) for record in records), (
            "application/x-bibtex; charset=utf-8"
        )
    if fmt == "ris":
        return "\n".join(_to_ris(record) for record in records), (
            "application/x-research-info-systems; charset=utf-8"
        )
    body = "\n".join(_to_dcndl(record) for record in records)
    return body, "application/xml; charset=utf-8"


# ── JSON ──


def _to_json(record: Record) -> str:
    return record.model_dump_json(indent=2, exclude={"raw"})


# ── CSV ──


def _to_csv(records: list[Record]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=_CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for record in records:
        row = record.model_dump(mode="json", exclude={"raw"})
        writer.writerow(
            {
                column: _csv_value(row.get(column))
                for column in _CSV_COLUMNS
            }
        )
    return buffer.getvalue()


def _csv_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return " | ".join(str(item) for item in value)
    if isinstance(value, dict):
        return " | ".join(f"{key}:{item}" for key, item in value.items())
    return str(value)


# ── BibTeX ──


def _bibtex_key(record: Record) -> str:
    """Ключ вида ndl_search-2024-title-slug."""
    year = re.match(r"^(\d{4})", record.issued or "")
    year_part = year.group(1) if year else "nd"
    slug_source = record.title_transcription or record.title or record.id
    slug = re.sub(r"[^A-Za-z0-9]+", "-", slug_source).strip("-").lower()[:40]
    provider = re.sub(r"[^a-z0-9_]", "", record.provider.lower())
    return f"{provider}-{year_part}-{slug or 'record'}"


def _bibtex_type(record: Record) -> str:
    if record.record_type == "bibliographic":
        return "book"
    if record.record_type in ("parliament_speech", "imperial_speech"):
        return "misc"
    return "misc"


def _bibtex_escape(value: str) -> str:
    return value.replace("{", "\\{").replace("}", "\\}").replace("\\", "\\\\")


def _to_bibtex(record: Record) -> str:
    fields: list[tuple[str, str]] = []
    if record.creators:
        fields.append(("author", " and ".join(record.creators)))
    fields.append(("title", record.title))
    if record.publisher:
        fields.append(("publisher", record.publisher))
    year = re.match(r"^(\d{4})", record.issued or "")
    if year:
        fields.append(("year", year.group(1)))
    if record.language:
        fields.append(("language", record.language))
    for key, value in record.identifiers.items():
        if key.lower() in ("isbn", "issn", "doi"):
            fields.append((key.lower(), value))
    if record.source_url:
        fields.append(("url", record.source_url))
    if record.record_type != "bibliographic":
        fields.append(("note", record.record_type))

    body = ",\n".join(
        f"  {name} = {{{_bibtex_escape(value)}}}"
        for name, value in fields
        if value
    )
    return f"@{_bibtex_type(record)}{{{_bibtex_key(record)},\n{body}\n}}"


# ── RIS ──


def _ris_type(record: Record) -> str:
    if record.record_type == "bibliographic":
        return "BOOK"
    if record.record_type in ("parliament_speech", "imperial_speech"):
        return "GEN"
    return "GEN"


def _to_ris(record: Record) -> str:
    lines: list[str] = [f"TY  - {_ris_type(record)}"]
    for creator in record.creators:
        lines.append(f"AU  - {creator}")
    lines.append(f"TI  - {record.title}")
    if record.publisher:
        lines.append(f"PB  - {record.publisher}")
    year = re.match(r"^(\d{4})", record.issued or "")
    if year:
        lines.append(f"PY  - {year.group(1)}")
        if record.issued and record.issued != year.group(1):
            lines.append(f"DA  - {record.issued}")
    for subject in record.subjects:
        lines.append(f"KW  - {subject}")
    for key, value in record.identifiers.items():
        if key.lower() in ("isbn", "issn"):
            lines.append(f"SN  - {value}")
        elif key.lower() == "doi":
            lines.append(f"DO  - {value}")
    if record.source_url:
        lines.append(f"UR  - {record.source_url}")
    if record.description:
        lines.append(f"AB  - {record.description}")
    if record.language:
        lines.append(f"LA  - {record.language}")
    lines.append("ER  - ")
    return "\n".join(lines)


# ── DC-NDL XML ──

_DC_NS = "http://purl.org/dc/elements/1.1/"
_DCTERMS_NS = "http://purl.org/dc/terms/"


def _to_dcndl(record: Record) -> str:
    """Плоский Dublin Core (dc + dcterms), совместимый с DC-NDL v3 по полям."""
    elements: list[str] = []

    def add(tag: str, value: str | None) -> None:
        if value:
            elements.append(f"  <{tag}>{escape(value)}</{tag}>")

    add("dc:title", record.title)
    if record.title_transcription:
        add("dc:title", record.title_transcription)
    for creator in record.creators:
        add("dc:creator", creator)
    if record.publisher:
        add("dc:publisher", record.publisher)
    if record.issued:
        add("dcterms:issued", record.issued)
    if record.language:
        add("dc:language", record.language)
    for subject in record.subjects:
        add("dc:subject", subject)
    if record.description:
        add("dc:description", record.description)
    if record.material_type:
        add("dc:type", record.material_type)
    for key, value in record.identifiers.items():
        add("dc:identifier", f"{key.upper()}:{value}" if key.lower() in
            ("isbn", "issn", "doi", "jpno") else value)
    if record.source_url:
        add("dc:identifier", record.source_url)
    add("dc:source", f"{record.provider}:{record.id}")

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<dc xmlns:dc="{_DC_NS}" xmlns:dcterms="{_DCTERMS_NS}">\n'
        + "\n".join(elements)
        + "\n</dc>"
    )
