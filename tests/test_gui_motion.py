"""Timing, cancellation and accessibility checks that do not require a display."""

from unittest.mock import Mock

import pytest

from steam_icon_fixer import gui_motion
from steam_icon_fixer.gui_feedback import sweep


@pytest.mark.parametrize("rate", [60, 120, 144, 165, 240])
def test_motion_frame_pacing_and_idle_cleanup(rate, monkeypatch):
    # A delayed frame should advance by elapsed time and skip missed deadlines.
    now = [0.0]
    monkeypatch.setattr(gui_motion, "perf_counter", lambda: now[0])
    root = Mock()
    motion = gui_motion.Motion(root)
    motion.hz = rate
    paints = []
    motion.animate("nav", 200, paints.append)
    try:
        assert root.after.call_args.args[0] == round(1000 / rate)
        now[0] = 0.100
        motion._tick()
        assert paints[-1] == pytest.approx(0.875)
        assert 1 <= root.after.call_args.args[0] <= round(1000 / rate) + 1
        replacement = []
        motion.animate("nav", 100, replacement.append)
        now[0] = 0.21
        motion._tick()
        assert replacement == [0.0, 1.0]
        assert len(paints) == 2
        assert motion._timer is None and not motion._precision
    finally:
        motion.finish()


def test_motion_respects_reduced_motion():
    root = Mock()
    motion = gui_motion.Motion(root)
    motion.system_enabled = False
    paint = Mock()
    motion.animate("nav", 150, paint)
    paint.assert_called_once_with(1.0)
    root.after.assert_not_called()


def test_waiting_highlight_enters_and_exits_without_wrapping_a_visible_bar():
    positions = [sweep(i * 1.15 / 240) for i in range(240)]
    assert positions[0] == (0, 0)
    assert all(0 <= a <= b <= 1 for a, b in positions)
    assert positions[-1][0] > 0.999 and positions[-1][1] == 1
    assert max(b - a for a, b in positions) > 0.3


def test_continuous_motion_settles_on_disable():
    motion = gui_motion.Motion(Mock())
    frames = []

    def callback(t):
        frames.append(t)
        return True

    motion.track("wheel", callback)
    motion.enabled = False
    motion.finish()
    assert frames == [0.0, None]
    assert motion._timer is None and not motion._precision


def test_apple_palette_meets_wcag_aa_contrast():
    from steam_icon_fixer import gui_widgets as w

    def rel_luminance(hex_color: str) -> float:
        rgb = [int(hex_color[i : i + 2], 16) / 255.0 for i in (1, 3, 5)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def contrast(fg: str, bg: str) -> float:
        hi, lo = sorted((rel_luminance(fg), rel_luminance(bg)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    for mode in (0, 1):  # 0 = light, 1 = dark
        assert contrast(w.TEXT[mode], w.CARD[mode]) >= 4.5
        assert contrast(w.MUTED[mode], w.CARD[mode]) >= 4.5
        assert contrast(w.MUTED[mode], w.BG[mode]) >= 4.5
        assert contrast(w.MUTED[mode], w.SIDE[mode]) >= 4.5
        assert contrast(w.BLUE[mode], w.CARD[mode]) >= 4.5
        assert contrast(w.BLUE[mode], w.TINT[mode]) >= 4.5
        assert contrast(w.PRIMARY_INK[mode], w.PRIMARY[mode]) >= 4.5
        assert contrast(w.GREEN[mode], w.GOOD[mode]) >= 4.5
        assert contrast(w.AMBER[mode], w.WARN[mode]) >= 4.5
        assert contrast(w.RED[mode], w.CARD[mode]) >= 4.5
