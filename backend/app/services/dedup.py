"""Дедупликация результатов кросс-поиска.

Работает в 3 прохода:
1. Точные дубли по (provider, id).
2. Дубли по международным идентификаторам: DOI, ISBN, ISSN, JPNO.
3. Нечёткие дубли: одинаковый нормализованный title + хотя бы один creator + год.

Каждый дубль сливается в первичную запись: объединяются идентификаторы,
создатели, предметы; в metadata пишется ``duplicate_of``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.domain.models import Record
from app.services import normalize

logger = logging.getLogger(__name__)


@dataclass
class DedupResult:
    records: list[Record]
    duplicates_removed: int
    duplicate_ids: list[str] = field(default_factory=list)
    merged_ids: list[str] = field(default_factory=list)


def deduplicate(
    records: list[Record],
    *,
    strict: bool = True,
) -> DedupResult:
    """Удаляет дубликаты из списка записей.

    Args:
        records: Список записей из всех провайдеров.
        strict: Если True — нечёткая дедупликация пропускается.
    """
    if not records:
        return DedupResult(records=[], duplicates_removed=0)

    duplicate_ids: list[str] = []

    # ── Проход 1: точные дубли по (provider, id) ──
    unique: list[Record] = []
    seen: set[str] = set()
    for record in records:
        key = f"{record.provider}:{record.id}"
        if key in seen:
            duplicate_ids.append(key)
            continue
        seen.add(key)
        unique.append(record)

    # ── Проход 2: дедупликация по идентификаторам ──
    id_map: dict[str, int] = {}  # normalized id → primary index
    groups: dict[int, list[Record]] = {}  # primary index → duplicates

    for idx, record in enumerate(unique):
        target: int | None = None
        for ident_key, ident_val in record.identifiers.items():
            normalized = _normalize_identifier(ident_key, ident_val)
            if normalized and normalized in id_map and id_map[normalized] != idx:
                target = id_map[normalized]
                break

        if target is None:
            for ident_key, ident_val in record.identifiers.items():
                normalized = _normalize_identifier(ident_key, ident_val)
                if normalized:
                    id_map.setdefault(normalized, idx)
            continue

        groups.setdefault(target, []).append(record)
        for ident_key, ident_val in record.identifiers.items():
            normalized = _normalize_identifier(ident_key, ident_val)
            if normalized:
                id_map.setdefault(normalized, target)
        duplicate_ids.append(f"id:{record.id}")

    # ── Проход 3: нечёткая дедупликация ──
    if not strict:
        _fuzzy_dedup(unique, groups, duplicate_ids)

    # ── Применяем объединения ──
    claimed_ids = {id(dup) for duplicates in groups.values() for dup in duplicates}

    final: list[Record] = []
    merged_ids: list[str] = []
    for idx, record in enumerate(unique):
        if id(record) in claimed_ids:
            merged_ids.append(record.id)
            continue
        merged = record
        for duplicate in groups.get(idx, []):
            merged = _merge_records(merged, duplicate)
        final.append(merged)

    return DedupResult(
        records=final,
        duplicates_removed=len(duplicate_ids),
        duplicate_ids=duplicate_ids,
        merged_ids=merged_ids,
    )


def _normalize_identifier(key: str, value: str | None) -> str | None:
    """Нормализует идентификатор для сравнения."""
    key_lower = key.lower().strip()
    value = value or ""

    if key_lower in ("doi", "doi_uri"):
        normalized = normalize.normalize_doi(value)
        return f"doi:{normalized}" if normalized else None
    if key_lower in ("isbn", "isbn10", "isbn13"):
        normalized = normalize.normalize_isbn(value)
        return f"isbn:{normalized}" if normalized else None
    if key_lower in ("issn", "issn_l"):
        normalized = normalize.normalize_issn(value)
        return f"issn:{normalized}" if normalized else None
    if key_lower in ("jpno", "ndlbib_id", "japanbib"):
        normalized = normalize.normalize_text(value)
        return f"jpno:{normalized}" if normalized else None

    return None


def _merge_records(primary: Record, secondary: Record) -> Record:
    """Объединяет две записи: primary + дополнительные данные из secondary."""
    merged = primary.model_copy()
    merged.identifiers = {**primary.identifiers, **secondary.identifiers}

    seen_creators: set[str] = set(primary.creators)
    for creator in secondary.creators:
        if creator not in seen_creators:
            merged.creators.append(creator)
            seen_creators.add(creator)

    seen_subjects: set[str] = set(primary.subjects)
    for subject in secondary.subjects:
        if subject not in seen_subjects:
            merged.subjects.append(subject)
            seen_subjects.add(subject)

    meta = dict(merged.metadata)
    previous = meta.get("duplicate_of")
    source = secondary.id
    meta["duplicate_of"] = f"{previous},{source}" if previous else source
    merged.metadata = meta
    return merged


def _fuzzy_dedup(
    records: list[Record],
    groups: dict[int, list[Record]],
    duplicate_ids: list[str],
) -> None:
    """Нечёткая дедупликация: title + creator + year.

    Для каждой пары записей с одинаковым нормализованным title и хотя бы
    одним общим создателем и совпадающим годом — объединяем.
    """
    claimed = {id(dup) for duplicates in groups.values() for dup in duplicates}

    for i in range(len(records)):
        ri = records[i]
        if id(ri) in claimed:
            continue
        title_i = _title_key(ri.title)
        creators_i = _creator_keys(ri.creators)
        year_i = normalize.extract_year(ri.issued)

        for j in range(i + 1, len(records)):
            rj = records[j]
            if id(rj) in claimed:
                continue
            if title_i != _title_key(rj.title):
                continue
            if not creators_i & _creator_keys(rj.creators):
                continue

            year_j = normalize.extract_year(rj.issued)
            if year_i and year_j and year_i != year_j:
                continue

            groups.setdefault(i, []).append(rj)
            claimed.add(id(rj))
            duplicate_ids.append(f"fuzzy:{ri.id}+{rj.id}")


def _title_key(title: str | None) -> str:
    """Ключ заголовка: без пробелов (японские заголовки пишутся слитно)."""
    return normalize.normalize_text(title).replace(" ", "")


def _creator_keys(creators: list[str]) -> set[str]:
    """Ключи создателей: регистронезависимо, без пробелов."""
    return {_title_key(creator).lower() for creator in creators if creator.strip()}
