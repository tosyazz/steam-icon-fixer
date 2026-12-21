"""Localized titles from synthetic Steam AppInfo caches, with no network or installed Steam.

Also covers the unified official-clienticon policy: every shortcut the service
creates or repairs points at a valid ICO from Steam's official desktop icon slot.
"""

import hashlib
import json
import struct
import zlib
from pathlib import Path

import pytest

from steam_icon_fixer import steam_names
from steam_icon_fixer.cli import main
from steam_icon_fixer.models import IconSource
from steam_icon_fixer.service import SteamIconFixerService
from steam_icon_fixer.url_shortcut import parse_shortcut_file
from tests.test_icon_resolver import _make_ico_bytes, _make_jpg_bytes
from tests.test_service_and_cli import _setup_mock_steam_env

TITLE = "\u793a\u4f8b\u6e38\u620f"
KEYS = ["appinfo", "appid", "common", "name", "name_localized", "schinese", "japanese", "other", "icon", "clienticon"]

_DEFAULT_ICO = _make_ico_bytes()
_DEFAULT_DIGEST = hashlib.sha1(_DEFAULT_ICO).hexdigest()


def _record(clienticon=_DEFAULT_DIGEST, icon=""):
    def key(kind, name):
        return struct.pack("<BI", kind, KEYS.index(name))

    def string(name, value):
        return key(1, name) + value.encode("utf-8") + b"\0"

    return (
        key(0, "appinfo") + key(2, "appid") + struct.pack("<I", 570)
        + key(0, "common") + string("name", "Library Default")
        + key(0, "other") + string("schinese", "unrelated") + b"\x08"
        + key(0, "name_localized") + string("japanese", "JP") + string("schinese", TITLE)
        + b"\x08" + string("clienticon", clienticon) + string("icon", icon)
        + b"\x08\x08\x08"
    )


def _cache(steam, version, **fields):
    keys = b"".join(s.encode() + b"\0" for s in KEYS)
    blob = _record(**fields)
    if version == 41:
        path = steam / "appcache" / "appinfo.vdf"
        app = struct.pack("<II", 570, 60 + len(blob)) + bytes(60) + blob + bytes(4)
        raw = (struct.pack("<IIQ", 0x07564429, 1, 16 + len(app)) + app
               + struct.pack("<I", len(KEYS)) + keys)
    else:
        path = steam / "appcache" / "appinfo" / "appinfo_ef.vdf"
        path.parent.mkdir(exist_ok=True)
        entry = bytes(20) + blob
        index = struct.pack("<IIII", 570, 0, len(entry), 64) + bytes(64)
        raw = struct.pack(
            "<11I", 0x0756442A, 1, 0xEF, 256, 1, len(index), len(KEYS), len(keys),
            len(entry), zlib.crc32(index + keys), 0,
        ) + index + keys + entry
    path.write_bytes(raw)
    if fields.get("clienticon", _DEFAULT_DIGEST) == _DEFAULT_DIGEST:
        official = steam / "steam" / "games" / f"{_DEFAULT_DIGEST}.ico"
        official.parent.mkdir(parents=True, exist_ok=True)
        official.write_bytes(_DEFAULT_ICO)
    return path


@pytest.mark.parametrize("version", [41, 42])
def test_create_uses_steam_ui_language_and_leaves_existing_files(tmp_path, monkeypatch, version):
    steam, desktop = _setup_mock_steam_env(tmp_path)
    _cache(steam, version)
    monkeypatch.setattr(steam_names, "client_language", lambda: "schinese")
    svc = SteamIconFixerService(steam, icon_output_dir=tmp_path / "icons")
    games, total = svc.find_missing_shortcuts(desktop)
    assert total == 2 and [g.name for g in games] == [TITLE]
    assert games[0].manifest_name == "Dota 2" and games[0].game_dir.name == "Dota 2"
    existing = desktop / "Counter-Strike 2.url"
    before = existing.read_bytes()
    results = svc.create_missing_shortcuts(games, desktop, allow_online=False, auto_refresh=False)
    target = desktop / (TITLE + ".url")
    assert results[0].success and results[0].target_path == target
    shortcut = parse_shortcut_file(target)
    assert shortcut.appid == "570"
    assert shortcut.icon_file == str(steam / "steam" / "games" / f"{_DEFAULT_DIGEST}.ico")
    assert existing.read_bytes() == before
    target.rename(desktop / "Dota 2.url")
    assert svc.find_missing_shortcuts(desktop) == ([], 2)
    assert not target.exists() and (desktop / "Dota 2.url").exists()


def test_cli_preview_uses_client_language_not_tool_language(tmp_path, monkeypatch, capsys):
    steam, desktop = _setup_mock_steam_env(tmp_path)
    _cache(steam, 42)
    monkeypatch.setattr(steam_names, "client_language", lambda: "schinese")
    assert main(["--lang", "en", "--steam-path", str(steam),
                 "create", "--dest", str(desktop), "--appids", "570", "--dry-run",
                 "--no-online", "--no-refresh", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)["results"][0]
    assert result["name"] == TITLE and result["target_path"].endswith(TITLE + ".url")
    assert result["icon_file"] == str(steam / "steam" / "games" / f"{_DEFAULT_DIGEST}.ico")
    assert not (desktop / (TITLE + ".url")).exists()


def test_language_changes_and_unavailable_translation(tmp_path, monkeypatch):
    steam, _ = _setup_mock_steam_env(tmp_path)
    _cache(steam, 42)
    for lang, expected in (("japanese", "JP"), ("schinese", TITLE), ("german", "Library Default")):
        monkeypatch.setattr(steam_names, "client_language", lambda: lang)
        assert steam_names.library_titles(steam, {"570"}) == {"570": expected}


@pytest.mark.parametrize("version", [41, 42])
def test_partial_or_invalid_cache_falls_back_to_manifest(tmp_path, monkeypatch, version):
    steam, _ = _setup_mock_steam_env(tmp_path)
    path = _cache(steam, version)
    monkeypatch.setattr(steam_names, "client_language", lambda: "schinese")
    svc = SteamIconFixerService(steam)
    raw = path.read_bytes()
    for broken in (b"", raw[:9], raw[:-12], b"unknown format"):
        path.write_bytes(broken)
        assert svc.list_installed_games()["570"].name == "Dota 2"


@pytest.mark.parametrize("version", [41, 42])
def test_read_icon_identifiers_after_localized_title(tmp_path, monkeypatch, version):
    steam, _ = _setup_mock_steam_env(tmp_path)
    monkeypatch.setattr(steam_names, "client_language", lambda: "schinese")
    _cache(steam, version, clienticon="A" * 40, icon="b" * 40)
    info = steam_names.library_info(steam, {"570"})["570"]
    assert (info.title, info.clienticon, info.icon) == (TITLE, "a" * 40, "b" * 40)
    _cache(steam, version, clienticon="../invalid", icon="z" * 40)
    info = steam_names.library_info(steam, {"570"})["570"]
    assert info.clienticon is None and info.icon is None


@pytest.fixture
def assets(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    steam, desktop = _setup_mock_steam_env(tmp_path)
    original = _make_ico_bytes((10, 120, 200, 255))
    digest = hashlib.sha1(original).hexdigest()
    library = _make_jpg_bytes((32, 32))
    icon = hashlib.sha1(library).hexdigest()
    _cache(steam, 42, clienticon=digest, icon=icon)
    nested = steam / "appcache" / "librarycache" / "570"
    nested.mkdir(exist_ok=True)
    (nested / f"{icon}.jpg").write_bytes(library)
    return steam, desktop, original, digest, steam / "steam" / "games" / f"{digest}.ico"


def _official_url(digest: str) -> str:
    return f"https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/570/{digest}.ico"


def test_create_fetches_official_icon_and_force_repair_reuses_it(assets):
    steam, desktop, original, digest, target = assets
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        assert url == _official_url(digest)
        return original

    svc = SteamIconFixerService(steam, fetcher=fetch)
    game = svc.list_installed_games()["570"]
    made = svc.create_missing_shortcuts([game], desktop, auto_refresh=False)
    assert made[0].success and made[0].source == IconSource.STEAM_CDN
    assert len(calls) == 1 and target.read_bytes() == original
    assert made[0].icon_file == str(target)
    shortcut = made[0].target_path
    assert parse_shortcut_file(shortcut).icon_file == str(target)

    repaired = svc.repair_shortcuts(
        [parse_shortcut_file(shortcut)], force=True, auto_refresh=False
    )
    assert repaired[0].success and repaired[0].source == IconSource.STEAM_GAMES_CACHE
    assert len(calls) == 1
    assert parse_shortcut_file(shortcut).icon_file == str(target)


def test_create_preserves_invalid_icon_and_keeps_downloaded_original(assets):
    steam, desktop, original, digest, target = assets
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"existing file")
    svc = SteamIconFixerService(steam, fetcher=lambda *_: original)
    made = svc.create_missing_shortcuts(
        [svc.list_installed_games()["570"]], desktop, auto_refresh=False,
    )
    assert made[0].success and made[0].source == IconSource.STEAM_CDN
    assert target.read_bytes() == b"existing file"
    backup = Path(made[0].icon_file)
    assert backup == target.with_name(f"steamiconfixer_original_{digest}.ico")
    assert backup.read_bytes() == original
    assert parse_shortcut_file(made[0].target_path).icon_file == str(backup)
    results = svc.repair_shortcuts(
        [parse_shortcut_file(made[0].target_path)], force=True, allow_online=False, auto_refresh=False
    )
    assert results[0].success and results[0].source == IconSource.STEAM_GAMES_CACHE
    assert results[0].new_icon_file == str(backup)


def test_invalid_icon_or_network_error_does_not_fall_back_to_library_art(assets):
    steam, desktop, original, digest, target = assets
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise TimeoutError
        return b"not an ICO"

    svc = SteamIconFixerService(steam, fetcher=fetch)
    (desktop / "Game.url").write_text("[InternetShortcut]\nURL=steam://run/570\n")
    results = svc.repair_shortcuts(
        [parse_shortcut_file(desktop / "Game.url")], auto_refresh=False
    )
    assert not results[0].success and results[0].source == IconSource.NONE
    assert "clienticon ICO" in results[0].message
    assert len(calls) == 3 and not target.exists()


def test_local_clienticon_with_updated_artwork_is_accepted(assets):
    steam, desktop, original, digest, target = assets
    updated = _make_ico_bytes((210, 75, 40, 255))
    assert hashlib.sha1(updated).hexdigest() != digest
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(updated)
    svc = SteamIconFixerService(steam, fetcher=lambda *_: pytest.fail("must stay offline"))
    made = svc.create_missing_shortcuts(
        [svc.list_installed_games()["570"]], desktop, auto_refresh=False,
    )
    assert made[0].success and made[0].source == IconSource.STEAM_GAMES_CACHE
    assert Path(made[0].icon_file) == target and parse_shortcut_file(made[0].target_path).icon_file == str(target)


def test_missing_official_icon_does_not_create_shortcut(assets):
    steam, desktop, original, digest, target = assets
    before = sorted(p.name for p in desktop.glob("*.url"))
    svc = SteamIconFixerService(steam)
    game = svc.list_installed_games()["570"]
    made = svc.create_missing_shortcuts(
        [game], desktop, allow_online=False, auto_refresh=False
    )
    assert not made[0].success and made[0].source == IconSource.NONE
    assert sorted(p.name for p in desktop.glob("*.url")) == before
    assert not target.exists()


def test_repair_without_official_icon_fails_and_keeps_shortcut(assets):
    steam, desktop, original, digest, target = assets
    shortcut = desktop / "Game.url"
    text = "[InternetShortcut]\nURL=steam://rungameid/570\nIconFile=C:\\Old\\missing.ico\n"
    shortcut.write_text(text, encoding="utf-8")
    svc = SteamIconFixerService(steam)
    results = svc.repair_shortcuts(
        [parse_shortcut_file(shortcut)], allow_online=False, auto_refresh=False
    )
    assert results[0].action == "failed" and not results[0].success
    assert shortcut.read_text(encoding="utf-8") == text


def test_dry_run_preview_and_no_writes(assets):
    steam, desktop, original, digest, target = assets
    calls = []
    svc = SteamIconFixerService(
        steam, fetcher=lambda u, _: calls.append(u) or original
    )
    game = svc.list_installed_games()["570"]
    before = sorted(p.name for p in target.parent.iterdir())
    before_urls = sorted(p.name for p in desktop.glob("*.url"))
    made = svc.create_missing_shortcuts([game], desktop, dry_run=True)
    assert made[0].success and made[0].source == IconSource.STEAM_CDN
    assert made[0].icon_file == str(target)
    assert len(calls) == 1 and target.parent.is_dir()
    assert not made[0].target_path.exists()
    assert not target.exists()
    assert sorted(p.name for p in target.parent.iterdir()) == before

    # Without a local copy and without network there is no icon, so nothing is previewed as created.
    made2 = svc.create_missing_shortcuts([game], desktop, allow_online=False, dry_run=True)
    assert not made2[0].success and made2[0].source == IconSource.NONE
    assert sorted(p.name for p in desktop.glob("*.url")) == before_urls


def test_cli_uses_official_icon_for_both_commands(assets, capsys):
    steam, desktop, original, digest, target = assets
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(original)
    args = ["--steam-path", str(steam)]
    flags = ["--no-online", "--no-refresh", "--json"]
    assert main([*args, "create", "--dest", str(desktop), "--appids", "570", *flags]) == 0
    created = json.loads(capsys.readouterr().out)["results"][0]
    assert created["icon_file"] == str(target) and created["source"] == "steam_games_cache"
    created_path = Path(created["target_path"])
    assert parse_shortcut_file(created_path).icon_file == str(target)
    assert main([*args, "fix", "--dirs", str(desktop), "--force", *flags]) == 0
    fixed = json.loads(capsys.readouterr().out)["results"]
    row = next(r for r in fixed if r["appid"] == "570")
    assert row["source"] == "steam_games_cache" and row["new_icon_file"] == str(target)
    assert target.read_bytes() == original


@pytest.mark.parametrize(
    "extra", [["--icon-source", "library"], ["--icon-source", "desktop"], ["--no-exe"]]
)
def test_cli_removed_icon_source_and_exe_fallback_options(assets, capsys, extra):
    steam, desktop, original, digest, target = assets
    args = ["--steam-path", str(steam)]
    with pytest.raises(SystemExit) as exc:
        main([*args, "create", "--dest", str(desktop), "--appids", "570", *extra])
    assert exc.value.code == 2
