from app.domain.models import SearchQuery
from app.providers.ndl_search.sru import build_cql, build_params, escape_cql


def test_escape_cql() -> None:
    assert escape_cql('foo "bar" baz') == 'foo \\"bar\\" baz'
    assert escape_cql("back\\slash") == "back\\\\slash"


def test_build_cql_combines_query_and_filters() -> None:
    query = SearchQuery(
        q="桜",
        filters={"ndc": ["913"], "dpid": ["R100000002"], "unknown": ["x"]},
    )
    assert build_cql(query) == 'anywhere="桜" and ndc="913" and dpid="R100000002"'


def test_build_cql_empty() -> None:
    assert build_cql(SearchQuery()) == ""


def test_build_cql_material_type_uses_mediatype() -> None:
    """NDL SRU ждёт ``mediatype``; ``materialType`` даёт illegal query syntax."""

    query = SearchQuery(q="桜", filters={"material_type": ["books"]})
    assert build_cql(query) == 'anywhere="桜" and mediatype="books"'


def test_build_params_pagination() -> None:
    params = build_params(SearchQuery(q="猫", page=3, page_size=25, sort="issued desc"))

    assert params["startRecord"] == 51
    assert params["maximumRecords"] == 25
    assert params["query"] == 'anywhere="猫"'
    assert params["sortBy"] == "issued desc"
    assert params["recordSchema"] == "dcndl"


def test_build_params_caps_page_size() -> None:
    params = build_params(SearchQuery(q="猫", page_size=100), max_page_size=500)
    assert params["maximumRecords"] == 100
