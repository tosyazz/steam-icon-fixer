"""Time-based desktop transitions. One timer for all active animations."""

from __future__ import annotations

import ctypes
import math
import sys
import tkinter as tk
from ctypes import wintypes
from time import perf_counter

import customtkinter as ctk


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
        ("device", wintypes.WCHAR * 32),
    ]


def display_preferences(hwnd: int) -> tuple[int, bool]:
    """Read refresh rate on the window's monitor and the Windows animation preference."""
    if sys.platform != "win32":
        return 60, True
    user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    enabled = wintypes.BOOL(1)
    user.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)  # SPI_GETCLIENTAREAANIMATION
    user.MonitorFromWindow.restype = wintypes.HANDLE
    monitor = user.MonitorFromWindow(wintypes.HWND(hwnd), 2)
    info = _MonitorInfo()
    info.size = ctypes.sizeof(info)
    hz = 60
    if monitor and user.GetMonitorInfoW(wintypes.HANDLE(monitor), ctypes.byref(info)):
        gdi.CreateDCW.restype = wintypes.HDC
        dc = gdi.CreateDCW("DISPLAY", info.device, None, None)
        if dc:
            try:
                rate = gdi.GetDeviceCaps(wintypes.HDC(dc), 116)  # VREFRESH
                if rate > 1:
                    hz = min(rate, 240)
            finally:
                gdi.DeleteDC(wintypes.HDC(dc))
    return hz, bool(enabled.value)


class Motion:
    def __init__(self, root):
        self.root = root
        self.hz = 60
        self.enabled = self.system_enabled = True
        self._jobs = {}
        self._timer = self._display_timer = None
        self._precision = False
        root.bind("<Configure>", self._moved, add="+")
        root.bind("<Destroy>", self._destroy, add="+")
        self._display_timer = root.after_idle(self._refresh)

    def _moved(self, event):
        if event.widget is self.root:
            if self._display_timer is not None:
                self.root.after_cancel(self._display_timer)
            self._display_timer = self.root.after(120, self._refresh)

    def _refresh(self):
        self._display_timer = None
        self.hz, self.system_enabled = display_preferences(self.root.winfo_id())
        if not self.system_enabled:
            self.finish()

    def _destroy(self, event):
        if event.widget is self.root:
            self._jobs.clear()
            self._stop()
            if self._display_timer is not None:
                self.root.after_cancel(self._display_timer)

    def animate(self, key, duration_ms, paint, *, smooth=False):
        """Run a transition, optionally easing both ends of the movement."""

        def frame(elapsed):
            t = 1.0 if elapsed is None else min(1.0, elapsed * 1000 / duration_ms)
            paint(t * t * (3 - 2 * t) if smooth else 1 - (1 - t) ** 3)
            return t < 1

        self.track(key, frame)

    def track(self, key, frame):
        """Call frame(elapsed seconds) while it returns True. None means settle immediately."""
        if not self.enabled or not self.system_enabled:
            self.cancel(key)
            frame(None)
            return
        start = perf_counter()
        if not frame(0.0):
            self.cancel(key)
            return
        self._jobs[key] = (start, frame)
        if self._timer is None:
            if sys.platform == "win32":
                self._precision = ctypes.windll.winmm.timeBeginPeriod(1) == 0
            self._deadline = start
            self._schedule()

    def _schedule(self):
        # Advance from the last deadline to avoid accumulating paint time.
        now = perf_counter()
        interval = 1 / self.hz
        self._deadline += interval
        if self._deadline < now:
            self._deadline += math.ceil((now - self._deadline) / interval) * interval
        self._timer = self.root.after(max(1, round(1000 * (self._deadline - now))), self._tick)

    def _tick(self):
        now = perf_counter()
        try:
            for key, job in tuple(self._jobs.items()):
                if self._jobs.get(key) is not job:
                    continue
                start, frame = job
                if not frame(now - start) and self._jobs.get(key) is job:
                    del self._jobs[key]
        finally:
            self._timer = None
            if self._jobs:
                self._schedule()
            else:
                self._stop()

    def _stop(self):
        if self._timer is not None:
            self.root.after_cancel(self._timer)
            self._timer = None
        if self._precision:
            ctypes.windll.winmm.timeEndPeriod(1)
            self._precision = False

    def cancel(self, key):
        self._jobs.pop(key, None)
        if not self._jobs:
            self._stop()

    def finish(self):
        jobs, self._jobs = self._jobs, {}
        self._stop()
        for _, frame in jobs.values():
            frame(None)


class SmoothList(ctk.CTkScrollableFrame):
    """Keep wheel momentum local to a page. Direct scrollbar drags always win."""

    def __init__(self, master, motion, **kwargs):
        self.motion = motion
        self._target = None
        self._velocity = 0.0
        super().__init__(master, **kwargs)
        self._scrollbar.bind("<ButtonPress-1>", lambda _: self.stop_scroll(), add="+")

    def stop_scroll(self):
        self.motion.cancel(self)
        self._target = None
        self._velocity = 0.0

    def _mouse_wheel_all(self, event):
        if sys.platform != "win32" or self._shift_pressed:
            return super()._mouse_wheel_all(event)
        if isinstance(event.widget, tk.Text) or not self.check_if_master_is_canvas(event.widget):
            return
        canvas = self._parent_canvas
        first, last = canvas.yview()
        limit = 1 - (last - first)
        if limit <= 0 or not event.delta:
            return
        step = 68 * self._get_widget_scaling() * event.delta / 120 / max(1, self.winfo_height())
        base = self._target
        if base is None or (base - first) * step > 0:
            base = first
            self._velocity = 0.0
        end = self._target = min(limit, max(0, base - step))
        # A critically damped spring carries velocity through a stream of wheel events.
        rate = 56 if abs(event.delta) < 120 else 38
        delta = first - end
        slope = self._velocity + rate * delta
        tolerance = 0.5 / max(1, self.winfo_height())

        def move(t):
            if t is not None:
                decay = math.exp(-rate * t)
                offset = (delta + slope * t) * decay
                self._velocity = slope * decay - rate * offset
            if t is None or abs(offset) < tolerance or delta * offset <= 0:
                canvas.yview_moveto(end)
                self._target = None
                self._velocity = 0.0
                return False
            canvas.yview_moveto(end + offset)
            return True

        self.motion.track(self, move)
