from pathlib import Path

import pytest

from app.core.errors import ParseError
from app.providers.crd.parser import parse_response

FIXTURES = Path(__file__).parent / "fixtures"


def parse(name: str, provider: str = "crd"):
    return parse_response((FIXTURES / name).read_bytes(), provider_id=provider)


def test_parses_reference_cases() -> None:
    page = parse("crd_reference.xml")

    assert page.total == 4266
    assert page.start == 1
    assert len(page.records) == 2

    record = page.records[0]
    assert record.id == "出雲－０４３"
    assert record.provider == "crd"
    assert record.record_type == "reference_case"
    assert record.title.startswith("「薄墨桜（うすずみざくら）」について知りたい")
    assert "出雲市立出雲中央図書館" in record.title
    assert record.issued == "1986-02-05"
    assert record.description
    assert record.source_url and record.source_url.startswith("https://crd.ndl.go.jp/")
    assert record.identifiers["sys-id"] == "1000037033"
    assert record.identifiers["lib-id"] == "2310034"
    assert record.identifiers["solution"] == "0"
    assert record.metadata["library"] == "出雲市立出雲中央図書館"
    assert "627" in record.subjects
    assert "桜" in record.subjects


def test_parses_manuals() -> None:
    page = parse("crd_manual.xml")

    assert page.total == 299
    record = page.records[0]
    assert record.record_type == "research_guide"
    assert record.id == "藩士-0001"
    assert record.description
    assert record.identifiers["completion"] == "1"


def test_parses_collections() -> None:
    page = parse("crd_collection.xml")

    assert page.total == 37
    record = page.records[0]
    assert record.record_type == "special_collection"
    assert record.id == "edoc2018図特05"
    assert record.title.startswith("桜・花見")
    assert record.metadata["library"]


def test_parses_library_profile() -> None:
    page = parse("crd_profile.xml")

    assert page.total == 843
    record = page.records[0]
    assert record.record_type == "library_profile"
    assert record.id == "航空図書館"
    assert record.metadata["tel"] == "03-3502-1205"
    assert record.metadata["isil"] == "JP-1005555"
    assert "東京都" in record.metadata["address"]


def test_parses_rnavi_manual() -> None:
    page = parse("crd_rnavi.xml", provider="rnavi")

    record = page.records[0]
    assert record.provider == "rnavi"
    assert record.record_type == "research_guide"
    assert record.id.startswith("ndls-rnavi-")


def test_error_payload_raises_parse_error() -> None:
    with pytest.raises(ParseError) as excinfo:
        parse("crd_error.xml")
    assert "0101" in excinfo.value.message


def test_empty_results() -> None:
    payload = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b"<result_set><hit_num>0</hit_num><results_get_position>1</results_get_position>"
        b"<results_num>20</results_num><results_cd>0</results_cd></result_set>"
    )
    page = parse_response(payload, provider_id="crd")
    assert page.total == 0
    assert page.records == []
