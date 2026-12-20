"""Inline activity and results that never resize the page below the header."""

from __future__ import annotations

import math
import tkinter as tk
from time import perf_counter
from tkinter import messagebox

import customtkinter as ctk

from .gui_widgets import AMBER, BLUE, CARD, EDGE, FONT, GREEN, MUTED


def blend(bg: str, fg: str, amount: float) -> str:
    """Blend the two theme colors without changing window opacity."""
    return "#" + "".join(
        f"{round(a + (b - a) * amount):02x}" for a, b in zip(bytes.fromhex(bg[1:]), bytes.fromhex(fg[1:]))
    )


def sweep(seconds: float) -> tuple[float, float]:
    """A travelling highlight. The leading and trailing edges ease independently."""
    phase = (seconds / 1.15) % 1
    tail = max(0.0, (phase - 0.22) / 0.78)
    head = min(1.0, phase / 0.78)
    return (1 - math.cos(tail * math.pi)) / 2, (1 - math.cos(head * math.pi)) / 2


class Feedback(tk.Canvas):
    """One surface for working, completing, success and warning states."""

    def __init__(self, header, title, action, motion):
        super().__init__(header, highlightthickness=0, bd=0, takefocus=0)
        self.title = title
        self.action = action
        self.motion = motion
        self._delay = None
        self.state = "idle"
        self.token = None
        self.message = ""
        self._text = self.create_text(0, 0, anchor="w")
        self._outgoing = self.create_text(0, 0, anchor="w", state="hidden")
        self._track = self.create_line(0, 0, 0, 0, capstyle="round")
        self._bar = self.create_line(0, 0, 0, 0, capstyle="round")
        self._disc = self.create_oval(0, 0, 0, 0, outline="")
        self._mark = self.create_line(0, 0, 0, 0, capstyle="round", joinstyle="round")
        self._alert = self.create_text(0, 0, text="!")
        self.bind("<Configure>", self.relayout)
        self.bind("<Button-1>", self._details)
        # This native Tk canvas does not receive CustomTkinter color updates on its own.
        ctk.AppearanceModeTracker.add(self.relayout)
        self.bind("<Destroy>", self._on_destroy)

    def _on_destroy(self, _event):
        ctk.AppearanceModeTracker.remove(self.relayout)
        self._cancel()

    def _cancel(self):
        if self._delay is not None:
            self.after_cancel(self._delay)
            self._delay = None
        self.motion.cancel(self)

    def clear(self):
        self._cancel()
        self.token = None
        self.itemconfigure(self._outgoing, state="hidden")
        self.place_forget()
        self.state = "idle"

    def begin(self, message):
        self.clear()
        self.token = object()
        self.message = message
        self.state = "pending"
        self._value = self._target = 0.0
        self._determinate = False
        self._delay = self.after(160, self._show_work)
        return self.token

    def progress(self, text, completed, total):
        if self.state not in ("pending", "working"):
            return
        self.message = text
        self._target = min(1, max(0, completed / max(1, total)))
        self._determinate = True
        if self.state == "working":
            self.relayout()
            if self._settled:
                self._last = perf_counter()
                self.motion.track(self, self._work_frame)

    def _show_work(self):
        self._delay = None
        self.state = "working"
        self._started = self._last = perf_counter()
        self._show()
        self.motion.track(self, self._work_frame)

    def _work_frame(self, elapsed):
        now = perf_counter()
        dt = now - self._last
        self._last = now
        opacity = 1 if elapsed is None else min(1, (now - self._started) / 0.13)
        self._settled = elapsed is None
        if elapsed is None:
            self._value = self._target
            segment = (0, self._value) if self._determinate else (0, 0)
        elif self._determinate and self._target > 0:
            self._value += (self._target - self._value) * (1 - math.exp(-dt * 21))
            if opacity == 1 and abs(self._target - self._value) * self._width < 0.4:
                self._value = self._target
                self._settled = True
            segment = (0, self._value)
        else:
            segment = sweep(elapsed)
        self._paint(opacity, 0, segment)
        return not self._settled

    def finish(self, message, warning=False):
        """A fast operation goes straight to its result, without flashing a waiting bar."""
        active = self.state == "working"
        self._cancel()
        if not message:
            self.clear()
            return
        self.token = None
        old_alpha = self._opacity if active else 0
        if active:
            self.coords(self._outgoing, *self.coords(self._text))
            self.itemconfigure(self._outgoing, text=self.itemcget(self._text, "text"))
        self.state = "warning" if warning else "success"
        self.message = message
        start = self._segment if active else (0, 0)
        self._show()

        def reveal(t):
            # Fade from the actual visible opacity, even when a request finishes
            # halfway through the entrance transition.
            leaving = old_alpha * max(0, 1 - t * 3)
            self.itemconfigure(
                self._outgoing,
                state="normal" if leaving else "hidden",
                fill=blend(self._bg, self._muted, leaving),
            )
            enter = t if not old_alpha else max(0, (t - 0.25) / 0.75)
            segment = start if warning else (start[0] * (1 - t), start[1] + (1 - start[1]) * t)
            self._paint(enter, enter, segment, old_alpha * (1 - t))

        self.motion.animate(self, 220 if active else 175, reveal, smooth=True)
        if not warning:
            self._delay = self.after(3000, self._dismiss)

    def _dismiss(self):
        self._delay = None

        def fade(t):
            if t == 1:
                self.place_forget()
                self.state = "idle"
            else:
                self._paint(1 - t, 1, (0, 0), 0)

        self.motion.animate(self, 190, fade, smooth=True)

    def _show(self):
        self._opacity = self._completion = self._line_opacity = 0
        self._segment = (0, 0)
        self.relayout()
        # Canvas.tkraise normally raises a canvas item instead of the widget.
        self.tk.call("raise", self._w)

    def relayout(self, _event=None):
        if self.state in ("idle", "pending"):
            return
        s = self._scale = ctk.ScalingTracker.get_widget_scaling(self.master)
        # Position cleanly to the right of the tab strip without shifting page layout.
        left = max(0, self.title.winfo_x() + self.title.winfo_width()) + round(14 * s)
        right = self.action.winfo_reqwidth() + round(14 * s) if self.action and self.action.winfo_manager() else round(12 * s)
        available = max(1, self.master.winfo_width() - left - right)
        self.place(x=left, relwidth=1, width=-left - right, relheight=1, y=0)
        # Reconfiguring a named Tk font can invalidate layout across all pages.
        face = (FONT, -round(12 * s), "bold")
        self.itemconfigure(self._text, font=face)
        self.itemconfigure(self._outgoing, font=face)
        self.itemconfigure(self._alert, font=face)
        dark = int(ctk.get_appearance_mode() == "Dark")
        self._bg = CARD[dark]
        self._ink = (AMBER if self.state == "warning" else GREEN)[dark]
        self._blue, self._muted, self._edge = BLUE[dark], MUTED[dark], EDGE[dark]
        self.configure(bg=self._bg)
        self._width = min(available, round(260 * s))
        self._middle = self.master.winfo_height() / 2
        limit = max(12, available - round(28 * s))
        text = self.message
        self._clipped = self.tk.call("font", "measure", face, text) > limit
        if self._clipped:
            lo, hi = 0, len(text)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if self.tk.call("font", "measure", face, text[:mid] + "…") <= limit:
                    lo = mid
                else:
                    hi = mid - 1
            text = text[:lo] + "…"
        self.configure(cursor="hand2" if self._clipped else "")
        self.itemconfigure(self._text, text=text)
        self.itemconfigure(self._mark, width=round(2 * s))
        for item in (self._bar, self._track):
            self.itemconfigure(item, width=round(3 * s))
        self._paint(self._opacity, self._completion, self._segment, self._line_opacity)

    def _details(self, _event):
        if self._clipped:
            messagebox.showinfo("SteamIconFixer", self.message, parent=self.winfo_toplevel())

    def _paint(self, opacity, completion, segment, line_opacity=None):
        s, mid = self._scale, self._middle
        self._opacity, self._completion, self._segment = opacity, completion, segment
        self._line_opacity = opacity if line_opacity is None else line_opacity
        working = self.state == "working"
        y = mid + s * (4 * (1 - opacity) - (5 if working else 0))
        self.coords(self._text, 0 if working else round(27 * s), y)
        self.itemconfigure(self._text, fill=blend(self._bg, self._muted if working else self._ink, opacity))
        lo, hi = segment
        width = max(1, self._width - 5 * s)
        for item, color, left, right in ((self._track, self._edge, 0, 1), (self._bar, self._blue, lo, hi)):
            x0, x1 = 2 * s + left * width, 2 * s + right * width
            self.coords(item, x0, mid + 10 * s, x1, mid + 10 * s)
            self.itemconfigure(
                item,
                fill=blend(self._bg, color, self._line_opacity),
                state="normal" if self._line_opacity > 0 and right > left else "hidden",
            )
        self.itemconfigure(self._disc, state="hidden" if working else "normal")
        self.itemconfigure(self._mark, state="normal" if self.state == "success" else "hidden")
        self.itemconfigure(self._alert, state="normal" if self.state == "warning" else "hidden")
        if working:
            return
        x = 9 * s
        r = s * (6 + 3 * completion)
        self.coords(self._disc, x - r, y - r, x + r, y + r)
        self.itemconfigure(self._disc, fill=blend(self._bg, self._ink, opacity))
        self.coords(self._alert, x, y)
        self.itemconfigure(self._alert, fill=self._bg)
        short, long = min(1, completion * 3), max(0, (completion * 3 - 1) / 2)
        self.coords(
            self._mark,
            x - 4 * s,
            y,
            x + (-4 + 3 * short) * s,
            y + 3 * short * s,
            x + (-4 + 3 * short + 5 * long) * s,
            y + (3 * short - 6 * long) * s,
        )
        self.itemconfigure(self._mark, fill=self._bg)
