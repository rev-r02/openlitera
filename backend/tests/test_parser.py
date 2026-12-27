from pathlib import Path

import pytest

from app.core.errors import ParseError
from app.domain.models import Availability
from app.providers.ndl_search.parser import parse_sru_response

FIXTURES = Path(__file__).parent / "fixtures"


def test_parses_embedded_rdf_record() -> None:
    page = parse_sru_response((FIXTURES / "sru_xml.xml").read_bytes(), "ndl_search")

    assert page.total == 78036
    assert len(page.records) == 1

    record = page.records[0]
    assert record.id == "ndl_search:028071794"
    assert record.title.startswith("あー、いいのいいの")
    assert record.title_transcription
    assert record.creators == ["早川 茉莉"]
    assert record.publisher == "東京 : 青土社"
    assert record.issued == "2016-11"
    assert record.material_type == "記事・論文"
    assert record.identifiers["NDLBibID"] == "028071794"
    assert record.availability == Availability.NDL
    assert record.holdings[0].library_code == "0000"
    assert record.holdings[0].call_number == "Z13-1137"


def test_parses_escaped_record_and_facets() -> None:
    page = parse_sru_response((FIXTURES / "sru_sample.xml").read_bytes(), "ndl_search")

    assert len(page.records) == 1
    assert page.records[0].id == "ndl_search:028071794"

    assert page.facets["REPOSITORY_NO"][0].value == "R100000002"
    assert page.facets["REPOSITORY_NO"][0].count == 27358
    assert {"NDC", "ISSUED_DATE", "LIBRARY"} <= set(page.facets)


def test_invalid_payload_raises_parse_error() -> None:
    with pytest.raises(ParseError):
        parse_sru_response(b"<not-xml", "ndl_search")
