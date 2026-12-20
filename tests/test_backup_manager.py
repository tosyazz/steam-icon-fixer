"""Tests for BackupManager snapshot creation, listing, restoration, and deletion."""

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
