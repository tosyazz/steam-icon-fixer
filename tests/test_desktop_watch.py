"""New desktop shortcuts only. Never interact with the real desktop or CDN."""

import os

import pytest

from steam_icon_fixer import desktop_watch
from steam_icon_fixer.desktop_watch import DesktopWatch
from steam_icon_fixer.service import SteamIconFixerService
from steam_icon_fixer.url_shortcut import parse_shortcut_file
from tests.test_service_and_cli import _setup_mock_steam_env


@pytest.fixture
def env(tmp_path, monkeypatch):
    steam, desktop = _setup_mock_steam_env(tmp_path)
    now = [0]
    monkeypatch.setattr(desktop_watch, "monotonic", lambda: now[0])
    service = SteamIconFixerService(steam)
    watch = DesktopWatch(desktop)
    assert watch.poll() == []
    return watch, service, desktop, now


def shortcut(path, icon=""):
    path.write_text(f"[InternetShortcut]\nURL=steam://rungameid/570\nIconFile={icon}\n")


def test_new_only_wait_for_stable_write(env):
    watch, service, desktop, now = env
    old = desktop / "Counter-Strike 2.url"
    old.touch()
    added = desktop / "new.URL"
    added.write_bytes(b"")
    assert not watch.poll()
    now[0] += 6
    shortcut(added)
    assert not watch.poll()
    now[0] += 6
    entries = watch.poll()
    assert [e.path for e in entries] == [added]
    results = service.repair_shortcuts(
        entries, before_write=watch.unchanged, allow_online=False, auto_refresh=False,
    )
    assert results[0].success
    assert not watch.complete(results[0])
    assert not parse_shortcut_file(added).needs_fix
    now[0] += 100
    assert not watch.poll() and not watch.pending


def test_skip_healthy_not_steam_remote_and_deleted(env):
    watch, service, desktop, now = env
    ico = next((service.steam_path / "steam" / "games").glob("*.ico"))
    shortcut(desktop / "healthy.url", ico)
    shortcut(desktop / "remote.url", r"\\example.invalid\icons\game.ico")
    (desktop / "web.url").write_text("[InternetShortcut]\nURL=https://example.org\n")
    (desktop / "deleted.url").touch()
    assert not watch.poll()
    (desktop / "deleted.url").unlink()
    for delay in [6, 16, 61]:
        now[0] += delay
        assert not watch.poll()
    assert not watch.pending


def test_steam_finishes_downloading_during_grace_period(env):
    watch, service, desktop, now = env
    icon = desktop / "later.ico"
    shortcut(desktop / "new.url", icon)
    watch.poll()
    icon.write_bytes(next((service.steam_path / "steam" / "games").glob("*.ico")).read_bytes())
    now[0] += 6
    assert not watch.poll() and not watch.pending


def test_retry_then_recover_after_steam_cache_appears(env):
    watch, service, desktop, now = env
    new = desktop / "new.url"
    shortcut(new)
    watch.poll()
    cache = service.steam_path / "appcache" / "appinfo.vdf"
    original = cache.read_bytes()
    cache.unlink()
    for delay in (6, 15, 60):
        now[0] += delay
        entries = watch.poll()
        assert len(entries) == 1
        if delay == 60:
            cache.write_bytes(original)
        results = service.repair_shortcuts(
            entries, allow_online=False, auto_refresh=False, before_write=watch.unchanged,
        )
        assert watch.complete(results[0]) == (delay != 60)
        assert results[0].success == (delay == 60)
        assert not watch.poll()
    assert not parse_shortcut_file(new).needs_fix


def test_retries_stop_on_repeated_failure(env):
    watch, service, desktop, now = env
    shortcut(desktop / "new.url")
    watch.poll()
    service.steam_path = None
    for delay in (6, 15, 60):
        now[0] += delay
        results = service.repair_shortcuts(watch.poll(), auto_refresh=False)
        assert not results[0].success
        assert watch.complete(results[0]) == (delay != 60)
    now[0] += 1000
    assert not watch.poll() and not watch.pending


def test_file_replaced_while_downloading_is_not_overwritten(env):
    watch, service, desktop, now = env
    new = desktop / "new.url"
    shortcut(new)
    watch.poll()
    now[0] += 6
    entries = watch.poll()
    for ico in (service.steam_path / "steam" / "games").glob("*.ico"):
        data = ico.read_bytes()
        ico.unlink()

    def fetch(*args):
        new.write_bytes(b"changed")
        return data

    service._fetcher = fetch
    results = service.repair_shortcuts(entries, before_write=watch.unchanged, auto_refresh=False)
    assert results[0].action == "skipped"
    assert new.read_bytes() == b"changed"


def test_same_length_edit_with_preserved_timestamp_cancels_write(env):
    watch, service, desktop, now = env
    path = desktop / "new.url"
    shortcut(path)
    watch.poll()
    now[0] += 6
    assert watch.poll() and watch.unchanged(path)
    stamp = path.stat()
    path.write_bytes(path.read_bytes().replace(b"570", b"730"))
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert not watch.unchanged(path)


def test_hard_link_never_written(env):
    watch, service, desktop, now = env
    os.link(desktop / "Counter-Strike 2.url", desktop / "alias.url")
    watch.poll()
    now[0] += 6
    assert not watch.poll()
