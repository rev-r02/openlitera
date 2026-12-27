"""Ранжирование результатов кросс-поиска.

Сортирует записи по:
1. Точное совпадение title == query
2. Все слова query найдены как подстроки в title
3. Частичное совпадение слов (латиница, пробелы)
4. Query содержится в title
5. Title содержится в query
6. Совпадение в creators
7. Совпадение в subjects
8. Совпадение в description
9. По дате (новые первыми) при одинаковом score
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.models import Record
from app.services import normalize


def rank(records: list[Record], query: str) -> list[Record]:
    """Сортирует записи по релевантности.

    Args:
        records: Список записей для сортировки.
        query: Поисковый запрос.

    Returns:
        Отсортированный список записей с установленным score.
    """
    if not records or not query.strip():
        for r in records:
            r.score = None
        return records

    query_lower = query.lower().strip()
    query_words = set(query_lower.split())

    scored: list[_Scored] = []
    for record in records:
        score = _compute_score(record, query_lower, query_words)
        scored.append(_Scored(record, score))

    # Сортировка: по score (убывание), затем по году (новые первыми)
    scored.sort(key=lambda s: (_year_sort_key(s.record), -s.score))

    for s in scored:
        s.record.score = round(s.score, 4)

    return [s.record for s in scored]


@dataclass
class _Scored:
    record: Record
    score: float


def _year_sort_key(record: Record) -> int:
    """Порядок по году: новые первыми (отрицательный год), None в конец."""
    year = normalize.extract_year(record.issued)
    if year:
        try:
            return -int(year)
        except ValueError:
            return 0
    return 0


def _compute_score(
    record: Record,
    query_lower: str,
    query_words: set[str],
) -> float:
    """Вычисляет score записи для данного query."""
    title = normalize.normalize_text(record.title).lower()
    title_words = set(title.split()) if title else set()

    # 1. Точное совпадение title == query
    if title == query_lower:
        return 1.0

    # 2. Все слова query найдены как подстроки в title (работает для японского)
    if query_lower and query_lower in title:
        return 0.9

    # 3. Каждое слово query найдено в title по отдельности (CJK-friendly)
    if query_words and all(word in title for word in query_words):
        return 0.85

    # 4. Частичное совпадение слов (латиница, пробелы)
    if query_words and title_words:
        overlap = len(query_words & title_words)
        precision = overlap / len(query_words)
        recall = overlap / len(title_words)
        if precision + recall > 0:
            return 2 * precision * recall / (precision + recall)

    # 5. Query содержит title
    if title and title in query_lower:
        return 0.4

    # 6. Совпадение в creators
    for creator in record.creators:
        if query_lower in normalize.normalize_text(creator).lower():
            return 0.2

    # 7. Совпадение в subjects
    for subject in record.subjects:
        if query_lower in normalize.normalize_text(subject).lower():
            return 0.15

    # 8. Совпадение в description
    desc = normalize.normalize_text(record.description).lower()
    if desc and query_lower in desc:
        return 0.1

    return 0.05  # baseline
