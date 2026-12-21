"""Shortcut folder authorization tests use only temporary shortcuts."""

import sys
from pathlib import Path

import pytest

from steam_icon_fixer import service, shell_copy, windows_shell
from steam_icon_fixer.icon_resolver import IconResolver
from steam_icon_fixer.models import IconSource, SteamGame
from steam_icon_fixer.service import SteamIconFixerService
from tests.test_icon_resolver import _make_ico_bytes
from tests.test_service_and_cli import _setup_mock_steam_env


@pytest.fixture
def denied_desktop(tmp_path, monkeypatch):
    steam, desktop = _setup_mock_steam_env(tmp_path)
    svc = SteamIconFixerService(steam, icon_output_dir=tmp_path / "icons")
    # These tests use synthetic AppIDs for the access flow; give them an official-style ICO.
    icon_path = tmp_path / "official.ico"
    icon_path.write_bytes(_make_ico_bytes())
    monkeypatch.setattr(
        IconResolver, "resolve", lambda self, appid: (icon_path, 0, IconSource.STEAM_GAMES_CACHE)
    )
    original = Path.open

    def restricted(path, mode="r", *args, **kwargs):
        if mode == "xb" and path.parent == desktop and path.stem.startswith("Denied"):
            raise PermissionError(13, "Access denied", str(path))
        return original(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", restricted)
    return svc, desktop


def test_authorization_only_for_denied_files_and_partial_success(denied_desktop, monkeypatch):
    svc, desktop = denied_desktop
    games = [SteamGame(str(i), name, name, desktop) for i, name in
             enumerate(("Direct", "Denied One", "Denied Two"), 100)]

    def authorize(files):
        assert [p.name for p in files] == ["Denied One.url", "Denied Two.url"]
        first, second = files
        first.write_bytes(files[first])
        return {second: "Cancelled"}

    monkeypatch.setattr(service, "copy_shortcuts_with_consent", authorize)
    results = svc.create_missing_shortcuts(
        games, desktop, request_access=True, allow_online=False, auto_refresh=False
    )
    assert [r.success for r in results] == [True, True, False]
    assert results[-1].access_denied and "Cancelled" in results[-1].message
    assert all(r.target_path.exists() == r.success for r in results)


def test_no_permission_dialog_for_preview_or_unattended_cli(denied_desktop, monkeypatch):
    svc, desktop = denied_desktop
    game = SteamGame("123", "Denied", "Denied", desktop)
    monkeypatch.setattr(service, "copy_shortcuts_with_consent", lambda _: pytest.fail("dialog"))
    for dry in (True, False):
        results = svc.create_missing_shortcuts(
            [game], desktop, dry_run=dry, request_access=dry, allow_online=False, auto_refresh=False
        )
        assert results[0].success == dry


def test_cancellation_does_not_create_shortcut(denied_desktop, monkeypatch):
    svc, desktop = denied_desktop
    game = SteamGame("123", "Denied", "Denied", desktop)
    monkeypatch.setattr(service, "copy_shortcuts_with_consent", lambda files: {p: "cancel" for p in files})
    results = svc.create_missing_shortcuts(
        [game], desktop, request_access=True, allow_online=False, auto_refresh=False
    )
    assert not results[0].success and not (desktop / "Denied.url").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Shell")
def test_native_copy_never_replaces_existing_shortcuts(tmp_path):
    target = tmp_path / "Test.url"
    payload = b"[InternetShortcut]\r\nURL=steam://rungameid/123\r\n"
    assert shell_copy.copy_shortcuts_with_consent({target: payload}) == {}
    assert target in shell_copy.copy_shortcuts_with_consent({target: b"different"})
    assert target.read_bytes() == payload


def test_default_scan_scope_is_standard_windows_folders(tmp_path, monkeypatch):
    steam, desktop = _setup_mock_steam_env(tmp_path)
    svc = SteamIconFixerService(steam, icon_output_dir=tmp_path / "icons")
    organizer = tmp_path / "Organizer" / "Games"
    organizer.mkdir(parents=True)
    shortcut = desktop / "Counter-Strike 2.url"
    shortcut.rename(organizer / shortcut.name)
    monkeypatch.setattr(windows_shell, "get_user_desktop_dir", lambda: desktop)
    monkeypatch.setattr(windows_shell, "get_public_desktop_dir", lambda: None)
    monkeypatch.setattr(windows_shell, "get_start_menu_steam_dirs", lambda: [])
    assert svc.default_scan_dirs() == [desktop]
    # Organizer folders are not scanned by default, but an explicit folder still works.
    assert svc.scan_shortcuts() == []
    assert {entry.appid for entry in svc.scan_shortcuts([organizer])} == {"730"}


def test_json_survives_legacy_windows_pipe(capsys):
    import json
    from steam_icon_fixer.cli import _print_json

    payload = {"name": "\u00c9dition \u6e38\u620f \U0001f3ae"}
    _print_json(payload)
    assert json.loads(capsys.readouterr().out.encode("gbk")) == payload


def test_temp_path_ignores_relative_or_missing_locations(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TEMP", ".")
    monkeypatch.setenv("TMP", str(tmp_path / "missing"))
    monkeypatch.delenv("TMPDIR", raising=False)
    if sys.platform == "win32":
        with pytest.raises(FileNotFoundError):
            shell_copy.system_temp_dir()
    else:
        assert shell_copy.system_temp_dir() == Path("/tmp")
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Shell")
def test_cancelled_copy_cleans_staging_file(tmp_path, monkeypatch):
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setenv("TEMP", str(temp))
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "game.url"

    def cancel(staged, destination):
        assert all(p.parent == temp and p.is_file() for p in staged)
        raise PermissionError("cancelled")

    monkeypatch.setattr(shell_copy, "_shell_copy", cancel)
    assert target in shell_copy.copy_shortcuts_with_consent({target: b"data"})
    assert list(tmp_path.rglob("*")) == [temp]
