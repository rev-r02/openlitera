"""Tests for thumbnail service validation and caching."""

import pytest

from app.services.thumbnails import ThumbnailNotAllowed, ThumbnailService, ThumbnailUnavailable


class _FakeResponse:
    def __init__(self, status_code: int = 200, content: bytes = b"fake") -> None:
        self.status_code = status_code
        self.content = content
        self.headers: dict = {"content-type": "image/jpeg"}


class _FakeHttp:
    def __init__(self, status: int = 200) -> None:
        self.calls: list[str] = []
        self._status = status

    async def get(self, url: str, **kwargs) -> _FakeResponse:
        self.calls.append(url)
        return _FakeResponse(status_code=self._status)


async def test_rejects_http() -> None:
    svc = ThumbnailService(
        _FakeHttp(),
        allowed_hosts=["example.com"],
        referer="https://example.com/",
    )
    try:
        svc.validate("http://example.com/img.png")
        assert False, "should raise"
    except ThumbnailNotAllowed:
        pass


async def test_rejects_disallowed_host() -> None:
    svc = ThumbnailService(
        _FakeHttp(),
        allowed_hosts=["example.com"],
        referer="https://example.com/",
    )
    try:
        svc.validate("https://evil.com/img.png")
        assert False, "should raise"
    except ThumbnailNotAllowed:
        pass


async def test_allows_https_on_whitelisted_host() -> None:
    svc = ThumbnailService(
        _FakeHttp(),
        allowed_hosts=["example.com"],
        referer="https://example.com/",
    )
    url = svc.validate("https://example.com/thumb/123")
    assert url == "https://example.com/thumb/123"


async def test_fetch_caches_second_call() -> None:
    http = _FakeHttp()
    svc = ThumbnailService(
        http,
        allowed_hosts=["example.com"],
        referer="https://example.com/",
    )
    url = "https://example.com/thumb/123"
    await svc.fetch(url)
    await svc.fetch(url)
    assert len(http.calls) == 1


# ── SSRF (ТЗ §3.2.3, тест-кейс №12) ──


def _allowed_service(http=None) -> ThumbnailService:
    return ThumbnailService(
        http or _FakeHttp(),
        allowed_hosts=["ndlsearch.ndl.go.jp"],
        referer="https://ndlsearch.ndl.go.jp/",
    )


@pytest.mark.parametrize(
    "url",
    [
        # Внутренние адреса и metadata endpoint облачного провайдера.
        "https://127.0.0.1/internal",
        "https://localhost:8000/health",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/",
        "https://[::1]/",
        # Схемы, кроме https.
        "file:///etc/passwd",
        "gopher://ndlsearch.ndl.go.jp:70/",
        "ftp://ndlsearch.ndl.go.jp/img.png",
        "//ndlsearch.ndl.go.jp/img.png",
        # Обход allowlist через userinfo: фактический хост — evil.com.
        "https://ndlsearch.ndl.go.jp@evil.com/img.png",
        # Обход через чужой хост в префиксе/суффиксе.
        "https://evil.com/https://ndlsearch.ndl.go.jp/img.png",
        "https://ndlsearch.ndl.go.jp.evil.com/img.png",
        "https://notndlsearch.ndl.go.jp/img.png",
        # Пустой хост.
        "https://",
    ],
)
def test_ssrf_rejects_url(url: str) -> None:
    """Запрещённый хост или схема -> ThumbnailNotAllowed (HTTP 400 на API)."""
    with pytest.raises(ThumbnailNotAllowed):
        _allowed_service().validate(url)


async def test_ssrf_fetch_does_not_touch_network() -> None:
    """Проверка схемы и хоста выполняется до обращения в сеть."""
    http = _FakeHttp()
    svc = _allowed_service(http)
    with pytest.raises(ThumbnailNotAllowed):
        await svc.fetch("https://169.254.169.254/latest/meta-data/")
    assert http.calls == []


async def test_fetch_rejects_non_image_content_type() -> None:
    """Ответ text/html не отдаётся наружу как изображение."""

    class _HtmlHttp:
        def __init__(self) -> None:
            self.calls: list[str] = []

        async def get(self, url: str, **kwargs) -> _FakeResponse:
            self.calls.append(url)
            return _FakeResponse(status_code=200, content=b"<html>x</html>")

    http = _HtmlHttp()
    http_response = _FakeResponse(status_code=200, content=b"<html>x</html>")
    http_response.headers = {"content-type": "text/html"}

    class _Stub:
        def __init__(self) -> None:
            self.calls: list[str] = []

        async def get(self, url: str, **kwargs):
            self.calls.append(url)
            return http_response

    svc = ThumbnailService(
        _Stub(),
        allowed_hosts=["example.com"],
        referer="https://example.com/",
    )
    with pytest.raises(ThumbnailUnavailable):
        await svc.fetch("https://example.com/img.png")

