"""SteamIconFixer Win11 two-column desktop tool UI. Only the Tk thread touches widgets."""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from collections import deque
from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path
from time import monotonic
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import __version__, steam_names
from .desktop_watch import POLL_MS, DesktopWatch
from .diagnostics import diagnose, repair_diagnosis
from .gui_feedback import Feedback
from .gui_motion import Motion, SmoothList
from .gui_widgets import (
    ACCENT,
    AMBER,
    ASSETS,
    BG,
    BLUE,
    CARD,
    CTRL,
    CTRL_BORDER,
    DIVIDER,
    EDGE,
    FONT,
    GOOD,
    GREEN,
    HOVER,
    MUTED,
    PRIMARY,
    PRIMARY_HOVER,
    R_CTRL,
    SCROLL,
    SCROLL_HOVER,
    SUB_CARD,
    TEXT,
    TINT,
    TINT_EDGE,
    WARN,
    ActionTip,
    attach_focus_ring,
    button,
    clear,
    divider,
    icon,
    label,
    panel,
    read_preview,
    status_pill,
    status_row,
    win_card,
)
from .i18n import Translator
from .models import ShortcutEntry, SteamGame
from .native_cache import fill_cache, inspect_cache
from .service import SteamIconFixerService
from .steam_hosts import apply_confirmed_hosts, inspect_hosts_restore
from .steam_locator import is_valid_steam_dir

PAGE_SIZE = 16
DEFAULT_THEME = "system"


def _apply_theme(mode: str) -> None:
    ctk.set_appearance_mode(mode)
    if mode == "system":
        # Switching back from a manual theme normally waits for the next polling tick.
        ctk.AppearanceModeTracker.init_appearance_mode()


class Page:
    """Persistent right-hand workspace layer with fixed top bar, Win11 scroll list, and fixed footer."""

    def __init__(self, deck, motion):
        self.frame = panel(deck, CARD)
        self.top = panel(self.frame, CARD, height=1)
        self.top.pack(fill="x")
        self.footer_edge = ctk.CTkFrame(self.frame, fg_color=EDGE, height=1, corner_radius=0)
        self.footer = panel(self.frame, CARD, height=1)
        self.footer.pack(side="bottom", fill="x")
        self.rows = SmoothList(
            self.frame,
            motion,
            fg_color=CARD,
            corner_radius=0,
            scrollbar_button_color=CARD,
            scrollbar_button_hover_color=SCROLL_HOVER,
        )
        self.rows.pack(fill="both", expand=True)
        self._scroll_visible = False
        self.rows.bind("<Configure>", self._size_scrollbar, add="+")
        self.rows._parent_canvas.bind("<Configure>", self._size_scrollbar, add="+")
        self.rendered = False
        self.batch = None
        self.resume_rows = None

    def show(self):
        if not self.frame.winfo_manager():
            self.frame.place(x=0, y=0, relwidth=1, relheight=1)
        self.frame.tkraise()

    def hide(self):
        if self.frame.winfo_manager():
            self.frame.place_forget()

    def set_footer_visible(self, visible: bool) -> None:
        if visible:
            if not self.footer_edge.winfo_manager():
                self.footer_edge.pack(side="bottom", fill="x", before=self.footer)
        else:
            if self.footer_edge.winfo_manager():
                self.footer_edge.pack_forget()
            self.footer.configure(height=1)

    def _size_scrollbar(self, _event):
        visible = self.rows.winfo_height() > self.rows._parent_canvas.winfo_height()
        if visible != self._scroll_visible:
            self._scroll_visible = visible
            self.rows.configure(scrollbar_button_color=SCROLL if visible else CARD)

    def stop_batch(self):
        if self.batch is not None:
            self.frame.after_cancel(self.batch)
            self.batch = None
        self.resume_rows = None
        self.rows.stop_scroll()

    def reset_list(self):
        self.stop_batch()
        clear(self.rows)
        clear(self.footer)
        self.set_footer_visible(False)
        self.rows._parent_canvas.yview_moveto(0)


class SteamIconFixerApp:
    """Win11 two-column tool workbench: fixed left control panel + right scrollable workspace."""

    def __init__(
        self,
        root: ctk.CTk,
        *,
        lang: str | None = None,
        steam_path: Path | str | None = None,
        theme: str | None = None,
    ) -> None:
        self.root = root
        self.tr = Translator(lang)
        self.t = self.tr.t
        self.theme = theme or DEFAULT_THEME
        _apply_theme(self.theme)
        self.settings_summary = tk.StringVar(root)
        self.page = "repair"
        self.notice = ""
        self.history = deque(maxlen=500)
        self.recent_lines = deque(maxlen=5)
        self.show_log = False
        self._running = False
        self.reads = {}
        self.loaded_at = {}
        self.motion = Motion(root)
        self.writing = False
        self.events = queue.SimpleQueue()
        self.service: SteamIconFixerService | None = None
        self.startup = partial(SteamIconFixerService, steam_path=steam_path)
        self.defaults: list[Path] = []
        self.folders: list[Path] = []
        self.entries: list[ShortcutEntry] = []
        self.previews = {}
        self.repaired = {}
        self.scanned = False
        self.issues_only = False
        self.shortcut_query = ""
        self.shortcut_search_timer = None
        self.games: list[SteamGame] = []
        self.games_language: str | None = None
        self.language_timer: str | None = None
        self.present: set[str] = set()
        self.selected: set[str] = set()
        self.tools_ready = False
        self.search_timer = None
        self.query = ""
        self.watch: DesktopWatch | None = None
        self.watch_timer = None
        self.confirming = False
        self.options = {
            key: tk.BooleanVar(root, value=key in ("online", "auto_refresh"))
            for key in ("recursive", "online", "auto_refresh", "force", "tools", "animations", "watch")
        }
        # Animations off by default for instant crisp Win11 tool responsiveness
        self.motion.enabled = self.options["animations"].get()

        root.title(self.t("app_title"))
        root.configure(fg_color=BG)
        if sys.platform == "win32":
            root.iconbitmap(str(ASSETS / "app.ico"))
        scale = ctk.ScalingTracker.get_window_scaling(root)
        width = min(1040, int(root.winfo_screenwidth() / scale) - 28)
        height = min(680, int(root.winfo_screenheight() / scale) - 88)
        root.minsize(min(840, width), min(520, height))
        root.geometry(f"{width}x{height}")
        root.protocol("WM_DELETE_WINDOW", self.close)

        self._build_topbar()
        self._build_workbench()
        self.action_tip = ActionTip(self.action_card, {
            self.btn_diagnose: lambda: self.t("tip_diagnose"),
            self.btn_primary_action: self._primary_hint,
            self.rescan: self._reload_hint,
            self.btn_refresh_desktop: lambda: self.t("tip_refresh"),
        })
        self._bind_shortcuts()
        self.initialize()

    # ------------------------------------------------------------------ Shell construction
    def _build_topbar(self) -> None:
        self.topbar = panel(self.root, CARD, height=48)
        self.topbar.pack(fill="x")
        self.topbar.pack_propagate(False)
        ctk.CTkFrame(self.root, fg_color=EDGE, height=1, corner_radius=0).pack(fill="x")

        brand = panel(self.topbar)
        brand.pack(side="left", padx=16)
        label(brand, "", image=icon("app", size=24), width=24).pack(side="left")
        label(brand, "SteamIconFixer", 15, TEXT, True).pack(side="left", padx=(8, 10))
        self.lbl_subtitle = label(brand, f"{self.t('subtitle')}  v{__version__}", 12, MUTED)
        self.lbl_subtitle.pack(side="left")

        right = panel(self.topbar)
        right.pack(side="right", padx=14)
        self.btn_theme = button(right, self._theme_btn_text(), self._cycle_theme, width=92, height=28)
        self.btn_theme.pack(side="right", padx=(6, 0))
        self.btn_lang = button(right, "中文 / EN", self._toggle_language, width=78, height=28)
        self.btn_lang.pack(side="right")

    def _build_workbench(self) -> None:
        self.body = panel(self.root, BG)
        self.body.pack(fill="both", expand=True, padx=14, pady=14)

        # ---- Left Fixed Control Panel (292px) ----
        self.side = panel(self.body, BG, width=292)
        self.side.pack(side="left", fill="y", padx=(0, 14))
        self.side.pack_propagate(False)

        # Card 1: Status Card
        self.status_card = win_card(self.side)
        self.status_card.pack(fill="x", pady=(0, 12))
        s_hdr = panel(self.status_card)
        s_hdr.pack(fill="x", padx=14, pady=(12, 8))
        self.lbl_status_card = label(s_hdr, self.t("status_card"), 13, TEXT, True)
        self.lbl_status_card.pack(side="left")
        self.status_badge = status_pill(s_hdr, self.t("badge_checking"), broken=False, width=88)
        self.status_badge.pack(side="right")
        divider(self.status_card, padx=14)

        self.stat_rows_box = panel(self.status_card)
        self.stat_rows_box.pack(fill="x", pady=(6, 10))
        self._build_status_rows()

        # Card 2: Quick Actions Card
        self.action_card = win_card(self.side)
        self.action_card.pack(fill="x", pady=(0, 12))
        actions_header = panel(self.action_card)
        actions_header.pack(fill="x", padx=14, pady=(8, 8))
        self.lbl_actions_card = label(actions_header, self.t("actions_card"), 13, TEXT, True)
        self.lbl_actions_card.pack(side="left")
        self.btn_diagnose = button(
            actions_header, self.t("diag_button"), self.check_icons, kind="soft", width=116, height=26
        )
        self.btn_diagnose.pack(side="right")

        self.btn_primary_action = button(
            self.action_card,
            self.t("repair_all"),
            self._on_primary_action,
            kind="primary",
            height=38,
            width=262,
        )
        self.btn_primary_action.pack(fill="x", padx=14, pady=(0, 10))

        sub_btns = panel(self.action_card)
        sub_btns.pack(fill="x", padx=14, pady=(0, 14))
        self.rescan = button(sub_btns, self.t("rescan"), self.reload, height=32, width=126)
        self.rescan.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.btn_refresh_desktop = button(
            sub_btns, self.t("refresh"), self.refresh, height=32, width=126
        )
        self.btn_refresh_desktop.pack(side="right", fill="x", expand=True, padx=(4, 0))

        # Card 3: Multi-Line Recent Status Card (qml-win11-tool-ui.md Section 6)
        self.recent_card = win_card(self.side)
        self.recent_card.pack(fill="both", expand=True)
        r_hdr = panel(self.recent_card)
        r_hdr.pack(fill="x", padx=14, pady=(12, 8))
        self.lbl_recent_card = label(r_hdr, self.t("recent_card"), 13, TEXT, True)
        self.lbl_recent_card.pack(side="left")
        divider(self.recent_card, padx=14)

        self.recent_label = label(
            self.recent_card,
            self.t("scanning"),
            12,
            MUTED,
            wraplength=258,
            justify="left",
            anchor="nw",
        )
        self.recent_label.pack(fill="both", expand=True, padx=14, pady=(10, 8))

        self.progress_bar = ctk.CTkProgressBar(
            self.recent_card,
            height=5,
            corner_radius=2,
            fg_color=DIVIDER,
            progress_color=PRIMARY,
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", padx=14, pady=(0, 12))

        # ---- Right Workspace Card (Fixed Tabs + Scrollable Body + Fixed Footer) ----
        self.right_card = win_card(self.body)
        self.right_card.pack(side="left", fill="both", expand=True)

        self.header = panel(self.right_card, CARD, height=48)
        self.header.pack(fill="x", padx=2, pady=(2, 0))
        self.header.pack_propagate(False)
        ctk.CTkFrame(self.right_card, fg_color=EDGE, height=1, corner_radius=0).pack(fill="x")

        self.tabs_bar = panel(self.header, CARD)
        self.tabs_bar.pack(side="left", padx=(12, 0), pady=8)
        self.nav: dict[str, ctk.CTkButton] = {}
        for key in ("repair", "create", "settings"):
            active = self.page == key
            btn = button(
                self.tabs_bar,
                self.t(key),
                partial(self.navigate, key),
                kind="tab_active" if active else "tab",
                height=30,
                width=84,
            )
            btn.pack(side="left", padx=(0, 4))
            self.nav[key] = btn

        self.feedback = Feedback(self.header, self.tabs_bar, None, self.motion)

        self.deck = panel(self.right_card, CARD)
        self.deck.pack(fill="both", expand=True, padx=2, pady=(0, 2))
        self.views = {
            name: Page(self.deck, self.motion) for name in ("repair", "create", "settings")
        }
        self.view.show()
        self.loading = panel(self.deck, CARD)

    def _build_status_rows(self) -> None:
        clear(self.stat_rows_box)
        self.val_steam = status_row(self.stat_rows_box, self.t("stat_steam"), self.t("badge_checking"), MUTED)
        self.val_total = status_row(self.stat_rows_box, self.t("stat_total"), "—", TEXT, bold=True)
        self.val_broken = status_row(self.stat_rows_box, self.t("stat_broken"), "—", TEXT, bold=True)
        self.val_scope = status_row(self.stat_rows_box, self.t("stat_scope"), "—", MUTED)

    def _bind_shortcuts(self) -> None:
        for idx, page in enumerate(("repair", "create", "settings"), start=1):
            self.root.bind(f"<Control-Key-{idx}>", lambda _e, p=page: self.navigate(p), add="+")
        self.root.bind("<F5>", lambda _e: self.reload(), add="+")

    # ------------------------------------------------------------------ Properties & Helpers
    @property
    def view(self):
        return self.views[self.page]

    @property
    def top(self):
        return self.view.top

    @property
    def footer(self):
        return self.view.footer

    @property
    def rows(self):
        return self.view.rows

    @property
    def busy(self):
        return (
            self._running
            or self.page in self.reads
            or (self.page == "repair" and "desktop" in self.reads)
            or (self.page in ("settings", "create") and self.view.batch is not None)
        )

    def _theme_btn_text(self) -> str:
        return f"{self.t('appearance')}: {self.t(self.theme)}"

    def _cycle_theme(self) -> None:
        order = ("light", "dark", "system")
        nxt = order[(order.index(self.theme) + 1) % len(order)]
        self._set_theme(nxt)

    def _set_theme(self, mode: str) -> None:
        self.theme = mode
        _apply_theme(mode)
        self.btn_theme.configure(text=self._theme_btn_text())
        self._update_settings_summary()

    def _toggle_language(self) -> None:
        self.set_language("English" if self.tr.lang == "zh" else "简体中文")

    def _push_recent(self, text: str) -> None:
        stamp = f"{datetime.now():%H:%M}  {text}"
        if not self.recent_lines or self.recent_lines[-1] != stamp:
            self.recent_lines.append(stamp)
        self.recent_label.configure(text="\n".join(self.recent_lines), text_color=TEXT)

    def _invalidate(self, *pages):
        for page in pages:
            self.views[page].rendered = False
            self.loaded_at.pop(page, None)
            self.reads.pop(page, None)
            if page == "repair":
                self.scanned = False

    def _loading(self, title):
        self.action_tip.hide()
        if not self.view.rendered and not self.notice:
            self.loading.place(x=0, y=0, relwidth=1, relheight=1)
            self.loading.tkraise()
        if not self.notice:
            self.feedback.begin(title)
            self._push_recent(title)
        self.rescan.configure(state="disabled")
        self.root.focus_set()

    def _submit(self, key, work, done):
        """Discard superseded results and deliver current results on the UI thread."""
        result = self.reads[key] = queue.SimpleQueue()

        def worker():
            try:
                data = work()
            except Exception as exc:  # noqa: BLE001 - report background errors to the UI
                result.put((False, str(exc) or type(exc).__name__))
            else:
                result.put((True, data))

        def poll():
            if self.reads.get(key) is not result:
                return
            if result.empty():
                self.root.after(12, poll)
                return
            del self.reads[key]
            done(*result.get())

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(8, poll)

    def _read(self, page, title, work, accept):
        self._loading(title)
        self._invalidate(page)

        def received(ok, data):
            if ok:
                accept(data)
                self.loaded_at[page] = monotonic()
            else:
                self._log(data)
                if page == self.page:
                    self._notify(f"{self.t('error')} · {data[:160]}", True)
            self.update_status_card()
            if self.page == page:
                if not self.notice:
                    self.feedback.clear()
                if self.view.rendered:
                    self.loading.place_forget()
                    self.rescan.configure(state="normal")
                    if self.view.resume_rows:
                        self.view.resume_rows()
                else:
                    self.draw()

        self._submit(page, work, received)

    def _run(self, title: str, work: Callable, done: Callable, *, writing=False) -> None:
        if self._running or self.page in self.reads:
            return
        self.action_tip.hide()
        self._running, self.writing = True, writing
        self.notice = ""
        self._log(title)
        self._push_recent(title)
        self.progress_bar.set(0.08)
        self.locked = []
        self._lock(self.topbar)
        self._lock(self.side)
        self._lock(self.header)
        self._lock(self.view.frame)
        self.feedback.begin(title)

        def worker():
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001
                self.events.put(("error", str(exc) or type(exc).__name__))
            else:
                self.events.put(("result", result))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(16, self._poll, done)

    def _lock(self, parent):
        for widget in parent.winfo_children():
            if isinstance(
                widget,
                (ctk.CTkButton, ctk.CTkCheckBox, ctk.CTkSwitch, ctk.CTkSegmentedButton,
                 ctk.CTkEntry, ctk.CTkRadioButton),
            ):
                if isinstance(widget, ctk.CTkSegmentedButton) or widget.cget("state") != "disabled":
                    self.locked.append(widget)
                    widget.configure(state="disabled")
            elif isinstance(widget, (ctk.CTkFrame, tk.Canvas, tk.Frame)):
                self._lock(widget)

    def _progress(self, current, total, name):
        self.events.put(("progress", (current, total, name)))

    def _poll(self, done):
        latest = None
        while not self.events.empty():
            event, data = self.events.get()
            if event == "progress":
                current, total, name = data
                key = "native_progress" if done in (self._cache_done, self._diagnosis_done) else (
                    "fixing" if self.page == "repair" else "creating"
                )
                text = f"{current}/{total}  " + self.t(key, name=name)
                self._log(text)
                latest = text, current - 1, total
                continue
            self._running, self.writing = False, False
            self.progress_bar.set(0)
            for widget in self.locked:
                if widget.winfo_exists():
                    widget.configure(state="normal")
            self.locked.clear()
            if event == "error":
                if done == self._watch_done:
                    self.options["watch"].set(False)
                    self._set_watch(False)
                message = f"{self.t('error')} · {data}"
                self._notify(message[:180] + "…" if len(message) > 180 else message, True)
                if len(message) > 180:
                    self._log(message)
                if self.service is None:
                    self.draw()
            else:
                done(data)
                if not self._running and not self.notice and self.page not in self.reads:
                    self.feedback.clear()
            return
        if latest:
            text, completed, total = latest
            self.feedback.progress(text, completed, total)
            self.progress_bar.set(min(1.0, max(0.05, completed / max(1, total))))
            self._push_recent(text)
        self.root.after(16, self._poll, done)

    def close(self):
        if self.writing:
            messagebox.showinfo(self.t("app_title"), self.t("close_wait"), parent=self.root)
        else:
            self.root.destroy()

    def _log(self, text):
        line = f"{datetime.now():%H:%M:%S}    {text}"
        self.history.append(line)
        if self.show_log and hasattr(self, "log_box") and self.log_box.winfo_exists():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", "\n" + line)
            self.log_box.configure(state="disabled")
            self.log_box.see("end")

    def _notify(self, text, warning=False):
        self.notice = text
        self._log(text)
        self._push_recent(text)
        self.feedback.finish(text, warning)

    # ------------------------------------------------------------------ Lifecycle & Navigation
    def initialize(self):
        self.page = "repair"

        def detect():
            service = self.startup()
            return service, service.default_scan_dirs(), service.default_desktop_dir()

        def ready(data):
            self.service, self.defaults, self.desktop = data
            self.destination = self.desktop
            self.folders = self.defaults.copy()
            self.update_status_card()
            self.scan()
            self.root.after(45, self._warm_controls)

        self._run(self.t("scanning"), detect, ready)

    def _warm_controls(self):
        settings = self.views["settings"]
        create = self.views["create"]
        if not settings.rendered and settings.batch is None:
            self._build_settings()
        if self.service and self.service.steam_path and not self.tools_ready and not create.top.winfo_children():
            self._prepare(create, self._create_controls(create.top))

    def _prepare(self, view, sections):
        def advance():
            view.batch = None
            if self._running:
                view.batch = view.frame.after(30, advance)
                return
            if next(sections, False):
                view.batch = view.frame.after(1, advance)

        advance()

    def navigate(self, page):
        if self._running or page == self.page or not self.service:
            return
        self.action_tip.hide()
        previous = self.page
        self.rows.stop_scroll()
        if self.search_timer is not None:
            self.root.after_cancel(self.search_timer)
            self.search_timer = None
            self.view.rendered = False
        if self.shortcut_search_timer is not None:
            self.root.after_cancel(self.shortcut_search_timer)
            self.shortcut_search_timer = None
        self.views[previous].hide()
        self.page = page
        if self.language_timer is not None:
            self.root.after_cancel(self.language_timer)
            self.language_timer = None
        if page == "create":
            self.language_timer = self.root.after(2000, self._check_steam_language)
        self.notice = ""
        self.feedback.clear()
        self.root.focus_set()
        self.update_nav(previous)
        if page in self.reads:
            key = {"create": "finding", "repair": "scanning"}[page]
            self._loading(self.t(key))
            return
        self.loading.place_forget()
        if self.rescan.cget("state") != "normal":
            self.rescan.configure(state="normal")
        self.view.show()
        stale = monotonic() - self.loaded_at.get(page, 0) > 30 or page not in self.loaded_at
        if page == "repair" and not self.scanned:
            self.scan()
        elif page == "create" and self.service.steam_path and (
            stale or self.games_language != steam_names.client_language()
        ):
            self.find_games()
        elif not self.view.rendered:
            self.draw()
        elif self.view.resume_rows:
            self.view.resume_rows()

    def reload(self):
        if self._running or self.page in self.reads:
            return
        self.notice = ""
        self.feedback.clear()
        if self.service is None:
            self.initialize()
        elif self.page == "repair":
            reuse = self.scanned and self.view.rendered and not self.repaired
            self.repaired.clear()
            self.scan(reuse=reuse)
        elif self.page == "create":
            self.find_games()
        else:
            self.scan()

    def update_nav(self, previous=None):
        keys = (previous, self.page) if previous else tuple(self.nav.keys())
        for key in keys:
            if key not in self.nav:
                continue
            active = self.page == key
            text = self.t(key)
            if key == "repair" and self.scanned:
                text = f"{text} ({len(self.entries)})"
            self.nav[key].configure(
                text=text,
                fg_color=TINT if active else "transparent",
                hover_color=HOVER if active else CTRL,
                text_color=BLUE if active else MUTED,
                border_width=1 if active else 0,
                border_color=TINT_EDGE if active else EDGE,
                font=(FONT, 12, "bold" if active else "normal"),
            )
        self.rescan.configure(text=self.t("rescan"))

    def update_status_card(self) -> None:
        """Keep the fixed left StatusCard and primary action button synced with live state."""
        t = self.t
        found_steam = bool(self.service and self.service.steam_path)
        if found_steam:
            steam_txt = f"{t('connected')} ({self.service.steam_path.name})"
            self.val_steam.configure(text=steam_txt, text_color=GREEN)
        else:
            self.val_steam.configure(text=t("not_detected"), text_color=AMBER)

        if self.folders:
            labels = []
            for p in self.folders[:2]:
                labels.append(self.folder_label(p))
            scope = "、".join(labels) if self.tr.lang == "zh" else ", ".join(labels)
            if len(self.folders) > 2:
                scope += f" +{len(self.folders) - 2}"
            self.val_scope.configure(text=scope)
        else:
            self.val_scope.configure(text="—")

        count = len(self.entries)
        broken = sum(e.needs_fix for e in self.entries)
        force = self.options["force"].get()

        if not self.scanned:
            self.val_total.configure(text="—")
            self.val_broken.configure(text="—", text_color=MUTED)
            self.status_badge.configure(text=t("badge_checking"), fg_color=CTRL, text_color=MUTED)
            self.btn_primary_action.configure(text=t("repair_all"))
        else:
            unit = " 个" if self.tr.lang == "zh" else ""
            self.val_total.configure(text=f"{count}{unit}")
            self.val_broken.configure(text=f"{broken}{unit}", text_color=AMBER if broken else GREEN)
            if broken:
                self.status_badge.configure(
                    text=t("badge_issues", n=broken), fg_color=WARN, text_color=AMBER
                )
            else:
                self.status_badge.configure(text=t("badge_ok"), fg_color=GOOD, text_color=GREEN)

            if not self.folders:
                self.btn_primary_action.configure(text=t("settings"))
            elif not count:
                self.btn_primary_action.configure(text=t("create"))
            elif broken:
                self.btn_primary_action.configure(text=t("repair_all_n", n=broken))
            elif force:
                self.btn_primary_action.configure(text=t("repair_force", n=count))
            else:
                self.btn_primary_action.configure(text=t("create"))

        if "repair" in self.nav:
            self.update_nav("repair")

    def _reload_hint(self) -> str:
        if not self.service:
            return self.t("tip_detect")
        return self.t("tip_games" if self.page == "create" else "tip_scan")

    def _primary_action(self) -> str:
        if not self.service or not self.scanned:
            return "reload"
        if not self.folders:
            return "settings"
        if self.entries and self.options["force"].get():
            return "force"
        return "repair" if any(e.needs_fix for e in self.entries) else "create"

    def _primary_hint(self) -> str:
        action = self._primary_action()
        return self._reload_hint() if action == "reload" else self.t(f"tip_{action}")

    def _on_primary_action(self) -> None:
        action = self._primary_action()
        if action == "reload":
            self.reload()
        elif action in ("settings", "create"):
            self.navigate(action)
        else:
            if self.page != "repair":
                self.navigate("repair")
            self.repair()

    # ------------------------------------------------------------------ Page Rendering
    def draw(self):
        self.loading.place_forget()
        self.view.show()
        self.rescan.configure(state="normal")
        self.view.rendered = True
        if self.page != "create" or not self.tools_ready or not (self.service and self.service.steam_path):
            clear(self.top)
            self.top.configure(height=1)
            if self.page == "create":
                self.tools_ready = False
            self.view.reset_list()
        else:
            self.view.stop_batch()
        if self.service is None:
            if self.notice:
                button(self.top, self.t("retry"), self.initialize, kind="primary").pack(
                    anchor="w", padx=16, pady=14
                )
            return
        self.rows.pack(fill="both", expand=True)
        if self.page in ("create", "repair") and not self.service.steam_path:
            bar = ctk.CTkFrame(
                self.top, fg_color=WARN, corner_radius=R_CTRL, border_width=1, border_color=EDGE
            )
            bar.pack(fill="x", padx=14, pady=(12, 4))
            button(bar, self.t("choose_steam"), self.choose_steam, width=148, height=30, kind="soft").pack(
                side="right", padx=10, pady=8
            )
            label(
                bar,
                self.t("not_detected") + " · " + self.t("steam_help"),
                12,
                AMBER,
                True,
                wraplength=360,
                justify="left",
            ).pack(side="left", padx=12, pady=8)
        {
            "repair": self.repair_page,
            "create": self.create_page,
            "settings": self._build_settings,
        }[self.page]()

    def _list(self, items, render, empty, index=0, *, footer_builder=None):
        """Render bounded crisp Win11 rows with 1px hairline dividers inside the workspace card."""
        self.view.reset_list()
        has_footer = False
        if footer_builder is not None:
            footer_builder(self.footer)
            has_footer = True
        if len(items) > PAGE_SIZE:
            has_footer = True
            pages = (len(items) + PAGE_SIZE - 1) // PAGE_SIZE
            pager = panel(self.footer, CARD)
            pager.pack(side="right", padx=14, pady=8)
            for direction, mark in ((-1, "‹"), (1, "›")):
                target = index + direction
                button(
                    pager,
                    mark,
                    partial(self._list, items, render, empty, target, footer_builder=footer_builder),
                    width=32,
                    height=26,
                    state="normal" if 0 <= target < pages else "disabled",
                ).pack(side="left")
                if direction == -1:
                    label(pager, f"{index + 1} / {pages}", 12, MUTED).pack(side="left", padx=10)
        self.view.set_footer_visible(has_footer)

        if not items:
            if empty:
                label(self.rows, empty, 13, MUTED, wraplength=440, justify="center").pack(
                    pady=36, padx=20
                )
            return

        view = self.view
        pending = deque(items[index * PAGE_SIZE : (index + 1) * PAGE_SIZE])
        rendered_count = 0

        def add_rows():
            nonlocal rendered_count
            view.batch = None
            if view is not self.view:
                view.resume_rows = add_rows
                return
            view.resume_rows = None
            if not self._running:
                deadline = monotonic() + 0.004
                while pending:
                    if rendered_count > 0:
                        divider(view.rows, padx=14)
                    row = panel(view.rows, CARD)
                    row.pack(fill="x")
                    render(row, pending.popleft())
                    rendered_count += 1
                    if monotonic() >= deadline:
                        break
            if pending:
                view.batch = view.frame.after(20 if self._running else 1, add_rows)

        add_rows()

    # ------------------------------------------------------------------ View 1: Shortcuts (Repair)
    def scan(self, *, reuse=False):
        folders = self.folders.copy()
        recursive = self.options["recursive"].get()
        previous = self.entries, self.previews
        language = self.tr.lang
        force = self.options["force"].get()
        self.scanned = False

        def work():
            entries = self.service.scan_shortcuts(folders, recursive=recursive)
            entries.sort(key=lambda e: (not e.needs_fix, e.name.casefold()))
            previews = {e.path: read_preview(e) for e in entries}
            return entries, previews, reuse and (entries, previews) == previous

        def ready(data):
            self.entries, self.previews, unchanged = data
            if unchanged and language == self.tr.lang and force == self.options["force"].get():
                self.views["repair"].rendered = True
            self.scanned = True
            broken = sum(e.needs_fix for e in self.entries)
            summary = self.t(
                "scan_summary", total=len(self.entries), broken=broken, ok=len(self.entries) - broken
            )
            self._log(summary)
            self._push_recent(summary)
            if not broken and not unchanged:
                self.issues_only = False

        self._read("repair", self.t("scanning"), work, ready)

    def repair_page(self):
        t = self.t
        count = len(self.entries)
        broken = sum(e.needs_fix for e in self.entries)

        # Filter + Search toolbar
        bar = panel(self.top, CARD)
        bar.pack(fill="x", padx=14, pady=(12, 10))

        self.btn_filter_all = button(
            bar,
            t("all"),
            lambda: self._set_issues_filter(False),
            kind="tab_active" if not self.issues_only else "normal",
            width=64,
            height=30,
        )
        self.btn_filter_all.pack(side="left", padx=(0, 6))

        self.btn_filter_broken = button(
            bar,
            f"{t('only_broken')} ({broken})",
            lambda: self._set_issues_filter(True),
            kind="tab_active" if self.issues_only else "normal",
            width=108,
            height=30,
        )
        self.btn_filter_broken.pack(side="left")

        search = ctk.CTkEntry(
            bar,
            placeholder_text=t("filter_shortcuts"),
            fg_color=SUB_CARD,
            text_color=TEXT,
            placeholder_text_color=MUTED,
            border_color=CTRL_BORDER,
            border_width=1,
            corner_radius=R_CTRL,
            width=210,
            height=30,
            font=(FONT, 12),
        )
        attach_focus_ring(search, idle_width=1, idle_color=CTRL_BORDER)
        search.pack(side="right")
        if self.shortcut_query:
            search.insert(0, self.shortcut_query)

        def apply_filter():
            self.shortcut_search_timer = None
            if self.page == "repair" and not self._running and "repair" not in self.reads:
                self.shortcut_rows()

        def on_key(_event):
            if self.page == "repair" and search.get() != self.shortcut_query:
                self.shortcut_query = search.get()
                if self.shortcut_search_timer is not None:
                    self.root.after_cancel(self.shortcut_search_timer)
                self.shortcut_search_timer = self.root.after(80, apply_filter)

        search.bind("<KeyRelease>", on_key)

        label(self.top, t("icon_source_help"), 12, MUTED, wraplength=700, justify="left").pack(
            anchor="w", padx=18, pady=(0, 8)
        )

        # Crisp column header strip
        hdr = panel(self.top, SUB_CARD, height=28)
        hdr.pack(fill="x", padx=14, pady=(0, 2))
        hdr.pack_propagate(False)
        label(hdr, t("col_game"), 12, MUTED).pack(side="left", padx=12)
        label(hdr, t("col_action"), 12, MUTED, width=74, anchor="center").pack(side="right", padx=(6, 12))
        label(hdr, t("col_status"), 12, MUTED, width=90, anchor="center").pack(side="right", padx=(6, 4))
        divider(self.top, padx=14)

        self.shortcut_rows()

    def _set_issues_filter(self, only_broken: bool) -> None:
        if self.issues_only == only_broken:
            return
        self.issues_only = only_broken
        for btn, active in (
            (self.btn_filter_all, not only_broken),
            (self.btn_filter_broken, only_broken),
        ):
            btn.configure(
                fg_color=TINT if active else CTRL,
                hover_color=HOVER if active else CTRL,
                text_color=BLUE if active else TEXT,
                border_color=TINT_EDGE if active else CTRL_BORDER,
                font=(FONT, 12, "bold" if active else "normal"),
            )
        self.shortcut_rows()

    def _repair_footer(self, footer) -> None:
        label(footer, self.t("footer_tip"), 12, MUTED).pack(side="left", padx=14, pady=11)
        button(
            footer,
            self.t("deep"),
            partial(self.refresh, True),
            kind="normal",
            width=126,
            height=28,
        ).pack(side="right", padx=14, pady=8)

    def shortcut_rows(self):
        query = self.shortcut_query.strip().casefold()
        entries = [
            e
            for e in self.entries
            if (e.needs_fix or not self.issues_only)
            and (not query or query in e.name.casefold() or query in e.appid)
        ]
        if not self.scanned:
            empty = self.t("scan_help")
        elif not self.folders:
            empty = self.t("no_dirs_help")
        elif not self.entries:
            empty = self.t("empty_help")
        elif query:
            empty = self.t("no_match")
        else:
            empty = self.t("none_broken")
        self._list(entries, self.shortcut_row, empty, footer_builder=self._repair_footer)

    def shortcut_row(self, row, entry):
        preview = self.previews.get(entry.path)
        picture = (
            ctk.CTkImage(preview, size=(34, 34))
            if preview
            else icon("blank" if entry.needs_fix else "app", size=34)
        )
        label(row, "", image=picture, width=34).pack(side="left", padx=(14, 12), pady=11)

        fixed = not entry.needs_fix and entry.path in self.repaired
        show_action = entry.needs_fix or self.options["force"].get()

        if show_action:
            button(
                row,
                self.t("fix_one" if entry.needs_fix else "replace"),
                partial(self.repair, entry),
                kind="normal",
                width=74,
                height=28,
            ).pack(side="right", padx=(8, 14))
            pill_padx = (8, 0)
        else:
            pill_padx = (8, 96)

        status_text = self.t("status_fixed" if fixed else f"status_{entry.status.value}")
        status_pill(row, status_text, broken=entry.needs_fix, width=90).pack(side="right", padx=pill_padx)

        info = panel(row)
        info.pack(side="left", fill="x", expand=True)
        label(info, entry.name, 13, TEXT, True).pack(fill="x")
        detail = (
            self.t(f"source_{self.repaired[entry.path].value}")
            if fixed
            else self.folder_label(entry.path.parent)
        )
        label(info, detail, 11, MUTED).pack(fill="x", pady=(2, 0))

    def folder_label(self, path: Path) -> str:
        if path == self.desktop:
            return self.t("desktop")
        if path in self.defaults:
            if path.name.lower() != "steam":
                return self.t("public_desktop")
            return self.t("public_menu" if "programdata" in str(path).lower() else "start_menu")
        return str(path) if len(str(path)) < 32 else str(Path("…") / path.name)

    def policy(self):
        return {
            "allow_online": self.options["online"].get(),
            "auto_refresh": self.options["auto_refresh"].get(),
            "progress_cb": self._progress,
        }

    def repair(self, entry=None):
        force = self.options["force"].get()
        targets = [entry] if entry else [e for e in self.entries if force or e.needs_fix]
        if not targets or not self.scanned:
            return
        work = partial(self.service.repair_shortcuts, targets, force=force, **self.policy())
        self._run(self.t("repair_all"), work, self.batch_done, writing=True)

    def batch_done(self, results):
        repair = self.page == "repair"
        completed = failed = 0
        failed_names = []
        for r in results:
            item = r.shortcut if repair else r.game
            if not r.success:
                failed += 1
                if item.name not in failed_names:
                    failed_names.append(item.name)
                self._log(f"{item.name} ({item.appid}) · {r.message}")
            elif not repair or r.action == "repaired":
                completed += 1
                if repair:
                    self.repaired[item.path] = r.source
                detail = self.t(f"source_{r.source.value}")
                self._log(f"{item.name} ({item.appid}) · {detail}")
        parts = []
        if failed:
            names = ("、" if self.tr.lang == "zh" else ", ").join(failed_names)
            parts.append(self.t("failed", n=failed, names=names))
            if not repair and any(r.access_denied for r in results):
                parts.append(self.t("shortcut_denied"))
        parts.append(self.t("fixed" if repair else "created", n=completed))

        self._notify("  ·  ".join(parts), bool(failed))
        self._invalidate("repair", "create")
        if repair:
            self.issues_only = False
            self.scan()
        else:
            self.find_games()

    # ------------------------------------------------------------------ View 2: Create Missing
    def _check_steam_language(self):
        """Only check the language while the list is visible. Rescan only on change."""
        self.language_timer = None
        if self.page != "create":
            return
        if (not self.busy and self.service.steam_path and "create" in self.loaded_at
                and self.games_language != steam_names.client_language()):
            self.find_games()
        self.language_timer = self.root.after(2000, self._check_steam_language)

    def find_games(self):
        self.games = []
        self.present.clear()
        if not self.service.steam_path:
            self.selected.clear()
            self.draw()
            return
        language = steam_names.client_language()
        work = partial(
            self.service.list_shortcut_status, self.destination,
            include_tools=self.options["tools"].get(), include_public=self.destination == self.desktop,
        )

        def ready(data):
            self.games_language = language
            self.games, self.present = data
            self.selected.intersection_update(g.appid for g in self.games if g.appid not in self.present)
            summary = self.t("missing_games_summary", missing=len(self.games) - len(self.present), total=len(self.games))
            self._log(summary)
            self._push_recent(summary)

        self._read("create", self.t("finding"), work, ready)

    def choose_destination(self):
        chosen = filedialog.askdirectory(parent=self.root, initialdir=self.destination, mustexist=True)
        if chosen:
            self.destination = Path(chosen)
            self.games = []
            self.present.clear()
            self.selected.clear()
            self.reload()

    def create_page(self):
        if not self.service.steam_path:
            return
        if not self.tools_ready:
            self._prepare(self.view, self._create_controls(self.top))
            return
        target = self.t("desktop") if self.destination == self.desktop else str(self.destination)
        self.save_path.configure(text=f"{self.t('destination')}: {target}")
        self.game_count.configure(text=self.t(
            "game_counts", total=len(self.games), present=len(self.present), missing=len(self.games) - len(self.present)
        ))
        self.game_rows()

    def _create_controls(self, top):
        t = self.t
        tools = panel(top, CARD)
        tools.pack(fill="x", padx=14, pady=(12, 8))
        self.select_button = button(
            tools, t("select_all"), self.toggle_all, width=96, height=32, state="disabled"
        )
        self.select_button.pack(side="right", padx=(8, 0))
        search = ctk.CTkEntry(
            tools,
            placeholder_text=t("search"),
            fg_color=SUB_CARD,
            text_color=TEXT,
            placeholder_text_color=MUTED,
            border_color=CTRL_BORDER,
            border_width=1,
            corner_radius=R_CTRL,
            height=32,
            font=(FONT, 12),
        )
        attach_focus_ring(search, idle_width=1, idle_color=CTRL_BORDER)
        search.pack(side="left", fill="x", expand=True)
        if self.query:
            search.insert(0, self.query)

        def apply_search():
            self.search_timer = None
            if (
                self.page == "create"
                and self.tools_ready
                and not self._running
                and not self.reads.get("create")
            ):
                self.game_rows()

        def filter_games(_event):
            if self.page == "create" and search.get() != self.query:
                self.query = search.get()
                if self.search_timer is not None:
                    self.root.after_cancel(self.search_timer)
                self.search_timer = self.root.after(80, apply_search)

        search.bind("<KeyRelease>", filter_games)
        yield True

        info = panel(top, CARD)
        info.pack(fill="x", padx=14, pady=(0, 8))
        tools_chk = ctk.CTkCheckBox(
            info,
            text=t("tools"),
            font=(FONT, 12),
            text_color=MUTED,
            variable=self.options["tools"],
            command=self.reload,
            checkbox_width=16,
            checkbox_height=16,
            corner_radius=4,
            border_width=2,
            fg_color=ACCENT,
        )
        attach_focus_ring(tools_chk, idle_width=2, idle_color=CTRL_BORDER, activate=tools_chk.toggle)
        tools_chk.pack(side="right")
        self.game_count = label(info, "", 12, MUTED)
        self.game_count.pack(side="left")
        label(top, t("icon_source_help"), 12, MUTED, wraplength=700, justify="left").pack(
            anchor="w", padx=18, pady=(0, 8)
        )
        divider(top, padx=14)
        yield True

        view = self.views["create"]
        view.set_footer_visible(True)
        self.add_button = button(
            view.footer,
            t("add_selected", n=0),
            self.create_selected,
            kind="primary",
            width=156,
            height=32,
            state="disabled",
        )
        self.add_button.pack(side="right", padx=(8, 14), pady=8)

        self.game_pager = panel(view.footer, CARD)
        self.prev_game_page = button(
            self.game_pager, "‹", lambda: self.game_rows(self.game_index - 1), width=30, height=26
        )
        self.prev_game_page.pack(side="left")
        self.game_position = label(self.game_pager, "", 12, MUTED)
        self.game_position.pack(side="left", padx=8)
        self.next_game_page = button(
            self.game_pager, "›", lambda: self.game_rows(self.game_index + 1), width=30, height=26
        )
        self.next_game_page.pack(side="left")

        dest_bar = panel(view.footer, CARD)
        dest_bar.pack(side="left", fill="x", expand=True, padx=(14, 4), pady=8)
        button(dest_bar, t("change"), self.choose_destination, width=78, height=28).pack(
            side="left", padx=(0, 8)
        )
        self.save_path = label(dest_bar, "", 12, MUTED, wraplength=240, justify="left")
        self.save_path.pack(side="left", fill="x", expand=True)

        self.game_group = panel(view.rows, CARD)
        self.game_slots = []
        self.game_dividers = []
        self.empty_games = None
        self.tools_ready = True
        if self.page == "create" and "create" not in self.reads:
            self.create_page()
            return
        view.rendered = False
        while len(self.game_slots) < PAGE_SIZE and self.page != "create":
            yield True
            self.add_game_slot()

    def game_rows(self, index=0):
        self.view.stop_batch()
        query = self.query.strip().casefold()
        self.filtered = [
            g for g in self.games
            if query in g.name.casefold() or query in g.manifest_name.casefold() or query in g.appid
        ]
        self.selectable = {g.appid for g in self.filtered if g.appid not in self.present}
        empty = "no_match" if self.games else "no_games"
        pages = max(1, (len(self.filtered) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.game_index = min(max(index, 0), pages - 1)
        self.rows.stop_scroll()
        self.rows._parent_canvas.yview_moveto(0)
        if pages > 1:
            self.game_pager.pack(side="right", padx=(0, 4), pady=8)
            self.game_position.configure(text=f"{self.game_index + 1}/{pages}")
            self.prev_game_page.configure(state="normal" if self.game_index else "disabled")
            self.next_game_page.configure(state="normal" if self.game_index + 1 < pages else "disabled")
        else:
            self.game_pager.pack_forget()

        start = self.game_index * PAGE_SIZE
        visible = self.filtered[start : start + PAGE_SIZE]
        if not visible:
            self.game_group.pack_forget()
            if self.empty_games is None:
                self.empty_games = label(self.rows, "", 13, MUTED, wraplength=440, justify="center")
            self.empty_games.configure(text=self.t(empty))
            self.empty_games.pack(pady=36, padx=20)
        else:
            if self.empty_games is not None:
                self.empty_games.pack_forget()
            if not self.game_group.winfo_manager():
                self.game_group.pack(fill="x")

        def show_game(idx, game):
            row, check, badge = self.game_slots[idx]
            sep = self.game_dividers[idx]
            exists = game.appid in self.present
            check.configure(
                text=game.name, state="disabled" if exists else "normal",
                fg_color=GREEN if exists else ACCENT, checkmark_color=CARD,
                command=partial(self.toggle_game, game.appid, check),
            )
            tk.Frame.configure(check, takefocus=0 if exists else 1)
            self._select(check, exists or game.appid in self.selected)
            if exists:
                badge.pack(side="right", before=check, padx=(8, 0))
            else:
                badge.pack_forget()
            if sep is not None:
                if idx > 0 and not sep.winfo_manager():
                    sep.pack(fill="x", padx=14)
                elif idx == 0 and sep.winfo_manager():
                    sep.pack_forget()
            if not row.winfo_manager():
                row.pack(fill="x", padx=16, pady=11)

        for position, ((row, _, _), sep) in enumerate(zip(self.game_slots, self.game_dividers)):
            if position >= len(visible):
                if sep is not None:
                    sep.pack_forget()
                row.pack_forget()
                continue
            show_game(position, visible[position])
        self.update_selection()

        def fill_remaining():
            while len(self.game_slots) < len(visible):
                idx = len(self.game_slots)
                game = visible[idx]
                self.add_game_slot()
                show_game(idx, game)
                yield True

        if len(self.game_slots) < len(visible):
            self._prepare(self.view, fill_remaining())

    @staticmethod
    def _select(check, selected):
        if bool(check.get()) != selected:
            if selected:
                check.select()
            else:
                check.deselect()

    def toggle_game(self, appid, check):
        if appid in self.present:
            return
        if check.get():
            self.selected.add(appid)
        else:
            self.selected.discard(appid)
        self.update_selection()

    def add_game_slot(self):
        sep = (
            ctk.CTkFrame(self.game_group, fg_color=DIVIDER, height=1, corner_radius=0)
            if self.game_slots
            else None
        )
        row = panel(self.game_group, CARD)
        check = ctk.CTkCheckBox(
            row,
            text="",
            text_color_disabled=MUTED,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=4,
            border_width=2,
            font=(FONT, 13, "bold"),
            text_color=TEXT,
            fg_color=ACCENT,
        )
        attach_focus_ring(check, idle_width=2, idle_color=CTRL_BORDER, activate=check.toggle)
        check.pack(side="left", fill="x", expand=True)
        badge = status_pill(row, self.t("shortcut_present"), broken=False, width=104)
        self.game_slots.append((row, check, badge))
        self.game_dividers.append(sep)

    def update_selection(self):
        self.add_button.configure(
            text=self.t("add_selected", n=len(self.selected)),
            state="normal" if self.selected else "disabled",
        )
        self.all_selected = bool(self.selectable) and self.selectable <= self.selected
        self.select_button.configure(
            text=self.t("select_none" if self.all_selected else "select_all"),
            state="normal" if self.selectable else "disabled",
        )

    def toggle_all(self):
        if self.all_selected:
            self.selected.difference_update(self.selectable)
        else:
            self.selected.update(self.selectable)
        for row, check, _ in self.game_slots:
            if row.winfo_manager() and check.cget("state") == "normal":
                self._select(check, not self.all_selected)
        self.update_selection()

    def create_selected(self):
        games = [g for g in self.games if g.appid in self.selected and g.appid not in self.present]
        if not games:
            return
        destination, policy = self.destination, self.policy()
        include_public = destination == self.desktop
        language = self.games_language
        include_tools = self.options["tools"].get()

        def work():
            # Steam may have added a shortcut since the list was displayed.
            current = self.service.shortcut_ids(destination, include_public=include_public)
            pending = [game for game in games if game.appid not in current]
            if pending and language != steam_names.client_language():
                # Steam changed language between the last UI check and this click.
                latest = self.service.list_installed_games(include_tools=include_tools)
                pending = [latest[g.appid] for g in pending if g.appid in latest]
            if not pending:
                return []
            return self.service.create_missing_shortcuts(
                pending, destination, request_access=sys.platform == "win32", **policy,
            )

        self._run(self.t("create"), work, self.batch_done, writing=True)

    # ------------------------------------------------------------------ View 3: Settings
    def _update_settings_summary(self):
        language = "简体中文" if self.tr.lang == "zh" else "English"
        self.settings_summary.set(f"{self._theme_btn_text()}  ·  {self.t('language')}: {language}")

    def _build_settings(self):
        view = self.views["settings"]
        view.rendered = True
        clear(view.footer)
        view.set_footer_visible(True)
        self._update_settings_summary()
        label(view.footer, "", 12, MUTED, textvariable=self.settings_summary).pack(side="left", padx=14, pady=11)
        button(view.footer, self.t("reset_settings"), self._reset_all_settings, width=116, height=28).pack(
            side="right", padx=14, pady=8
        )
        self._prepare(view, self._settings_sections(view.rows))

    def _reset_all_settings(self) -> None:
        self._set_theme(DEFAULT_THEME)
        for key in ("recursive", "force", "tools", "animations", "watch"):
            self.options[key].set(False)
            self.option_changed(key)
        for key in ("online", "auto_refresh"):
            self.options[key].set(True)
            self.option_changed(key)
        self.change_folders(self.defaults)

    def _settings_sections(self, rows):
        t = self.t

        def section(title_key: str):
            label(rows, t(title_key), 13, TEXT, True).pack(anchor="w", padx=14, pady=(12, 6))
            box = win_card(rows, surface=SUB_CARD)
            box.pack(fill="x", padx=14, pady=(0, 4))
            return box

        def switch_row(box, key: str, desc_key: str, *, first: bool = False):
            if not first:
                divider(box, padx=14)
            line = panel(box)
            line.pack(fill="x", padx=14, pady=10)
            sw = ctk.CTkSwitch(
                line,
                text="",
                width=42,
                variable=self.options[key],
                progress_color=ACCENT,
                command=partial(self.option_changed, key),
            )
            attach_focus_ring(sw, idle_width=0, idle_color=EDGE, activate=sw.toggle)
            sw.pack(side="right", padx=(12, 0))
            info = panel(line)
            info.pack(side="left", fill="x", expand=True)
            label(info, t(key), 13, TEXT).pack(fill="x")
            label(info, t(desc_key), 11, MUTED).pack(fill="x", pady=(1, 0))

        one_time = section("one_time")
        for idx, (title, detail, action, callback) in enumerate((
            ("diag_title", "diag_desc", "diag_button", self.check_icons),
            ("native_cache", "native_desc", "inspect_cache", self.check_cache),
            ("hosts_undo", "hosts_undo_desc", "hosts_restore", self.restore_hosts),
        )):
            if idx:
                divider(one_time, padx=14)
            row = panel(one_time)
            row.pack(fill="x", padx=14, pady=10)
            button(row, t(action), callback, width=112, height=30, kind="normal" if idx else "soft").pack(
                side="right", padx=(10, 0)
            )
            info = panel(row)
            info.pack(side="left", fill="x", expand=True)
            label(info, t(title), 13, TEXT).pack(fill="x")
            label(info, t(detail), 11, MUTED, wraplength=338, justify="left").pack(fill="x", pady=(2, 0))
            yield True

        # Group 1: Steam & scan folders (Stable)
        steam_box = section("section_steam")
        s_row = panel(steam_box)
        s_row.pack(fill="x", padx=14, pady=10)
        button(s_row, t("change"), self.choose_steam, width=78, height=28).pack(side="right")
        button(s_row, t("auto"), partial(self.set_steam, None), width=78, height=28).pack(
            side="right", padx=6
        )
        s_info = panel(s_row)
        s_info.pack(side="left", fill="x", expand=True)
        label(s_info, t("steam"), 13, TEXT).pack(fill="x")
        label(
            s_info,
            str(self.service.steam_path or t("not_detected")),
            11,
            MUTED,
            wraplength=380,
            justify="left",
        ).pack(fill="x", pady=(1, 0))
        yield True

        divider(steam_box, padx=14)
        f_hdr = panel(steam_box)
        f_hdr.pack(fill="x", padx=14, pady=(10, 6))
        button(f_hdr, t("add_folder"), self.add_folder, width=82, height=28).pack(side="right")
        button(f_hdr, t("reset"), partial(self.change_folders, self.defaults), width=78, height=28).pack(
            side="right", padx=6
        )
        label(f_hdr, t("folders"), 13, TEXT).pack(side="left")
        for folder in self.folders:
            yield True
            item = panel(steam_box)
            item.pack(fill="x", padx=14, pady=(0, 6))
            others = [p for p in self.folders if p != folder]
            button(
                item, t("remove"), partial(self.change_folders, others), width=60, height=26, kind="danger"
            ).pack(side="right")
            label(item, str(folder), 11, MUTED, wraplength=420, justify="left").pack(side="left")
        switch_row(steam_box, "recursive", "recursive_desc")
        yield True

        # Group 2: Repair Strategy
        policy = section("section_repair")
        label(policy, t("icon_source_help"), 12, MUTED, wraplength=440, justify="left").pack(
            anchor="w", padx=14, pady=(10, 6)
        )
        yield True
        switch_row(policy, "online", "online_desc", first=True)
        yield True
        switch_row(policy, "auto_refresh", "auto_refresh_desc")
        yield True
        switch_row(policy, "watch", "watch_desc")
        yield True

        # Group 3: Advanced & Maintenance
        adv = section("section_cache")
        switch_row(adv, "force", "force_desc", first=True)
        yield True
        switch_row(adv, "animations", "animations_desc")
        yield True
        divider(adv, padx=14)
        deep_row = panel(adv)
        deep_row.pack(fill="x", padx=14, pady=10)
        button(deep_row, t("deep"), partial(self.refresh, True), kind="danger", width=116, height=30).pack(
            side="right", padx=(10, 0)
        )
        d_info = panel(deep_row)
        d_info.pack(side="left", fill="x", expand=True)
        label(d_info, t("deep"), 13, TEXT).pack(fill="x")
        label(d_info, t("deep_desc"), 11, MUTED).pack(fill="x", pady=(1, 0))
        yield True

        # Activity Log Disclosure
        self.log_button = button(
            rows,
            ("−  " if self.show_log else "+  ") + t("log"),
            self.toggle_log,
            kind="link",
            width=148,
            height=28,
        )
        self.log_button.pack(anchor="w", padx=14, pady=(8, 6))
        self.log_box = ctk.CTkTextbox(
            rows,
            fg_color=SUB_CARD,
            border_width=1,
            border_color=EDGE,
            text_color=MUTED,
            height=150,
            font=(FONT, 12),
            wrap="word",
        )
        if self.show_log:
            self.display_log()

    def display_log(self):
        self.log_box.pack(fill="x", padx=14, pady=(0, 12))
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.insert("end", "\n".join(self.history))
        self.log_box.configure(state="disabled")
        self.log_box.see("end")
        self.root.after_idle(self.views["settings"].rows._parent_canvas.yview_moveto, 1)

    def toggle_log(self):
        self.show_log = not self.show_log
        self.log_button.configure(text=("−  " if self.show_log else "+  ") + self.t("log"))
        if self.show_log:
            self.display_log()
        else:
            self.log_box.pack_forget()

    # ------------------------------------------------------------------ Actions & Options
    def set_language(self, value):
        self.action_tip.hide()
        self.tr.set_lang("zh" if value == "简体中文" else "en")
        self.motion.finish()
        self.feedback.clear()
        self.tools_ready = False
        self.views["create"].reset_list()
        clear(self.views["create"].top)
        for view in self.views.values():
            view.rendered = False

        # Refresh static chrome labels
        self.lbl_subtitle.configure(text=f"{self.t('subtitle')}  v{__version__}")
        self.btn_theme.configure(text=self._theme_btn_text())
        self.lbl_status_card.configure(text=self.t("status_card"))
        self.lbl_actions_card.configure(text=self.t("actions_card"))
        self.lbl_recent_card.configure(text=self.t("recent_card"))
        self.btn_refresh_desktop.configure(text=self.t("refresh"))
        self.btn_diagnose.configure(text=self.t("diag_button"))
        self._build_status_rows()
        self.update_status_card()
        self.update_nav()
        self.notice = ""
        self.draw()
        self.root.after(50, self._warm_controls)

    def choose_steam(self):
        chosen = filedialog.askdirectory(parent=self.root, initialdir=self.service.steam_path)
        if chosen:
            self.set_steam(Path(chosen))

    def set_steam(self, path):
        invalid = self.t("steam_help")

        def work():
            if path and not is_valid_steam_dir(path):
                raise ValueError(invalid)
            return self.service.set_steam_path(path)

        def ready(detected):
            self.games = []
            self.present.clear()
            self.selected.clear()
            if not detected:
                self._notify(self.t("steam_help"), True)
            self.update_status_card()
            self._invalidate("repair", "create")
            self.views["settings"].rendered = False
            self.tools_ready = False
            if self.page != "create":
                self.views["create"].reset_list()
                clear(self.views["create"].top)
            self.repaired.clear()
            if self.page == "create":
                self.find_games()
            elif self.page == "repair":
                self.scan()
            else:
                self.draw()

        self._run(self.t("working"), work, ready)

    def add_folder(self):
        chosen = filedialog.askdirectory(parent=self.root)
        if chosen and Path(chosen) not in self.folders:
            self.change_folders([*self.folders, Path(chosen)])

    def change_folders(self, folders):
        self.folders = folders.copy()
        self._invalidate("repair")
        self.update_status_card()
        self.draw()

    def option_changed(self, key):
        if key == "watch":
            self._set_watch(self.options[key].get())
        elif key == "recursive":
            self._invalidate("repair")
        elif key == "force":
            self.views["repair"].rendered = False
            if self.options[key].get():
                self.issues_only = False
            self.update_status_card()
        elif key == "animations":
            self.motion.enabled = self.options[key].get()
            if not self.motion.enabled:
                self.motion.finish()

    def _confirm_maintenance(self, title, message):
        self.confirming = True
        try:
            return messagebox.askyesno(self.t(title), message, default="no", parent=self.root)
        finally:
            self.confirming = False

    def check_cache(self):
        if not self.service.steam_path:
            self._notify(self.t("steam_help"), True)
            return
        self._run(self.t("native_cache"), partial(inspect_cache, self.service), self._cache_ready)

    def _cache_ready(self, plan):
        summary = self.t("native_count", ok=plan.healthy, need=len(plan.pending),
                         errors=len(plan.errors), unknown=plan.unidentified)
        self._log(summary)
        if not plan.pending:
            for error in plan.errors:
                self._log(error)
            self._notify(summary, bool(plan.errors))
            messagebox.showinfo(self.t("native_cache"), summary, parent=self.root)
            return
        online = self.options["online"].get()
        prompt = "\n\n".join((summary, self.t("native_online" if online else "native_offline"),
                              self.t("native_confirm", path=plan.directory)))
        if self._confirm_maintenance("native_cache", prompt):
            work = partial(fill_cache, plan, allow_online=online, progress=self._progress,
                           auto_refresh=self.options["auto_refresh"].get())
            self._run(self.t("native_cache"), work, self._cache_done, writing=True)

    def _cache_done(self, result):
        for path in result.backups:
            self._log(str(path))
        for error in result.errors:
            self._log(error)
        if result.saved:
            self._invalidate("repair")
        self._notify(self.t("native_done", saved=result.saved, failed=len(result.errors),
                            backups=len(result.backups)), bool(result.errors))

    def check_icons(self):
        if not self.service.steam_path:
            self._notify(self.t("steam_help"), True)
            return
        work = partial(diagnose, self.service, self.folders.copy(),
                       recursive=self.options["recursive"].get(), online=self.options["online"].get())
        self._run(self.t("diag_running"), work, self._diagnosis_ready)

    def _download_report(self, network, online):
        if not online:
            return self.t("diag_offline")
        if not network:
            return self.t("diag_no_sample")
        for host, ok in network.items():
            self._log(f"{host} · {'ICO OK' if ok else 'ICO unavailable'}")
        return self.t("diag_samples", passed=sum(network.values()), total=len(network))

    def _diagnosis_ready(self, plan):
        cache = plan.cache
        lines = [
            self.t("diag_writable" if plan.writable else "diag_read_only"),
            self.t("diag_files", missing=len(cache.pending) - cache.damaged, bad=cache.damaged),
            self.t("diag_links", broken=plan.broken, dependent=len(plan.targets) - plan.broken),
            self._download_report(plan.network, plan.online),
        ]
        if plan.network and not all(plan.network.values()):
            lines.append(self.t("diag_unverified"))
        if cache.unidentified:
            lines.append(self.t("diag_unknown", n=cache.unidentified))
        errors = plan.errors + cache.errors
        if errors:
            lines.append(self.t("diag_errors", n=len(errors)))
        domains = "\n".join(plan.hosts.domains) if plan.hosts else ""
        if domains:
            lines.append(self.t("diag_hosts", domains=domains))
        for line in lines + errors:
            self._log(line)
        report = "\n".join(lines)
        if not (domains or plan.originals or (cache.pending and plan.writable)):
            if self.options["auto_refresh"].get():
                if self._confirm_maintenance("diag_title", report + "\n\n" + self.t("diag_refresh")):
                    self.refresh()
            else:
                messagebox.showinfo(self.t("diag_title"), report + "\n\n" + self.t("diag_clean"), parent=self.root)
            return
        if not self._confirm_maintenance("diag_title", report + "\n\n" + self.t("diag_confirm")):
            return
        approved = bool(domains) and self._confirm_maintenance(
            "diag_title", self.t("hosts_confirm", domains=domains)
        )
        work = partial(repair_diagnosis, self.service, plan, fix_hosts=approved,
                       auto_refresh=self.options["auto_refresh"].get(), progress=self._progress)
        self._run(self.t("diag_button"), work, self._diagnosis_done, writing=True)

    def _diagnosis_done(self, result):
        summary = self.t("diag_result", saved=result.saved, repaired=result.repaired, total=result.total)
        issues = [self.t(key) for key in result.warnings]
        if result.errors:
            issues.append(self.t("diag_errors", n=len(result.errors)))
        if result.network and not all(result.network.values()):
            issues.append(self.t("diag_unverified"))
        lines = [summary, self._download_report(result.network, result.online)]
        if result.host_backup:
            lines.append(self.t("hosts_done", n=result.host_count, path=result.host_backup))
        for line in result.notes + result.errors + issues + lines[1:]:
            self._log(line)
        self._notify(summary, bool(issues))
        messagebox.showinfo(self.t("diag_title"), "\n\n".join(lines + issues + [self.t("diag_note")]),
                            parent=self.root)
        self._invalidate("repair")
        if self.page == "repair":
            self.scan()

    def restore_hosts(self):
        self._run(self.t("hosts_restore"), inspect_hosts_restore, self._restore_hosts_ready)

    def _restore_hosts_ready(self, plan):
        title = "hosts_restore"
        if not plan.domains:
            message = self.t("hosts_no_backup")
            self._notify(message)
            messagebox.showinfo(self.t(title), message, parent=self.root)
            return
        prompt = self.t("hosts_restore_confirm", domains="\n".join(plan.domains))
        if not self._confirm_maintenance(title, prompt):
            return
        admin, changed = self.t("hosts_admin"), self.t("hosts_changed")

        def work():
            try:
                return apply_confirmed_hosts(plan)
            except PermissionError:
                raise RuntimeError(admin) from None
            except FileExistsError:
                raise RuntimeError(changed) from None

        def done(backup):
            message = self.t("hosts_restored", n=len(plan.domains), path=backup)
            self._notify(message)
            messagebox.showinfo(self.t(title), message, parent=self.root)

        self._run(self.t(title), work, done, writing=True)

    def _set_watch(self, enabled):
        self.reads.pop("watch", None)
        if self.watch_timer is not None:
            self.root.after_cancel(self.watch_timer)
            self.watch_timer = None
        self.watch = DesktopWatch(self.desktop) if enabled else None
        if enabled:
            self._submit("watch", self.watch.poll, self._watch_ready)

    def _watch_tick(self):
        self.watch_timer = None
        if self.watch is None:
            return
        if self.confirming or self.busy or self.reads:
            self.watch_timer = self.root.after(POLL_MS, self._watch_tick)
            return
        self._submit("watch", self.watch.poll, self._watch_ready)

    def _watch_ready(self, ok, entries):
        if not ok:
            self.options["watch"].set(False)
            self._set_watch(False)
            self._notify(self.t("watch_stopped") + " · " + entries, True)
            return
        self.watch_timer = self.root.after(POLL_MS, self._watch_tick)
        if not entries or self.confirming or self.busy or self.reads:
            return
        # Serialize automatic repairs with manual writes. Never inherit force mode.
        work = partial(
            self.service.repair_shortcuts, entries, before_write=self.watch.unchanged,
            allow_online=self.options["online"].get(),
            auto_refresh=self.options["auto_refresh"].get(),
        )
        self._run(self.t("watch"), work, self._watch_done, writing=True)

    def _watch_done(self, results):
        messages = []
        failed = False
        for result in results:
            retry = self.watch.complete(result)
            if result.action == "skipped":
                continue
            item = result.shortcut
            if result.success:
                self.repaired[item.path] = result.source
                key = "watch_fixed"
            else:
                self._log(f"{item.name} ({item.appid}) · {result.message}")
                key = "watch_retry" if retry else "watch_failed"
                failed = True
            messages.append(self.t(key, name=item.name))
        if not messages:
            return
        self._notify(" · ".join(messages), failed)
        self._invalidate("repair", "create")
        if self.page == "repair":
            self.scan()
        elif self.page == "create":
            self.find_games()

    def refresh(self, deep=False):
        if self._running or self.page in self.reads or "desktop" in self.reads:
            return
        if deep and not messagebox.askyesno(
            self.t("deep"), self.t("deep_confirm"), default="no", parent=self.root
        ):
            return

        def ready(result):
            ok, msg = result
            success = "deep_refresh_done" if deep else "cache_refreshed"
            self._notify(self.t(success if ok else msg), not ok)

        work = partial(self.service.refresh_cache, deep=deep)
        if deep:
            self._run(self.t("rebuilding"), work, ready, writing=True)
            return

        title = self.t("refreshing")
        self.notice = ""
        self._log(title)
        self._push_recent(title)
        token = self.feedback.begin(title)

        def received(ok, data):
            result = data if ok else (False, data)
            if self.feedback.token is token:
                ready(result)
            else:
                msg = self.t("cache_refreshed" if result[0] else result[1])
                self._log(msg)
                self._push_recent(msg)

        self._submit("desktop", work, received)


def launch_gui(
    *,
    lang: str | None = None,
    steam_path: Path | str | None = None,
) -> int:
    """Launch the Win11 desktop tool GUI with CustomTkinter per-monitor DPI scaling."""
    if sys.platform == "win32":
        ctk.ThemeManager.theme["CTkFont"]["family"] = FONT
    root = ctk.CTk()
    SteamIconFixerApp(root, lang=lang, steam_path=steam_path)
    root.mainloop()
    return 0
