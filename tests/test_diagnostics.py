"""End-to-end independence from the application, using isolated Steam and hosts files."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from steam_icon_fixer import diagnostics, native_cache, steam_hosts
from steam_icon_fixer.service import SteamIconFixerService
from steam_icon_fixer.steam_names import library_info
from steam_icon_fixer.url_shortcut import parse_shortcut_file
from tests.test_service_and_cli import _setup_mock_steam_env


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    steam, desktop = _setup_mock_steam_env(tmp_path)
    hosts = tmp_path / "hosts"
    hosts.write_bytes(b"127.0.0.1 unrelated.example\n")
    monkeypatch.setattr(steam_hosts, "system_hosts", lambda: hosts)
    monkeypatch.setattr(steam_hosts, "_refused", lambda addr: True)
    forbidden = Mock(side_effect=AssertionError("Unexpected network request"))
    monkeypatch.setattr(diagnostics, "fetch_official_icon", forbidden)
    monkeypatch.setattr(native_cache, "fetch_official_icon", forbidden)
    service = SteamIconFixerService(steam, icon_output_dir=tmp_path / "local")
    monkeypatch.setattr(service, "refresh_cache", Mock(return_value=(True, "")))
    info = library_info(steam, {"570", "730"})
    icon = steam / "steam/games" / f"{info['570'].clienticon}.ico"
    return service, desktop, icon, hosts


def shortcut(path, icon):
    path.write_text(f"[InternetShortcut]\nURL=steam://rungameid/570\nIconFile={icon}\n")


def test_portable_folder_removal_does_not_break_icons(isolated, tmp_path):
    service, desktop, icon, hosts = isolated
    old = tmp_path / "portable" / "SteamIconFixer" / "icons" / icon.name
    old.parent.mkdir(parents=True)
    icon.rename(old)
    path = desktop / "Renamed.url"
    shortcut(path, old)
    custom = desktop / "Custom.url"
    own = service.icon_output_dir / "favorite.ico"
    own.parent.mkdir()
    own.write_bytes(old.read_bytes())
    shortcut(custom, own)
    original = custom.read_bytes()
    plan = diagnostics.diagnose(service, [desktop], recursive=False, online=False)
    assert plan.broken == 1 and len(plan.targets) == 2
    assert not icon.exists() and not plan.network
    result = diagnostics.repair_diagnosis(service, plan, fix_hosts=False, auto_refresh=True)
    assert not result.errors and result.saved == 1 and result.repaired == 2
    service.refresh_cache.assert_called_once_with(deep=False)
    old.unlink()
    old.parent.rmdir()
    assert custom.read_bytes() == original
    assert Path(parse_shortcut_file(path).icon_file) == icon
    assert not any(entry.needs_fix for entry in service.scan_shortcuts([desktop]))
    again = diagnostics.diagnose(service, [desktop], recursive=False, online=False)
    assert not again.targets and not again.cache.pending
    # A shortcut written later by Steam can reference its normal icon path.
    future = desktop / "Future.url"
    shortcut(future, icon)
    assert not parse_shortcut_file(future).needs_fix


def test_missing_and_corrupt_native_icon_can_be_healed_in_place(isolated, monkeypatch):
    service, desktop, icon, hosts = isolated
    shortcut(desktop / "Game.url", icon)
    original = (desktop / "Game.url").read_bytes()
    data = icon.read_bytes()
    icon.write_bytes(b"bad ico")
    service.icon_output_dir.mkdir()
    (service.icon_output_dir / icon.name).write_bytes(data)
    plan = diagnostics.diagnose(service, [desktop], recursive=False, online=False)
    assert plan.cache.damaged == 1
    outcome = diagnostics.repair_diagnosis(service, plan, fix_hosts=False, auto_refresh=False)
    assert outcome.saved == 1 and outcome.repaired == 2 and not outcome.errors
    assert (desktop / "Game.url").read_bytes() == original
    assert icon.read_bytes() == data
    assert next(icon.parent.glob("*.bak")).read_bytes() == b"bad ico"
    service.refresh_cache.assert_not_called()


@pytest.mark.parametrize("confirm", [False, True])
def test_download_recheck_only_after_hosts_consent(isolated, monkeypatch, confirm):
    service, desktop, icon, hosts = isolated
    before = b"127.0.0.1 cdn.cloudflare.steamstatic.com\n127.0.0.1 example.net\n"
    hosts.write_bytes(before)
    data = icon.read_bytes()
    def fetch(url, timeout):
        if "cdn.cloudflare" in url and hosts.read_bytes() == before:
            return None
        return data
    monkeypatch.setattr(diagnostics, "fetch_official_icon", fetch)
    plan = diagnostics.diagnose(service, [desktop], recursive=False, online=True)
    assert plan.hosts.domains == ("cdn.cloudflare.steamstatic.com",)
    assert sum(plan.network.values()) == 2 and hosts.read_bytes() == before
    result = diagnostics.repair_diagnosis(service, plan, fix_hosts=confirm, auto_refresh=False)
    assert all(result.network.values()) == confirm
    assert result.repaired == 1 and (hosts.read_bytes() != before) == confirm
    if confirm:
        assert result.host_backup.read_bytes() == before
        assert hosts.read_bytes().endswith(b"\n127.0.0.1 example.net\n")
    else:
        assert "diag_hosts_skipped" in result.warnings and not result.host_backup


def test_read_only_directory_does_not_create_new_dependency(isolated, monkeypatch):
    service, desktop, icon, _ = isolated
    service.icon_output_dir.mkdir()
    icon.rename(service.icon_output_dir / icon.name)
    shortcut(desktop / "Game.url", icon)
    monkeypatch.setattr(diagnostics, "directory_is_writable", lambda _: False)
    plan = diagnostics.diagnose(service, [desktop], recursive=False, online=False)
    outcome = diagnostics.repair_diagnosis(service, plan, fix_hosts=False, auto_refresh=False)
    assert "diag_read_only" in outcome.warnings and outcome.errors
    assert Path(parse_shortcut_file(desktop / "Game.url").icon_file) == icon
    assert not icon.exists()


def test_changed_shortcut_is_skipped(isolated):
    service, desktop, _, _ = isolated
    plan = diagnostics.diagnose(service, [desktop], recursive=False, online=False)
    path = plan.targets[0].path
    path.write_bytes(b"updated by the user")
    result = diagnostics.repair_diagnosis(service, plan, fix_hosts=False, auto_refresh=False)
    assert result.errors and not result.repaired
    assert path.read_bytes() == b"updated by the user"


def test_denied_hosts_access_does_not_block_shortcut_repair(isolated, monkeypatch):
    service, desktop, _, hosts = isolated
    hosts.write_bytes(b"0.0.0.0 media.steampowered.com")
    plan = diagnostics.diagnose(service, [desktop], recursive=False, online=False)
    monkeypatch.setattr(diagnostics, "apply_confirmed_hosts", Mock(side_effect=PermissionError()))
    outcome = diagnostics.repair_diagnosis(service, plan, fix_hosts=True, auto_refresh=False)
    assert outcome.warnings == ["hosts_admin"] and outcome.repaired == 1
    assert hosts.read_bytes() == plan.hosts.original


def test_unavailable_hosts_and_missing_appinfo_reported(isolated, monkeypatch):
    service, desktop, _, _ = isolated
    (service.steam_path / "appcache/appinfo.vdf").unlink()
    monkeypatch.setattr(diagnostics, "inspect_hosts", Mock(side_effect=PermissionError("denied")))
    plan = diagnostics.diagnose(service, [desktop], recursive=False, online=True)
    assert not plan.network and plan.cache.unidentified == 2 and plan.errors
    assert not plan.hosts and not plan.originals
