"""Desktop workflow tests use a temporary Steam library and no shell actions."""

import threading
import time
import tkinter as tk
from pathlib import Path
from string import Formatter
from unittest.mock import Mock

import customtkinter as ctk
import pytest

from steam_icon_fixer.gui import SteamIconFixerApp
from steam_icon_fixer.gui_widgets import read_preview
from steam_icon_fixer.i18n import TRANSLATIONS
from steam_icon_fixer.models import ShortcutEntry, ShortcutStatus, SteamGame
from steam_icon_fixer.service import SteamIconFixerService
from tests.test_service_and_cli import _setup_mock_steam_env


def test_translation_placeholders_match():
    def fields(text):
        return {name for _, name, _, _ in Formatter().parse(text) if name}

    for key, text in TRANSLATIONS["en"].items():
        assert fields(text) == fields(TRANSLATIONS["zh"][key]), key


def test_preview_handles_disappearing_or_corrupt_icon(tmp_path):
    file = tmp_path / "game.ico"
    entry = ShortcutEntry(tmp_path / "game.url", "1", "Game", "", str(file), 0, ShortcutStatus.OK)
    assert read_preview(entry) is None
    file.write_bytes(b"bad")
    assert read_preview(entry) is None


def test_desktop_workflow(tmp_path, monkeypatch):
    steam, desktop, backups = _setup_mock_steam_env(tmp_path)
    monkeypatch.setattr(SteamIconFixerService, "default_scan_dirs", lambda _: [desktop])
    monkeypatch.setattr(SteamIconFixerService, "default_desktop_dir", lambda _: desktop)
    monkeypatch.setattr("steam_icon_fixer.service.refresh_icon_cache", Mock(return_value=(True, "")))
    confirm = Mock(return_value=False)
    monkeypatch.setattr("steam_icon_fixer.gui.messagebox.askyesno", confirm)
    scan = SteamIconFixerService.scan_shortcuts

    def check_thread(*args, **kwargs):
        assert threading.current_thread() is not threading.main_thread()
        return scan(*args, **kwargs)

    monkeypatch.setattr(SteamIconFixerService, "scan_shortcuts", check_thread)
    system_mode = Mock(return_value=0)
    monkeypatch.setattr(ctk.AppearanceModeTracker, "detect_appearance_mode", system_mode)
    ctk.set_appearance_mode("dark")
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        if "display" in str(exc).lower():
            pytest.skip("Tk needs a display")
        raise

    errors = []
    root.report_callback_exception = lambda _, error, _tb: errors.append(error)

    def wait(until=None):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            root.update()
            if errors:
                raise errors[0]
            if until() if until else not app.busy and app.service:
                return
            time.sleep(0.01)
        pytest.fail(f"GUI timeout: {app.history}")

    try:
        app = SteamIconFixerApp(root, lang="zh", steam_path=steam, backup_root=backups)
        assert app.theme == "system" and ctk.get_appearance_mode() == "Light"
        assert app.t("system") in app.btn_theme.cget("text")
        assert not app.options["animations"].get() and not app.motion.enabled
        app.options["online"].set(False)
        app.options["auto_refresh"].set(False)
        wait()
        assert app.scanned and app.entries[0].needs_fix

        # The icon source is no longer a choice: every shortcut uses Steam's
        # official desktop clienticon ICO.
        assert "icon_source" not in app.policy()
        assert not any(isinstance(w, ctk.CTkRadioButton) for row in app.top.winfo_children()
                       for w in row.winfo_children())
        # Neither a shell refresh nor an unchanged re-scan should rebuild the list.
        home = app.top.winfo_children()[0]
        deck_y = app.deck.winfo_y()
        with monkeypatch.context() as refresh:
            quick = Mock(return_value=(True, ""))
            refresh.setattr(app.service, "refresh_cache", quick)
            app.refresh()
            app.refresh()
            wait()
            quick.assert_called_once_with(deep=False)
            assert app.feedback.state == "success"
            assert app.feedback._delay is not None
            assert app.deck.winfo_y() == deck_y and home.winfo_exists()
            app.reload()
            wait()
            assert home.winfo_exists() and app.feedback.state == "idle"

            # A slow result must not replace a newer notice on a different page.
            pause = threading.Event()

            def slow_refresh(**kwargs):
                pause.wait(timeout=4)
                return True, ""

            refresh.setattr(app.service, "refresh_cache", slow_refresh)
            app.refresh()
            wait(lambda: app.feedback.state == "working")
            assert app.deck.winfo_y() == deck_y and home.winfo_exists()
            app.navigate("settings")
            app._notify("New status")
            pause.set()
            wait(lambda: "desktop" not in app.reads)
            assert app.page == "settings" and app.feedback.message == "New status"
            app.navigate("repair")
            refresh.setattr(app.service, "refresh_cache", Mock(return_value=(False, "Access denied")))
            app.refresh()
            wait()
            assert app.feedback.state == "warning" and app.feedback.message == "Access denied"
            assert app.feedback._delay is None
            assert home.winfo_exists()

        app.feedback.begin("Working")
        app.feedback.progress("2/3", 1, 3)
        wait(lambda: app.feedback.state == "working" and app.feedback._settled)
        assert app.feedback._value == 1 / 3
        app.feedback.progress("3/3", 2, 3)
        wait(lambda: app.feedback._settled)
        assert app.feedback._value == 2 / 3
        app.feedback.clear()
        app.repair()
        wait()
        entry = app.entries[0]
        assert not entry.needs_fix and app.previews[entry.path].size == (80, 80)
        assert app.t("saved") in app.notice

        app.navigate("create")
        wait()
        assert [game.appid for game in app.games] == ["570"]
        assert "icon_source" not in app.policy()
        assert not any(isinstance(w, ctk.CTkRadioButton) for row in app.top.winfo_children()
                       for w in row.winfo_children())
        game = app.games[0]
        game.name, game.manifest_name = "\u793a\u4f8b", "Dota 2"
        app.query = "dota"
        app.game_rows()
        assert app.filtered == [game] and app.game_slots[0][1].cget("text") == game.name
        game.name, game.manifest_name = "Dota 2", ""
        app.query = ""
        app.game_rows()
        check = app.rows.winfo_children()[0].winfo_children()[0]
        check.toggle()
        assert app.selected == {"570"}
        current_rows = app.rows
        with monkeypatch.context() as cached:
            find = Mock(side_effect=AssertionError("Unexpected repeat scan"))
            cached.setattr(app.service, "find_missing_shortcuts", find)
            app.navigate("settings")
            app.navigate("repair")
            app.navigate("create")
            wait()
            assert app.rows is current_rows and check.winfo_exists() and check.get()
            find.assert_not_called()
        check.toggle()
        assert not app.selected
        app.toggle_all()
        app.query = "no match"
        app.game_rows()
        assert app.selected == {"570"} and not app.filtered
        app.query = ""
        app.game_rows()
        app.create_selected()
        wait()
        assert not app.games and (desktop / "Dota 2.url").is_file()
        app.navigate("backups")
        wait()
        assert len(app.snapshots) == 2
        added = next(s for s in app.snapshots if s.action == "create")
        app.modify_backup(added, False)
        assert not app.busy and (desktop / "Dota 2.url").is_file()
        confirm.return_value = True
        app.modify_backup(added, False)
        wait()
        assert not (desktop / "Dota 2.url").exists()
        app.modify_backup(added, True)
        wait()
        assert len(app.snapshots) == 1
        app.modify_backup(app.snapshots[0], False)
        wait()
        app.navigate("repair")
        wait()
        assert app.entries[0].needs_fix
        app.navigate("settings")
        app.set_language("English")
        assert app.tr.lang == "en"
        wait()
        assert app.top.winfo_height() < 10 and app.footer.winfo_height() >= 30
        app.toggle_log()
        cache = Mock(return_value=(True, ""))
        monkeypatch.setattr(app.service, "refresh_cache", cache)
        confirm.return_value = False
        app.refresh(deep=True)
        cache.assert_not_called()
        confirm.return_value = True
        app.refresh(deep=True)
        wait()
        cache.assert_called_once_with(deep=True)
        app.change_folders([])
        app.navigate("repair")
        wait()
        assert app.scanned and not app.entries
        with monkeypatch.context() as invalid:
            invalid.setattr(
                app.service, "scan_shortcuts", Mock(side_effect=OSError("Test folder unavailable"))
            )
            app.reload()
            wait()
            assert not app.scanned and "Test folder unavailable" in app.notice
        app.change_folders([desktop])
        app.reload()
        wait()
        assert app.scanned and app.entries and not app.notice
        # A delayed page load must not hijack navigation or replace newer data.
        gate = threading.Event()
        late = threading.Event()
        games = [SteamGame(str(i), f"Game {i}", "mock", steam) for i in range(24)]

        def slow(*args, **kwargs):
            gate.wait(timeout=4)
            late.set()
            return [], 0

        with monkeypatch.context() as reads:
            reads.setattr(app.service, "find_missing_shortcuts", slow)
            app.navigate("create")
            assert app.busy
            app.navigate("settings")
            assert app.page == "settings"
            app.set_steam(steam)
            wait()
            reads.setattr(app.service, "find_missing_shortcuts", lambda *a, **kw: (games, len(games)))
            app.navigate("create")
            wait()
            gate.set()
            wait(lambda: late.is_set())
            assert app.games == games
            first = app.game_slots[0][1]
            first.toggle()
            app.game_rows(1)
            assert app.game_slots[0][1] is first and not first.get()
            assert first.cget("text") == "Game 16"
            app.game_rows(0)
            assert first.get()
            app.options["animations"].set(False)
            app.option_changed("animations")
            app.rows._parent_canvas.yview_moveto(0.2)
            wait()
            scroll = app.rows._parent_canvas.yview()
            app.navigate("repair")
            app.navigate("create")
            wait()
            assert app.motion._timer is None
            assert app.rows._parent_canvas.yview() == scroll
            assert app.selected == {"0"}
        app.navigate("repair")
        wait()
        app.service.steam_path = None
        app._invalidate("create")
        app.navigate("create")
        wait()

        # Win11 workbench checks: persistent left status/recent cards, fixed footer, Tab focus & hidden-page unmapping
        app.set_steam(steam)
        wait()
        app.navigate("repair")
        wait()
        assert app.side.winfo_ismapped()
        assert len(app.recent_lines) >= 1 and app.recent_label.cget("text")
        deck_y_win11 = app.deck.winfo_y()
        app._notify("Win11 workbench status check")
        root.update()
        assert app.deck.winfo_y() == deck_y_win11
        assert "Win11 workbench status check" in app.recent_label.cget("text")
        app.navigate("settings")
        wait()
        app._notify("Theme test", warning=True)
        light_bg = app.feedback.cget("bg")
        system_mode.return_value = 1
        wait(lambda: ctk.get_appearance_mode() == "Dark")
        assert app.feedback.cget("bg") != light_bg
        app._cycle_theme()
        assert app.theme == "light" and ctk.get_appearance_mode() == "Light"
        assert app.t("light") in app.settings_summary.get()
        app._cycle_theme()
        assert app.theme == "dark" and ctk.get_appearance_mode() == "Dark"
        system_mode.return_value = 0
        app._reset_all_settings()
        wait()
        assert "icon_source" not in app.policy()
        assert app.theme == "system" and ctk.get_appearance_mode() == "Light"
        assert app.t("system") in app.settings_summary.get()
        assert app.t("system") in app.btn_theme.cget("text")
        # Active page is mapped and buttons join Tab order; hidden pages are unmapped (skipped by Tab)
        assert tk.Frame.cget(app.btn_primary_action, "takefocus") == "1"
        assert tk.Frame.cget(app.rescan, "takefocus") == "1"
        for page_name, view in app.views.items():
            assert bool(view.frame.winfo_ismapped()) is (page_name == app.page)
        assert not errors
    finally:
        root.destroy()


def test_repeated_preview_reuses_pixels_until_icon_changes(tmp_path):
    icon = tmp_path / "game.ico"
    icon.write_bytes((Path(__file__).parents[1] / "src" / "steam_icon_fixer" / "app.ico").read_bytes())
    entry = ShortcutEntry(tmp_path / "game.url", "1", "Game", "", str(icon), 0, ShortcutStatus.OK)
    first = read_preview(entry)
    assert first is not None and read_preview(entry) is first
    icon.write_bytes(b"invalid")
    assert read_preview(entry) is None
