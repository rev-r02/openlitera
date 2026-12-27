from app.services import normalize


def test_normalize_text_collapses_whitespace_and_zero_width() -> None:
    assert normalize.normalize_text("  hello\u200b   world  ") == "hello world"
    assert normalize.normalize_text(None) == ""
    assert normalize.normalize_text("") == ""


def test_normalize_date_variants() -> None:
    assert normalize.normalize_date("2024") == "2024"
    assert normalize.normalize_date("2024-03") == "2024-03"
    assert normalize.normalize_date("2024-03-15") == "2024-03-15"
    assert normalize.normalize_date("20240315") == "2024-03-15"
    assert normalize.normalize_date("") is None
    assert normalize.normalize_date("不明") is None


def test_extract_year() -> None:
    assert normalize.extract_year("2024-03-15") == "2024"
    assert normalize.extract_year("20240315") == "2024"
    assert normalize.extract_year("令和6年(2024)") == "2024"
    assert normalize.extract_year("平成30年") is None
    assert normalize.extract_year(None) is None


def test_normalize_isbn_issn_doi() -> None:
    assert normalize.normalize_isbn("978-4-00-000000-0") == "9784000000000"
    assert normalize.normalize_isbn("4-00-000000-X") == "400000000x"
    assert normalize.normalize_issn("1234-5678") == "12345678"
    assert normalize.normalize_issn("1234-567x") == "1234567X"
    assert normalize.normalize_doi("https://doi.org/10.1000/ABC") == "10.1000/abc"
    assert normalize.normalize_doi("http://dx.doi.org/10.1/X") == "10.1/x"
    assert normalize.normalize_doi("") is None
