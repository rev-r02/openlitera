from pathlib import Path

import pytest

from app.core.errors import ParseError
from app.providers.parliament.parser import parse_response

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def parse(name: str, provider: str = "kokkai", *, include_text: bool = False):
    return parse_response(load(name), provider_id=provider, include_text=include_text)


def test_parses_json_speech_page() -> None:
    page = parse("kokkai_speech.json")

    assert page.total == 67197
    assert page.returned == 3
    assert page.start == 1
    assert page.next_record_position == 4
    assert len(page.records) == 3

    record = page.records[0]
    assert record.id == "122205367X00320261106_090"
    assert record.provider == "kokkai"
    assert record.record_type == "parliament_speech"
    assert record.identifiers["issueID"] == "122205367X00320261106"
    assert record.creators == ["日野紗里亜"]
    assert record.issued == "2026-11-06"
    assert record.metadata["house"] == "衆議院"
    assert record.metadata["meeting"]
    assert record.description
    # search results omit the full text
    assert record.text is None
    assert record.source_url and record.source_url.startswith("https://kokkai.ndl.go.jp/txt/")
    assert record.availability.value == "online"


def test_include_text_attaches_transcript() -> None:
    page = parse("kokkai_speech.json", include_text=True)
    assert page.records[0].text
    assert "○" in page.records[0].text


def test_parses_xml_speech_page() -> None:
    page = parse("kokkai_speech.xml")

    assert page.total == 67197
    assert len(page.records) == 2
    record = page.records[0]
    assert record.id == "122205367X00320261106_090"
    assert record.creators == ["日野紗里亜"]
    assert record.description


def test_json_and_xml_yield_the_same_record() -> None:
    json_record = parse("kokkai_speech.json", include_text=True).records[0]
    xml_record = parse("kokkai_speech.xml", include_text=True).records[0]

    assert json_record.id == xml_record.id
    assert json_record.title == xml_record.title
    # Text may differ in trailing whitespace due to fixture trimming
    assert json_record.text[:500] == xml_record.text[:500]
    assert json_record.metadata == xml_record.metadata
    assert json_record.identifiers == xml_record.identifiers


def test_parses_meeting_list() -> None:
    page = parse("kokkai_meeting_list.json")

    assert page.total == 17580
    record = page.records[0]
    assert record.record_type == "parliament_meeting"
    assert record.metadata["speech_count"]
    # meeting_list carries only speech headers, not the texts
    assert record.text is None


def test_parses_full_meeting_with_transcript() -> None:
    page = parse("kokkai_meeting.json", include_text=True)

    assert page.total == 1
    record = page.records[0]
    assert record.id == "122215254X00120261005"
    assert record.record_type == "parliament_meeting"
    assert record.text
    assert "○" in record.text
    assert record.metadata["speech_count"] == "3"
    assert record.creators


def test_parses_teikoku_speech_with_imperial_fields() -> None:
    page = parse("teikoku_speech.json", "teikoku")

    record = page.records[0]
    assert record.provider == "teikoku"
    assert record.record_type == "parliament_speech"
    assert record.metadata["house"] in {"貴族院", "衆議院"}
    assert record.metadata.get("pdf_url")


def test_teikoku_record_type_override() -> None:
    page = parse_response(
        load("teikoku_speech.json"),
        provider_id="teikoku",
        speech_record_type="imperial_speech",
    )
    assert page.records[0].record_type == "imperial_speech"


def test_xml_diagnostics_raise_parse_error() -> None:
    with pytest.raises(ParseError) as excinfo:
        parse("kokkai_error.xml")
    assert "19005" in excinfo.value.message


def test_json_error_payload_raises_parse_error() -> None:
    payload = (
        b'{"message": "(19007)\\u691c\\u7d22\\u6761\\u4ef6\\u3092'
        b'\\u6307\\u5b9a\\u3057\\u3066\\u304f\\u3060\\u3055\\u3044\\u3002"}'
    )
    with pytest.raises(ParseError):
        parse_response(payload, provider_id="kokkai")


def test_empty_body_raises_parse_error() -> None:
    with pytest.raises(ParseError):
        parse_response(b"   ", provider_id="kokkai")
