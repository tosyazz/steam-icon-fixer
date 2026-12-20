"""Build the SteamIconFixer application icon.

The artwork depicts the problem the app prevents: a blank Windows shortcut
(a folded white page with the blue shortcut arrow) marked with a red
prohibition sign. It is rendered at 4x resolution with Pillow and exported as
a multi-resolution Windows ICO so it can be reproduced without an editor.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "src" / "steam_icon_fixer" / "app.ico"
PREVIEW_SIZE = 1024
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _s(value: float) -> int:
    return round(value * PREVIEW_SIZE / 256)


def _blank() -> Image.Image:
    return Image.new("RGBA", (PREVIEW_SIZE, PREVIEW_SIZE), (0, 0, 0, 0))


def _mask() -> Image.Image:
    return Image.new("L", (PREVIEW_SIZE, PREVIEW_SIZE), 0)


def _box(left: float, top: float, right: float, bottom: float) -> tuple[int, int, int, int]:
    return _s(left), _s(top), _s(right), _s(bottom)


def _vertical(top: tuple[int, int, int], bottom: tuple[int, int, int], y0: float, y1: float) -> Image.Image:
    image = Image.new("RGB", (PREVIEW_SIZE, PREVIEW_SIZE))
    draw = ImageDraw.Draw(image)
    first, last = _s(y0), _s(y1)
    for y in range(PREVIEW_SIZE):
        t = min(1.0, max(0.0, (y - first) / max(1, last - first)))
        color = tuple(round(a + (b - a) * t) for a, b in zip(top, bottom))
        draw.line(((0, y), (PREVIEW_SIZE, y)), fill=color)
    return image


def _paint(image: Image.Image, mask: Image.Image, fill) -> Image.Image:
    if isinstance(fill, Image.Image):
        layer = fill.convert("RGBA")
        layer.putalpha(mask)
    else:
        color = tuple(fill)
        layer = Image.new("RGBA", (PREVIEW_SIZE, PREVIEW_SIZE), color if len(color) == 4 else (*color, 0))
        layer.putalpha(mask)
    return Image.alpha_composite(image, layer)


def _shadowed(image: Image.Image, mask: Image.Image, *, dy: float, blur: float, opacity: float) -> Image.Image:
    shadow = ImageChops.offset(mask, 0, _s(dy)).filter(ImageFilter.GaussianBlur(_s(blur)))
    shadow = shadow.point(lambda value: round(value * opacity))
    layer = Image.new("RGBA", (PREVIEW_SIZE, PREVIEW_SIZE), (10, 27, 46, 0))
    layer.putalpha(shadow)
    return Image.alpha_composite(image, layer)


def _page_mask() -> Image.Image:
    mask = _mask()
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(_box(54, 32, 198, 220), radius=_s(13), fill=255)
    # The diagonal cut gives the page its folded top-right corner.
    draw.polygon([(_s(154), _s(32)), (_s(226), _s(32)), (_s(226), _s(104))], fill=0)
    return mask


def _page(canvas: Image.Image) -> Image.Image:
    page = _page_mask()
    canvas = _shadowed(canvas, page, dy=6, blur=9, opacity=0.30)
    paper = _vertical((255, 255, 255), (241, 247, 253), 32, 220)
    canvas = _paint(canvas, page, paper)

    # Shaded triangular dog-ear, with a subtle crease along its inner edges.
    fold = _mask()
    ImageDraw.Draw(fold).polygon(
        [(_s(154), _s(32)), (_s(198), _s(76)), (_s(154), _s(76))], fill=255
    )
    fold_fill = _vertical((234, 244, 254), (193, 214, 235), 32, 76)
    canvas = _paint(canvas, fold, fold_fill)

    # A cool gray-blue outline keeps the blank page visible on light and dark UIs.
    eroded = page.filter(ImageFilter.MinFilter(25))
    outline = ImageChops.subtract(page, eroded)
    canvas = _paint(canvas, outline, (112, 139, 168))
    crease = _blank()
    draw = ImageDraw.Draw(crease)
    draw.line(
        [(_s(154), _s(32)), (_s(154), _s(76)), (_s(198), _s(76))],
        fill=(135, 161, 188, 235),
        width=_s(1.8),
        joint="curve",
    )
    return Image.alpha_composite(canvas, crease)


def _shortcut_badge(canvas: Image.Image) -> Image.Image:
    outer = _mask()
    ImageDraw.Draw(outer).rounded_rectangle(_box(14, 162, 96, 244), radius=_s(21), fill=255)
    canvas = _shadowed(canvas, outer, dy=3, blur=4, opacity=0.29)
    canvas = _paint(canvas, outer, (248, 251, 255, 255))

    inner = _mask()
    ImageDraw.Draw(inner).rounded_rectangle(_box(18, 166, 92, 240), radius=_s(17), fill=255)
    blue = _vertical((57, 154, 251), (10, 85, 203), 166, 240)
    canvas = _paint(canvas, inner, blue)

    # A bold up-right arrow: the universal Windows shortcut overlay.
    arrow = _mask()
    draw = ImageDraw.Draw(arrow)
    start = (39.5, 223.5)
    base_center = (61.7, 197.3)
    shaft_width = _s(10)
    draw.line((_s(start[0]), _s(start[1]), _s(base_center[0]), _s(base_center[1])), fill=255, width=shaft_width)
    for x, y in (start, base_center):
        radius = shaft_width / 2
        draw.ellipse((_s(x) - radius, _s(y) - radius, _s(x) + radius, _s(y) + radius), fill=255)
    draw.polygon(
        [
            (_s(79), _s(180)),
            (_s(73), _s(208.4)),
            (_s(50.5), _s(186.1)),
        ],
        fill=255,
    )
    return _paint(canvas, arrow, (255, 255, 255))


def _prohibition(canvas: Image.Image) -> Image.Image:
    cx, cy, outer_radius, thickness, halo = 157, 152, 52, 13, 5.5
    centerline = outer_radius - thickness / 2
    reach = centerline / math.sqrt(2)
    start = (cx - reach, cy - reach)
    end = (cx + reach, cy + reach)

    sign = _mask()
    draw = ImageDraw.Draw(sign)
    draw.ellipse(_box(cx - outer_radius, cy - outer_radius, cx + outer_radius, cy + outer_radius), fill=255)
    inner_radius = outer_radius - thickness
    draw.ellipse(_box(cx - inner_radius, cy - inner_radius, cx + inner_radius, cy + inner_radius), fill=0)
    draw.line(
        (_s(start[0]), _s(start[1]), _s(end[0]), _s(end[1])),
        fill=255,
        width=_s(thickness),
    )
    radius = _s(thickness) / 2
    for x, y in (start, end):
        draw.ellipse((_s(x) - radius, _s(y) - radius, _s(x) + radius, _s(y) + radius), fill=255)

    # White sticker-like halo (dilated ring + diagonal) separates red from the page.
    clear = _mask()
    draw = ImageDraw.Draw(clear)
    expanded = outer_radius + halo
    draw.ellipse(_box(cx - expanded, cy - expanded, cx + expanded, cy + expanded), fill=255)
    hole = inner_radius - halo
    draw.ellipse(_box(cx - hole, cy - hole, cx + hole, cy + hole), fill=0)
    halo_width = thickness + 2 * halo
    draw.line(
        (_s(start[0]), _s(start[1]), _s(end[0]), _s(end[1])),
        fill=255,
        width=_s(halo_width),
    )
    halo_radius = _s(halo_width) / 2
    for x, y in (start, end):
        draw.ellipse((_s(x) - halo_radius, _s(y) - halo_radius, _s(x) + halo_radius, _s(y) + halo_radius), fill=255)

    canvas = _shadowed(canvas, clear, dy=2.5, blur=3.5, opacity=0.28)
    canvas = _paint(canvas, clear, (255, 255, 255, 255))
    red = _vertical((255, 93, 89), (220, 33, 53), 100, 204)
    return _paint(canvas, sign, red)


def _compose() -> Image.Image:
    canvas = _blank()
    canvas = _page(canvas)
    canvas = _shortcut_badge(canvas)
    canvas = _prohibition(canvas)
    return canvas


def build(output: Path, preview: Path | None = None) -> None:
    master = _compose()
    output.parent.mkdir(parents=True, exist_ok=True)
    frames = [master.resize((size, size), Image.Resampling.LANCZOS).convert("RGBA") for size in ICON_SIZES]
    frames[-1].save(output, format="ICO", sizes=[(s, s) for s in ICON_SIZES], append_images=frames[:-1])
    if preview is not None:
        preview.parent.mkdir(parents=True, exist_ok=True)
        frames[-1].save(preview)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--preview", type=Path, default=None)
    args = parser.parse_args()
    build(args.output, args.preview)
    print(f"Wrote {args.output}")
