"""ICO validation and image-to-ICO conversion utilities."""

from __future__ import annotations

import struct
from io import BytesIO
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ICON_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def is_valid_ico_bytes(data: bytes) -> bool:
    """Validate that raw bytes form a structurally sound Windows .ico file."""
    if len(data) < 22:
        return False
    reserved, ico_type, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or ico_type != 1 or count == 0 or count > 256:
        return False

    header_end = 6 + count * 16
    if len(data) < header_end:
        return False

    valid_entries = 0
    for idx in range(count):
        off = 6 + idx * 16
        _, _, _, _, _, _, bytes_in_res, image_offset = struct.unpack_from("<BBBBHHII", data, off)
        if bytes_in_res == 0:
            continue
        if image_offset < header_end or image_offset + bytes_in_res > len(data):
            return False

        payload = data[image_offset : image_offset + bytes_in_res]
        if payload.startswith(PNG_SIGNATURE):
            valid_entries += 1
        elif len(payload) >= 40:
            bi_size = struct.unpack_from("<I", payload, 0)[0]
            if bi_size in (12, 40, 52, 56, 108, 124):
                valid_entries += 1

    return valid_entries > 0


def is_valid_pe_file(path: Path) -> bool:
    """Check whether a file is a valid Windows PE binary (.exe / .dll)."""
    try:
        with path.open("rb") as fh:
            dos = fh.read(64)
            if len(dos) < 64 or dos[:2] != b"MZ":
                return False
            e_lfanew = struct.unpack_from("<I", dos, 0x3C)[0]
            fh.seek(e_lfanew)
            sig = fh.read(4)
            return sig == b"PE\x00\x00"
    except OSError:
        return False


def validate_icon_file(path: Path) -> tuple[bool, str]:
    """Validate whether a file can be rendered by Windows Explorer as a shortcut IconFile.

    Returns (is_valid, reason_code).
    reason_code is one of: "ok", "missing", "unsupported", "corrupt".
    """
    if not path.is_file():
        return False, "missing"

    ext = path.suffix.lower()
    if ext == ".ico":
        try:
            data = path.read_bytes()
        except OSError:
            return False, "corrupt"
        return (True, "ok") if is_valid_ico_bytes(data) else (False, "corrupt")

    if ext in (".exe", ".dll", ".icl", ".scr"):
        return (True, "ok") if is_valid_pe_file(path) else (False, "corrupt")

    return False, "unsupported"


def _wrap_png_as_ico(png_bytes: bytes) -> bytes | None:
    """Pure-Python fallback that wraps a PNG payload in a Vista+ ICO container."""
    if len(png_bytes) < 24 or not png_bytes.startswith(PNG_SIGNATURE):
        return None
    if png_bytes[12:16] != b"IHDR":
        return None
    width, height = struct.unpack_from(">II", png_bytes, 16)
    if width == 0 or height == 0:
        return None
    b_width = 0 if width >= 256 else width
    b_height = 0 if height >= 256 else height
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", b_width, b_height, 0, 0, 1, 32, len(png_bytes), 22)
    return header + entry + png_bytes


def convert_image_bytes_to_ico(data: bytes, output_path: Path) -> bool:
    """Convert raw image or ICO bytes into a valid multi-resolution .ico file."""
    if not data:
        return False

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Already a valid ICO binary: preserve verbatim
    if is_valid_ico_bytes(data):
        output_path.write_bytes(data)
        return True

    # Preferred path: Pillow multi-resolution RGBA square ICO
    try:
        from PIL import Image

        with Image.open(BytesIO(data)) as img:
            rgba = img.convert("RGBA")
            w, h = rgba.size
            if w <= 0 or h <= 0:
                return False

            if w != h:
                side = max(w, h)
                canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
                canvas.paste(rgba, ((side - w) // 2, (side - h) // 2), rgba)
                rgba = canvas

            if rgba.width < 256:
                rgba = rgba.resize((256, 256), Image.Resampling.LANCZOS)

            buf = BytesIO()
            rgba.save(buf, format="ICO", sizes=ICON_SIZES)
            ico_bytes = buf.getvalue()
            if is_valid_ico_bytes(ico_bytes):
                output_path.write_bytes(ico_bytes)
                return True
    except ImportError:
        pass
    except Exception:
        pass

    # Pure-Python fallback for PNG inputs when Pillow is unavailable
    wrapped = _wrap_png_as_ico(data)
    if wrapped and is_valid_ico_bytes(wrapped):
        output_path.write_bytes(wrapped)
        return True

    return False


def convert_image_file_to_ico(source_path: Path, output_path: Path) -> bool:
    """Read an image or .ico file from disk and write a validated .ico file."""
    try:
        raw = source_path.read_bytes()
    except OSError:
        return False
    return convert_image_bytes_to_ico(raw, output_path)
