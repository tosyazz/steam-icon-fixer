"""Directory checks and read-only discovery of legacy icon locations."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def system_temp_dir() -> Path:
    """Use an existing system temp location. Never probe or fall back to cwd."""
    candidates = ("TEMP", "TMP") if os.name == "nt" else ("TMPDIR", "TEMP", "TMP")
    for key in candidates:
        folder = Path(os.environ.get(key, ""))
        if folder.is_absolute() and folder.is_dir():
            return folder
    if os.name != "nt" and Path("/tmp").is_dir():
        return Path("/tmp")
    raise FileNotFoundError("System temporary directory is unavailable")


def directory_is_writable(directory: Path) -> bool:
    """Check permission to create a file, leaving the directory unchanged."""
    if not directory.is_dir():
        return False
    if os.name != "nt":
        return os.access(directory, os.W_OK | os.X_OK)

    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_dir = kernel.CreateFileW
    open_dir.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                         wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    open_dir.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    # FILE_ADD_FILE, share read/write/delete, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS.
    handle = open_dir(str(directory), 0x2, 0x7, None, 3, 0x02000000, None)
    if handle == wintypes.HANDLE(-1).value:
        return False
    kernel.CloseHandle(handle)
    return True


def default_data_dir(kind: str) -> Path:
    """Return the legacy per-user data folder (%LOCALAPPDATA% on Windows)."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "SteamIconFixer" / kind
    return Path.home() / ".steam_icon_fixer" / kind


def portable_data_dirs(kind: str) -> list[Path]:
    """Find legacy cache locations without creating or writing to them."""
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):
        try:
            dirs.append(Path(sys.executable).resolve().parent / "SteamIconFixer" / kind)
        except OSError:
            pass
    try:
        dirs.append(Path.cwd() / "SteamIconFixer" / kind)
    except OSError:
        pass
    return dirs
