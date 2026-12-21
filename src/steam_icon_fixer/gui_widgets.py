"""Win11 Fluent-inspired restrained tool UI tokens, controls, and vector glyphs."""

from __future__ import annotations

import os
import tkinter as tk
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw

from .models import ShortcutEntry

# CustomTkinter color pairs are ordered (light, dark).
# Restrained low-saturation Win11 neutral palette; all text pairs verified >= 5.5:1 (WCAG AA).
BG = ("#F3F4F6", "#1C1D20")
SIDE = ("#FFFFFF", "#26282C")
CARD = ("#FFFFFF", "#26282C")
SUB_CARD = ("#F8F9FB", "#2D3036")
CARD_ALT = ("#F4F6F9", "#303339")
EDGE = ("#DFE3EA", "#383B42")
DIVIDER = ("#ECEFF4", "#33363D")
CTRL = ("#F6F7F9", "#303339")
CTRL_HOVER = ("#EAEEF3", "#3B3F47")
CTRL_BORDER = ("#D5DAE2", "#454953")
TEXT = ("#1F2328", "#EFF1F5")
MUTED = ("#59616E", "#A7AEBA")
BLUE = ("#1F5A8A", "#7AB5E8")
TINT = ("#EBF2F8", "#233344")
TINT_EDGE = ("#C4D7E8", "#3B5672")
HOVER = ("#DCE9F4", "#2D4258")
PRIMARY = ("#1F5A8A", "#5C9AD2")
PRIMARY_HOVER = ("#174870", "#74ACE0")
PRIMARY_INK = ("#FFFFFF", "#0D1721")
GREEN = ("#235E40", "#78CFA0")
GOOD = ("#EDF6F1", "#1F3329")
AMBER = ("#824D10", "#EAB872")
WARN = ("#FBF3E8", "#382B19")
RED = ("#A33038", "#F29BA2")
DANGER_BG = ("#FBEFEF", "#3A2326")
DANGER_HOVER = ("#F6E0E2", "#492C30")
DANGER_EDGE = ("#E5B8BC", "#6B3D42")
SCROLL = ("#D5D9E2", "#474B55")
SCROLL_HOVER = ("#AEB4C2", "#636976")
FOCUS = ("#1F5A8A", "#7AB5E8")
ACCENT = PRIMARY
WHITE = "#FFFFFF"

# Crisp Win11 radii (no oversized bubble corners)
R_CARD = 8
R_CTRL = 6
R_BADGE = 4

FONT = "Microsoft YaHei UI" if os.name == "nt" else "DejaVu Sans"
ASSETS = Path(__file__).parent


def read_preview(entry: ShortcutEntry) -> Image.Image | None:
    """Read only ICO files in a worker. Never start a game to get its icon."""
    if not entry.needs_fix and entry.icon_file:
        path = Path(os.path.expandvars(entry.icon_file))
        if path.suffix.lower() == ".ico":
            try:
                stat = path.stat()
                return _cached_preview(path, stat.st_mtime_ns, stat.st_size)
            except (OSError, ValueError, IndexError, SyntaxError, Image.DecompressionBombError):
                pass  # A preview can disappear or be unreadable after diagnosis.
    return None


@lru_cache(maxsize=128)
def _cached_preview(path: Path, mtime_ns: int, size: int) -> Image.Image:
    """Reuse decoded pixels across scans, invalidated by file time or size."""
    with Image.open(path, formats=("ICO",)) as icon_im:
        return icon_im.convert("RGBA").resize((80, 80), Image.Resampling.LANCZOS)


@lru_cache(maxsize=96)
def _glyph(name: str, color: str, size: int) -> Image.Image:
    scale = 4
    im = Image.new("RGBA", (24 * scale, 24 * scale))
    d = ImageDraw.Draw(im)

    def xy(*p: float) -> tuple[int, ...]:
        return tuple(round(v * scale) for v in p)

    def line(*p: float, width: float = 1.9) -> None:
        d.line(xy(*p), fill=color, width=round(width * scale), joint="curve")

    def box(x: float, y: float, w: float, h: float, radius: float = 2.0) -> None:
        d.rounded_rectangle(
            xy(x, y, x + w, y + h),
            radius=round(radius * scale),
            outline=color,
            width=round(1.8 * scale),
        )

    if name == "repair":
        for x in (3, 13):
            for y in (3, 13):
                box(x, y, 8, 8, 1.5)
    elif name == "create":
        box(2.5, 3.5, 19, 14, 2.0)
        line(8, 20.5, 16, 20.5)
        line(12, 17.5, 12, 20.5)
        line(8.5, 10.5, 15.5, 10.5)
        line(12, 7, 12, 14)
    elif name == "rescan":
        d.arc(xy(3, 3, 21, 21), start=212, end=510, fill=color, width=round(1.8 * scale))
        line(3, 4, 3, 9, 8, 9)
        line(16, 15, 21, 15, 21, 20)
    elif name == "settings":
        for y, x in ((6, 9), (12, 15.5), (18, 8)):
            line(3, y, x - 2.5, y)
            line(x + 2.5, y, 21, y)
            d.ellipse(xy(x - 2.4, y - 2.4, x + 2.4, y + 2.4), outline=color, width=round(1.8 * scale))
    elif name == "folder":
        line(3, 7, 3, 4.5, 9.5, 4.5, 11.8, 7, 21, 7, 21, 19, 3, 19, 3, 7)
    elif name == "bolt":
        d.polygon(xy(13.5, 2, 4, 13.5, 11, 13.5, 9.5, 22, 20, 10.5, 13, 10.5), fill=color)
    elif name == "check":
        line(5, 12.5, 9.8, 17.2, 19, 7.5, width=2.2)
    elif name == "alert":
        d.ellipse(xy(3, 3, 21, 21), outline=color, width=round(1.9 * scale))
        line(12, 7.5, 12, 13.2, width=2.0)
        d.ellipse(xy(10.9, 15.6, 13.1, 17.8), fill=color)
    elif name == "blank":
        d.rounded_rectangle(
            xy(1.5, 1.5, 22.5, 22.5),
            radius=round(3.5 * scale),
            fill="#EEF1F5",
            outline="#C8CFD9",
            width=round(1.2 * scale),
        )
        d.polygon(
            xy(6, 4.5, 14, 4.5, 18.5, 9, 18.5, 19.5, 6, 19.5),
            fill="#DDE2EA",
            outline="#98A2B3",
            width=round(1.0 * scale),
        )
        d.polygon(xy(14, 4.5, 14, 9, 18.5, 9), fill="#98A2B3")
        d.ellipse(xy(13, 13, 22, 22), fill="#C97B22")
        d.line(xy(17.5, 15, 17.5, 18.5), fill="#FFFFFF", width=round(1.6 * scale))
        d.ellipse(xy(16.7, 19.4, 18.3, 21), fill="#FFFFFF")
    else:
        raise ValueError(name)
    return im.resize((size * 2, size * 2), Image.Resampling.LANCZOS)


@lru_cache(maxsize=2)
def _asset(name: str) -> Image.Image:
    with Image.open(ASSETS / name) as image:
        return image.convert("RGBA")


def icon(name: str, color=TEXT, size: int = 16) -> ctk.CTkImage:
    if name == "app":
        return ctk.CTkImage(_asset("app.ico"), size=(size, size))
    light, dark = color if isinstance(color, tuple) else (color, color)
    return ctk.CTkImage(_glyph(name, light, size), _glyph(name, dark, size), size=(size, size))


def panel(master, color="transparent", radius: int = 0, **kw) -> ctk.CTkFrame:
    return ctk.CTkFrame(master, fg_color=color, corner_radius=radius, **kw)


def win_card(master, *, surface=CARD, radius: int = R_CARD, **kw) -> ctk.CTkFrame:
    """Crisp Win11 flat card with 1px neutral hairline border and 8px radius."""
    return ctk.CTkFrame(
        master,
        fg_color=surface,
        corner_radius=radius,
        border_width=1,
        border_color=EDGE,
        **kw,
    )


def divider(master, padx: int | tuple[int, int] = 14) -> ctk.CTkFrame:
    """1px subtle Win11 horizontal separator."""
    line = ctk.CTkFrame(master, fg_color=DIVIDER, height=1, corner_radius=0)
    line.pack(fill="x", padx=padx)
    return line


def label(
    master,
    text: str,
    size: int = 13,
    color=TEXT,
    bold: bool = False,
    height: int = 0,
    anchor: str = "w",
    **kw,
) -> ctk.CTkLabel:
    return ctk.CTkLabel(
        master,
        text=text,
        text_color=color,
        font=(FONT, size, "bold" if bold else "normal"),
        anchor=anchor,
        height=height,
        **kw,
    )


class ActionTip:
    """One delayed, non-focusable hint next to the quick actions card."""

    DELAY_MS = 350

    def __init__(self, card, hints: dict[ctk.CTkButton, Callable[[], str]]):
        self.card = card
        self.hints = hints
        self.active = None
        self.timer = None
        self.leaving = None
        root = card.winfo_toplevel()
        self.bubble = ctk.CTkLabel(
            root, text="", height=0, fg_color=TEXT, text_color=CARD,
            font=(FONT, 12), corner_radius=R_CTRL, wraplength=280,
            padx=9, pady=7, justify="left", takefocus=0,
        )
        for btn in hints:
            btn.bind("<Enter>", lambda _, b=btn: self._enter(b), add="+")
            btn.bind("<Leave>", lambda _, b=btn: self._leave(b), add="+")
        root.bind("<ButtonPress>", self.hide, add="+")
        root.bind("<Escape>", self.hide, add="+")
        root.bind("<FocusOut>", self.hide, add="+")
        tk.Misc.bind(card, "<Unmap>", self.hide, add="+")

    def _enter(self, btn):
        if self.leaving is not None:
            self.card.after_cancel(self.leaving)
            self.leaving = None
        if self.active is btn:
            return
        self.hide()
        if btn.cget("state") == "normal":
            self.active = btn
            self.timer = self.card.after(self.DELAY_MS, self._show)

    def _leave(self, btn):
        # The button background and its text are separate Tk widgets.
        if self.active is btn and self.leaving is None:
            self.leaving = self.card.after_idle(self.hide)

    def _show(self):
        self.timer = None
        btn = self.active
        if not btn or not btn.winfo_ismapped() or btn.cget("state") != "normal":
            self.hide()
            return
        self.bubble.configure(text=self.hints[btn]())
        center = btn.winfo_rooty() - self.card.winfo_rooty() + btn.winfo_height() / 2
        self.bubble.place(in_=self.card, relx=1, x=8, rely=center / self.card.winfo_height(), anchor="w")
        self.bubble.lift()

    def hide(self, _event=None):
        for timer in (self.timer, self.leaving):
            if timer is not None:
                self.card.after_cancel(timer)
        if self.active is not None:
            self.bubble.place_forget()
        self.timer = self.leaving = self.active = None


def attach_focus_ring(
    widget,
    *,
    idle_width: int = 1,
    idle_color=CTRL_BORDER,
    activate=None,
) -> None:
    """Enable real Tab focus on CustomTkinter controls with a crisp focus border."""
    widget._idle_border = (idle_width, idle_color)
    widget._focus_enabled = True
    try:
        tk.Frame.configure(widget, takefocus=1)
    except Exception:
        pass

    def on_focus_in(_event):
        if getattr(widget, "_focus_enabled", True):
            try:
                widget.configure(border_width=2, border_color=FOCUS)
            except Exception:
                pass

    def on_focus_out(_event):
        w, c = getattr(widget, "_idle_border", (1, CTRL_BORDER))
        try:
            widget.configure(border_width=w, border_color=c)
        except Exception:
            pass

    def on_activate(_event):
        if activate is None:
            return None
        try:
            if widget.cget("state") == "disabled":
                return "break"
        except Exception:
            pass
        activate()
        return "break"

    widget.bind("<FocusIn>", on_focus_in, add="+")
    widget.bind("<FocusOut>", on_focus_out, add="+")
    if activate is not None:
        widget.bind("<Return>", on_activate, add="+")
        widget.bind("<space>", on_activate, add="+")


def button(
    master,
    text: str,
    command,
    *,
    kind: str = "normal",
    glyph: str | None = None,
    width: int = 88,
    height: int = 32,
    **kw,
) -> ctk.CTkButton:
    """Win11 tool button: normal (WinButton), primary (PrimaryButton), soft, danger (DangerButton), link."""
    styles = {
        "normal": (CTRL, CTRL_HOVER, TEXT, 1, CTRL_BORDER),
        "primary": (PRIMARY, PRIMARY_HOVER, PRIMARY_INK, 0, PRIMARY),
        "soft": (TINT, HOVER, BLUE, 1, TINT_EDGE),
        "danger": (DANGER_BG, DANGER_HOVER, RED, 1, DANGER_EDGE),
        "link": ("transparent", CTRL_HOVER, BLUE, 0, EDGE),
        "tab_active": (TINT, HOVER, BLUE, 1, TINT_EDGE),
        "tab": ("transparent", CTRL, MUTED, 0, EDGE),
    }
    fg, hover, ink, bw, bc = styles[kind]
    large = height >= 38
    btn = ctk.CTkButton(
        master,
        text=text,
        command=command,
        width=width,
        height=height,
        corner_radius=R_CTRL,
        fg_color=fg,
        hover_color=hover,
        text_color=ink,
        text_color_disabled=MUTED,
        border_width=bw,
        border_color=bc,
        image=icon(glyph, ink, 15) if glyph else None,
        font=(FONT, 13 if large else 12, "bold" if kind in ("primary", "tab_active") else "normal"),
        **kw,
    )
    attach_focus_ring(btn, idle_width=bw, idle_color=bc, activate=command)
    return btn


def status_pill(master, text: str, *, broken: bool, width: int = 86) -> ctk.CTkLabel:
    """Subtle low-saturation Win11 status tag with crisp 4px radius."""
    fg = WARN if broken else GOOD
    ink = AMBER if broken else GREEN
    return ctk.CTkLabel(
        master,
        text=text,
        text_color=ink,
        fg_color=fg,
        corner_radius=R_BADGE,
        font=(FONT, 12, "bold"),
        width=width,
        height=24,
        anchor="center",
    )


def status_row(master, key_text: str, value_text: str, value_color=TEXT, *, bold: bool = False) -> ctk.CTkLabel:
    """Two-column key/value row for the Win11 left StatusCard. Returns the value label for live updates."""
    row = panel(master)
    row.pack(fill="x", padx=14, pady=3)
    label(row, key_text, 12, MUTED).pack(side="left")
    val = label(row, value_text, 12, value_color, bold, anchor="e")
    val.pack(side="right")
    return val


def clear(master) -> None:
    """Release Tk images on the UI thread before destroying widgets."""
    for child in master.winfo_children():
        if isinstance(child, ctk.CTkFrame) and not isinstance(child, ctk.CTkSegmentedButton):
            clear(child)
        elif isinstance(child, (ctk.CTkLabel, ctk.CTkButton)) and child.cget("image") is not None:
            child.configure(image=None)
        child.destroy()
