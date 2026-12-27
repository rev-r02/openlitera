"""Тесты санитайзинга HTML из источников (ТЗ §3.2.3, тест-кейс №11).

NDL Search реально отдаёт в description разметку (<p>, <br>), поэтому поле
проходит через bleach перед отдачей клиенту и перед записью в кэш.
"""

from app.domain.models import Record
from app.services import normalize
from app.services.normalize import ALLOWED_TAGS, sanitize_html, sanitize_record


def test_allows_safe_formatting_tags() -> None:
    source = "<p>本研究の目的は</p><p>второй абзац</p>"
    assert sanitize_html(source) == source


def test_allows_line_break() -> None:
    assert sanitize_html("<p>строка<br>перенос</p>") == "<p>строка<br>перенос</p>"


def test_strips_script_tag() -> None:
    result = sanitize_html("<script>alert(document.cookie)</script>полезный текст")
    assert "<script" not in result
    assert "</script" not in result
    assert "полезный текст" in result


def test_strips_event_handler_attribute() -> None:
    result = sanitize_html('<img src="x" onerror="alert(1)">')
    assert "onerror" not in result
    assert "<img" not in result


def test_strips_iframe() -> None:
    assert sanitize_html('<iframe src="https://evil.example/"></iframe>') == ""


def test_neutralizes_javascript_protocol_link() -> None:
    result = sanitize_html('<a href="javascript:alert(1)">click</a>')
    assert "javascript:" not in result
    assert "<a" not in result


def test_drops_attributes_on_allowed_tag() -> None:
    result = sanitize_html('<b onclick="evil()" style="color:red">bold</b>')
    assert result == "<b>bold</b>"


def test_markup_only_field_becomes_empty_not_raw_xss() -> None:
    """Регресс: пустой результат не должен откатываться на исходный текст."""
    assert sanitize_html("<script>alert(1)</script>") != "<script>alert(1)</script>"
    assert sanitize_html("<img src=x onerror=alert(1)>") == ""


def test_plain_text_untouched() -> None:
    assert sanitize_html("обычный текст без разметки") == "обычный текст без разметки"


def test_none_and_empty_pass_through() -> None:
    assert sanitize_html(None) is None
    assert sanitize_html("") == ""


def test_allowed_tags_membership() -> None:
    assert "p" in ALLOWED_TAGS
    for dangerous in ("script", "iframe", "img", "a", "object", "style"):
        assert dangerous not in ALLOWED_TAGS


def test_sanitize_record_mutates_description() -> None:
    record = Record(
        id="r1",
        provider="ndl_search",
        title="タイトル",
        description="<p>текст</p><script>alert(1)</script>",
    )
    sanitize_record(record)
    assert record.description == "<p>текст</p>alert(1)"


def test_sanitize_record_skips_records_without_markup() -> None:
    record = Record(
        id="r2", provider="ndl_search", title="T", description="обычное описание"
    )
    sanitize_record(record)
    assert record.description == "обычное описание"


def test_sanitize_record_handles_missing_description() -> None:
    record = Record(id="r3", provider="ndl_search", title="T")
    sanitize_record(record)
    assert record.description is None
