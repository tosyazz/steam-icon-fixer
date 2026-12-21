"""Tests for Steam .url shortcut parsing, diagnosis, updating, and creation."""

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from steam_icon_fixer.icon_converter import validate_icon_file
from steam_icon_fixer.models import ShortcutStatus, SteamGame
from steam_icon_fixer.url_shortcut import (
    create_url_shortcut,
    extract_icon_hash,
    parse_shortcut_file,
    parse_steam_url_appid,
    sanitize_shortcut_filename,
    scan_steam_shortcuts,
    update_url_shortcut_icon,
)


def _make_valid_ico(path: Path) -> Path:
    img = Image.new("RGBA", (32, 32), (30, 144, 255, 255))
    buf = BytesIO()
    img.save(buf, format="ICO", sizes=[(32, 32)])
    path.write_bytes(buf.getvalue())
    return path


def test_parse_steam_url_appid() -> None:
    assert parse_steam_url_appid("steam://rungameid/730") == "730"
    assert parse_steam_url_appid("steam://launch/1245620/dialog") == "1245620"
    assert parse_steam_url_appid("steam://rungameid/000730") == "730"
    assert parse_steam_url_appid("https://store.steampowered.com/app/730") is None


def test_extract_icon_hash() -> None:
    h = "8dbc71957312bbd3baea65848b545be9eae2a355"
    assert extract_icon_hash(rf"C:\Steam\steam\games\{h}.ico") == h
    assert extract_icon_hash(r"C:\Steam\steam\games\custom.ico") is None


def test_shortcut_diagnosis_and_safe_update(tmp_path: Path) -> None:
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    good_ico = _make_valid_ico(tmp_path / "good.ico")
    corrupt_ico = tmp_path / "corrupt.ico"
    corrupt_ico.write_bytes(b"<html>404 Not Found</html>")
    jpg_file = tmp_path / "bad.jpg"
    jpg_file.write_bytes(b"\xff\xd8\xff\xe0dummy")

    # Healthy shortcut
    healthy = desktop / "Healthy.url"
    healthy.write_text(
        f"[InternetShortcut]\nURL=steam://rungameid/10\nIconIndex=0\nIconFile={good_ico}\n",
        encoding="utf-8",
    )

    # Missing file shortcut
    missing = desktop / "Missing.url"
    missing.write_text(
        "[{000214A0-0000-0000-C000-000000000046}]\nProp3=19,0\n"
        "[InternetShortcut]\nIDList=\nURL=steam://rungameid/730\nIconIndex=0\n"
        "IconFile=C:\\NonExistent\\8dbc71957312bbd3baea65848b545be9eae2a355.ico\n",
        encoding="utf-8",
    )

    # Corrupt .ico shortcut
    corrupt = desktop / "Corrupt.url"
    corrupt.write_text(
        f"[InternetShortcut]\nURL=steam://rungameid/570\nIconFile={corrupt_ico}\n",
        encoding="utf-8",
    )

    # Unsupported format (.jpg)
    unsupported = desktop / "BadFormat.url"
    unsupported.write_text(
        f"[InternetShortcut]\nURL=steam://rungameid/440\nIconFile={jpg_file}\n",
        encoding="utf-8",
    )

    # Non-Steam shortcut should be ignored
    (desktop / "Google.url").write_text(
        "[InternetShortcut]\nURL=https://www.google.com\n",
        encoding="utf-8",
    )

    entries = {e.name: e for e in scan_steam_shortcuts([desktop])}
    assert set(entries.keys()) == {"Healthy", "Missing", "Corrupt", "BadFormat"}
    assert entries["Healthy"].status == ShortcutStatus.OK
    assert entries["Missing"].status == ShortcutStatus.MISSING_ICON_FILE
    assert entries["Missing"].expected_hash == "8dbc71957312bbd3baea65848b545be9eae2a355"
    assert entries["Corrupt"].status == ShortcutStatus.CORRUPT_ICON_FILE
    assert entries["BadFormat"].status == ShortcutStatus.UNSUPPORTED_ICON_FORMAT

    # Update missing shortcut and verify extra section is preserved
    update_url_shortcut_icon(missing, good_ico, icon_index=0)
    updated_text = missing.read_text(encoding="utf-8")
    assert "Prop3=19,0" in updated_text
    assert f"IconFile={good_ico}" in updated_text

    reparsed = parse_shortcut_file(missing)
    assert reparsed is not None
    assert reparsed.status == ShortcutStatus.OK


def test_create_url_shortcut_and_sanitize(tmp_path: Path) -> None:
    assert sanitize_shortcut_filename('Cyberpunk: 2077 / "Edition"?') == "Cyberpunk 2077  Edition"
    assert sanitize_shortcut_filename("CON") == "CON_game"

    ico = _make_valid_ico(tmp_path / "game.ico")
    game = SteamGame(
        appid="1091500",
        name="Cyberpunk: 2077",
        install_dir="Cyberpunk 2077",
        library_path=tmp_path,
    )
    (tmp_path / "Desktop").mkdir()
    created = create_url_shortcut(tmp_path / "Desktop", game, icon_file=ico)
    assert created.name == "Cyberpunk 2077.url"
    parsed = parse_shortcut_file(created)
    assert parsed is not None
    assert parsed.appid == "1091500"
    assert parsed.status == ShortcutStatus.OK


def test_malformed_bom_does_not_stop_scan(tmp_path):
    (tmp_path / "broken.url").write_bytes(b"\xff\xfeA")
    (tmp_path / "valid.url").write_text("[InternetShortcut]\nURL=steam://run/570\n")
    assert [e.appid for e in scan_steam_shortcuts([tmp_path])] == ["570"]
    assert sanitize_shortcut_filename("CON.test") == "CON_game.test"
    assert extract_icon_hash("A" * 40 + ".ICO") == "a" * 40


def test_icon_validation_detects_same_size_rewrites(tmp_path: Path) -> None:
    # NTFS can preserve mtime across quick same-size rewrites, so validation
    # must read the current content rather than trusting file metadata alone.
    ico = _make_valid_ico(tmp_path / "rewritten.ico")
    original = ico.read_bytes()
    assert validate_icon_file(ico) == (True, "ok")
    ico.write_bytes(b"\0" * len(original))
    assert validate_icon_file(ico) == (False, "corrupt")
    ico.write_bytes(original)
    assert validate_icon_file(ico) == (True, "ok")


def test_interrupted_shortcut_update_keeps_original(tmp_path, monkeypatch):
    path = tmp_path / "original.url"
    data = b"[InternetShortcut]\nURL=steam://run/570\n"
    path.write_bytes(data)

    def interrupted(*_):
        raise OSError("disk full")

    monkeypatch.setattr("steam_icon_fixer.safe_files.os.fsync", interrupted)
    with pytest.raises(OSError, match="disk full"):
        update_url_shortcut_icon(path, "icon.ico")
    assert path.read_bytes() == data
    assert list(tmp_path.iterdir()) == [path]


def test_missing_destination_is_not_created(tmp_path):
    destination = tmp_path / "missing"
    game = SteamGame("570", "Dota", "Dota", tmp_path)
    with pytest.raises(FileNotFoundError):
        create_url_shortcut(destination, game, icon_file=tmp_path / "game.ico")
    assert not destination.exists()
