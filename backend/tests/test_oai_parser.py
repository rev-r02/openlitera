"""Тесты парсера OAI-PMH и сборки параметров."""

import asyncio
import unicodedata
from pathlib import Path

import pytest

from app.providers.ndl_search.oai import (
    OaiErrorResponse,
    OaiGetRecordResponse,
    OaiIdentifyResponse,
    OaiListResponse,
    OaiListSetsResponse,
    OaiPmhClient,
    build_oai_params,
    parse_oai_response,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _nfc(text: str) -> str:
    """NDL отдаёт CJK-совместимые идеограммы (U+F9XX); сравниваем в NFC."""
    return unicodedata.normalize("NFC", text)


def _nfc_all(values: list[str]) -> list[str]:
    return [_nfc(v) for v in values]


def test_parse_identify() -> None:
    resp = parse_oai_response(_load("oai_identify.xml"))
    assert isinstance(resp, OaiIdentifyResponse)
    assert resp.data.repository_name == "国立国会図書館サーチ"
    assert resp.data.protocol_version == "Version 2.0"
    assert resp.data.deleted_record == "persistent"
    assert resp.data.earliest_datestamp.startswith("2022-10-01")


def test_parse_list_records() -> None:
    resp = parse_oai_response(_load("oai_list_records.xml"))
    assert isinstance(resp, OaiListResponse)
    page = resp.data
    assert len(page.records) == 3
    assert page.complete_list_size == 2880
    assert page.cursor == 0
    assert page.resumption_token  # токен присутствует

    first = page.records[0]
    assert first.identifier == "oai:ndlsearch.ndl.go.jp:R100000002-I027020250"
    # local_id — без OAI-префикса
    assert first.local_id == "R100000002-I027020250"
    assert first.datestamp == "2026-11-20T15:49:07Z"
    assert "iss-ndl-opac" in first.set_specs
    assert first.deleted is False
    assert _nfc_all(first.metadata["title"]) == _nfc_all(["漢語形容動詞辞典"])
    assert _nfc_all(first.metadata["creator"]) == _nfc_all(["李仁淳 編著"])


def test_parse_list_records_dc_entities_unescaped() -> None:
    """J&amp;C в XML → J&C в значении."""
    resp = parse_oai_response(_load("oai_list_records.xml"))
    page = resp.data
    publisher_found = []
    for rec in page.records:
        publisher_found.extend(rec.metadata.get("publisher", []))
    assert "J&C" in publisher_found


def test_parse_deleted_record() -> None:
    resp = parse_oai_response(_load("oai_deleted.xml"))
    assert isinstance(resp, OaiListResponse)
    page = resp.data
    assert len(page.records) == 2
    deleted = [r for r in page.records if r.deleted]
    assert len(deleted) == 1
    assert deleted[0].metadata == {}  # у deleted нет метаданных
    assert deleted[0].identifier.endswith("I000000099999")


def test_parse_error() -> None:
    resp = parse_oai_response(_load("oai_error.xml"))
    assert isinstance(resp, OaiErrorResponse)
    assert resp.error.code == "badArgument"


def test_parse_get_record() -> None:
    resp = parse_oai_response(_load("oai_get_record.xml"))
    assert isinstance(resp, OaiGetRecordResponse)
    rec = resp.data
    assert rec.local_id == "R100000002-I027020250"
    assert _nfc_all(rec.metadata["title"]) == _nfc_all(["漢語形容動詞辞典"])
    assert rec.deleted is False


def test_parse_list_sets() -> None:
    resp = parse_oai_response(_load("oai_list_sets.xml"))
    assert isinstance(resp, OaiListSetsResponse)
    specs = [s.set_spec for s in resp.data]
    assert "iss-ndl-opac" in specs


def test_build_params_identify_no_metadata_prefix() -> None:
    params = build_oai_params("Identify")
    assert params == {"verb": "Identify"}


def test_build_params_resumption_token_self_sufficient() -> None:
    """С токеном не передаём metadataPrefix/from/until/set."""
    params = build_oai_params(
        "ListRecords",
        metadata_prefix="dcndl",
        from_="2026-01-01",
        resumption_token="oai_dc/2026/token",
    )
    assert params == {"verb": "ListRecords", "resumptionToken": "oai_dc/2026/token"}


def test_build_params_list_records_full() -> None:
    params = build_oai_params(
        "ListRecords",
        metadata_prefix="oai_dc",
        from_="2026-11-20",
        until="2026-11-21",
        set_="iss-ndl-opac",
    )
    assert params == {
        "verb": "ListRecords",
        "metadataPrefix": "oai_dc",
        "from": "2026-11-20",
        "until": "2026-11-21",
        "set": "iss-ndl-opac",
    }


def test_build_params_get_record() -> None:
    params = build_oai_params(
        "GetRecord",
        identifier="oai:ndlsearch.ndl.go.jp:R1-I1",
    )
    assert params["identifier"] == "oai:ndlsearch.ndl.go.jp:R1-I1"
    assert params["metadataPrefix"] == "oai_dc"


class _FakeHttp:
    """Возвращает фиксированное тело как httpx-подобный ответ."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    async def get(self, url: str):
        class _Resp:
            status_code = 200
            content = self._body

        return _Resp()


def _no_records_body() -> bytes:
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
        b"<responseDate>2026-11-28T00:00:00Z</responseDate>"
        b'<request verb="ListRecords">https://ndlsearch.ndl.go.jp/api/oaipmh</request>'
        b'<error code="noRecordsMatch">no record match the search criteria</error>'
        b"</OAI-PMH>"
    )


def test_no_records_match_is_empty_page_not_error() -> None:
    client = OaiPmhClient(_FakeHttp(_no_records_body()), rate_limit=0)
    page = asyncio.run(client.list_records(from_="2026-11-20", set_="aozora"))
    assert page.records == []
    assert page.resumption_token is None


def test_other_oai_errors_still_raise() -> None:
    body = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
        b'<request verb="ListRecords">x</request>'
        b'<error code="badArgument">bad</error>'
        b"</OAI-PMH>"
    )
    client = OaiPmhClient(_FakeHttp(body), rate_limit=0)
    with pytest.raises(ValueError, match="badArgument"):
        asyncio.run(client.list_records(from_="2026-11-20"))
