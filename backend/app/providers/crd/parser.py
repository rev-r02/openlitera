"""Parser for CRD (レファレンス協同データベース) API responses.

All four types (reference, manual, collection, profile) share one
``<result_set>`` envelope. Parsing is synchronous and CPU-bound;
providers dispatch it to the shared thread pool.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from lxml import etree

from app.core.errors import ParseError
from app.domain.models import Availability, FacetValue, Holding, Record

_REF_KEYS = ("question", "answer", "reg-id", "crt-date", "solution", "keyword",
             "res-type", "con-type", "ans-proc", "note", "ptn-type")
_MANUAL_KEYS = ("theme", "guide", "reg-id", "crt-date", "completion", "keyword",
                "note")
_COLL_KEYS = ("col-name", "pro-key", "reg-id", "outline", "keyword", "catalog",
              "literature", "number", "continue", "note")
_PROFILE_KEYS = ("lib-type", "lib-name", "abbr", "pro-key", "zip-code",
                 "add-pref", "add-city", "add-street", "tel1", "e-mail",
                 "lib-url", "open-info", "restriction", "outline", "feature",
                 "notes", "access", "isil")

_MAX_DESCRIPTION = 280


@dataclass(slots=True)
class CrdPage:
    total: int = 0
    start: int = 1
    returned: int = 0
    records: list[Record] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def parse_response(payload: bytes, *, provider_id: str) -> CrdPage:
    """Parse a CRD ``<result_set>`` in XML."""

    try:
        root = etree.fromstring(payload)
    except etree.XMLSyntaxError as exc:
        raise ParseError(provider_id, f"invalid XML: {exc}") from exc

    results_cd = _as_int(root.findtext("results_cd"))
    if results_cd == 1:
        errors: list[str] = []
        for item in root.findall(".//err_list/err_item"):
            code = (item.findtext("err_code") or "").strip()
            msg = (item.findtext("err_msg") or "").strip()
            errors.append(f"CRD {code}: {msg}")
        raise ParseError(provider_id, "; ".join(errors))

    page = CrdPage()
    page.total = _as_int(root.findtext("hit_num"))
    page.start = _as_int(root.findtext("results_get_position"), default=1)
    page.returned = _as_int(root.findtext("results_num"))

    for res_node in root.findall("result"):
        for child in res_node:
            if child.tag == "reference":
                page.records.append(_ref_to_record(child, provider_id))
            elif child.tag == "manual":
                page.records.append(_manual_to_record(child, provider_id))
            elif child.tag == "collection":
                page.records.append(_coll_to_record(child, provider_id))
            elif child.tag == "profile":
                page.records.append(_profile_to_record(child, provider_id))

    return page


# ------------------------------------------------------------------- reference


def _ref_to_record(node: etree._Element, provider_id: str) -> Record:
    question = _text(node.findtext("question"))
    answer = _text(node.findtext("answer"))
    crt_date = _text(node.findtext("crt-date"))
    url = _text(node.findtext("url"))
    sys_node = node.find("system")
    lib_id = _text(sys_node.findtext("lib-id")) if sys_node is not None else None
    lib_name = _text(sys_node.findtext("lib-name")) if sys_node is not None else None
    sys_id = _text(sys_node.findtext("sys-id")) if sys_node is not None else None
    reg_id = _text(node.findtext("reg-id"))

    title = question or f"CRD case {reg_id or sys_id or '?'}"
    if lib_name:
        title = f"{title} — {lib_name}"

    keywords = [kw.text for kw in node.findall("keyword") if kw.text]
    ndcs = [cls.text for cls in node.findall("class") if cls.text]
    bibls: list[str] = []
    for b in node.findall("bibl"):
        desc = _text(b.findtext("bibl-desc"))
        note = _text(b.findtext("bibl-note"))
        if note:
            bibls.append(f"{desc} {note}".strip())
        elif desc:
            bibls.append(desc)

    return Record(
        id=reg_id or sys_id or question or f"crd-{id(node)}",
        provider=provider_id,
        record_type="reference_case",
        title=title,
        issued=crt_date and _fmt_date(crt_date),
        language="ja",
        subjects=ndcs + keywords,
        description=_snippet(answer),
        identifiers={
            "reg-id": reg_id or "",
            "sys-id": sys_id or "",
            "lib-id": lib_id or "",
            "solution": _text(node.findtext("solution")) or "",
            "res-type": _text(node.findtext("res-type")) or "",
            "con-type": _text(node.findtext("con-type")) or "",
        },
        availability=Availability.ONLINE,
        source_url=url,
        metadata={
            "library": lib_name or "",
            "library_id": lib_id or "",
            "ans_proc": _text(node.findtext("ans-proc")) or "",
            "note": _text(node.findtext("note")) or "",
            "ptn_type": _text(node.findtext("ptn-type")) or "",
            "bibl": "; ".join(bibls),
            "keywords": ", ".join(keywords),
        },
        raw=None,
    )


# ------------------------------------------------------------------- manual


def _manual_to_record(node: etree._Element, provider_id: str) -> Record:
    theme = _text(node.findtext("theme"))
    guide = _text(node.findtext("guide"))
    crt_date = _text(node.findtext("crt-date"))
    completion = _text(node.findtext("completion"))
    url = _text(node.findtext("url"))
    sys_node = node.find("system")
    lib_name = _text(sys_node.findtext("lib-name")) if sys_node is not None else None
    reg_id = _text(node.findtext("reg-id"))
    sys_id = _text(sys_node.findtext("sys-id")) if sys_node is not None else None

    title = theme or f"Manual {reg_id or sys_id or '?'}"
    if lib_name:
        title = f"{title} — {lib_name}"

    keywords = [kw.text for kw in node.findall("keyword") if kw.text]
    ndcs = [cls.text for cls in node.findall("class") if cls.text]
    bibls: list[str] = []
    for b in node.findall("bibl"):
        desc = _text(b.findtext("bibl-desc"))
        note = _text(b.findtext("bibl-note"))
        if note:
            bibls.append(f"{desc} {note}".strip())
        elif desc:
            bibls.append(desc)

    return Record(
        id=reg_id or sys_id or theme or f"crd-man-{id(node)}",
        provider=provider_id,
        record_type="research_guide",
        title=title,
        issued=crt_date and _fmt_date(crt_date),
        language="ja",
        subjects=ndcs + keywords,
        description=_snippet(guide),
        identifiers={
            "reg-id": reg_id or "",
            "sys-id": sys_id or "",
            "completion": completion or "",
        },
        availability=Availability.ONLINE,
        source_url=url,
        metadata={
            "library": lib_name or "",
            "bibl": "; ".join(bibls),
            "keywords": ", ".join(keywords),
            "note": _text(node.findtext("note")) or "",
        },
        raw=None,
    )


# ------------------------------------------------------------------- collection


def _coll_to_record(node: etree._Element, provider_id: str) -> Record:
    col_name = _text(node.findtext("col-name"))
    outline = _text(node.findtext("outline"))
    url = _text(node.findtext("url"))
    sys_node = node.find("system")
    lib_name = _text(sys_node.findtext("lib-name")) if sys_node is not None else None
    reg_id = _text(node.findtext("reg-id"))
    sys_id = _text(sys_node.findtext("sys-id")) if sys_node is not None else None
    pro_key = _text(node.findtext("pro-key"))
    catalog = _text(node.findtext("catalog"))
    literature = _text(node.findtext("literature"))
    number = _text(node.findtext("number"))
    continue_val = _text(node.findtext("continue"))

    title = col_name or f"Collection {reg_id or sys_id or '?'}"
    if lib_name:
        title = f"{title} — {lib_name}"

    keywords = [kw.text for kw in node.findall("keyword") if kw.text]
    ndcs = [cls.text for cls in node.findall("class") if cls.text]

    return Record(
        id=reg_id or sys_id or col_name or f"crd-col-{id(node)}",
        provider=provider_id,
        record_type="special_collection",
        title=title,
        language="ja",
        subjects=ndcs + keywords,
        description=_snippet(outline),
        identifiers={
            "reg-id": reg_id or "",
            "sys-id": sys_id or "",
            "pro-key": pro_key or "",
            "catalog": catalog or "",
            "literature": literature or "",
            "number": number or "",
            "continue": continue_val or "",
        },
        availability=Availability.ONLINE,
        source_url=url,
        metadata={
            "library": lib_name or "",
            "keywords": ", ".join(keywords),
            "note": _text(node.findtext("note")) or "",
        },
        raw=None,
    )


# ------------------------------------------------------------------- profile


def _profile_to_record(node: etree._Element, provider_id: str) -> Record:
    lib_name = _text(node.findtext("lib-name")) or "Library"
    url = _text(node.findtext("url"))
    sys_node = node.find("system")
    reg_id = _text(sys_node.findtext("reg-id")) if sys_node is not None else None
    sys_id = _text(sys_node.findtext("sys-id")) if sys_node is not None else None
    pro_key = _text(node.findtext("pro-key"))
    lib_type = _text(node.findtext("lib-type"))
    abbr = _text(node.findtext("abbr"))
    address = _text(node.findtext("add-street"))
    city = _text(node.findtext("add-city"))
    pref = _text(node.findtext("add-pref"))
    tel = _text(node.findtext("tel1"))
    email = _text(node.findtext("e-mail"))
    lib_url = _text(node.findtext("lib-url"))
    open_info = _text(node.findtext("open-info"))
    restriction = _text(node.findtext("restriction"))
    outline = _text(node.findtext("outline"))
    feature = _text(node.findtext("feature"))
    notes = _text(node.findtext("notes"))
    access = _text(node.findtext("access"))
    isil = _text(node.findtext("isil"))

    addr_parts = [p for p in (pref, city, address) if p]
    full_addr = " ".join(addr_parts) if addr_parts else None

    return Record(
        id=lib_name or f"crd-pro-{id(node)}",
        provider=provider_id,
        record_type="library_profile",
        title=lib_name,
        language="ja",
        description=_snippet(outline),
        identifiers={
            "lib-type": lib_type or "",
            "pro-key": pro_key or "",
            "isil": isil or "",
            "sys-id": sys_id or "",
        },
        availability=Availability.ONLINE,
        source_url=url,
        metadata={
            "abbr": abbr or "",
            "address": full_addr or "",
            "tel": tel or "",
            "email": email or "",
            "lib_url": lib_url or "",
            "open_info": open_info or "",
            "restriction": restriction or "",
            "feature": feature or "",
            "notes": notes or "",
            "access": access or "",
            "isil": isil or "",
        },
        raw=None,
    )


# ------------------------------------------------------------------- helpers


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value.strip() or None
    return None


def _as_int(value: Any, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _snippet(text: str | None, limit: int = _MAX_DESCRIPTION) -> str | None:
    if not text:
        return None
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[:limit].rstrip() + "…"


def _fmt_date(raw: str) -> str:
    """YYYYMMDD → YYYY-MM-DD."""
    if len(raw) == 8 and raw.isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    return raw
