from collections import deque

import pytest
import requests

from scripts import fetch_external


class FakeBody:
    def __init__(self, chunks):
        self.chunks = deque(chunks)
        self.closed = False

    def stream(self, chunk_size, *, decode_content):
        assert chunk_size == 64 * 1024 and decode_content
        while self.chunks:
            yield self.chunks.popleft()

    def close(self):
        self.closed = True

    def release_conn(self):
        pass


def response(status=200, location=None, chunks=(b"ok",)):
    reply = requests.Response()
    reply.status_code = status
    if location is not None:
        reply.headers["Location"] = location
    reply.raw = FakeBody(chunks)
    return reply


class FakeAdapter(requests.adapters.BaseAdapter):
    def __init__(self):
        self.replies = deque()
        self.requests = []

    def send(self, request, **kwargs):
        assert kwargs["stream"] is True
        assert request.headers["User-Agent"] == "corpus-fetch/1.0"
        self.requests.append(request)
        reply = self.replies.popleft()
        reply.url, reply.request = request.url, request
        return reply

    def close(self):
        pass


@pytest.fixture
def fetch(monkeypatch):
    fetcher = fetch_external.Fetcher()
    adapter = FakeAdapter()
    for scheme in ("https://", "http://"):
        fetcher.s.mount(scheme, adapter)
    monkeypatch.setattr(fetch_external, "MIN_INTERVAL", 0)
    return fetcher, adapter


@pytest.mark.parametrize("host,allowed", [
    ("mevzuat.gov.tr", True), ("www.mevzuat.gov.tr", True),
    ("ibb.istanbul", True), ("uploads.ibb.istanbul", True),
    ("iski.istanbul", True), ("iskiapi.iski.istanbul", True),
    ("IBB.ISTANBUL", True), ("x-ibb.istanbul", False), ("ibb.istanbul.evil.com", False),
    ("ibb.istanbul@evil.com", False), ("evil.com\\@ibb.istanbul", False), ("", False),
])
def test_host_allowlist(fetch, host, allowed):
    fetcher, adapter = fetch
    url = f"https://{host}/file"
    if allowed:
        adapter.replies.append(response())
        assert fetcher.get(url).content == b"ok"
        assert len(adapter.requests) == 1
    else:
        with pytest.raises(ValueError, match="backslash" if "\\" in host else "off-allowlist host"):
            fetcher.get(url)
        assert not adapter.requests


@pytest.mark.parametrize("location,match", [
    ("//ibb.istanbul.evil.com/file", "off-allowlist host"),
    ("http://uploads.ibb.istanbul/file", "only https"),
    ("https://uploads.ibb.istanbul:8443/file", "port 443"),
    (" /file", "whitespace"),
    ("/file\\name", "backslash"),
])
def test_disallowed_redirect_is_never_requested(fetch, location, match):
    fetcher, adapter = fetch
    adapter.replies.append(response(302, location))
    with pytest.raises(ValueError, match=match):
        fetcher.get("https://ibb.istanbul/file", allow_redirects=True)
    assert [request.url for request in adapter.requests] == ["https://ibb.istanbul/file"]


def test_http_is_never_requested(fetch):
    fetcher, adapter = fetch
    with pytest.raises(ValueError, match="only https"):
        fetcher.get("http://iski.istanbul/file")
    assert not adapter.requests


@pytest.mark.parametrize("url,match", [
    ("https://ibb.istanbul:8443/file", "port 443"),
    ("https://ibb.istanbul/a b", "whitespace"),
    ("https://ibb.istanbul/a\\b", "backslash"),
])
def test_rejects_unsafe_initial_url(fetch, url, match):
    fetcher, adapter = fetch
    with pytest.raises(ValueError, match=match):
        fetcher.get(url)
    assert not adapter.requests


def test_default_https_port_and_environment_disabled(fetch):
    fetcher, adapter = fetch
    assert fetcher.s.trust_env is False
    adapter.replies.append(response())
    assert fetcher.get("https://ibb.istanbul:443/file").content == b"ok"


def test_captcha_text_ignores_redirect_body(fetch):
    fetcher, adapter = fetch
    adapter.replies.extend([response(302, "/file", (b"captcha",)), response()])
    assert fetcher.get("https://ibb.istanbul/start").content == b"ok"
    adapter.replies.append(response(400, chunks=(b"captcha",)))
    with pytest.raises(fetch_external.Blocked):
        fetcher.get("https://ibb.istanbul/file")


def test_follows_five_redirects_and_rejects_a_sixth(fetch):
    fetcher, adapter = fetch
    for final in (response(chunks=(b'{"ok":true}',)), response(302, "/sixth")):
        adapter.requests.clear()
        adapter.replies.extend([response(303, "//uploads.ibb.istanbul/1"),
                                *(response(302, f"/{n}") for n in range(2, 6)), final])
        if final.is_redirect:
            with pytest.raises(ValueError, match="too many redirects"):
                fetcher.post("https://ibb.istanbul/start", json={"query": "test"})
        else:
            assert fetcher.post("https://ibb.istanbul/start", json={"query": "test"}).json() == {"ok": True}
        first, *redirects = adapter.requests
        assert first.method == "POST" and first.body
        assert [request.url for request in redirects] == [f"https://uploads.ibb.istanbul/{n}" for n in range(1, 6)]
        assert all(request.method == "GET" and request.body is None for request in redirects)


@pytest.mark.parametrize("status", [200, 302])
def test_streaming_stops_at_size_limit(fetch, monkeypatch, status):
    fetcher, adapter = fetch
    assert fetch_external.MAX_RESPONSE_BYTES == 25 * 1024 * 1024
    monkeypatch.setattr(fetch_external, "MAX_RESPONSE_BYTES", 8)
    adapter.replies.append(response(chunks=(b"1234", b"5678")))
    assert fetcher.get("https://ibb.istanbul/file", stream=False).content == b"12345678"
    oversized = response(status, "/file2", (b"1234", b"5678", b"9", b"unread"))
    adapter.replies.append(oversized)
    with pytest.raises(ValueError, match="response exceeds 8 bytes"):
        fetcher.get("https://ibb.istanbul/file")
    assert oversized.raw.closed and list(oversized.raw.chunks) == [b"unread"]
    assert len(adapter.requests) == 2
