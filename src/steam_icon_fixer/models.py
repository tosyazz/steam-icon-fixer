"""Core data models for SteamIconFixer."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class ShortcutStatus(str, Enum):
    """Health status of a Steam .url shortcut icon."""

    OK = "ok"
    MISSING_ICON_FIELD = "missing_icon_field"
    MISSING_ICON_FILE = "missing_icon_file"
    CORRUPT_ICON_FILE = "corrupt_icon_file"
    UNSUPPORTED_ICON_FORMAT = "unsupported_icon_format"


class IconSource(str, Enum):
    """Where Steam's official desktop clienticon ICO was found."""

    STEAM_GAMES_CACHE = "steam_games_cache"
    STEAM_CDN = "steam_cdn"
    NONE = "none"


@dataclass(slots=True)
class SteamGame:
    """Represents an installed Steam application discovered from appmanifest_*.acf."""

    appid: str
    name: str
    install_dir: str
    library_path: Path
    state_flags: int = 4
    is_tool: bool = False
    manifest_name: str = ""

    @property
    def game_dir(self) -> Path:
        return self.library_path / "steamapps" / "common" / self.install_dir

    def to_dict(self) -> dict[str, Any]:
        return {
            "appid": self.appid,
            "name": self.name,
            "install_dir": self.install_dir,
            "library_path": str(self.library_path),
            "game_dir": str(self.game_dir),
            "state_flags": self.state_flags,
            "is_tool": self.is_tool,
        }


@dataclass(slots=True)
class ShortcutEntry:
    """Represents a Steam .url shortcut discovered during scanning."""

    path: Path
    appid: str
    name: str
    url: str
    icon_file: str | None
    icon_index: int
    status: ShortcutStatus
    detail: str = ""
    expected_hash: str | None = None

    @property
    def needs_fix(self) -> bool:
        return self.status != ShortcutStatus.OK

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "appid": self.appid,
            "name": self.name,
            "url": self.url,
            "icon_file": self.icon_file,
            "icon_index": self.icon_index,
            "status": self.status.value,
            "needs_fix": self.needs_fix,
            "detail": self.detail,
            "expected_hash": self.expected_hash,
        }


@dataclass(slots=True)
class RepairResult:
    """Result of attempting to repair a single Steam shortcut."""

    shortcut: ShortcutEntry
    success: bool
    action: str  # "repaired", "skipped", "failed", "dry_run"
    source: IconSource = IconSource.NONE
    new_icon_file: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.shortcut.path),
            "appid": self.shortcut.appid,
            "name": self.shortcut.name,
            "success": self.success,
            "action": self.action,
            "source": self.source.value,
            "new_icon_file": self.new_icon_file,
            "message": self.message,
        }


@dataclass(slots=True)
class CreateShortcutResult:
    """Result of creating a new Steam shortcut for an installed game."""

    game: SteamGame
    target_path: Path
    success: bool
    source: IconSource = IconSource.NONE
    icon_file: str | None = None
    message: str = ""
    access_denied: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "appid": self.game.appid,
            "name": self.game.name,
            "target_path": str(self.target_path),
            "access_denied": self.access_denied,
            "success": self.success,
            "source": self.source.value,
            "icon_file": self.icon_file,
            "message": self.message,
        }


@dataclass(slots=True)
class BackupItem:
    """A single file entry recorded inside a backup snapshot."""

    original_path: str
    operation: str  # "modified" or "created"
    backup_relpath: str | None = None
    created_sha256: str | None = None
    created_mtime_ns: int | None = None


@dataclass(slots=True)
class BackupSnapshot:
    """Metadata for a timestamped backup session."""

    backup_id: str
    created_at: str
    action: str  # "fix" or "create"
    snapshot_dir: Path
    items: list[BackupItem] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "backup_id": self.backup_id,
            "created_at": self.created_at,
            "action": self.action,
            "item_count": len(self.items),
            "snapshot_dir": str(self.snapshot_dir),
            "items": [
                {
                    "original_path": item.original_path,
                    "operation": item.operation,
                    "backup_relpath": item.backup_relpath,
                    "created_sha256": item.created_sha256,
                    "created_mtime_ns": item.created_mtime_ns,
                }
                for item in self.items
            ],
        }
