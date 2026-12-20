"""Tests for Valve KeyValues (VDF/ACF) parsing and Steam library discovery."""

from pathlib import Path

import pytest

from steam_icon_fixer.steam_locator import discover_installed_games, get_library_folders
from steam_icon_fixer.vdf_parser import VDFParseError, parse_vdf


def test_parse_modern_libraryfolders_vdf() -> None:
    sample = r"""
    // Steam library folders
    "libraryfolders"
    {
        "0"
        {
            "path"      "C:\\Program Files (x86)\\Steam"
            "label"     ""
            "apps"
            {
                "730"   "123456"
            }
        }
        "1"
        {
            "path"      "D:\\SteamLibrary"
        }
    }
    """
    parsed = parse_vdf(sample)
    assert "libraryfolders" in parsed
    assert parsed["libraryfolders"]["0"]["path"] == r"C:\Program Files (x86)\Steam"
    assert parsed["libraryfolders"]["1"]["path"] == r"D:\SteamLibrary"


def test_parse_vdf_invalid_raises() -> None:
    with pytest.raises(VDFParseError):
        parse_vdf('"root" { "unclosed" "val" ')


def test_discover_libraries_and_games(tmp_path: Path) -> None:
    steam_root = tmp_path / "Steam"
    extra_lib = tmp_path / "SteamLibrary"
    (steam_root / "steamapps" / "common" / "Counter-Strike 2").mkdir(parents=True)
    (extra_lib / "steamapps" / "common" / "Hades").mkdir(parents=True)

    escaped_extra = str(extra_lib).replace("\\", "\\\\")
    (steam_root / "steamapps" / "libraryfolders.vdf").write_text(
        f'"libraryfolders"\n{{\n  "0" {{ "path" "{str(steam_root).replace(chr(92), chr(92)*2)}" }}\n'
        f'  "1" {{ "path" "{escaped_extra}" }}\n}}\n',
        encoding="utf-8",
    )

    (steam_root / "steamapps" / "appmanifest_730.acf").write_text(
        '"AppState"\n{\n "appid" "730"\n "name" "Counter-Strike 2"\n "installdir" "Counter-Strike 2"\n "StateFlags" "4"\n}\n',
        encoding="utf-8",
    )
    (steam_root / "steamapps" / "appmanifest_228980.acf").write_text(
        '"AppState"\n{\n "appid" "228980"\n "name" "Steamworks Common Redistributables"\n "installdir" "Steamworks Shared"\n "StateFlags" "4"\n}\n',
        encoding="utf-8",
    )
    (extra_lib / "steamapps" / "appmanifest_1145360.acf").write_text(
        '"AppState"\n{\n "appid" "1145360"\n "name" "Hades"\n "installdir" "Hades"\n "StateFlags" "4"\n}\n',
        encoding="utf-8",
    )

    libs = get_library_folders(steam_root)
    assert len(libs) == 2

    games = discover_installed_games(steam_root, include_tools=False)
    assert set(games.keys()) == {"730", "1145360"}
    assert games["1145360"].game_dir == extra_lib / "steamapps" / "common" / "Hades"

    all_apps = discover_installed_games(steam_root, include_tools=True)
    assert "228980" in all_apps
    assert all_apps["228980"].is_tool is True
