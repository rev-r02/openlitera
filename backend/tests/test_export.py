import csv
import io
import json

import pytest
from lxml import etree

from app.domain.models import Record
from app.services.export import FORMATS, export_record, export_records


def make(**overrides) -> Record:
    data = {
        "id": "ndl_search:1",
        "provider": "ndl_search",
        "title": "吾輩は猫である",
        "title_transcription": "Wagahai wa neko de aru",
        "creators": ["夏目漱石"],
        "publisher": "岩波書店",
        "issued": "1906",
        "language": "jpn",
        "subjects": ["日本文学", "小説"],
        "identifiers": {"isbn": "9784003101018", "jpno": "40031010"},
        "source_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I000000000000",
    }
    data.update(overrides)
    return Record(**data)


def test_all_formats_return_content_and_media_type() -> None:
    record = make()
    for fmt in FORMATS:
        body, media_type = export_record(record, fmt)
        assert body.strip()
        assert media_type


def test_json_round_trip() -> None:
    body, media_type = export_record(make(), "json")
    assert media_type == "application/json"
    payload = json.loads(body)
    assert payload["title"] == "吾輩は猫である"
    assert payload["creators"] == ["夏目漱石"]
    assert "raw" not in payload


def test_csv_has_header_and_values() -> None:
    body, media_type = export_record(make(), "csv")
    assert media_type.startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(body)))
    assert len(rows) == 1
    assert rows[0]["title"] == "吾輩は猫である"
    assert rows[0]["creators"] == "夏目漱石"
    assert "isbn:9784003101018" in rows[0]["identifiers"]


def test_csv_multiple_records() -> None:
    records = [make(), make(id="ndl_search:2", title="こころ")]
    body, _ = export_records(records, "csv")
    rows = list(csv.DictReader(io.StringIO(body)))
    assert len(rows) == 2


def test_bibtex_structure() -> None:
    body, media_type = export_record(make(), "bibtex")
    assert media_type.startswith("application/x-bibtex")
    assert body.startswith("@book{")
    assert "author = {夏目漱石}" in body
    assert "title = {吾輩は猫である}" in body
    assert "year = {1906}" in body
    assert "isbn = {9784003101018}" in body
    assert body.endswith("}")


def test_bibtex_speech_uses_misc() -> None:
    record = make(record_type="parliament_speech", identifiers={})
    body, _ = export_record(record, "bibtex")
    assert body.startswith("@misc{")


def test_ris_structure() -> None:
    body, media_type = export_record(make(), "ris")
    assert media_type.startswith("application/x-research-info-systems")
    assert body.startswith("TY  - BOOK")
    assert "AU  - 夏目漱石" in body
    assert "TI  - 吾輩は猫である" in body
    assert "PY  - 1906" in body
    assert "SN  - 9784003101018" in body
    assert body.endswith("ER  - ")


def test_ris_full_date_adds_da() -> None:
    record = make(record_type="parliament_speech", issued="2024-01-26")
    body, _ = export_record(record, "ris")
    assert "PY  - 2024" in body
    assert "DA  - 2024-01-26" in body


def test_dcndl_is_valid_xml_with_expected_fields() -> None:
    body, media_type = export_record(make(), "dcndl")
    assert media_type.startswith("application/xml")
    root = etree.fromstring(body.encode())
    ns = {"dc": "http://purl.org/dc/elements/1.1/", "dcterms": "http://purl.org/dc/terms/"}
    assert root.findtext("dc:title", namespaces=ns) == "吾輩は猫である"
    assert root.findtext("dcterms:issued", namespaces=ns) == "1906"
    creators = [node.text for node in root.findall("dc:creator", namespaces=ns)]
    assert creators == ["夏目漱石"]


def test_dcndl_escapes_special_characters() -> None:
    record = make(title="Tom & Jerry <Vol.1>")
    body, _ = export_record(record, "dcndl")
    assert "&amp;" in body
    assert "&lt;Vol.1&gt;" in body
    etree.fromstring(body.encode())


def test_unknown_format_raises() -> None:
    with pytest.raises(ValueError):
        export_record(make(), "yaml")


def test_export_records_json_is_array() -> None:
    body, _ = export_records([make(), make(id="ndl_search:2")], "json")
    payload = json.loads(body)
    assert isinstance(payload, list)
    assert len(payload) == 2
