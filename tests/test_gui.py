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
    steam, desktop = _setup_mock_steam_env(tmp_path)
    monkeypatch.setattr(SteamIconFixerService, "default_scan_dirs", lambda _: [desktop])
    monkeypatch.setattr(SteamIconFixerService, "default_desktop_dir", lambda _: desktop)
    monkeypatch.setattr("steam_icon_fixer.service.get_public_desktop_dir", lambda: tmp_path / "Public")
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
        app = SteamIconFixerApp(root, lang="zh", steam_path=steam)
        assert app.theme == "system" and ctk.get_appearance_mode() == "Light"
        assert app.t("system") in app.btn_theme.cget("text")
        assert not app.options["animations"].get() and not app.motion.enabled
        app.options["online"].set(False)
        app.options["auto_refresh"].set(False)
        wait()
        assert app.scanned and app.entries[0].needs_fix

        # Exercise the real Tk bindings without moving the user's mouse.
        tip = app.action_tip
        bubble = tip.bubble
        tip.DELAY_MS = 35

        def hover(btn, key):
            btn._canvas.event_generate("<Enter>")
            wait(lambda: bubble.winfo_ismapped() and bubble.cget("text") == app.t(key))
            assert bubble.winfo_rootx() >= app.action_card.winfo_rootx() + app.action_card.winfo_width()
            assert bubble.winfo_rootx() + bubble.winfo_width() <= root.winfo_rootx() + root.winfo_width()
            assert bubble.winfo_height() > 15
            btn._canvas.event_generate("<Leave>")
            btn._text_label.event_generate("<Enter>")
            root.update()
            assert bubble.winfo_ismapped() and tip.timer is None
            btn._text_label.event_generate("<Leave>")
            wait(lambda: not bubble.winfo_ismapped())

        app.btn_diagnose._canvas.event_generate("<Enter>")
        assert not bubble.winfo_ismapped()
        app.btn_diagnose._canvas.event_generate("<Leave>")
        wait(lambda: tip.timer is None)
        assert not bubble.winfo_ismapped()
        hover(app.btn_diagnose, "tip_diagnose")
        app.btn_primary_action._canvas.event_generate("<Enter>")
        wait(lambda: bubble.winfo_ismapped())
        root.event_generate("<Escape>")
        if root.focus_displayof() is not None:
            assert tip.active is None
        else:
            # Headless Tk servers can ignore synthetic keyboard events.
            assert root.bind("<Escape>")
            tip.hide()
        hover(app.btn_primary_action, "tip_repair")
        hover(app.rescan, "tip_scan")
        hover(app.btn_refresh_desktop, "tip_refresh")
        app.options["force"].set(True)
        hover(app.btn_primary_action, "tip_force")
        app.options["force"].set(False)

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
            app.btn_refresh_desktop._canvas.event_generate("<Enter>")
            wait(lambda: bubble.winfo_ismapped())
            app.btn_refresh_desktop._canvas.event_generate("<ButtonPress-1>")
            assert tip.active is None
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
        assert set(app.nav) == {"repair", "create", "settings"}
        hover(app.btn_primary_action, "tip_create")

        app.navigate("create")
        wait()
        assert [game.appid for game in app.games] == ["570", "730"]
        assert app.present == {"730"} and not app.selected
        assert app.game_count.cget("text") == app.t("game_counts", total=2, present=1, missing=1)
        _, locked, badge = app.game_slots[1]
        assert locked.get() and locked.cget("state") == "disabled" and badge.winfo_ismapped()
        locked.toggle()
        assert locked.get() and not app.selected and app.add_button.cget("state") == "disabled"
        app.query = "730"
        app.game_rows()
        assert app.game_slots[0][1].get() and app.select_button.cget("state") == "disabled"
        app.toggle_all()
        assert not app.selected
        app.query = ""
        app.game_rows()
        assert not app.game_slots[0][1].get() and app.game_slots[0][1].cget("state") == "normal"
        assert not app.game_slots[0][2].winfo_manager()
        hover(app.rescan, "tip_games")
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
        check = app.game_slots[0][1]
        check.toggle()
        assert app.selected == {"570"}
        current_rows = app.rows
        with monkeypatch.context() as cached:
            find = Mock(side_effect=AssertionError("Unexpected repeat scan"))
            cached.setattr(app.service, "list_shortcut_status", find)
            app.navigate("settings")
            app.navigate("repair")
            app.navigate("create")
            wait()
            assert app.rows is current_rows and check.winfo_exists() and check.get()
            find.assert_not_called()
        check.toggle()
        assert not app.selected
        app.toggle_all()
        assert locked.get() and app.selected == {"570"}
        app.toggle_all()
        assert locked.get() and not app.selected
        app.toggle_all()
        app.query = "no match"
        app.game_rows()
        assert app.selected == {"570"} and not app.filtered
        app.query = ""
        app.game_rows()
        app.create_selected()
        wait()
        assert (desktop / "Dota 2.url").is_file()
        assert app.present == {"570", "730"} and not app.selected
        assert len(list(desktop.glob("*.url"))) == 2
        assert all(c.get() and c.cget("state") == "disabled" for _, c, _ in app.game_slots[:2])
        assert app.select_button.cget("state") == app.add_button.cget("state") == "disabled"
        (desktop / "Dota 2.url").unlink()
        app._invalidate("create")
        app.navigate("settings")
        app.set_language("English")
        assert app.tr.lang == "en"
        wait()
        assert app.top.winfo_height() < 10 and app.footer.winfo_height() >= 30
        app.navigate("create")
        wait()
        assert app.present == {"730"}
        assert app.game_slots[1][2].cget("text") == "Shortcut exists"
        # Steam creates a differently named shortcut after the user selects the game.
        app.toggle_all()
        assert app.selected == {"570"}
        late_url = desktop / "Different title.url"
        late_url.write_text("[InternetShortcut]\nURL=steam://run/570\n")
        app.create_selected()
        wait()
        assert app.present == {"570", "730"} and not app.selected
        assert not (desktop / "Dota 2.url").exists()
        late_url.unlink()
        app.navigate("settings")
        wait()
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
        hover(app.btn_primary_action, "tip_settings")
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
            return [], set()

        with monkeypatch.context() as reads:
            reads.setattr(app.service, "list_shortcut_status", slow)
            app.loaded_at["create"] = time.monotonic() - 31
            app.navigate("create")
            assert app.busy
            app.navigate("settings")
            assert app.page == "settings"
            app.set_steam(steam)
            wait()
            reads.setattr(app.service, "list_shortcut_status", lambda *a, **kw: (games, {"17"}))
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
            assert app.game_slots[1][1].get() and app.game_slots[1][1].cget("state") == "disabled"
            app.game_rows(0)
            assert not app.game_slots[1][1].get() and app.game_slots[1][1].cget("state") == "normal"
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
        # Both one-shot actions preview before writing. Never use the real hosts file.
        with monkeypatch.context() as maintenance:
            from steam_icon_fixer.steam_hosts import HostsPlan
            preview = HostsPlan(b"old", b"new", ("cdn.cloudflare.steamstatic.com",))
            apply = Mock(return_value=tmp_path / "hosts.bak")
            maintenance.setattr("steam_icon_fixer.diagnostics.inspect_hosts", Mock(return_value=preview))
            maintenance.setattr("steam_icon_fixer.diagnostics.apply_confirmed_hosts", apply)
            maintenance.setattr("steam_icon_fixer.gui.apply_confirmed_hosts", apply)
            maintenance.setattr("steam_icon_fixer.gui.messagebox.showinfo", Mock())
            confirm.return_value = False
            assert app.btn_diagnose.winfo_ismapped()
            assert app.btn_diagnose.cget("text") == app.t("diag_button")
            app.btn_diagnose.invoke()
            wait()
            assert preview.domains[0] in confirm.call_args.args[1]
            assert confirm.call_args.kwargs["default"] == "no"
            apply.assert_not_called()
            confirm.side_effect = [True, False]
            app.check_icons()
            wait()
            apply.assert_not_called()
            assert "hosts" in confirm.call_args.args[1]
            assert confirm.call_args.kwargs["default"] == "no"
            confirm.side_effect = None
            confirm.return_value = True
            app.check_icons()
            wait()
            apply.assert_called_once_with(preview)
            undo = HostsPlan(b"new", b"old", preview.domains, restoring=True)
            maintenance.setattr("steam_icon_fixer.gui.inspect_hosts_restore", Mock(return_value=undo))
            confirm.return_value = False
            app.restore_hosts()
            wait()
            assert confirm.call_args.args[0] == app.t("hosts_restore")
            assert confirm.call_args.kwargs["default"] == "no"
            apply.assert_called_once_with(preview)
            confirm.return_value = True
            app.restore_hosts()
            wait()
            apply.assert_called_with(undo)
            ico = next((steam / "steam/games").glob("*.ico"))
            data = ico.read_bytes()
            ico.unlink()
            app.service.icon_output_dir = tmp_path / "local-cache"
            app.service.icon_output_dir.mkdir()
            (app.service.icon_output_dir / ico.name).write_bytes(data)
            confirm.return_value = False
            app.check_cache()
            wait()
            assert not ico.exists()
            confirm.return_value = True
            app.check_cache()
            wait()
            assert ico.read_bytes() == data
            assert app.page == "settings" and app.watch is None
        assert not app.options["watch"].get() and app.watch is None
        monkeypatch.setattr("steam_icon_fixer.gui.POLL_MS", 50)
        monkeypatch.setattr("steam_icon_fixer.desktop_watch.SETTLE_SECONDS", 0.05)
        app.options["watch"].set(True)
        app.option_changed("watch")
        wait(lambda: app.watch.known is not None)
        incoming = desktop / "Steam New.url"
        incoming.write_text("[InternetShortcut]\nURL=steam://rungameid/570\n")
        wait(lambda: not app.busy and "Steam New" in app.notice)
        assert "IconFile=" in incoming.read_text()
        assert app.page == "settings"
        app.options["watch"].set(False)
        app.option_changed("watch")
        assert app.watch is None and app.watch_timer is None and "watch" not in app.reads
        app._notify("Theme test", warning=True)
        light_bg = app.feedback.cget("bg")
        system_mode.return_value = 1
        wait(lambda: ctk.get_appearance_mode() == "Dark")
        assert app.feedback.cget("bg") != light_bg
        hover(app.btn_diagnose, "tip_diagnose")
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


def test_create_tab_tracks_steam_language_without_renaming_shortcuts(tmp_path, monkeypatch):
    from steam_icon_fixer import steam_names
    from tests.test_steam_names import TITLE, _cache

    steam, desktop = _setup_mock_steam_env(tmp_path)
    _cache(steam, 42)
    original = desktop / "Counter-Strike 2.url"
    before = original.read_bytes()
    language = Mock(return_value="schinese")
    monkeypatch.setattr(steam_names, "client_language", language)
    monkeypatch.setattr(SteamIconFixerService, "default_scan_dirs", lambda _: [desktop])
    monkeypatch.setattr(SteamIconFixerService, "default_desktop_dir", lambda _: desktop)
    monkeypatch.setattr("steam_icon_fixer.service.get_public_desktop_dir", lambda: None)
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        if "display" in str(exc).lower():
            pytest.skip("Tk needs a display")
        raise

    errors = []
    root.report_callback_exception = lambda _, error, _tb: errors.append(error)

    def wait(ready):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            root.update()
            if errors:
                raise errors[0]
            if ready() and not app.busy:
                return
            time.sleep(0.01)
        pytest.fail(f"Stale titles: {app.games_language}, {app.games}")

    try:
        app = SteamIconFixerApp(root, lang="en", steam_path=steam)
        app.options["online"].set(False)
        app.options["auto_refresh"].set(False)
        wait(lambda: app.scanned)
        app.navigate("create")
        wait(lambda: app.games_language == "schinese")
        check = app.game_slots[0][1]
        assert check.cget("text") == TITLE and app.tr.lang == "en"
        check.toggle()
        assert app.selected == {"570"}
        app.navigate("settings")
        assert app.language_timer is None
        language.return_value = "japanese"
        app.navigate("create")
        assert app.busy  # A new Steam locale invalidates even a fresh list.
        wait(lambda: app.games_language == "japanese")
        assert check.cget("text") == "JP" and check.get()

        # An open tab should pick up changes without polling the game library.
        language.return_value = "english"
        wait(lambda: app.games_language == "english")
        assert check.cget("text") == "Library Default" and check.get()
        app.query = "dota"
        app.game_rows()
        assert [g.appid for g in app.filtered] == ["570"]
        app.query = ""
        app.game_rows()

        # A click just before the next language check must use the new name.
        language.return_value = "schinese"
        app.create_selected()
        wait(lambda: app.present == {"570", "730"})
        assert (desktop / (TITLE + ".url")).is_file()
        language.return_value = "japanese"
        wait(lambda: app.games_language == "japanese")
        assert {c.cget("text") for _, c, _ in app.game_slots[:2]} == {"Counter-Strike 2", "JP"}
        assert all(c.get() and c.cget("state") == "disabled" for _, c, _ in app.game_slots[:2])
        assert {p.name for p in desktop.iterdir()} == {original.name, TITLE + ".url"}
        assert original.read_bytes() == before
    finally:
        root.destroy()
