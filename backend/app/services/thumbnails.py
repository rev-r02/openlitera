"""Server-side proxy for source thumbnails.

NDL thumbnails return HTTP 403 unless the request carries a
``Referer: https://ndlsearch.ndl.go.jp/`` header, and browsers cannot set that
header for cross-origin images. The proxy adds the header, validates the target
host and caches the bytes so the source is not hammered.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


class ThumbnailError(Exception):
    pass


class ThumbnailNotAllowed(ThumbnailError):
    pass


class ThumbnailUnavailable(ThumbnailError):
    pass


class ThumbnailService:
    def __init__(
        self,
        http,
        *,
        allowed_hosts: list[str],
        referer: str,
        ttl: int = 604800,
        max_bytes: int = 64 * 1024 * 1024,
    ) -> None:
        self._http = http
        self._allowed_hosts = set(allowed_hosts)
        self._referer = referer
        self._ttl = ttl
        self._max_bytes = max_bytes
        self._cache: OrderedDict[str, tuple[float, bytes, str]] = OrderedDict()
        self._size = 0
        self._lock = asyncio.Lock()

    def validate(self, url: str) -> str:
        parsed = urlparse(url)
        if parsed.scheme != "https":
            raise ThumbnailNotAllowed("only https thumbnail URLs are allowed")
        if parsed.hostname not in self._allowed_hosts:
            raise ThumbnailNotAllowed(f"thumbnail host is not allowed: {parsed.hostname}")
        return parsed.geturl()

    async def fetch(self, url: str) -> tuple[bytes, str]:
        target = self.validate(url)

        now = time.monotonic()
        async with self._lock:
            entry = self._cache.get(target)
            if entry and entry[0] > now:
                self._cache.move_to_end(target)
                return entry[1], entry[2]
            if entry:
                self._size -= len(entry[1])
                del self._cache[target]

        try:
            response = await self._http.get(target, headers={"Referer": self._referer})
        except Exception as exc:  # noqa: BLE001 - network boundary
            raise ThumbnailUnavailable(f"thumbnail source unreachable: {exc}") from exc

        if response.status_code == 404:
            raise ThumbnailUnavailable("thumbnail not found")
        if response.status_code >= 400:
            raise ThumbnailUnavailable(f"thumbnail source returned HTTP {response.status_code}")

        content = response.content
        if not content:
            raise ThumbnailUnavailable("thumbnail source returned empty body")

        content_type = response.headers.get("content-type", "image/jpeg").split(";")[0].strip()
        if not content_type.startswith("image/"):
            raise ThumbnailUnavailable(f"unexpected content type: {content_type}")

        async with self._lock:
            self._cache[target] = (time.monotonic() + self._ttl, content, content_type)
            self._size += len(content)
            while self._size > self._max_bytes and self._cache:
                _, (evicted, _, _) = self._cache.popitem(last=False)
                self._size -= len(evicted)

        return content, content_type
