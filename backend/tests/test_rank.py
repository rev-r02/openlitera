from app.domain.models import Record
from app.services.rank import rank


def make(
    record_id: str,
    title: str,
    *,
    creators: list[str] | None = None,
    subjects: list[str] | None = None,
    issued: str | None = None,
    description: str | None = None,
) -> Record:
    return Record(
        id=f"ndl_search:{record_id}",
        provider="ndl_search",
        title=title,
        creators=creators or [],
        subjects=subjects or [],
        issued=issued,
        description=description,
    )


def test_exact_title_match_is_first() -> None:
    records = [
        make("1", "Neko no hon"),
        make("2", "Inu no hon"),
        make("3", "Suzume"),
    ]
    ranked = rank(records, "neko no hon")

    assert ranked[0].id == "ndl_search:1"
    assert ranked[0].score == 1.0
    # Регистр не важен: обе формы получают максимальный score
    upper = rank([make("1", "NEKO NO HON")], "neko no hon")
    assert upper[0].score == 1.0


def test_all_query_words_in_title_scores_high() -> None:
    records = [
        make("1", "猫の本 全巻"),
        make("2", "犬の本"),
    ]
    ranked = rank(records, "猫 本")

    assert ranked[0].id == "ndl_search:1"
    assert ranked[0].score >= 0.85


def test_creator_match_beats_no_match() -> None:
    records = [
        make("1", "無関係", creators=["夏目漱石"]),
        make("2", "タイトル"),
    ]
    ranked = rank(records, "夏目漱石")

    assert ranked[0].id == "ndl_search:1"
    assert ranked[0].score == 0.2
    assert ranked[1].score == 0.05


def test_same_score_sorted_by_year_newest_first() -> None:
    records = [
        make("old", "こころ", issued="1906"),
        make("new", "こころ", issued="2001"),
        make("none", "こころ"),
    ]
    ranked = rank(records, " nonexistentquery")

    scores = {r.score for r in ranked}
    assert len(scores) == 1
    assert [r.id for r in ranked] == [
        "ndl_search:new",
        "ndl_search:old",
        "ndl_search:none",
    ]


def test_empty_query_keeps_order_and_clears_score() -> None:
    records = [make("1", "A"), make("2", "B")]
    ranked = rank(records, "")

    assert [r.id for r in ranked] == ["ndl_search:1", "ndl_search:2"]
    assert all(r.score is None for r in ranked)


def test_empty_records() -> None:
    assert rank([], "test") == []


def test_subject_and_description_matches() -> None:
    records = [
        make("1", "タイトル", subjects=["文学"]),
        make("2", "タイトル"),
        make("3", "タイトル", description="описание про 文学"),
    ]
    ranked = rank(records, "文学")

    scores = {r.id: r.score for r in ranked}
    assert scores["ndl_search:1"] == 0.15
    assert scores["ndl_search:3"] == 0.1
    assert scores["ndl_search:2"] == 0.05
