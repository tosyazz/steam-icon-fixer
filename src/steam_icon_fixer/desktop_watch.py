"""Session-only monitoring for newly created Steam desktop shortcuts."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from .models import RepairResult, ShortcutEntry
from .url_shortcut import parse_shortcut_file

POLL_MS = 3000
SETTLE_SECONDS = 5
RETRY_DELAYS = (15, 60)


@dataclass
class Pending:
    stamp: tuple[int, int, int]
    due: float
    failures: int = 0
    original: bytes | None = None


def _stamp(info: os.stat_result) -> tuple[int, int, int]:
    return info.st_ctime_ns, info.st_mtime_ns, info.st_size


class DesktopWatch:
    """Only inspect new files once Steam has finished writing them."""

    def __init__(self, desktop: Path):
        self.desktop = desktop
        self.known: set[Path] | None = None
        self.pending: dict[Path, Pending] = {}

    def poll(self) -> list[ShortcutEntry]:
        now = monotonic()
        current = set()
        # On Windows scandir caches metadata. Never read old .url files on idle ticks.
        with os.scandir(self.desktop) as files:
            for item in files:
                if not item.name.lower().endswith(".url"):
                    continue
                path = self.desktop / item.name
                current.add(path)
                if self.known is None or (path in self.known and path not in self.pending):
                    continue
                try:
                    stamp = _stamp(item.stat(follow_symlinks=False))
                except OSError:
                    current.discard(path)
                    continue
                previous = self.pending.get(path)
                if previous is None or stamp != previous.stamp:
                    self.pending[path] = Pending(stamp, now + SETTLE_SECONDS)
        self.known = current
        ready = []
        for path, task in list(self.pending.items()):
            if path not in current:
                del self.pending[path]
            elif now >= task.due:
                task.original = self._read_candidate(path)
                entry = parse_shortcut_file(path, local_only=True) if task.original else None
                if entry and entry.needs_fix:
                    ready.append(entry)
                elif entry:
                    del self.pending[path]
                else:
                    # Empty or partially written shortcuts can become readable later.
                    self._retry(path)
        return ready

    def _read_candidate(self, path: Path) -> bytes | None:
        try:
            info = path.lstat()
            if (
                stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_size <= 64 * 1024 and _stamp(info) == self.pending[path].stamp
            ):
                return path.read_bytes()
        except OSError:
            pass
        return None

    def unchanged(self, path: Path) -> bool:
        # NTFS timestamps alone cannot reliably identify a same-size rewrite.
        task = self.pending.get(path)
        return bool(task and task.original and task.original == self._read_candidate(path))

    def _retry(self, path: Path) -> bool:
        task = self.pending[path]
        if task.failures >= len(RETRY_DELAYS):
            del self.pending[path]
            return False
        task.due = monotonic() + RETRY_DELAYS[task.failures]
        task.failures += 1
        return True

    def complete(self, result: RepairResult) -> bool:
        """Return True only when another repair attempt is scheduled."""
        path = result.shortcut.path
        if result.action == "failed":
            return self._retry(path)
        # Do not retry a shortcut that someone replaced during resolution.
        self.pending.pop(path, None)
        return False
