"""Windows shell helpers: Known Folder paths (OneDrive-aware) and icon cache refresh."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

SHCNE_ASSOCCHANGED = 0x08000000
SHCNF_IDLIST = 0x0000


def _get_known_folder_path(guid_str: str) -> Path | None:
    """Resolve a Windows Known Folder GUID via SHGetKnownFolderPath."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        ole32 = ctypes.windll.ole32
        shell32 = ctypes.windll.shell32

        guid = GUID()
        hr = ole32.CLSIDFromString(ctypes.c_wchar_p(guid_str), ctypes.byref(guid))
        if hr != 0:
            return None

        pwstr = ctypes.c_wchar_p()
        hr = shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(pwstr))
        if hr != 0 or not pwstr.value:
            return None

        try:
            return Path(pwstr.value)
        finally:
            ole32.CoTaskMemFree(pwstr)
    except Exception:
        return None


def get_user_desktop_dir() -> Path:
    """Return the user's actual Desktop directory (supports OneDrive redirection)."""
    known = _get_known_folder_path("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")
    if known and known.is_dir():
        return known
    return Path.home() / "Desktop"


def get_public_desktop_dir() -> Path | None:
    """Return the Public Desktop directory if it exists."""
    known = _get_known_folder_path("{C4AA340D-F20F-4863-AFEF-F87EF2E6BA25}")
    if known and known.is_dir():
        return known
    public_env = os.environ.get("PUBLIC")
    if public_env:
        candidate = Path(public_env) / "Desktop"
        if candidate.is_dir():
            return candidate
    return None


def get_start_menu_steam_dirs() -> list[Path]:
    """Return existing Steam Start Menu folders."""
    dirs: list[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        p = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Steam"
        if p.is_dir():
            dirs.append(p)
    programdata = os.environ.get("PROGRAMDATA")
    if programdata:
        p = Path(programdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Steam"
        if p.is_dir():
            dirs.append(p)
    return dirs


def get_default_scan_dirs() -> list[Path]:
    """Return deduplicated default scan directories (User Desktop, Public Desktop, Start Menu).

    Only standard Windows locations are included so the public build works the
    same for every Steam user.  Folders managed by third-party desktop
    organizers are deliberately *not* part of this default; users who keep
    shortcuts there can add them as custom scan folders.
    """
    candidates: list[Path] = [get_user_desktop_dir()]
    public_desktop = get_public_desktop_dir()
    if public_desktop:
        candidates.append(public_desktop)
    candidates.extend(get_start_menu_steam_dirs())

    unique: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        if not p.is_dir():
            continue
        key = os.path.normcase(os.path.normpath(str(p)))
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def touch_shortcut_files(paths: list[Path]) -> None:
    """Bump file mtime so Windows Explorer reloads shortcut icons."""
    now = time.time()
    for p in paths:
        try:
            if p.is_file():
                os.utime(p, (now, now))
        except OSError:
            continue


def _run_hidden(args: list[str], timeout: float = 10.0) -> int:
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=creation_flags,
            check=False,
        )
        return completed.returncode
    except (OSError, subprocess.SubprocessError):
        return -1


def notify_shell_icon_change() -> bool:
    """Call Win32 SHChangeNotify(SHCNE_ASSOCCHANGED) to refresh shell icons."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
        return True
    except Exception:
        return False


def refresh_icon_cache(*, deep: bool = False) -> tuple[bool, str]:
    """Refresh Windows icon cache without rebooting.

    When deep=False (default): calls SHChangeNotify and ie4uinit.exe -show.
    When deep=True: restarts explorer.exe and removes iconcache_*.db files.
    """
    if sys.platform != "win32":
        return False, "Icon cache refresh is only supported on Windows."

    if not deep:
        notified = notify_shell_icon_change()
        updated = _run_hidden(["ie4uinit.exe", "-show"]) == 0
        if not (notified or updated):
            return False, "refresh_failed"
        return True, "Standard icon cache refresh triggered."

    # Deep rebuild: terminate Explorer, delete cache DBs, restart Explorer
    if _run_hidden(["taskkill", "/f", "/im", "explorer.exe"], timeout=10.0) != 0:
        return False, "explorer_stop_failed"
    time.sleep(0.8)

    local_appdata = os.environ.get("LOCALAPPDATA")
    deleted = 0
    if local_appdata:
        base = Path(local_appdata)
        legacy_db = base / "IconCache.db"
        try:
            if legacy_db.is_file():
                legacy_db.unlink()
                deleted += 1
        except OSError:
            pass

        explorer_dir = base / "Microsoft" / "Windows" / "Explorer"
        if explorer_dir.is_dir():
            for pattern in ("iconcache_*.db", "thumbcache_*.db"):
                for db_file in explorer_dir.glob(pattern):
                    try:
                        db_file.unlink()
                        deleted += 1
                    except OSError:
                        continue

    try:
        subprocess.Popen(["explorer.exe"])
    except OSError:
        return False, "Failed to restart explorer.exe."

    time.sleep(0.5)
    notify_shell_icon_change()
    _run_hidden(["ie4uinit.exe", "-show"])
    return True, f"Deep rebuild completed ({deleted} cache file(s) cleared)."


def open_folder_in_explorer(path: Path) -> bool:
    """Open a directory in the native OS file manager."""
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
            return True
        except OSError:
            return False
    return False
