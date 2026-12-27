from abc import ABC, abstractmethod
from typing import ClassVar

from app.domain.models import ProviderCapabilities, ProviderSearchResult, Record, SearchQuery


class SourceProvider(ABC):
    """Service Provider Interface for an external bibliographic source.

    A new source is added by creating ``app/providers/<name>/`` with a subclass,
    registering it in the application lifespan and shipping contract tests.
    Nothing outside the provider package should know its wire format.
    """

    capabilities: ClassVar[ProviderCapabilities]

    @abstractmethod
    async def search(self, query: SearchQuery) -> ProviderSearchResult:
        """Run a search and return provider-normalised records."""

    @abstractmethod
    async def get_record(self, record_id: str) -> Record | None:
        """Fetch a single record by provider-native identifier."""

    async def health(self) -> bool:
        """Cheap liveness probe used by ``/ready``. Override when the source has one."""
        return True

    async def aclose(self) -> None:
        """Release provider-owned resources (HTTP clients, pools)."""
        return None
