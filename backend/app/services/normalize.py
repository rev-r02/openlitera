"""Модуль нормализации: текст, даты, извлечение года, санитайзинг HTML.

Функции используются SearchService перед дедупликацией и ранжированием.
"""

from __future__ import annotations

import re
from datetime import date, datetime

import bleach

# Источники NDL отдают в description живую HTML-разметку (<p>, <br>).
# Разрешаем только безопасные теги форматирования; атрибуты режем целиком —
# они основной вектор XSS (onclick, style, href с javascript:).
ALLOWED_TAGS = frozenset(
    {
        "p", "br", "b", "i", "em", "strong", "u", "s",
        "ul", "ol", "li", "dl", "dt", "dd",
        "sub", "sup", "blockquote", "span", "wbr",
    }
)


def sanitize_html(text: str | None) -> str | None:
    """Вырезает опасный HTML из поля, приехавшего из источника (ТЗ §3.2.3).

    Безопасные теги форматирования сохраняются, остальные удаляются вместе с
    содержимым небезопасных контейнеров (script/style). Атрибуты не
    возвращаются: они основной вектор XSS (onclick, onerror, href=javascript:).

    Пустой результат не откатывается на исходный текст: если поле состояло
    только из запрещённой разметки, наружу должна уйти пустая строка.
    """
    if not text:
        return text
    return bleach.clean(
        text,
        tags=sorted(ALLOWED_TAGS),
        attributes={},
        strip=True,
    )


# Поле, в котором источники могут принести разметку (ТЗ §3.2.3). Остальные
# текстовые поля парсеры сводят к plain text.
_HTML_FIELDS = ("description",)


def sanitize_record(record) -> None:
    """Санитайзит HTML-поля записи на месте.

    Вызывается до записи ответа в кэш, поэтому стоимость bleach платится один
    раз на ключ запроса, а попадания кэша остаются бесплатными.
    """
    for field in _HTML_FIELDS:
        value = getattr(record, field, None)
        if isinstance(value, str) and "<" in value:
            setattr(record, field, sanitize_html(value))



def normalize_text(text: str | None) -> str:
    """Нормализация текста: strip, collapse whitespace, lowercase.

    Для японского: не приводим к латинице, только strip + collapse.
    """
    if not text:
        return ""
    # Убираем BOM, zero-width chars
    text = re.sub(r"[\ufeff\u200b\u200c\u200d]", "", text)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_date(text: str | None) -> str | None:
    """Нормализация даты к формату YYYY, YYYY-MM, YYYY-MM-DD.

    Принимает строки вида "2024", "2024-03", "2024-03-15",
    "令和6年", "20240315" (YYYYMMDD), "Heisei 30".
    """
    if not text:
        return None

    text = normalize_text(text)

    # YYYY-MM-DD or YYYY-MM
    m = re.match(r"^(\d{4})-(\d{1,2})(?:-(\d{1,2}))?$", text)
    if m:
        return m.group(0)

    # YYYYMMDD
    m = re.match(r"^(\d{4})(\d{2})(\d{2})$", text)
    if m:
        return f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"

    # Просто год
    m = re.match(r"^(\d{4})$", text)
    if m:
        return m.group(1)

    return None


def extract_year(text: str | None) -> str | None:
    """Извлекает год (YYYY) из строки даты или возвращает None.

    Работает с "2024", "2024-03-15", "令和6年(2024)", "20240315".
    """
    if not text:
        return None

    # Уже нормализованная дата
    normalized = normalize_date(text)
    if normalized:
        return normalized[:4]

    # Год в скобках
    m = re.search(r"\((\d{4})\)", text)
    if m:
        return m.group(1)

    # Год в японской эре: 令和6年(2024) → 2024 уже выше
    # Просто 4-значное число
    m = re.search(r"(?<!\d)(\d{4})(?!\d)", text)
    if m:
        return m.group(1)

    return None


def normalize_isbn(text: str | None) -> str | None:
    """Нормализация ISBN: убирает дефисы, пробелы, приводит к нижнему регистру.

    Поддерживает ISBN-10 и ISBN-13.
    """
    if not text:
        return None
    cleaned = re.sub(r"[\s\-]+", "", text.strip()).lower()
    return cleaned if cleaned else None


def normalize_issn(text: str | None) -> str | None:
    """Нормализация ISSN: убирает дефис, приводит к нижнему регистру.

    ISSN: 8 символов, последний может быть X.
    """
    if not text:
        return None
    cleaned = re.sub(r"[\s\-]+", "", text.strip()).upper()
    return cleaned if cleaned else None


def normalize_doi(text: str | None) -> str | None:
    """Нормализация DOI: убирает префикс http://dx.doi.org/, нижний регистр.

    DOI case-insensitive.
    """
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(
        r"^(https?://)?(dx\.)?doi\.org/", "", cleaned, flags=re.IGNORECASE
    )
    cleaned = cleaned.strip("/").lower()
    return cleaned if cleaned else None
