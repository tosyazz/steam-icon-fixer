"""Per-user and portable folders for downloaded icons and automatic backups."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path


def directory_is_writable(directory: Path) -> bool:
    """Probe a directory with one unique file, front-loading the permission check.

    Do not use tempfile here. On Windows, tempfile treats PermissionError from
    os.open() as a name collision while os.access(W_OK) still reports True for
    the directory, so it retries for up to TMP_MAX (2**31-1) iterations and the
    calling worker never returns.
    """
    for _ in range(3):
        probe = directory / f".steamiconfixer-write-probe-{uuid.uuid4().hex}.tmp"
        try:
            fd = os.open(probe, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            continue
        except OSError:
            return False
        os.close(fd)
        try:
            probe.unlink()
        except OSError:
            pass
        return True
    return False


def default_data_dir(kind: str) -> Path:
    """Return the preferred per-user data folder (%LOCALAPPDATA% on Windows)."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "SteamIconFixer" / kind
    return Path.home() / ".steam_icon_fixer" / kind


def portable_data_dirs(kind: str) -> list[Path]:
    """Return fallback folders next to the program and in the working directory.

    These let a portable or restricted launch keep working when the per-user
    folder cannot be created (for example, the app lives inside a folder the
    current process may write to, while %LOCALAPPDATA% is denied).
    """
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
