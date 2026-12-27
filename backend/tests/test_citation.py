import pytest

from app.domain.models import Record
from app.services.citation import STYLES, cite


def make(**overrides) -> Record:
    data = {
        "id": "ndl_search:1",
        "provider": "ndl_search",
        "title": "吾輩は猫である",
        "title_transcription": "Wagahai wa neko de aru",
        "creators": ["夏目漱石"],
        "publisher": "岩波書店",
        "issued": "1906",
        "source_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I000000000000",
    }
    data.update(overrides)
    return Record(**data)


def test_all_styles_return_non_empty_text() -> None:
    record = make()
    for style in STYLES:
        text = cite(record, style)
        assert text.strip()
        assert "吾輩は猫である" in text


def test_apa_full_record() -> None:
    text = cite(make(), "apa")
    assert text.startswith("夏目漱石.")
    assert "(1906)." in text
    assert "岩波書店." in text
    assert text.endswith(".")


def test_apa_missing_year_uses_nd() -> None:
    text = cite(make(issued=None), "apa")
    assert "(n.d.)." in text


def test_mla_uses_quotes() -> None:
    text = cite(make(), "mla")
    assert "«吾輩は猫である»." in text
    assert "岩波書店, 1906." in text


def test_chicago_format() -> None:
    text = cite(make(), "chicago")
    assert "夏目漱石." in text
    assert "岩波書店, 1906." in text


def test_sist02_format() -> None:
    text = cite(make(), "sist02")
    assert "夏目漱石." in text
    assert "岩波書店, 1906." in text


def test_speech_record_uses_issued_as_date() -> None:
    record = make(
        record_type="parliament_speech",
        title="第213回国会 本会議 第1号",
        issued="2024-01-26",
        publisher=None,
        source_url="https://kokkai.ndl.go.jp/txt/121305254X00120240126/1",
    )
    text = cite(record, "apa")
    assert "(2024-01-26)." in text


def test_minimal_record_does_not_crash() -> None:
    record = Record(id="x:1", provider="x", title="Без метаданных")
    for style in STYLES:
        text = cite(record, style)
        assert "Без метаданных" in text


def test_unknown_style_raises() -> None:
    with pytest.raises(ValueError):
        cite(make(), "vancouver")


def test_empty_creators_omitted() -> None:
    text = cite(make(creators=[]), "apa")
    assert not text.startswith(".")
    assert "(1906)." in text
