"""Tests for the small WinHTTP downloader (no real network access)."""

from __future__ import annotations

import ctypes

import pytest

from steam_icon_fixer import winhttp_client as wc

SLUG = "a" * 40
URL = f"https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/730/{SLUG}.ico"


class _FakeApi:
    """Minimal stand-in for the typed WinHTTP API wrapper."""

    def __init__(self, routes: dict[str, tuple[int, dict[str, str], bytes]]) -> None:
        self.routes = routes
        self._next_handle = 100
        self.live: set[int] = set()
        self.sessions: list[tuple[str, int]] = []
        self.timeouts: list[tuple[int, int, int, int, int]] = []
        self.hosts: list[tuple[str, int]] = []
        self.requests: list[tuple[str, str, int]] = []
        self._requests: dict[int, dict[str, object]] = {}
        self._last_error = 0
        self.automatic_proxy_available = True

    def last_error(self) -> int:
        return self._last_error

    def _handle(self) -> int:
        self._next_handle += 1
        self.live.add(self._next_handle)
        return self._next_handle

    def Open(self, agent, access_type, proxy, bypass, flags):
        self.sessions.append((agent, access_type))
        if access_type == wc._WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY and not self.automatic_proxy_available:
            self._last_error = 12002
            return 0
        self._last_error = 0
        return self._handle()

    def SetTimeouts(self, handle, resolve, connect, send, receive):
        self.timeouts.append((handle, resolve, connect, send, receive))
        return True

    def Connect(self, session, host, port, reserved):
        self.hosts.append((host, port))
        return self._handle()

    def OpenRequest(self, connect, verb, path, version, referrer, accept_types, flags):
        self.requests.append((verb, path, flags))
        request = self._handle()
        self._requests[request] = {"path": path, "pos": 0, "route": self.routes.get(path)}
        return request

    def SendRequest(self, request, headers, headers_length, optional, optional_length, total_length, ctx):
        return bool(self._requests[request]["route"])

    def ReceiveResponse(self, request, reserved):
        return bool(self._requests[request]["route"])

    def QueryHeaders(self, request, level, name, buffer, size_ref, index_ref):
        route = self._requests[request]["route"]
        status, headers, body = route
        if level & wc._WINHTTP_QUERY_FLAG_NUMBER:
            ctypes.cast(buffer, ctypes.POINTER(ctypes.c_uint32)).contents.value = status
            size_ref._obj.value = 4
            return True
        assert level == wc._WINHTTP_QUERY_RAW_HEADERS_CRLF
        # WinHTTP returns WINHTTP_QUERY_RAW_HEADERS_CRLF as UTF-16LE bytes.
        raw = (f"HTTP/1.1 {status} X\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers.items())).encode("utf-16-le")
        if not buffer:
            size_ref._obj.value = len(raw)
            self._last_error = wc._WINHTTP_INSUFFICIENT_BUFFER
            return False
        ctypes.memmove(buffer, raw, len(raw))
        size_ref._obj.value = len(raw)
        self._last_error = 0
        return True

    def QueryDataAvailable(self, request, available_ref):
        state = self._requests[request]
        status, headers, body = state["route"]
        available_ref._obj.value = max(0, len(body) - state["pos"])
        return True

    def ReadData(self, request, buffer, length, received_ref):
        state = self._requests[request]
        body = state["route"][2]
        start = state["pos"]
        chunk = body[start : start + length]
        state["pos"] = start + len(chunk)
        ctypes.memmove(buffer, chunk, len(chunk))
        received_ref._obj.value = len(chunk)
        return True

    def CloseHandle(self, handle):
        self.live.discard(handle)
        return True


def _route(status: int = 200, body: bytes = b"ico bytes", **headers: str):
    return status, headers, body


def _patch_api(monkeypatch, api: _FakeApi) -> None:
    monkeypatch.setattr(wc, "_get_api", lambda: api)


def test_official_url_validation_rejects_other_schemes_hosts_and_ports() -> None:
    for host in wc.OFFICIAL_ICON_HOSTS:
        assert wc.is_official_steam_url(f"https://{host}/steamcommunity/public/images/apps/730/{SLUG}.ico")
    assert wc.is_official_steam_url(f"https://cdn.cloudflare.steamstatic.com:443/x.ico")
    for bad in (
        "http://cdn.cloudflare.steamstatic.com/icon.ico",
        "https://evil.example/icon.ico",
        "https://cdn.cloudflare.steamstatic.com.evil.example/icon.ico",
        "https://cdn.cloudflare.steamstatic.com:444/icon.ico",
        "https://user@cdn.cloudflare.steamstatic.com/icon.ico",
        "https://cdn.cloudflare.steamstatic.com:bad/icon.ico",
        "not a url",
    ):
        assert not wc.is_official_steam_url(bad), bad


def test_winhttp_get_downloads_and_closes_every_handle(monkeypatch) -> None:
    api = _FakeApi({"/steamcommunity/public/images/apps/730/" + SLUG + ".ico": _route(body=b"ico bytes")})
    _patch_api(monkeypatch, api)

    assert wc._winhttp_get(URL, timeout=2.5) == b"ico bytes"
    assert api.sessions and api.sessions[0][1] == wc._WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY
    assert api.hosts == [("cdn.cloudflare.steamstatic.com", 443)]
    assert api.requests == [("GET", "/steamcommunity/public/images/apps/730/" + SLUG + ".ico", wc._WINHTTP_FLAG_SECURE)]
    assert api.timeouts and {entry[1:] for entry in api.timeouts} == {(2500, 2500, 2500, 2500)}
    assert api.live == set()


def test_winhttp_get_follows_only_official_redirects(monkeypatch) -> None:
    api = _FakeApi(
        {
            "/old.ico": _route(302, location=f"https://media.steampowered.com/new/{SLUG}.ico"),
            "/new/" + SLUG + ".ico": _route(body=b"redirected"),
        }
    )
    _patch_api(monkeypatch, api)
    assert wc._winhttp_get("https://cdn.cloudflare.steamstatic.com/old.ico") == b"redirected"
    assert [host for host, _port in api.hosts] == ["cdn.cloudflare.steamstatic.com", "media.steampowered.com"]
    assert api.live == set()

    for evil_location in ("https://evil.example/x.ico", "http://media.steampowered.com/x.ico", "https://media.steampowered.com:444/x.ico"):
        bad_api = _FakeApi({"/old.ico": _route(302, location=evil_location), "/x.ico": _route()})
        _patch_api(monkeypatch, bad_api)
        assert wc._winhttp_get("https://cdn.cloudflare.steamstatic.com/old.ico") is None
        assert [host for host, _port in bad_api.hosts] == ["cdn.cloudflare.steamstatic.com"]
        assert bad_api.live == set()


def test_winhttp_get_caps_body_and_rejects_http_errors(monkeypatch) -> None:
    path = "/x.ico"
    api = _FakeApi({path: _route(body=b"123456")})
    _patch_api(monkeypatch, api)
    assert wc._winhttp_get("https://cdn.cloudflare.steamstatic.com" + path, max_bytes=5) is None
    assert api.live == set()

    for route, expected in ((_route(body=b"12345"), b"12345"), (_route(body=b""), b""), (_route(404, body=b"no"), None), (_route(500, body=b"no"), None)):
        api = _FakeApi({path: route})
        _patch_api(monkeypatch, api)
        assert wc._winhttp_get("https://cdn.cloudflare.steamstatic.com" + path, max_bytes=5) == expected
        assert api.live == set()


def test_winhttp_get_falls_back_to_default_proxy_mode(monkeypatch) -> None:
    api = _FakeApi({"/x.ico": _route()})
    api.automatic_proxy_available = False
    _patch_api(monkeypatch, api)
    assert wc._winhttp_get("https://cdn.cloudflare.steamstatic.com/x.ico") == b"ico bytes"
    assert [mode for _agent, mode in api.sessions] == [
        wc._WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY,
        wc._WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
    ]


def test_winhttp_get_never_touches_api_for_unofficial_url(monkeypatch) -> None:
    def unexpected():
        pytest.fail("WinHTTP must not be contacted for an unofficial URL")

    monkeypatch.setattr(wc, "_get_api", unexpected)
    assert wc._winhttp_get("https://evil.example/x.ico") is None
    assert wc._winhttp_get("http://cdn.cloudflare.steamstatic.com/x.ico") is None


def test_header_location_parser_is_case_insensitive_and_needs_a_value() -> None:
    assert wc._header_location("HTTP/1.1 302 Found\r\nLocation: /next.ico\r\n\r\n") == "/next.ico"
    assert wc._header_location("HTTP/1.1 302 Found\r\nlocation:/next.ico\r\n") == "/next.ico"
    assert wc._header_location("\ufeffHTTP/1.1 302 Found\r\nLocation: /next.ico\r\n") == "/next.ico"
    assert wc._header_location("HTTP/1.1 302 Found\r\nLocation:\r\n") is None
    assert wc._header_location(None) is None
