"""End-to-end tests for SteamIconFixerService and CLI subcommands."""

import json
from io import BytesIO
from pathlib import Path

from PIL import Image

from steam_icon_fixer.cli import main
from steam_icon_fixer.models import ShortcutStatus
from steam_icon_fixer.service import SteamIconFixerService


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
        entries, allow_online=False, allow_exe_fallback=False, auto_refresh=False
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
        missing, desktop, allow_online=False, allow_exe_fallback=False, auto_refresh=False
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
