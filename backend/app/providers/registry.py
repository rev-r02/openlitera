from collections.abc import Iterable

from app.domain.models import ProviderCapabilities
from app.providers.base import SourceProvider


class UnknownProvider(LookupError):
    def __init__(self, provider_id: str) -> None:
        super().__init__(f"Unknown provider: {provider_id}")
        self.provider_id = provider_id


class ProviderRegistry:
    """In-process registry. Providers are stateless singletons created at startup."""

    def __init__(self) -> None:
        self._providers: dict[str, SourceProvider] = {}

    def register(self, provider: SourceProvider) -> None:
        provider_id = provider.capabilities.id
        if provider_id in self._providers:
            raise ValueError(f"Provider already registered: {provider_id}")
        self._providers[provider_id] = provider

    def get(self, provider_id: str) -> SourceProvider:
        try:
            return self._providers[provider_id]
        except KeyError as exc:
            raise UnknownProvider(provider_id) from exc

    def select(self, provider_ids: Iterable[str] | None = None) -> list[SourceProvider]:
        if provider_ids is None:
            return list(self._providers.values())

        selected: list[SourceProvider] = []
        unknown: list[str] = []
        for provider_id in provider_ids:
            provider = self._providers.get(provider_id)
            if provider is None:
                unknown.append(provider_id)
            else:
                selected.append(provider)
        if unknown:
            raise UnknownProvider(", ".join(sorted(set(unknown))))
        return selected

    def capabilities(self) -> list[ProviderCapabilities]:
        return [provider.capabilities for provider in self._providers.values()]

    def __iter__(self):
        return iter(self._providers.values())

    def __len__(self) -> int:
        return len(self._providers)
