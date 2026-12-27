"""Parser for NDL Search SRU responses carrying DC-NDL (RDF) records.

Parsing is synchronous and CPU-bound on purpose: it is dispatched to a thread
pool by the provider, which keeps the event loop free.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from lxml import etree

from app.core.errors import ParseError
from app.domain.models import Availability, FacetValue, Holding, Record

NS = {
    "srw": "http://www.loc.gov/zing/srw/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "dcndl": "http://ndl.go.jp/dcndl/terms/",
    "foaf": "http://xmlns.com/foaf/0.1/",
}

_NDL_LIBRARY_CODE = "0000"
_DIGITAL_COLLECTION = "dl.ndl.go.jp"
_DIAGNOSTIC_NS = "{http://www.loc.gov/zing/srw/diagnostic/}"


def qname(tag: str) -> str:
    prefix, local = tag.split(":", 1)
    return f"{{{NS[prefix]}}}{local}"


@dataclass(slots=True)
class SruPage:
    total: int = 0
    next_record_position: int | None = None
    records: list[Record] = field(default_factory=list)
    facets: dict[str, list[FacetValue]] = field(default_factory=dict)
    diagnostics: list[str] = field(default_factory=list)


def _text(node: etree._Element | None) -> str | None:
    if node is None or node.text is None:
        return None
    value = node.text.strip()
    return value or None


def _agent_names(node: etree._Element, tag: str) -> list[str]:
    """Collect ``foaf:name`` values or plain text for a repeating element."""

    names: list[str] = []
    for element in node.findall(qname(tag)):
        direct = _text(element)
        if direct:
            names.append(direct)
        for name in element.iter(qname("foaf:name")):
            value = _text(name)
            if value:
                names.append(value)
    return _dedupe(names)


def _identifiers(node: etree._Element) -> dict[str, str]:
    identifiers: dict[str, str] = {}
    for element in node.iter(qname("dcterms:identifier")):
        value = _text(element)
        if not value:
            continue
        datatype = element.get(qname("rdf:datatype"), "")
        kind = datatype.rsplit("/", 1)[-1] if datatype else "other"
        identifiers.setdefault(kind, value)
    return identifiers


def _subjects(node: etree._Element) -> list[str]:
    subjects: list[str] = []
    for element in node.findall(qname("dc:subject")):
        value = _text(element) or _text(element.find(qname("rdf:value")))
        if value:
            subjects.append(value)
    for element in node.findall(qname("dcterms:subject")):
        label = element.get(qname("rdfs:label"))
        resource = element.get(qname("rdf:resource"), "")
        value = label or (resource.rsplit("/", 1)[-1] if resource else None)
        if value:
            subjects.append(value)
    return _dedupe(subjects)


def _holdings(root: etree._Element) -> list[Holding]:
    holdings: list[Holding] = []
    for item in root.iter(qname("dcndl:Item")):
        library: str | None = None
        library_code: str | None = None
        call_number: str | None = None
        agent = item.find(f"{qname('dcndl:holdingAgent')}/{qname('foaf:Agent')}")
        if agent is not None:
            library = _text(agent.find(qname("foaf:name")))
            for identifier in agent.findall(qname("dcterms:identifier")):
                if identifier.get(qname("rdf:datatype"), "").endswith("NDLLibCode"):
                    library_code = _text(identifier)
        call_number = _text(item.find(qname("dcndl:callNumber")))
        if library or library_code or call_number:
            holdings.append(
                Holding(
                    library=library or "Неизвестная библиотека",
                    library_code=library_code,
                    call_number=call_number,
                )
            )
    return holdings


def _availability(root: etree._Element, holdings: list[Holding]) -> Availability:
    resources = [element.get(qname("rdf:resource"), "") for element in root.iter(qname("rdfs:seeAlso"))]
    resources += [element.get(qname("rdf:about"), "") for element in root.iter()]
    if any(_DIGITAL_COLLECTION in resource for resource in resources):
        return Availability.ONLINE
    if any(holding.library_code == _NDL_LIBRARY_CODE for holding in holdings):
        return Availability.NDL
    if holdings:
        return Availability.LIBRARIES
    return Availability.UNKNOWN


def _record_from_rdf(payload: etree._Element, provider_id: str) -> Record | None:
    node = payload.find(f".//{qname('dcndl:BibResource')}")
    if node is None:
        node = payload.find(f".//{qname('dcndl:BibAdminResource')}")
    if node is None:
        return None

    root = payload
    source_url = node.get(qname("rdf:about"))
    identifiers = _identifiers(node)

    title = _text(node.find(qname("dcterms:title"))) or _text(node.find(qname("dc:title")))
    if not title:
        title_node = node.find(qname("dc:title"))
        if title_node is not None:
            title = _text(title_node.find(f"{qname('rdf:Description')}/{qname('rdf:value')}"))
    transcription_node = node.find(
        f"{qname('dc:title')}/{qname('rdf:Description')}/{qname('dcndl:transcription')}"
    )
    if transcription_node is None:
        transcription_node = node.find(f"{qname('dcterms:title')}/{qname('dcndl:transcription')}")

    material_type = None
    for element in node.findall(qname("dcndl:materialType")):
        material_type = element.get(qname("rdfs:label")) or element.get(
            qname("rdf:resource"), ""
        ).rsplit("/", 1)[-1]
        if material_type:
            break

    description = _text(node.find(qname("dcterms:abstract"))) or _text(node.find(qname("dc:description")))

    thumbnail = node.find(qname("foaf:thumbnail"))
    if thumbnail is None:
        thumbnail = root.find(f".//{qname('foaf:thumbnail')}")

    holdings = _holdings(root)
    dpid = None
    if source_url:
        dpid = source_url.split("/books/", 1)[-1].split("#", 1)[0]
    record_id = identifiers.get("NDLBibID") or dpid
    if not record_id or not title:
        return None

    clean_source_url = source_url.split("#", 1)[0] if source_url else None

    return Record(
        id=f"{provider_id}:{record_id}",
        provider=provider_id,
        title=title,
        title_transcription=_text(transcription_node),
        creators=_agent_names(node, "dcterms:creator") or _agent_names(node, "dc:creator"),
        publisher=(_agent_names(node, "dcterms:publisher") or [None])[0],
        issued=_text(node.find(qname("dcterms:issued"))) or _text(node.find(qname("dcterms:date"))),
        language=_text(node.find(qname("dcterms:language"))),
        subjects=_subjects(node),
        material_type=material_type,
        description=description,
        identifiers=identifiers,
        holdings=holdings,
        availability=_availability(root, holdings),
        source_url=clean_source_url,
        thumbnail_url=thumbnail.get(qname("rdf:resource")) if thumbnail is not None else None,
    )


def _parse_facets(extra: etree._Element | None) -> dict[str, list[FacetValue]]:
    if extra is None:
        return {}

    container = extra
    if len(extra) == 0 and (extra.text or "").strip():
        try:
            container = etree.fromstring(extra.text.strip().encode("utf-8"))
        except etree.XMLSyntaxError:
            return {}

    facets: dict[str, list[FacetValue]] = {}
    groups = list(container) if container.tag.rsplit("}", 1)[-1] == "facets" else [container]
    for group in groups:
        name = group.get("name") or group.tag.rsplit("}", 1)[-1]
        values: list[FacetValue] = []
        for entry in group:
            value = entry.get("name") or _text(entry)
            if value is None:
                continue
            try:
                count = int((_text(entry) or "0").strip())
            except ValueError:
                count = 0
            values.append(FacetValue(value=value, label=value, count=count))
        if values:
            facets[name] = values
    return facets


def parse_sru_response(payload: bytes, provider_id: str) -> SruPage:
    """Turn a raw SRU XML document into normalised records and facets."""

    try:
        root = etree.fromstring(payload)
    except etree.XMLSyntaxError as exc:
        raise ParseError(provider_id, f"invalid SRU payload: {exc}") from exc

    message = root.find(f".//{_DIAGNOSTIC_NS}message")
    if message is not None:
        raise ParseError(provider_id, _text(message) or "SRU diagnostic")

    total_raw = root.findtext(qname("srw:numberOfRecords"), "0")
    try:
        total = int(total_raw.strip())
    except (AttributeError, ValueError):
        total = 0

    page = SruPage(total=total)
    next_position = root.findtext(qname("srw:nextRecordPosition"))
    if next_position:
        try:
            page.next_record_position = int(next_position.strip())
        except ValueError:
            pass

    diagnostics: list[str] = []
    for record_data in root.iter(qname("srw:recordData")):
        payloads: list[etree._Element] = list(record_data)
        if not payloads:
            # Some SRU deployments escape the RDF payload instead of embedding it.
            raw = (record_data.text or "").strip()
            if raw.startswith("<"):
                try:
                    payloads = [etree.fromstring(raw.encode("utf-8"))]
                except etree.XMLSyntaxError:
                    diagnostics.append("skipped unparsable escaped recordData")
                    continue
        for child in payloads:
            record = _record_from_rdf(child, provider_id)
            if record is not None:
                page.records.append(record)
            else:
                diagnostics.append("skipped record without title or identifier")

    page.facets = _parse_facets(root.find(qname("srw:extraResponseData")))
    page.diagnostics = _dedupe(diagnostics)
    return page


def _dedupe(values: list[Any]) -> list[Any]:
    seen: set[Any] = set()
    result: list[Any] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
