"""Download official Steam artwork through Windows' native WinHTTP stack.

The application only needs HTTPS GETs to three Steam CDN hosts.  Using WinHTTP
instead of Python's ``urllib.request``/``ssl`` stack keeps OpenSSL and the HTTP
client modules out of the executable and verifies TLS certificates with the
Windows certificate store.  Redirects are followed manually and only when the
new URL still points at one of the official HTTPS hosts.
"""

from __future__ import annotations

import ctypes
import sys
import time
from urllib.parse import urljoin, urlsplit

from . import __version__

USER_AGENT = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) SteamIconFixer/{__version__}"
OFFICIAL_ICON_HOSTS = (
    "cdn.cloudflare.steamstatic.com",
    "media.steampowered.com",
    "shared.fastly.steamstatic.com",
)
MAX_ICON_DOWNLOAD_BYTES = 4 * 1024 * 1024
_REDIRECT_CODES = frozenset((301, 302, 303, 307, 308))
_MAX_REDIRECTS = 5
_CHUNK_SIZE = 64 * 1024

_WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY = 4
_WINHTTP_ACCESS_TYPE_DEFAULT_PROXY = 0
_WINHTTP_FLAG_SECURE = 0x00800000
_WINHTTP_QUERY_STATUS_CODE = 19
_WINHTTP_QUERY_RAW_HEADERS_CRLF = 22
_WINHTTP_QUERY_FLAG_NUMBER = 0x20000000
_WINHTTP_NO_ERROR = 0
_WINHTTP_INSUFFICIENT_BUFFER = 122


def is_official_steam_url(url: str) -> bool:
    """Return True only for credential-free HTTPS URLs on the Steam icon CDNs."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme.lower() == "https"
        and (parts.hostname or "").lower() in OFFICIAL_ICON_HOSTS
        and parts.username is None
        and parts.password is None
        and port in (None, 443)
    )


class _WinHttpApi:
    """Small typed wrapper around the WinHTTP functions used by this module."""

    def __init__(self) -> None:
        dll = ctypes.WinDLL("winhttp", use_last_error=True)
        handle = ctypes.c_void_p
        dword = ctypes.c_uint32
        bool_ = ctypes.c_int
        wide = ctypes.c_wchar_p
        void_p = ctypes.c_void_p
        dword_p = ctypes.POINTER(dword)

        self.Open = dll.WinHttpOpen
        self.Open.argtypes = [wide, dword, wide, wide, dword]
        self.Open.restype = handle
        self.SetTimeouts = dll.WinHttpSetTimeouts
        self.SetTimeouts.argtypes = [handle, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        self.SetTimeouts.restype = bool_
        self.Connect = dll.WinHttpConnect
        self.Connect.argtypes = [handle, wide, ctypes.c_uint16, dword]
        self.Connect.restype = handle
        self.OpenRequest = dll.WinHttpOpenRequest
        self.OpenRequest.argtypes = [handle, wide, wide, wide, wide, void_p, dword]
        self.OpenRequest.restype = handle
        self.SendRequest = dll.WinHttpSendRequest
        self.SendRequest.argtypes = [handle, wide, dword, void_p, dword, dword, ctypes.c_size_t]
        self.SendRequest.restype = bool_
        self.ReceiveResponse = dll.WinHttpReceiveResponse
        self.ReceiveResponse.argtypes = [handle, void_p]
        self.ReceiveResponse.restype = bool_
        self.QueryHeaders = dll.WinHttpQueryHeaders
        self.QueryHeaders.argtypes = [handle, dword, wide, void_p, dword_p, dword_p]
        self.QueryHeaders.restype = bool_
        self.QueryDataAvailable = dll.WinHttpQueryDataAvailable
        self.QueryDataAvailable.argtypes = [handle, dword_p]
        self.QueryDataAvailable.restype = bool_
        self.ReadData = dll.WinHttpReadData
        self.ReadData.argtypes = [handle, void_p, dword, dword_p]
        self.ReadData.restype = bool_
        self.CloseHandle = dll.WinHttpCloseHandle
        self.CloseHandle.argtypes = [handle]
        self.CloseHandle.restype = bool_

    @staticmethod
    def last_error() -> int:
        return ctypes.get_last_error()


_API: _WinHttpApi | None = None


def _get_api() -> _WinHttpApi:
    global _API
    if _API is None:
        _API = _WinHttpApi()
    return _API


def _timeout_ms(timeout: float) -> int:
    try:
        value = int(float(timeout) * 1000)
    except (TypeError, ValueError, OverflowError):
        value = 8000
    return max(1, min(value, 0x7FFFFFFF))


def _status_code(api: _WinHttpApi, request: ctypes.c_void_p) -> int | None:
    value = ctypes.c_uint32(0)
    size = ctypes.c_uint32(4)
    index = ctypes.c_uint32(0)
    ok = api.QueryHeaders(
        request,
        _WINHTTP_QUERY_STATUS_CODE | _WINHTTP_QUERY_FLAG_NUMBER,
        None,
        ctypes.byref(value),
        ctypes.byref(size),
        ctypes.byref(index),
    )
    return int(value.value) if ok else None


def _response_headers(api: _WinHttpApi, request: ctypes.c_void_p) -> str | None:
    """Read WinHTTP's raw CRLF response headers as Unicode (used for Location).

    ``WinHttpQueryHeaders`` returns ``WINHTTP_QUERY_RAW_HEADERS_CRLF`` as
    UTF-16LE text and reports the buffer size in bytes.  Decoding the bytes as
    Latin-1 would leave a NUL between every character and break redirects.
    """
    size = ctypes.c_uint32(0)
    ok = api.QueryHeaders(request, _WINHTTP_QUERY_RAW_HEADERS_CRLF, None, None, ctypes.byref(size), None)
    if ok or api.last_error() != _WINHTTP_INSUFFICIENT_BUFFER or not size.value:
        return None
    buffer = ctypes.create_string_buffer(size.value)
    index = ctypes.c_uint32(0)
    if not api.QueryHeaders(
        request, _WINHTTP_QUERY_RAW_HEADERS_CRLF, None, buffer, ctypes.byref(size), ctypes.byref(index)
    ):
        return None
    return buffer.raw[: size.value].decode("utf-16-le", "replace").rstrip("\x00")


def _header_location(raw_headers: str | None) -> str | None:
    if not raw_headers:
        return None
    for line in raw_headers.lstrip("\ufeff").splitlines()[1:]:
        name, separator, value = line.partition(":")
        if separator and name.strip().lower() == "location":
            location = value.strip()
            if location:
                return location
    return None


def _read_limited(api: _WinHttpApi, request: ctypes.c_void_p, max_bytes: int) -> bytes | None:
    data = bytearray()
    buffer = ctypes.create_string_buffer(min(_CHUNK_SIZE, max(1, max_bytes + 1)))
    while True:
        available = ctypes.c_uint32(0)
        if not api.QueryDataAvailable(request, ctypes.byref(available)):
            return None
        if available.value == 0:
            return bytes(data)
        wanted = min(available.value, _CHUNK_SIZE, max_bytes + 1 - len(data))
        if wanted <= 0:
            return None
        received = ctypes.c_uint32(0)
        if not api.ReadData(request, buffer, wanted, ctypes.byref(received)):
            return None
        if received.value == 0:
            return bytes(data)
        data.extend(buffer.raw[: received.value])
        if len(data) > max_bytes:
            return None


def _fetch_hop(
    api: _WinHttpApi,
    session: ctypes.c_void_p,
    url: str,
    timeout_ms: int,
    max_bytes: int,
) -> tuple[str, bytes | str] | None:
    """Fetch one URL: return ("ok", body), ("redirect", target) or None."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    connect = api.Connect(session, host, 443, 0)
    if not connect:
        return None
    request = None
    try:
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        request = api.OpenRequest(connect, "GET", path, None, None, None, _WINHTTP_FLAG_SECURE)
        if not request:
            return None
        if not api.SetTimeouts(request, timeout_ms, timeout_ms, timeout_ms, timeout_ms):
            return None
        headers = f"User-Agent: {USER_AGENT}\r\nAccept: */*\r\n"
        if not api.SendRequest(request, headers, 0xFFFFFFFF, None, 0, 0, 0):
            return None
        if not api.ReceiveResponse(request, None):
            return None
        status = _status_code(api, request)
        if status == 200:
            body = _read_limited(api, request, max_bytes)
            return ("ok", body) if body is not None else None
        if status not in _REDIRECT_CODES:
            return None
        location = _header_location(_response_headers(api, request))
        return ("redirect", location) if location is not None else None
    finally:
        if request:
            api.CloseHandle(request)
        api.CloseHandle(connect)


def _winhttp_get(url: str, timeout: float = 8.0, max_bytes: int = MAX_ICON_DOWNLOAD_BYTES) -> bytes | None:
    """GET an HTTPS URL on the official icon CDN hosts; redirects stay on them."""
    if not is_official_steam_url(url) or max_bytes <= 0:
        return None
    try:
        api = _get_api()
        timeout_ms = _timeout_ms(timeout)
        session = api.Open(USER_AGENT, _WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, None, None, 0)
        if not session:
            # Older systems without the automatic-proxy mode still support the
            # default proxy configuration.
            session = api.Open(USER_AGENT, _WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, None, None, 0)
        if not session:
            return None
        try:
            if not api.SetTimeouts(session, timeout_ms, timeout_ms, timeout_ms, timeout_ms):
                return None
            current = url
            for hop in range(_MAX_REDIRECTS + 1):
                result = _fetch_hop(api, session, current, timeout_ms, max_bytes)
                if result is None:
                    return None
                kind, value = result
                if kind == "ok":
                    return value  # type: ignore[return-value]
                if hop == _MAX_REDIRECTS:
                    return None
                current = urljoin(current, value)  # type: ignore[arg-type]
                if not is_official_steam_url(current):
                    return None
            return None
        finally:
            api.CloseHandle(session)
    except (OSError, ValueError, OverflowError, AttributeError):
        return None


def fetch_official_icon(url: str, timeout: float = 8.0) -> bytes | None:
    """Download an official Steam icon, bounded in size and time."""
    return _winhttp_get(url, timeout, MAX_ICON_DOWNLOAD_BYTES)
