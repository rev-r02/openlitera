from app.domain.models import SearchQuery
from app.providers.ndl_search.sru import build_params


def test_page_beyond_limit_returns_zero_page_size() -> None:
    query = SearchQuery(q="test", page=26, page_size=20)
    params = build_params(query, max_page_size=500, max_records=500)
    assert params["maximumRecords"] == 0


def test_last_valid_page_clamps() -> None:
    query = SearchQuery(q="test", page=25, page_size=20)
    params = build_params(query, max_page_size=500, max_records=500)
    assert params["startRecord"] == 481
    assert params["maximumRecords"] == 20


def test_last_page_clamps_to_remainder() -> None:
    query = SearchQuery(q="test", page=9, page_size=60)
    params = build_params(query, max_page_size=500, max_records=500)
    assert params["startRecord"] == 481
    assert params["maximumRecords"] == 20


def test_default_no_max_records() -> None:
    query = SearchQuery(q="test", page=1, page_size=50)
    params = build_params(query, max_page_size=500)
    assert params["maximumRecords"] == 50
    assert params["startRecord"] == 1
