class ProviderError(Exception):
    """Base error raised by a provider adapter."""

    def __init__(self, provider: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.message = message
        self.retryable = retryable


class ProviderUnavailable(ProviderError):
    """Provider is down, rate-limited or the circuit breaker is open."""


class ProviderTimeout(ProviderError):
    """Provider did not answer within the configured deadline."""


class ParseError(ProviderError):
    """Provider returned a payload the adapter cannot understand."""
