"""End-to-end tests for SteamIconFixerService and CLI subcommands."""

import hashlib
import json
import struct
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from steam_icon_fixer.cli import main
from steam_icon_fixer.models import ShortcutStatus
from steam_icon_fixer.service import SteamIconFixerService

_APPINFO_KEYS = ["appinfo", "appid", "common", "name", "clienticon"]


def _ico_bytes(color: tuple[int, int, int, int]) -> bytes:
    buf = BytesIO()
    Image.new("RGBA", (32, 32), color).save(buf, format="ICO", sizes=[(32, 32)])
    return buf.getvalue()


def _appinfo_record(appid: int, title: str, clienticon: str) -> bytes:
    def key(kind: int, name: str) -> bytes:
        return struct.pack("<BI", kind, _APPINFO_KEYS.index(name))

    return (
        key(0, "appinfo") + key(2, "appid") + struct.pack("<I", appid)
        + key(0, "common") + key(1, "name") + title.encode("utf-8") + b"\0"
        + key(1, "clienticon") + clienticon.encode("ascii") + b"\0"
        + b"\x08\x08\x08"
    )


def _add_official_icons(steam: Path, games: list[tuple[str, str, tuple[int, int, int, int]]]) -> None:
    """Write sha1-named official-style ICOs plus a v41 AppInfo cache naming each clienticon."""
    games_dir = steam / "steam" / "games"
    games_dir.mkdir(parents=True, exist_ok=True)
    records = b""
    for appid, title, color in games:
        ico = _ico_bytes(color)
        digest = hashlib.sha1(ico).hexdigest()
        (games_dir / f"{digest}.ico").write_bytes(ico)
        blob = _appinfo_record(int(appid), title, digest)
        # size covers the 60-byte record header, the blob and its 4-byte CRC.
        records += struct.pack("<II", int(appid), 64 + len(blob)) + bytes(60) + blob + bytes(4)
    keys = b"".join(name.encode("ascii") + b"\0" for name in _APPINFO_KEYS)
    header = struct.pack("<IIQ", 0x07564429, 1, 16 + len(records))
    cache = steam / "appcache"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "appinfo.vdf").write_bytes(header + records + struct.pack("<I", len(_APPINFO_KEYS)) + keys)


def _setup_mock_steam_env(tmp_path: Path) -> tuple[Path, Path, Path]:
    steam = tmp_path / "Steam"
    desktop = tmp_path / "Desktop"
    backups = tmp_path / "Backups"
    desktop.mkdir()

    # Create installed games 730 (has broken shortcut) and 570 (missing shortcut)
    (steam / "steamapps" / "common" / "CS2").mkdir(parents=True)
    (steam / "steamapps" / "common" / "Dota 2").mkdir(parents=True)

    (steam / "steamapps" / "appmanifest_730.acf").write_text(
        '"AppState"\n{\n "appid" "730"\n "name" "Counter-Strike 2"\n "installdir" "CS2"\n "StateFlags" "4"\n}\n',
        encoding="utf-8",
    )
    (steam / "steamapps" / "appmanifest_570.acf").write_text(
        '"AppState"\n{\n "appid" "570"\n "name" "Dota 2"\n "installdir" "Dota 2"\n "StateFlags" "4"\n}\n',
        encoding="utf-8",
    )

    # Place valid librarycache icons for both games
    libcache = steam / "appcache" / "librarycache"
    libcache.mkdir(parents=True)
    for appid, color in (("730", (20, 100, 220)), ("570", (200, 40, 40))):
        img = Image.new("RGB", (64, 64), color)
        buf = BytesIO()
        img.save(buf, format="JPEG")
        (libcache / f"{appid}_icon.jpg").write_bytes(buf.getvalue())

    # The official desktop clienticon ICOs and their AppInfo identifiers.
    _add_official_icons(
        steam,
        [
            ("730", "Counter-Strike 2", (20, 100, 220, 255)),
            ("570", "Dota 2", (200, 40, 40, 255)),
        ],
    )

    # Broken shortcut for 730
    (desktop / "Counter-Strike 2.url").write_text(
        "[InternetShortcut]\nURL=steam://rungameid/730\nIconIndex=0\nIconFile=C:\\OldSteam\\missing.ico\n",
        encoding="utf-8",
    )
    return steam, desktop, backups


def test_service_repair_create_and_rollback(tmp_path: Path) -> None:
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    svc = SteamIconFixerService(steam_path=steam, backup_root=backups)

    # Scan detects 1 broken shortcut
    entries = svc.scan_shortcuts([desktop])
    assert len(entries) == 1
    assert entries[0].status == ShortcutStatus.MISSING_ICON_FILE

    # Repair shortcut
    results, fix_snap = svc.repair_shortcuts(
        entries, allow_online=False, auto_refresh=False
    )
    assert len(results) == 1
    assert results[0].action == "repaired"
    assert fix_snap is not None

    # Re-scan confirms healthy
    entries_after = svc.scan_shortcuts([desktop])
    assert entries_after[0].status == ShortcutStatus.OK

    # Find missing shortcuts -> Dota 2 (570)
    missing, total = svc.find_missing_shortcuts(desktop)
    assert total == 2
    assert [g.appid for g in missing] == ["570"]

    # Create missing shortcut
    create_res, create_snap = svc.create_missing_shortcuts(
        missing, desktop, allow_online=False, auto_refresh=False
    )
    assert len(create_res) == 1 and create_res[0].success
    assert create_snap is not None
    assert (desktop / "Dota 2.url").is_file()

    # Rollback creation removes Dota 2.url
    _, removed = svc.restore_backup(create_snap.backup_id, auto_refresh=False)
    assert removed == 1
    assert not (desktop / "Dota 2.url").exists()


def test_cli_scan_fix_create_and_backups(tmp_path: Path, capsys) -> None:
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    base_args = [
        "--lang",
        "en",
        "--steam-path",
        str(steam),
        "--backup-dir",
        str(backups),
    ]

    # scan --json
    rc = main([*base_args, "scan", "--dirs", str(desktop), "--json"])
    assert rc == 0
    scan_data = json.loads(capsys.readouterr().out)
    assert scan_data["total"] == 1
    assert scan_data["broken"] == 1

    # fix --dry-run
    rc = main(
        [*base_args, "fix", "--dirs", str(desktop), "--no-online", "--no-refresh", "--dry-run", "--json"]
    )
    assert rc == 0
    dry_data = json.loads(capsys.readouterr().out)
    assert dry_data["dry_run"] is True
    assert dry_data["repaired"] == 1
    assert dry_data["backup_id"] is None

    # fix (real)
    rc = main([*base_args, "fix", "--dirs", str(desktop), "--no-online", "--no-refresh", "--json"])
    assert rc == 0
    fix_data = json.loads(capsys.readouterr().out)
    assert fix_data["repaired"] == 1
    assert fix_data["backup_id"] is not None

    # create --all
    rc = main(
        [*base_args, "create", "--dest", str(desktop), "--all", "--no-online", "--no-refresh", "--json"]
    )
    assert rc == 0
    create_data = json.loads(capsys.readouterr().out)
    assert create_data["created"] == 1

    # backups list
    rc = main([*base_args, "backups", "list", "--json"])
    assert rc == 0
    snaps = json.loads(capsys.readouterr().out)
    assert len(snaps) == 2

    # backups restore
    rc = main([*base_args, "backups", "restore", fix_data["backup_id"], "--no-refresh"])
    assert rc == 0
    capsys.readouterr()


def test_dry_run_leaves_no_icons_or_folders(tmp_path, monkeypatch):
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    svc = SteamIconFixerService(steam, backup_root=backups)
    game = svc.list_installed_games()["570"]
    original = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    monkeypatch.setattr(svc, "list_installed_games", lambda **kw: pytest.fail("unnecessary manifest scan"))
    monkeypatch.setattr("steam_icon_fixer.service.refresh_icon_cache", lambda **kw: pytest.fail("refresh"))
    fixed, snap = svc.repair_shortcuts(svc.scan_shortcuts([desktop]), dry_run=True, allow_online=False)
    assert fixed[0].action == "dry_run" and snap is None
    created, snap = svc.create_missing_shortcuts([game], tmp_path / "new", dry_run=True, allow_online=False)
    assert created[0].success and snap is None
    assert not any(p.exists() for p in (backups, tmp_path / "new"))
    assert original == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def test_create_collision_and_rollback_preserve_existing_file(tmp_path):
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    svc = SteamIconFixerService(steam, backup_root=backups)
    game = svc.list_installed_games()["570"]
    existing = desktop / "Dota 2.url"
    existing.write_bytes(b"unrelated file")
    preview, _ = svc.create_missing_shortcuts([game], desktop, allow_online=False, dry_run=True)
    created, snapshot = svc.create_missing_shortcuts([game], desktop, allow_online=False, auto_refresh=False)
    assert created[0].target_path == preview[0].target_path == desktop / "Dota 2 (570).url"
    assert existing.read_bytes() == b"unrelated file"
    assert svc.restore_backup(snapshot.backup_id, auto_refresh=False) == (0, 1)
    assert not created[0].target_path.exists()
    assert existing.read_bytes() == b"unrelated file"


def test_failed_icon_write_does_not_abort_batch(tmp_path, monkeypatch):
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    svc = SteamIconFixerService(steam, backup_root=backups)
    (desktop / "Z.url").write_text("[InternetShortcut]\nURL=steam://run/570\n")
    from steam_icon_fixer.icon_resolver import IconResolver

    resolve = IconResolver.resolve

    def fail_one(self, appid, **kw):
        if appid == "570":
            raise PermissionError("cannot save icon")
        return resolve(self, appid, **kw)

    monkeypatch.setattr(IconResolver, "resolve", fail_one)
    results, snapshot = svc.repair_shortcuts(svc.scan_shortcuts([desktop]), allow_online=False, auto_refresh=False)
    assert [r.action for r in results] == ["repaired", "failed"]
    assert svc.restore_backup(snapshot.backup_id, auto_refresh=False) == (1, 0)


def test_cli_create_deduplicates_appids_and_skips_extra_scan(tmp_path, monkeypatch, capsys):
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    monkeypatch.setattr(SteamIconFixerService, "find_missing_shortcuts", lambda *a, **k: pytest.fail("scan"))
    assert main(["--steam-path", str(steam), "--backup-dir", str(backups), "create", "--dest",
                 str(desktop), "--appids", "570", "570", "--no-online", "--dry-run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["created"] == 1
    assert not (desktop / "Dota 2.url").exists()


def test_cli_create_reports_unknown_appid_as_failure(tmp_path, capsys):
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    rc = main([
        "--steam-path", str(steam), "--backup-dir", str(backups), "create", "--dest",
        str(desktop), "--appids", "000570", "999999", "--no-online", "--no-refresh", "--json",
    ])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    assert data["created"] == 1 and data["failed"] == 1
    assert [r["success"] for r in data["results"]] == [True, False]
    unknown = data["results"][1]
    assert unknown["appid"] == "999999" and unknown["name"] == "AppID 999999"
    assert "Not installed" in unknown["message"]
    assert (desktop / "Dota 2.url").is_file()
    assert not (desktop / "AppID 999999.url").exists()


def test_cli_refuses_conflicting_refresh_modes(tmp_path, monkeypatch):
    monkeypatch.setattr(SteamIconFixerService, "refresh_cache", lambda *a, **k: pytest.fail("refresh"))
    with pytest.raises(SystemExit) as exc:
        main(["fix", "--dirs", str(tmp_path), "--no-refresh", "--deep-refresh"])
    assert exc.value.code == 2
    assert main(["fix", "--dirs", str(tmp_path), "--deep-refresh"]) == 0


def test_missing_games_does_not_open_icon_files(tmp_path, monkeypatch):
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    svc = SteamIconFixerService(steam, backup_root=backups)
    monkeypatch.setattr("steam_icon_fixer.url_shortcut.validate_icon_file", lambda p: pytest.fail(str(p)))
    missing, total = svc.find_missing_shortcuts(desktop)
    assert total == 2 and [g.appid for g in missing] == ["570"]


@pytest.mark.parametrize("notified,code,ok", [(False, 1, False), (True, 1, True), (False, 0, True)])
def test_standard_refresh_needs_one_working_method(monkeypatch, notified, code, ok):
    from steam_icon_fixer import windows_shell

    monkeypatch.setattr(windows_shell.sys, "platform", "win32")
    monkeypatch.setattr(windows_shell, "notify_shell_icon_change", lambda: notified)
    monkeypatch.setattr(windows_shell, "_run_hidden", lambda args: code)
    assert windows_shell.refresh_icon_cache()[0] is ok


def test_deep_refresh_aborts_if_explorer_cannot_stop(tmp_path, monkeypatch):
    from steam_icon_fixer import windows_shell

    cache = tmp_path / "IconCache.db"
    cache.write_bytes(b"unchanged")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(windows_shell.sys, "platform", "win32")
    monkeypatch.setattr(windows_shell, "_run_hidden", lambda *a, **k: 1)
    monkeypatch.setattr(windows_shell.subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected restart"))
    assert windows_shell.refresh_icon_cache(deep=True) == (False, "explorer_stop_failed")
    assert cache.read_bytes() == b"unchanged"
