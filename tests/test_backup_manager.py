"""Tests for BackupManager snapshot creation, listing, restoration, and deletion."""

import hashlib
import json
from pathlib import Path

from steam_icon_fixer.backup_manager import BackupManager


def test_backup_and_restore_roundtrip(tmp_path: Path) -> None:
    backup_root = tmp_path / "backups"
    desktop = tmp_path / "Desktop"
    desktop.mkdir()

    existing_url = desktop / "Existing.url"
    original_content = "[InternetShortcut]\nURL=steam://rungameid/730\nIconFile=C:\\Broken.ico\n"
    existing_url.write_text(original_content, encoding="utf-8")

    created_url = desktop / "Created.url"

    mgr = BackupManager(backup_root=backup_root)

    # Empty session should not leave artifacts
    empty_session = mgr.start_session("fix")
    assert empty_session.commit() is None
    assert mgr.list_backups() == []

    # Real session recording both modify and create
    session = mgr.start_session("fix")
    session.record_before_modify(existing_url)
    existing_url.write_text(
        "[InternetShortcut]\nURL=steam://rungameid/730\nIconFile=C:\\Fixed.ico\n",
        encoding="utf-8",
    )
    created_url.write_text("[InternetShortcut]\nURL=steam://rungameid/570\n", encoding="utf-8")
    session.record_created(created_url)

    snapshot = session.commit()
    assert snapshot is not None
    assert len(snapshot.items) == 2

    listed = mgr.list_backups()
    assert len(listed) == 1
    assert listed[0].backup_id == snapshot.backup_id

    # Restore snapshot
    restored, removed, touched = mgr.restore_backup(snapshot.backup_id)
    assert restored == 1
    assert removed == 1
    assert existing_url in touched
    assert existing_url.read_text(encoding="utf-8") == original_content
    assert not created_url.exists()

    # Delete snapshot
    assert mgr.delete_backup(snapshot.backup_id) is True
    assert mgr.list_backups() == []


def test_default_backup_root_uses_portable_folder_when_local_app_data_is_blocked(
    tmp_path: Path, monkeypatch
) -> None:
    from steam_icon_fixer import backup_manager as backup_module

    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(blocked))
    portable = tmp_path / "portable-backups"
    monkeypatch.setattr(
        backup_module, "portable_data_dirs", lambda kind: [portable] if kind == "backups" else []
    )

    manager = backup_module.BackupManager()
    assert manager.backup_root == portable

    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    shortcut = desktop / "Game.url"
    shortcut.write_text("[InternetShortcut]\nURL=steam://rungameid/730\n", encoding="utf-8")
    session = manager.start_session("fix")
    session.record_before_modify(shortcut)
    snapshot = session.commit()
    assert snapshot is not None
    assert snapshot.snapshot_dir.is_dir()
    assert manager.list_backups()[0].backup_id == session.backup_id


def test_restore_ignores_manifest_paths_that_escape_the_snapshot(tmp_path: Path) -> None:
    backup_root = tmp_path / "backups"
    snapshot_dir = backup_root / "20260101_000000_evil"
    files = snapshot_dir / "files"
    files.mkdir(parents=True)
    (snapshot_dir / "backup.txt").write_text("should never be copied", encoding="utf-8")
    (backup_root / "secret.txt").write_text("secret", encoding="utf-8")
    shortcut = tmp_path / "Desktop" / "Game.url"
    shortcut.parent.mkdir()
    shortcut.write_text("keep shortcut guard", encoding="utf-8")
    other = tmp_path / "notes.txt"
    other.write_text("keep other guard", encoding="utf-8")
    manifest = {
        "backup_id": snapshot_dir.name,
        "created_at": "2026-01-01T00:00:00",
        "action": "fix",
        "items": [
            # Both paths resolve outside the snapshot directory.
            {"original_path": str(shortcut), "operation": "modified", "backup_relpath": "../secret.txt"},
            {"original_path": str(shortcut), "operation": "modified", "backup_relpath": "files/../../secret.txt"},
            # A valid backup source may only restore a .url shortcut.
            {"original_path": str(other), "operation": "modified", "backup_relpath": "backup.txt"},
            {
                "original_path": str(other),
                "operation": "created",
                "created_sha256": hashlib.sha256(other.read_bytes()).hexdigest(),
            },
        ],
    }
    (snapshot_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    manager = BackupManager(backup_root=backup_root)
    assert manager.restore_backup(snapshot_dir.name) == (0, 0, [])
    assert shortcut.read_text(encoding="utf-8") == "keep shortcut guard"
    assert other.read_text(encoding="utf-8") == "keep other guard"
