from enum import StrEnum

from pydantic import BaseModel, Field


class Availability(StrEnum):
    ONLINE = "online"
    NDL = "ndl"
    LIBRARIES = "libraries"
    UNKNOWN = "unknown"


class Holding(BaseModel):
    library: str
    library_code: str | None = None
    call_number: str | None = None


class Record(BaseModel):
    """Provider-independent bibliographic record."""

    id: str
    provider: str
    title: str
    title_transcription: str | None = None
    creators: list[str] = Field(default_factory=list)
    publisher: str | None = None
    issued: str | None = None
    language: str | None = None
    subjects: list[str] = Field(default_factory=list)
    material_type: str | None = None
    description: str | None = None
    identifiers: dict[str, str] = Field(default_factory=dict)
    holdings: list[Holding] = Field(default_factory=list)
    availability: Availability = Availability.UNKNOWN
    source_url: str | None = None
    thumbnail_url: str | None = None
    record_type: str = "bibliographic"
    text: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
    score: float | None = None
    raw: dict | None = Field(default=None, exclude=True)


class FacetValue(BaseModel):
    value: str
    label: str | None = None
    count: int


class SearchQuery(BaseModel):
    q: str = ""
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    sort: str | None = None
    filters: dict[str, list[str]] = Field(default_factory=dict)
    providers: list[str] | None = None
    record_schema: str = "dcndl"
    mode: str = "records"


class ProviderSearchResult(BaseModel):
    provider: str
    total: int
    page: int
    page_size: int
    records: list[Record] = Field(default_factory=list)
    facets: dict[str, list[FacetValue]] = Field(default_factory=dict)
    elapsed_ms: int = 0
    warnings: list[str] = Field(default_factory=list)


class ProviderCapabilities(BaseModel):
    id: str
    title: str
    description: str
    domains: list[str] = Field(default_factory=list)
    record_schemas: list[str] = Field(default_factory=list)
    max_page_size: int = 50
    default_page_size: int = 20
    supports_facets: bool = False
    supports_sort: bool = False
    supports_fulltext: bool = False
    supports_holdings: bool = False
    requires_auth: bool = False
    license_note: str | None = None


class ProviderStatus(BaseModel):
    provider: str
    ok: bool
    total: int | None = None
    elapsed_ms: int = 0
    error: str | None = None


class SearchResponse(BaseModel):
    query: str
    page: int
    page_size: int
    total: int
    took_ms: int
    records: list[Record] = Field(default_factory=list)
    facets: dict[str, list[FacetValue]] = Field(default_factory=dict)
    providers: list[ProviderStatus] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    cached: bool = False
