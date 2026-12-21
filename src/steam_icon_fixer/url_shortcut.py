"""Steam .url Internet Shortcut parsing, diagnostics, safe updating, and creation."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from .icon_converter import validate_icon_file
from .safe_files import install_file, read_regular
from .models import ShortcutEntry, ShortcutStatus, SteamGame

_STEAM_URL_RE = re.compile(
    r"^steam://(?:rungameid|launch|run)/(\d+)(?:[/?#].*)?$",
    re.IGNORECASE,
)
_SHA1_ICO_RE = re.compile(r"([0-9a-fA-F]{40})\.(?:ico|jpg|png)$", re.IGNORECASE)
_INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def read_text_auto(path: Path) -> tuple[str, str]:
    """Read a .url file while detecting its encoding."""
    return _decode_text(path.read_bytes())


def _decode_text(raw: bytes) -> tuple[str, str]:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16"), "utf-16"
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"

    encodings = ["utf-8"]
    if sys.platform == "win32":
        encodings.append("mbcs")
    encodings.extend(["gbk", "cp1252"])

    for enc in encodings:
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8"


def _encode_url_text(text: str) -> bytes:
    """Write a .url file using an encoding Windows Explorer (url.dll) reads reliably."""
    # Normalize to CRLF for Windows .url compatibility
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    if not normalized.endswith("\r\n"):
        normalized += "\r\n"

    try:
        raw = normalized.encode("mbcs" if sys.platform == "win32" else "utf-8")
    except UnicodeEncodeError:
        raw = normalized.encode("utf-16")

    return raw


def parse_steam_url_appid(url: str) -> str | None:
    """Extract the numeric Steam AppID from a steam:// URL."""
    match = _STEAM_URL_RE.match(url.strip())
    if not match:
        return None
    try:
        # "000730" and "730" are the same Steam application.
        return str(int(match.group(1)))
    except ValueError:
        return None


def extract_icon_hash(icon_file: str | None) -> str | None:
    """Extract a 40-char Steam SHA1 icon hash from an IconFile path if present."""
    if not icon_file:
        return None
    name = re.split(r"[\\/]", icon_file.strip().strip('"'))[-1]
    match = _SHA1_ICO_RE.match(name)
    return match.group(1).lower() if match else None


def _parse_url_sections(text: str) -> dict[str, dict[str, str]]:
    sections: dict[str, dict[str, str]] = {}
    current_section = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith((";", "#")):
            continue
        if line.startswith("[") and line.endswith("]"):
            current_section = line[1:-1].strip().lower()
            sections.setdefault(current_section, {})
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            sections.setdefault(current_section, {})[key.strip().lower()] = val.strip()
    return sections


def _read_internet_shortcut(path: Path) -> dict[str, str] | None:
    if not path.is_file() or path.suffix.lower() != ".url":
        return None

    try:
        text, _ = read_text_auto(path)
    except (OSError, UnicodeError):
        return None

    return _parse_url_sections(text).get("internetshortcut")


def existing_steam_appids(directory: Path) -> set[str]:
    """Check only URLs when finding missing games; icons may be on slow or offline drives."""
    appids = set()
    for path in directory.glob("*.url"):
        inet = _read_internet_shortcut(path)
        if inet and (appid := parse_steam_url_appid(inet.get("url", ""))):
            appids.add(appid)
    return appids


def parse_shortcut_file(path: Path, *, local_only: bool = False) -> ShortcutEntry | None:
    """Parse a .url file and return a ShortcutEntry if it is a Steam game shortcut."""
    inet = _read_internet_shortcut(path)
    if not inet:
        return None
    url = inet.get("url", "")
    appid = parse_steam_url_appid(url)
    if not appid:
        return None

    raw_icon_file = inet.get("iconfile")
    icon_file = raw_icon_file.strip().strip('"') if raw_icon_file else None
    if local_only and icon_file:
        # Never follow a network icon reference during automatic inspection.
        expanded = os.path.expandvars(icon_file).replace("/", "\\")
        if expanded.startswith("\\\\"):
            return None
    raw_index = inet.get("iconindex", "0")
    try:
        icon_index = int(raw_index)
    except ValueError:
        icon_index = 0

    expected_hash = extract_icon_hash(icon_file)
    status, detail = diagnose_icon_file(icon_file)

    return ShortcutEntry(
        path=path,
        appid=appid,
        name=path.stem,
        url=url,
        icon_file=icon_file,
        icon_index=icon_index,
        status=status,
        detail=detail,
        expected_hash=expected_hash,
    )


def diagnose_icon_file(icon_file: str | None) -> tuple[ShortcutStatus, str]:
    """Diagnose the health of an IconFile value from a Steam .url shortcut."""
    if not icon_file or not icon_file.strip():
        return ShortcutStatus.MISSING_ICON_FIELD, "No IconFile entry in .url"

    expanded = os.path.expandvars(icon_file.strip().strip('"'))
    icon_path = Path(expanded)
    is_valid, reason = validate_icon_file(icon_path)
    if is_valid:
        return ShortcutStatus.OK, str(icon_path)
    if reason == "missing":
        return ShortcutStatus.MISSING_ICON_FILE, f"Missing file: {icon_path}"
    if reason == "unsupported":
        return ShortcutStatus.UNSUPPORTED_ICON_FORMAT, f"Unsupported format: {icon_path.suffix}"
    return ShortcutStatus.CORRUPT_ICON_FILE, f"Invalid/corrupt icon file: {icon_path}"


def scan_steam_shortcuts(
    directories: list[Path],
    *,
    recursive: bool = False,
) -> list[ShortcutEntry]:
    """Scan one or more directories for Steam .url shortcuts."""
    entries: list[ShortcutEntry] = []
    seen_paths: set[str] = set()

    for directory in directories:
        if not directory.is_dir():
            continue
        iterator = directory.rglob("*.url") if recursive else directory.glob("*.url")
        for url_path in sorted(iterator):
            try:
                norm_key = os.path.normcase(str(url_path.resolve()))
            except OSError:
                norm_key = os.path.normcase(str(url_path))
            if norm_key in seen_paths:
                continue
            seen_paths.add(norm_key)

            entry = parse_shortcut_file(url_path)
            if entry is not None:
                entries.append(entry)

    return entries


def update_url_shortcut_icon(
    path: Path,
    icon_file: Path | str,
    icon_index: int = 0,
) -> None:
    """Safely update IconFile and IconIndex inside an existing .url file, preserving structure."""
    original = read_regular(path)
    if original is None:
        raise FileNotFoundError(str(path))
    text, _ = _decode_text(original)
    lines = text.splitlines()
    icon_str = str(icon_file)

    out_lines: list[str] = []
    in_inet = False
    found_inet = False
    updated_file = False
    updated_index = False

    def flush_missing_keys() -> None:
        nonlocal updated_file, updated_index
        if not updated_index:
            out_lines.append(f"IconIndex={icon_index}")
            updated_index = True
        if not updated_file:
            out_lines.append(f"IconFile={icon_str}")
            updated_file = True

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_inet:
                flush_missing_keys()
            section_name = stripped[1:-1].strip().lower()
            in_inet = section_name == "internetshortcut"
            if in_inet:
                found_inet = True
            out_lines.append(line)
            continue

        if in_inet and "=" in line:
            key = line.split("=", 1)[0].strip().lower()
            if key == "iconfile":
                if not updated_file:
                    out_lines.append(f"IconFile={icon_str}")
                    updated_file = True
                continue
            if key == "iconindex":
                if not updated_index:
                    out_lines.append(f"IconIndex={icon_index}")
                    updated_index = True
                continue

        out_lines.append(line)

    if in_inet:
        flush_missing_keys()
    elif not found_inet:
        out_lines.extend(
            [
                "[InternetShortcut]",
                f"IconIndex={icon_index}",
                f"IconFile={icon_str}",
            ]
        )

    install_file(path, original, _encode_url_text("\n".join(out_lines)), keep_backup=False)


def sanitize_shortcut_filename(name: str, fallback_appid: str = "game") -> str:
    """Convert a Steam game display name into a valid Windows filename stem."""
    cleaned = _INVALID_FILENAME_CHARS_RE.sub("", name).strip(" .")
    if not cleaned:
        cleaned = f"Steam_{fallback_appid}"
    base, dot, ext = cleaned.partition(".")
    if base.upper() in _WINDOWS_RESERVED_NAMES:
        cleaned = f"{base}_game{dot}{ext}"
    return cleaned


class ShortcutAccessDenied(PermissionError):
    """A new shortcut could not be opened. No data was written."""

    def __init__(self, path: Path, data: bytes, cause: PermissionError) -> None:
        super().__init__(cause.errno, cause.strerror or str(cause), str(path))
        self.target = path
        self.data = data


def create_url_shortcut(
    dest_dir: Path,
    game: SteamGame,
    icon_file: Path | str | None = None,
    icon_index: int = 0,
    *,
    dry_run: bool = False,
    reserved: set[Path] | None = None,
) -> Path:
    """Create a shortcut without overwriting unrelated or same-name entries."""
    stem = sanitize_shortcut_filename(game.name, fallback_appid=game.appid)
    target = dest_dir / f"{stem}.url"
    if target.exists() or (reserved is not None and target in reserved):
        target = dest_dir / f"{stem} ({game.appid}).url"
        if target.exists() or (reserved is not None and target in reserved):
            raise FileExistsError(f"Shortcut already exists: {target}")
    if dry_run:
        return target

    lines = [
        "[{000214A0-0000-0000-C000-000000000046}]",
        "Prop3=19,0",
        "[InternetShortcut]",
        "IDList=",
        f"IconIndex={icon_index}",
        f"URL=steam://rungameid/{game.appid}",
    ]
    if icon_file:
        lines.append(f"IconFile={icon_file}")

    data = _encode_url_text("\n".join(lines))
    try:
        stream = target.open("xb")
    except PermissionError as exc:
        if os.path.lexists(target):
            raise
        raise ShortcutAccessDenied(target, data, exc) from exc
    with stream:
        stream.write(data)
    return target
