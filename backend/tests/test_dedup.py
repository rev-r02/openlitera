from app.domain.models import Record
from app.services.dedup import deduplicate


def make(
    provider: str,
    record_id: str,
    *,
    title: str = "Title",
    creators: list[str] | None = None,
    issued: str | None = None,
    identifiers: dict[str, str] | None = None,
) -> Record:
    return Record(
        id=f"{provider}:{record_id}",
        provider=provider,
        title=title,
        creators=creators or [],
        issued=issued,
        identifiers=identifiers or {},
    )


def test_removes_exact_duplicates_by_provider_and_id() -> None:
    records = [make("ndl_search", "1"), make("ndl_search", "1"), make("kokkai", "2")]
    result = deduplicate(records)

    assert len(result.records) == 2
    assert result.duplicates_removed == 1
    assert {r.id for r in result.records} == {"ndl_search:1", "kokkai:2"}


def test_removes_duplicates_by_isbn_and_merges_identifiers() -> None:
    a = make("ndl_search", "a", title="猫の本", identifiers={"isbn": "978-4-00-000000-0"})
    b = make("crd", "b", title="猫の本 (CRD)", identifiers={"isbn": "9784000000000"})
    result = deduplicate([a, b])

    assert len(result.records) == 1
    assert result.duplicates_removed == 1
    merged = result.records[0]
    # Идентификаторы объединены
    assert "isbn" in merged.identifiers
    # В metadata помечен источник-дубль
    assert merged.metadata.get("duplicate_of") == "crd:b"


def test_doi_case_insensitive_match() -> None:
    a = make("ndl_search", "a", identifiers={"doi": "10.1000/ABC"})
    b = make("crd", "b", identifiers={"doi": "https://doi.org/10.1000/abc"})
    result = deduplicate([a, b])

    assert len(result.records) == 1
    assert result.duplicates_removed == 1


def test_records_without_identifiers_are_kept() -> None:
    records = [make("ndl_search", "a"), make("kokkai", "b"), make("crd", "c")]
    result = deduplicate(records)

    assert len(result.records) == 3
    assert result.duplicates_removed == 0


def test_fuzzy_dedup_merges_same_title_creator_year() -> None:
    a = make("ndl_search", "a", title="  こころ ", creators=["夏目漱石"], issued="1906")
    b = make("kokkai", "b", title="こころ", creators=["夏目 漱石"], issued="1906-01")
    result = deduplicate([a, b], strict=False)

    assert len(result.records) == 1
    assert result.duplicates_removed == 1


def test_fuzzy_dedup_keeps_different_year() -> None:
    a = make("ndl_search", "a", title="こころ", creators=["夏目漱石"], issued="1906")
    b = make("crd", "b", title="こころ", creators=["夏目漱石"], issued="2001")
    result = deduplicate([a, b], strict=False)

    assert len(result.records) == 2


def test_strict_mode_skips_fuzzy_pass() -> None:
    a = make("ndl_search", "a", title="こころ", creators=["夏目漱石"], issued="1906")
    b = make("kokkai", "b", title="こころ", creators=["夏目漱石"], issued="1906")
    result = deduplicate([a, b], strict=True)

    assert len(result.records) == 2
    assert result.duplicates_removed == 0


def test_empty_input() -> None:
    result = deduplicate([])
    assert result.records == []
    assert result.duplicates_removed == 0
