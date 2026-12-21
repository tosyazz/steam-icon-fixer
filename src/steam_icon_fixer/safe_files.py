"""Install complete files without truncating the original."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from uuid import uuid4

from .app_dirs import system_temp_dir


def read_regular(path: Path) -> bytes | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or getattr(info, "st_file_attributes", 0) & 0x400:
        raise OSError(f"Unsafe file type: {path.name}")
    return path.read_bytes()


def _staging_dir(destination: Path) -> Path:
    """Keep atomic replacement on one volume, including redirected desktops."""
    temp = system_temp_dir()
    if temp.stat().st_dev != destination.stat().st_dev:
        return destination
    return temp


def install_file(path: Path, original: bytes | None, data: bytes, *, keep_backup: bool = True) -> Path | None:
    """Commit only a complete file. Keep a sibling backup by default when replacing a file."""
    suffix = ".SteamIconFixer-" + uuid4().hex
    temporary = _staging_dir(path.parent) / (suffix + ".tmp")
    backup = path.with_name(path.name + suffix + ".bak") if keep_backup else None
    stream = temporary.open("xb")
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if read_regular(path) != original:
            raise FileExistsError(f"File changed: {path.name}")
        if original is None:
            if os.name == "nt":
                temporary.rename(path)  # Windows refuses to replace an existing file.
            else:
                os.link(temporary, path)
            return None
        if os.name == "nt":
            # ReplaceFileW preserves the destination ACL and creates the backup.
            import ctypes
            from ctypes import wintypes

            replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
            replace.argtypes = [wintypes.LPCWSTR] * 3 + [wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
            replace.restype = wintypes.BOOL
            if not replace(str(path), str(temporary), str(backup) if backup else None, 0, None, None):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            if backup:
                with backup.open("xb") as saved:
                    saved.write(original)
            temporary.replace(path)
        return backup
    finally:
        temporary.unlink(missing_ok=True)
