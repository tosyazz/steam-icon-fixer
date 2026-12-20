"""Tests for the official Steam desktop clienticon ICO resolver."""

import hashlib
import os
import tempfile
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from steam_icon_fixer import icon_resolver
from steam_icon_fixer.icon_converter import is_valid_ico_bytes
from steam_icon_fixer.icon_resolver import IconResolver, default_http_fetch
from steam_icon_fixer.models import IconSource
from steam_icon_fixer.steam_names import AppInfo

APPID = "730"


def _make_jpg_bytes(size: tuple[int, int] = (64, 64)) -> bytes:
    img = Image.new("RGB", size, (40, 120, 220))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _make_ico_bytes(color: tuple[int, int, int, int] = (80, 200, 120, 255)) -> bytes:
    img = Image.new("RGBA", (32, 32), color)
    buf = BytesIO()
    img.save(buf, format="ICO", sizes=[(32, 32)])
    return buf.getvalue()


def _digest(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _resolver(steam: Path | None, clienticon: str | None, **kwargs) -> IconResolver:
    resolver = IconResolver(steam, **kwargs)
    resolver._info[APPID] = AppInfo("Test Game", clienticon=clienticon, icon="f" * 40)
    return resolver


def _cdn_url(host: str, digest: str, appid: str = APPID) -> str:
    return f"https://{host}/steamcommunity/public/images/apps/{appid}/{digest}.ico"


def test_local_official_clienticon_ico_is_used(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    ico = _make_ico_bytes()
    digest = _digest(ico)
    ico_path = steam / "steam" / "games" / f"{digest}.ico"
    ico_path.parent.mkdir(parents=True)
    ico_path.write_bytes(ico)

    def unexpected_fetch(*_args):
        pytest.fail("online fetch must not run when the official ICO exists locally")

    resolver = _resolver(steam, digest, allow_online=True, fetcher=unexpected_fetch)
    resolved, idx, source = resolver.resolve(APPID)
    assert resolved == ico_path
    assert idx == 0
    assert source == IconSource.STEAM_GAMES_CACHE


def test_missing_clienticon_returns_none_even_with_library_art(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    cache = steam / "appcache" / "librarycache"
    cache.mkdir(parents=True)
    (cache / "730_icon.jpg").write_bytes(_make_jpg_bytes())
    (cache / "730").mkdir()
    (cache / "730" / f"{'b' * 40}.jpg").write_bytes(_make_jpg_bytes())

    missing = _resolver(steam, None, allow_online=False)
    assert missing.resolve(APPID) == (None, 0, IconSource.NONE)
    assert missing.last_error == "no_clienticon"
    # Even with a clienticon identifier, a library JPG is never converted or used instead.
    offline = _resolver(steam, "a" * 40, allow_online=False)
    assert offline.resolve(APPID) == (None, 0, IconSource.NONE)
    assert offline.last_error == "offline"


def test_library_sidecar_icons_are_ignored(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    cache = steam / "appcache"
    (cache / "librarycache").mkdir(parents=True)
    (cache / "librarycache" / "730_icon.jpg").write_bytes(_make_jpg_bytes())
    ico = _make_ico_bytes()
    digest = _digest(ico)
    # Wrong hash, non-ICO bytes in the expected official location: rejected.
    official = steam / "steam" / "games" / f"{digest}.ico"
    official.parent.mkdir(parents=True)
    official.write_bytes(_make_jpg_bytes())
    assert _resolver(steam, digest, allow_online=False).resolve(APPID) == (None, 0, IconSource.NONE)


def test_downloads_official_ico_from_steam_cdn(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    steam.mkdir()
    ico = _make_ico_bytes()
    digest = _digest(ico)
    calls: list[str] = []

    def fake_fetch(url: str, _timeout: float) -> bytes | None:
        calls.append(url)
        if url == _cdn_url("cdn.cloudflare.steamstatic.com", digest):
            return ico
        return None

    resolver = _resolver(steam, digest, allow_online=True, fetcher=fake_fetch)
    path, idx, source = resolver.resolve(APPID)
    assert source == IconSource.STEAM_CDN
    assert idx == 0
    assert path == steam / "steam" / "games" / f"{digest}.ico"
    assert path.read_bytes() == ico
    assert is_valid_ico_bytes(path.read_bytes())
    assert calls == [_cdn_url("cdn.cloudflare.steamstatic.com", digest)]
    # The verified result is cached per digest for the resolver's lifetime.
    assert resolver.resolve(APPID) == (path, 0, IconSource.STEAM_CDN)
    assert len(calls) == 1


def test_cdn_host_failover_and_wrong_digest_is_rejected(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    steam.mkdir()
    ico = _make_ico_bytes()
    other_ico = _make_ico_bytes((10, 20, 30, 255))
    digest = _digest(ico)
    calls: list[str] = []

    def fake_fetch(url: str, _timeout: float) -> bytes | None:
        calls.append(url)
        if "cdn.cloudflare.steamstatic.com" in url:
            raise OSError("timed out")
        if "media.steampowered.com" in url:
            return other_ico  # valid ICO but SHA-1 does not match the clienticon
        if "shared.fastly.steamstatic.com" in url:
            return ico
        return None

    resolver = _resolver(steam, digest, allow_online=True, fetcher=fake_fetch)
    path, _, source = resolver.resolve(APPID)
    assert source == IconSource.STEAM_CDN
    assert path == steam / "steam" / "games" / f"{digest}.ico"
    assert path.read_bytes() == ico
    assert calls == [
        _cdn_url("cdn.cloudflare.steamstatic.com", digest),
        _cdn_url("media.steampowered.com", digest),
        _cdn_url("shared.fastly.steamstatic.com", digest),
    ]


def test_wrong_digest_from_every_host_returns_none_without_writing(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    steam.mkdir()
    expected_digest = "a" * 40
    other_ico = _make_ico_bytes()
    calls: list[str] = []

    def fake_fetch(url: str, _timeout: float) -> bytes | None:
        calls.append(url)
        return other_ico

    resolver = _resolver(steam, expected_digest, allow_online=True, fetcher=fake_fetch)
    assert resolver.resolve(APPID) == (None, 0, IconSource.NONE)
    assert resolver.last_error == "download_failed"
    assert len(calls) == 3
    assert not (steam / "steam").exists()


def test_dry_run_download_never_writes(tmp_path: Path) -> None:
    output = tmp_path / "icons"
    ico = _make_ico_bytes()
    digest = _digest(ico)
    resolver = _resolver(
        None,
        digest,
        icon_output_dir=output,
        allow_online=True,
        dry_run=True,
        fetcher=lambda url, _timeout: ico if url == _cdn_url("cdn.cloudflare.steamstatic.com", digest) else None,
    )
    path, _, source = resolver.resolve(APPID)
    assert source == IconSource.STEAM_CDN
    assert path == output / f"{digest}.ico"
    assert not output.exists()


def test_existing_modified_ico_is_preserved_and_official_copy_kept(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    games_dir = steam / "steam" / "games"
    games_dir.mkdir(parents=True)
    ico = _make_ico_bytes()
    digest = _digest(ico)
    existing = games_dir / f"{digest}.ico"
    existing.write_bytes(b"user-modified icon bytes")
    fetcher = lambda url, _timeout: ico if url == _cdn_url("cdn.cloudflare.steamstatic.com", digest) else None

    resolver = _resolver(steam, digest, allow_online=True, fetcher=fetcher)
    path, _, source = resolver.resolve(APPID)
    assert source == IconSource.STEAM_CDN
    assert path == games_dir / f"steamiconfixer_original_{digest}.ico"
    assert path.read_bytes() == ico
    assert existing.read_bytes() == b"user-modified icon bytes"

    # Later offline runs reuse the verified original copy instead of the modified file.
    offline = _resolver(steam, digest, allow_online=False)
    assert offline.resolve(APPID) == (path, 0, IconSource.STEAM_GAMES_CACHE)


def test_original_backup_in_icon_output_dir_is_reused(tmp_path: Path) -> None:
    output = tmp_path / "icons"
    output.mkdir()
    ico = _make_ico_bytes()
    digest = _digest(ico)
    original = output / f"steamiconfixer_original_{digest}.ico"
    original.write_bytes(ico)
    resolver = _resolver(None, digest, icon_output_dir=output, allow_online=False)
    assert resolver.resolve(APPID) == (original, 0, IconSource.STEAM_GAMES_CACHE)


def test_conversion_preserves_alpha_and_rejects_truncated_png(tmp_path):
    from steam_icon_fixer.icon_converter import convert_image_bytes_to_ico

    output = tmp_path / "icon.ico"
    buf = BytesIO()
    Image.new("RGBA", (512, 256), (255, 80, 80, 128)).save(buf, format="PNG")
    assert not convert_image_bytes_to_ico(buf.getvalue()[:24], output)
    assert not output.exists()
    assert convert_image_bytes_to_ico(buf.getvalue(), output)
    with Image.open(output) as img:
        assert img.size == (256, 256)
        assert img.getpixel((128, 128))[3] == 128
        assert img.getpixel((128, 0))[3] == 0


def _deny_probe_writes(monkeypatch, directory: Path) -> None:
    """Make the resolver's own write probe fail like Windows ACL denial does."""
    from steam_icon_fixer import icon_resolver as resolver_module

    real_open = os.open

    def fake_open(path, flags, mode=0o777, *, dir_fd=None):
        if Path(path).parent == directory:
            raise PermissionError(13, "Permission denied", str(path))
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(resolver_module.os, "open", fake_open)


def test_permission_denied_probe_falls_back_without_tempfile_hang(tmp_path, monkeypatch):
    steam = tmp_path / "Steam"
    games_dir = steam / "steam" / "games"
    games_dir.mkdir(parents=True)
    fallback_root = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(fallback_root))
    _deny_probe_writes(monkeypatch, games_dir)
    # A tempfile retry loop would spin for TMP_MAX iterations on this error.
    monkeypatch.setattr(tempfile, "TemporaryFile", lambda *a, **k: pytest.fail("tempfile write probe"))
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", lambda *a, **k: pytest.fail("tempfile write probe"))

    resolver = _resolver(steam, "a" * 40, allow_online=False)
    output = resolver._get_output_dir()
    assert output == fallback_root / "SteamIconFixer" / "icons"
    assert list(games_dir.iterdir()) == []


def test_unwritable_steam_games_dir_is_not_cached_as_output_dir(tmp_path, monkeypatch):
    from steam_icon_fixer.icon_resolver import _directory_is_writable

    locked = tmp_path / "locked"
    locked.mkdir()
    _deny_probe_writes(monkeypatch, locked)
    assert _directory_is_writable(locked) is False
    assert _directory_is_writable(tmp_path) is True
    assert sorted(p.name for p in tmp_path.iterdir()) == ["locked"]


def test_download_falls_back_to_local_app_data_when_steam_dir_is_read_only(tmp_path, monkeypatch):
    steam = tmp_path / "Steam"
    games_dir = steam / "steam" / "games"
    games_dir.mkdir(parents=True)
    fallback_root = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(fallback_root))
    _deny_probe_writes(monkeypatch, games_dir)
    ico = _make_ico_bytes()
    digest = _digest(ico)
    fetcher = lambda url, _timeout: ico if url == _cdn_url("cdn.cloudflare.steamstatic.com", digest) else None

    resolver = _resolver(steam, digest, allow_online=True, fetcher=fetcher)
    path, index, source = resolver.resolve(APPID)
    assert source == IconSource.STEAM_CDN
    assert index == 0
    assert path == fallback_root / "SteamIconFixer" / "icons" / f"{digest}.ico"
    assert path.read_bytes() == ico


def test_fully_unwritable_icon_dirs_fail_gracefully(tmp_path, monkeypatch):
    from steam_icon_fixer import icon_resolver as resolver_module

    steam = tmp_path / "Steam"
    games_dir = steam / "steam" / "games"
    games_dir.mkdir(parents=True)
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(blocked))
    _deny_probe_writes(monkeypatch, games_dir)
    monkeypatch.setattr(resolver_module, "_portable_icon_dirs", lambda: [])
    ico = _make_ico_bytes()
    digest = _digest(ico)
    fetcher = lambda url, _timeout: ico if url == _cdn_url("cdn.cloudflare.steamstatic.com", digest) else None

    resolver = _resolver(steam, digest, allow_online=True, fetcher=fetcher)
    assert resolver.resolve(APPID) == (None, 0, IconSource.NONE)
    assert resolver.last_error == "save_failed"


def test_download_falls_back_to_portable_dir_when_app_data_is_unwritable(tmp_path, monkeypatch):
    from steam_icon_fixer import icon_resolver as resolver_module

    steam = tmp_path / "Steam"
    games_dir = steam / "steam" / "games"
    games_dir.mkdir(parents=True)
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(blocked))
    _deny_probe_writes(monkeypatch, games_dir)
    portable = tmp_path / "portable"
    monkeypatch.setattr(resolver_module, "_portable_icon_dirs", lambda: [portable])
    ico = _make_ico_bytes()
    digest = _digest(ico)
    fetcher = lambda url, _timeout: ico if url == _cdn_url("cdn.cloudflare.steamstatic.com", digest) else None

    resolver = _resolver(steam, digest, allow_online=True, fetcher=fetcher)
    path, index, source = resolver.resolve(APPID)
    assert (path, index, source) == (portable / f"{digest}.ico", 0, IconSource.STEAM_CDN)
    assert path.read_bytes() == ico

    # Later offline runs reuse the verified copy saved in the portable folder.
    offline = _resolver(steam, digest, allow_online=False)
    assert offline.resolve(APPID) == (path, 0, IconSource.STEAM_GAMES_CACHE)


def test_repeated_resolve_keeps_the_cached_failure_reason(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    steam.mkdir()
    offline = _resolver(steam, "a" * 40, allow_online=False)
    assert offline.resolve(APPID) == (None, 0, IconSource.NONE)
    assert offline.last_error == "offline"
    # The memoized failure for a second shortcut with the same icon must keep its reason.
    assert offline.resolve(APPID) == (None, 0, IconSource.NONE)
    assert offline.last_error == "offline"

    calls = []

    def failing_fetch(url: str, _timeout: float) -> None:
        calls.append(url)
        return None

    online = _resolver(steam, "b" * 40, allow_online=True, fetcher=failing_fetch)
    assert online.resolve(APPID) == (None, 0, IconSource.NONE)
    assert online.last_error == "download_failed"
    assert online.resolve(APPID) == (None, 0, IconSource.NONE)
    assert online.last_error == "download_failed"
    assert len(calls) == 3


def test_uppercase_clienticon_digest_is_normalized(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    ico = _make_ico_bytes()
    digest = _digest(ico)
    ico_path = steam / "steam" / "games" / f"{digest}.ico"
    ico_path.parent.mkdir(parents=True)
    ico_path.write_bytes(ico)
    resolver = _resolver(steam, digest.upper(), allow_online=False)
    assert resolver.resolve(APPID) == (ico_path, 0, IconSource.STEAM_GAMES_CACHE)
    assert resolver.last_error is None


def test_default_http_fetch_accepts_only_official_hosts_and_caps_body(monkeypatch) -> None:
    url = _cdn_url("cdn.cloudflare.steamstatic.com", "a" * 40)
    oversized = b"x" * (icon_resolver._MAX_ICON_DOWNLOAD_BYTES + 1)
    seen_timeouts: list[float | None] = []

    class _Response:
        status = 200

        def __init__(self, data: bytes) -> None:
            self._data = data

        def geturl(self) -> str:
            return url

        def read(self, amount: int = -1) -> bytes:
            return self._data[:amount] if amount >= 0 else self._data

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class _Opener:
        def __init__(self, data: bytes) -> None:
            self._data = data

        def open(self, req, timeout=None):
            seen_timeouts.append(timeout)
            return _Response(self._data)

    monkeypatch.setattr("urllib.request.build_opener", lambda *handlers: _Opener(oversized))
    assert default_http_fetch(url, timeout=2.5) is None
    assert seen_timeouts == [2.5]

    monkeypatch.setattr("urllib.request.build_opener", lambda *handlers: _Opener(b"ico bytes"))
    assert default_http_fetch(url) == b"ico bytes"
    # Non-official or plain-HTTP URLs are refused before any request is opened.
    assert default_http_fetch("https://evil.example/icon.ico") is None
    assert default_http_fetch("http://cdn.cloudflare.steamstatic.com/icon.ico") is None
