"""Генерация библиографических цитат из нормализованных записей.

Поддерживаемые стили: APA 7, MLA 9, Chicago 17, SIST 02 (японский стандарт).
Данные могут быть неполными — стиль деградирует мягко, без исключений.
"""

from __future__ import annotations

import re

from app.domain.models import Record

STYLES = ("apa", "mla", "chicago", "sist02")


def cite(record: Record, style: str = "apa") -> str:
    """Возвращает цитату записи в выбранном стиле.

    Args:
        record: Нормализованная запись.
        style: Один из STYLES.

    Raises:
        ValueError: Если стиль неизвестен.
    """
    style = (style or "apa").lower().strip()
    if style not in STYLES:
        raise ValueError(f"Unknown citation style: {style}")

    return {
        "apa": _apa,
        "mla": _mla,
        "chicago": _chicago,
        "sist02": _sist02,
    }[style](record)


# ── Вспомогательные ──


def _year(record: Record) -> str:
    """Год публикации или 'n.d.'."""
    issued = (record.issued or "").strip()
    if not issued:
        return "n.d."
    match = re.match(r"^(\d{4})", issued)
    return match.group(1) if match else issued


def _creators(record: Record) -> list[str]:
    return [c.strip() for c in record.creators if c and c.strip()]


def _first_creator(record: Record) -> str:
    creators = _creators(record)
    return creators[0] if creators else ""


def _join_creators(record: Record) -> str:
    """Все авторы через запятую."""
    return ", ".join(_creators(record))


def _title(record: Record) -> str:
    return (record.title or "").strip().rstrip(".")


def _publisher(record: Record) -> str:
    return (record.publisher or "").strip().rstrip(".")


def _url(record: Record) -> str:
    return (record.source_url or "").strip()


def _join_nonempty(parts: list[str], sep: str = ". ") -> str:
    """Склеивает непустые части с точкой-разделителем, без дублей точек."""
    cleaned = [part.strip().rstrip(".") for part in parts if part and part.strip()]
    return sep.join(cleaned)


def _append_period(text: str) -> str:
    """Добавляет точку в конце, если её нет."""
    text = text.strip()
    if not text:
        return text
    return text if text.endswith((".", "!", "?")) else f"{text}."


# ── APA 7 ──


def _apa(record: Record) -> str:
    """APA 7: Автор. (Год). Название. Издатель. URL"""
    authors = _join_creators(record)
    year = _year(record)
    title = _title(record)
    publisher = _publisher(record)
    url = _url(record)

    # Для речевых записей APA использует формат: Speaker. (Date). Title [Speech].
    if record.record_type in ("parliament_speech", "imperial_speech"):
        date = record.issued or "n.d."
        body = _join_nonempty([authors, f"({date})", title, url])
        return _append_period(body)

    parts = []
    if authors:
        parts.append(f"{authors}.")
    parts.append(f"({year}).")
    parts.append(f"{title}.")
    if publisher:
        parts.append(f"{publisher}.")
    if url:
        parts.append(url)
    return _append_period(" ".join(parts))


# ── MLA 9 ──


def _mla(record: Record) -> str:
    """MLA 9: Автор. «Название». Издатель, Год. URL"""
    authors = _join_creators(record)
    title = _title(record)
    publisher = _publisher(record)
    year = _year(record)
    url = _url(record)

    parts = []
    if authors:
        parts.append(f"{authors}.")
    parts.append(f"«{title}».")
    tail = []
    if publisher:
        tail.append(publisher)
    if year != "n.d.":
        tail.append(year)
    if tail:
        parts.append(", ".join(tail) + ".")
    if url:
        parts.append(url)
    return _append_period(" ".join(parts))


# ── Chicago 17 (notes-bibliography) ──


def _chicago(record: Record) -> str:
    """Chicago: Автор. Название. Место: Издатель, Год. URL"""
    authors = _join_creators(record)
    title = _title(record)
    publisher = _publisher(record)
    year = _year(record)
    url = _url(record)

    parts = []
    if authors:
        parts.append(f"{authors}.")
    parts.append(f"{title}.")
    tail = []
    if publisher:
        tail.append(publisher)
    if year != "n.d.":
        tail.append(year)
    if tail:
        parts.append(", ".join(tail) + ".")
    if url:
        parts.append(url)
    return _append_period(" ".join(parts))


# ── SIST 02 (японский стандарт) ──


def _sist02(record: Record) -> str:
    """SIST 02: 著者. タイトル. 出版者, 年. URL"""
    authors = _join_creators(record)
    title = _title(record)
    publisher = _publisher(record)
    year = _year(record)
    url = _url(record)

    parts = []
    if authors:
        parts.append(f"{authors}.")
    parts.append(f"{title}.")
    tail = []
    if publisher:
        tail.append(publisher)
    if year != "n.d.":
        tail.append(year)
    if tail:
        parts.append(", ".join(tail) + ".")
    if url:
        parts.append(url)
    return _append_period(" ".join(parts))
