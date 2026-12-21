"""One-time repairs on isolated fixtures only."""

from unittest.mock import Mock

import pytest

from steam_icon_fixer import native_cache, steam_hosts
from steam_icon_fixer.safe_files import install_file
from steam_icon_fixer.service import SteamIconFixerService
from steam_icon_fixer.steam_names import library_info
from tests.test_service_and_cli import _setup_mock_steam_env


@pytest.fixture
def cache(tmp_path, monkeypatch):
    steam, desktop = _setup_mock_steam_env(tmp_path)
    service = SteamIconFixerService(steam, icon_output_dir=tmp_path / "icons")
    key = library_info(steam, {"570"})["570"].clienticon
    target = steam / "steam" / "games" / f"{key}.ico"
    data = target.read_bytes()
    target.unlink()
    monkeypatch.setattr(native_cache, "refresh_icon_cache", Mock())
    monkeypatch.setattr(native_cache, "fetch_official_icon", Mock(return_value=data))
    return service, target, data


@pytest.mark.parametrize("layout", ["folder", "flat"])
def test_uninstalled_library_entry_native_name_and_idempotence(cache, layout):
    service, target, data = cache
    (service.steam_path / "steamapps" / "appmanifest_570.acf").unlink()
    library = service.steam_path / "appcache/librarycache"
    if layout == "folder":
        (library / "570_icon.jpg").unlink()
        (library / "570").mkdir()
    (library / "999999").mkdir()
    plan = native_cache.inspect_cache(service)
    assert plan.healthy == 1 and plan.unidentified == 1
    assert plan.pending == {target.stem: ["570"]} and not target.exists()
    progress = Mock()
    result = native_cache.fill_cache(plan, allow_online=True, auto_refresh=True, progress=progress)
    assert result.saved == 1 and not result.errors and not result.backups
    assert target.read_bytes() == data
    progress.assert_called_once_with(1, 1, "570")
    assert f"/570/{target.name}" in native_cache.fetch_official_icon.call_args.args[0]
    native_cache.refresh_icon_cache.assert_called_once_with(deep=False)
    assert not native_cache.inspect_cache(service).pending
    assert not native_cache.fill_cache(plan, allow_online=True, auto_refresh=True).saved
    native_cache.fetch_official_icon.assert_called_once()


def test_offline_fallback_copy_and_backup_corrupt_file(cache):
    service, target, data = cache
    target.write_bytes(b"bad")
    service.icon_output_dir.mkdir()
    (service.icon_output_dir / target.name).write_bytes(data)
    result = native_cache.fill_cache(native_cache.inspect_cache(service), allow_online=False, auto_refresh=False)
    assert result.saved == 1 and target.read_bytes() == data
    assert len(result.backups) == 1 and result.backups[0].read_bytes() == b"bad"
    native_cache.fetch_official_icon.assert_not_called()
    native_cache.refresh_icon_cache.assert_not_called()


@pytest.mark.parametrize("online", [False, True])
def test_no_icon_no_write(cache, online):
    service, target, _ = cache
    native_cache.fetch_official_icon.return_value = b"html"
    result = native_cache.fill_cache(native_cache.inspect_cache(service), allow_online=online, auto_refresh=True)
    assert not result.saved and len(result.errors) == 1 and not target.exists()
    assert native_cache.fetch_official_icon.called is online
    native_cache.refresh_icon_cache.assert_not_called()


def test_concurrent_download_not_replaced(cache):
    service, target, data = cache
    def download(*args):
        target.write_bytes(b"Steam wrote this during download")
        return data
    native_cache.fetch_official_icon.side_effect = download
    result = native_cache.fill_cache(native_cache.inspect_cache(service), allow_online=True, auto_refresh=False)
    assert result.errors and target.read_bytes() == b"Steam wrote this during download"


@pytest.fixture
def hosts(tmp_path, monkeypatch):
    path = tmp_path / "hosts"
    path.write_bytes(
        b"\xef\xbb\xbf127.0.0.1 cdn.cloudflare.steamstatic.com #S302\r\n"
        b"127.0.0.1 other.example #S302\r\n"
        b"127.0.0.1 shared.fastly.steamstatic.com #manual\n"
        b"127.0.0.1 media.steampowered.com extra.example #S302\n"
        b"::1 media.steampowered.com #S302\n"
        b"127.0.0.1 shared.fastly.steamstatic.com #S302\r\n"
        b"# 127.0.0.1 media.steampowered.com #S302\n"
        b"0.0.0.0 media.steampowered.com #S302\r\n"
        b"# unrelated \xff"
    )
    monkeypatch.setattr(steam_hosts, "system_hosts", lambda: path)
    monkeypatch.setattr(steam_hosts, "_refused", Mock(side_effect=lambda addr: addr == "127.0.0.1"))
    return path


def test_hosts_preview_no_write_and_exact_scope(hosts):
    before = hosts.read_bytes()
    plan = steam_hosts.inspect_hosts()
    assert list(hosts.parent.iterdir()) == [hosts] and hosts.read_bytes() == before
    assert plan.domains == ("cdn.cloudflare.steamstatic.com", "shared.fastly.steamstatic.com",
                            "media.steampowered.com")
    assert steam_hosts._refused.call_count == 2
    backup = steam_hosts.apply_confirmed_hosts(plan)
    assert backup.read_bytes() == before
    updated = hosts.read_bytes()
    prefix = b"# SteamIconFixer disabled: "
    assert updated.count(prefix) == 4 and updated.replace(prefix, b"") == before
    assert prefix + b"127.0.0.1 shared.fastly.steamstatic.com #manual" in updated
    assert prefix + b"0.0.0.0 media.steampowered.com" in updated
    assert prefix + b"::1" not in updated and prefix + b"127.0.0.1 media.steampowered.com extra" not in updated
    assert not steam_hosts.inspect_hosts().domains


def test_confirmed_restore_rechecks_backup_and_preserves_previous_version(hosts):
    original = hosts.read_bytes()
    assert not steam_hosts.inspect_hosts_restore().domains
    repair = steam_hosts.inspect_hosts()
    backup = steam_hosts.apply_confirmed_hosts(repair)
    fixed = hosts.read_bytes()
    restore = steam_hosts.inspect_hosts_restore()
    assert restore.restoring and restore.domains == repair.domains
    assert hosts.read_bytes() == fixed
    assert restore.updated == original
    backup_of_fixed = steam_hosts.apply_confirmed_hosts(restore)
    assert hosts.read_bytes() == original and backup.read_bytes() == original
    assert backup_of_fixed.read_bytes() == fixed
    assert not steam_hosts.inspect_hosts_restore().domains


@pytest.mark.parametrize("edit", ["current", "backup", "deleted"])
def test_restore_refuses_changes_after_preview(hosts, edit):
    backup = steam_hosts.apply_confirmed_hosts(steam_hosts.inspect_hosts())
    restore = steam_hosts.inspect_hosts_restore()
    if edit == "deleted":
        backup.unlink()
    else:
        path = hosts if edit == "current" else backup
        path.write_bytes(path.read_bytes() + b"\n# user edit\n")
    current = hosts.read_bytes()
    assert not steam_hosts.inspect_hosts_restore().domains
    with pytest.raises(FileExistsError):
        steam_hosts.apply_confirmed_hosts(restore)
    assert hosts.read_bytes() == current


def test_restore_rejects_unrelated_hosts_entry(hosts):
    prior = b"127.0.0.1 unrelated.example #S302\n"
    hosts.write_bytes(b"# SteamIconFixer disabled: " + prior)
    hosts.with_name("hosts.SteamIconFixer-" + "a" * 32 + ".bak").write_bytes(prior)
    assert not steam_hosts.inspect_hosts_restore().domains


def test_proxy_starting_aborts_confirmed_repair(hosts, monkeypatch):
    plan = steam_hosts.inspect_hosts()
    monkeypatch.setattr(steam_hosts, "_refused", lambda _: False)
    with pytest.raises(FileExistsError):
        steam_hosts.apply_confirmed_hosts(plan)
    assert hosts.read_bytes() == plan.original and list(hosts.parent.iterdir()) == [hosts]


def test_hosts_modified_aborts_repair(hosts):
    plan = steam_hosts.inspect_hosts()
    hosts.write_bytes(b"changed")
    with pytest.raises(FileExistsError):
        steam_hosts.apply_confirmed_hosts(plan)
    assert hosts.read_bytes() == b"changed"


def test_no_overwrite_without_backup(tmp_path):
    path = tmp_path / "sample"
    path.write_bytes(b"first")
    with pytest.raises(FileExistsError):
        install_file(path, None, b"second")
    assert path.read_bytes() == b"first"
    assert list(tmp_path.iterdir()) == [path]


def test_timeout_and_network_failure_are_not_refusal(monkeypatch):
    sock = Mock()
    sock.return_value.__enter__ = Mock(return_value=sock)
    sock.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(steam_hosts.socket, "socket", sock)
    for code in (0, 10060, 10051):
        sock.connect_ex.return_value = code
        assert not steam_hosts._refused("127.0.0.1")
    sock.connect_ex.return_value = 10061
    assert steam_hosts._refused("127.0.0.1")


def test_native_cache_does_not_recreate_removed_directory(cache):
    service, target, _ = cache
    plan = native_cache.inspect_cache(service)
    target.parent.rename(target.parent.with_name("moved"))
    with pytest.raises(FileNotFoundError):
        native_cache.fill_cache(plan, allow_online=True, auto_refresh=False)
    assert not target.parent.exists()
    native_cache.fetch_official_icon.assert_not_called()


@pytest.mark.parametrize("cross_volume", [False, True])
@pytest.mark.parametrize("fail", [False, True])
def test_atomic_writes_clean_up_on_both_volumes(tmp_path, monkeypatch, cross_volume, fail):
    from steam_icon_fixer import safe_files

    temp = tmp_path / "system-temp"
    temp.mkdir()
    target = tmp_path / "Desktop"
    target.mkdir()
    path = target / "game.url"
    path.write_bytes(b"old")
    monkeypatch.setattr(safe_files, "system_temp_dir", lambda: temp)
    if cross_volume:
        class OtherVolume:
            def stat(self):
                return Mock(st_dev=target.stat().st_dev + 1)

        monkeypatch.setattr(safe_files, "system_temp_dir", OtherVolume)
    staged_in = target if cross_volume else temp
    fsync = safe_files.os.fsync

    def check_staging(fd):
        assert len(list(staged_in.glob(".SteamIconFixer-*.tmp"))) == 1
        assert path.read_bytes() == b"old"
        if fail:
            raise OSError("interrupted")
        fsync(fd)

    monkeypatch.setattr(safe_files.os, "fsync", check_staging)
    if fail:
        with pytest.raises(OSError, match="interrupted"):
            install_file(path, b"old", b"new", keep_backup=False)
    else:
        install_file(path, b"old", b"new", keep_backup=False)
    assert path.read_bytes() == (b"old" if fail else b"new")
    assert set(tmp_path.rglob("*")) == {temp, target, path}
