"""Automatic timestamped backup snapshots and one-click rollback for shortcut changes."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from .models import BackupItem, BackupSnapshot


def get_default_backup_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "SteamIconFixer" / "backups"
    return Path.home() / ".steam_icon_fixer" / "backups"


class BackupSession:
    """Records modified and created shortcut files before changes are written."""

    def __init__(self, backup_root: Path, action: str) -> None:
        now = datetime.now()
        short_id = uuid.uuid4().hex[:6]
        self.backup_id = f"{now.strftime('%Y%m%d_%H%M%S')}_{short_id}"
        self.created_at = now.isoformat(timespec="seconds")
        self.action = action
        self.snapshot_dir = backup_root / self.backup_id
        self.files_dir = self.snapshot_dir / "files"
        self.items: list[BackupItem] = []
        self._seen_paths: set[str] = set()

    def record_before_modify(self, target: Path) -> None:
        """Back up an existing shortcut before modifying it."""
        if not target.is_file():
            return
        key = os.path.normcase(str(target))
        if key in self._seen_paths:
            return
        self._seen_paths.add(key)

        self.files_dir.mkdir(parents=True, exist_ok=True)
        rel_name = f"{len(self.items):04d}_{target.name}"
        shutil.copy2(target, self.files_dir / rel_name)
        self.items.append(
            BackupItem(
                original_path=str(target),
                operation="modified",
                backup_relpath=f"files/{rel_name}",
            )
        )

    def record_created(self, target: Path) -> None:
        """Record a newly created shortcut so rollback can cleanly remove it."""
        key = os.path.normcase(str(target))
        if key in self._seen_paths:
            return
        self._seen_paths.add(key)

        self.items.append(
            BackupItem(
                original_path=str(target),
                operation="created",
                backup_relpath=None,
            )
        )

    def commit(self) -> BackupSnapshot | None:
        """Persist manifest.json if any changes were recorded; otherwise clean up."""
        if not self.items:
            if self.snapshot_dir.exists():
                shutil.rmtree(self.snapshot_dir, ignore_errors=True)
            return None

        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        snapshot = BackupSnapshot(
            backup_id=self.backup_id,
            created_at=self.created_at,
            action=self.action,
            snapshot_dir=self.snapshot_dir,
            items=list(self.items),
        )
        manifest_path = self.snapshot_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return snapshot


class BackupManager:
    """Manages backup snapshots: creation, listing, restoration, and deletion."""

    def __init__(self, backup_root: Path | None = None) -> None:
        self.backup_root = backup_root or get_default_backup_root()

    def start_session(self, action: str) -> BackupSession:
        return BackupSession(self.backup_root, action=action)

    def list_backups(self) -> list[BackupSnapshot]:
        if not self.backup_root.is_dir():
            return []

        snapshots: list[BackupSnapshot] = []
        for entry in sorted(self.backup_root.iterdir(), reverse=True):
            if not entry.is_dir():
                continue
            manifest_path = entry / "manifest.json"
            if not manifest_path.is_file():
                continue
            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
                items = [
                    BackupItem(
                        original_path=item["original_path"],
                        operation=item["operation"],
                        backup_relpath=item.get("backup_relpath"),
                    )
                    for item in data.get("items", [])
                ]
                snapshots.append(
                    BackupSnapshot(
                        backup_id=data["backup_id"],
                        created_at=data.get("created_at", ""),
                        action=data.get("action", "fix"),
                        snapshot_dir=entry,
                        items=items,
                    )
                )
            except (OSError, KeyError, json.JSONDecodeError, TypeError):
                continue

        snapshots.sort(key=lambda s: s.created_at, reverse=True)
        return snapshots

    def get_backup(self, backup_id: str) -> BackupSnapshot | None:
        for snap in self.list_backups():
            if snap.backup_id == backup_id:
                return snap
        return None

    def restore_backup(self, backup_id: str) -> tuple[int, int, list[Path]]:
        """Restore a backup snapshot.

        Returns (restored_modified_count, removed_created_count, touched_paths).
        """
        snapshot = self.get_backup(backup_id)
        if snapshot is None:
            raise FileNotFoundError(f"Backup snapshot not found: {backup_id}")

        restored = 0
        removed = 0
        touched: list[Path] = []

        for item in snapshot.items:
            target = Path(item.original_path)
            if item.operation == "modified" and item.backup_relpath:
                src = snapshot.snapshot_dir / item.backup_relpath
                if src.is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, target)
                    restored += 1
                    touched.append(target)
            elif item.operation == "created":
                if target.is_file():
                    target.unlink()
                    removed += 1

        return restored, removed, touched

    def delete_backup(self, backup_id: str) -> bool:
        snapshot = self.get_backup(backup_id)
        if snapshot is None:
            return False
        shutil.rmtree(snapshot.snapshot_dir, ignore_errors=True)
        return not snapshot.snapshot_dir.exists()
