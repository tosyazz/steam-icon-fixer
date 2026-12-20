"""Steam install discovery must not assume one machine's drive layout."""

from pathlib import Path

from steam_icon_fixer import steam_locator


def test_common_steam_paths_check_every_available_drive(monkeypatch):
    monkeypatch.setattr(steam_locator, "_available_windows_drives", lambda: ["C:", "D:", "E:"])
    paths = steam_locator._common_steam_paths()
    per_drive = len(steam_locator._COMMON_STEAM_RELATIVE_PATHS)
    assert len(paths) == 3 * per_drive
    assert paths[0] == Path("C:\\") / "Steam"
    # The old hard-coded list only covered C:, D: and E:; every mounted drive is now searched.
    for drive in ("C:", "D:", "E:"):
        for relative in ("Steam", "Program Files (x86)\\Steam", "Program Files\\Steam"):
            assert Path(f"{drive}\\") / relative in paths


def test_common_steam_paths_are_empty_without_windows_drives(monkeypatch):
    monkeypatch.setattr(steam_locator, "_available_windows_drives", lambda: [])
    assert steam_locator._common_steam_paths() == []


def test_explicit_override_must_be_a_valid_steam_folder(tmp_path, monkeypatch):
    valid = tmp_path / "Steam"
    (valid / "steamapps").mkdir(parents=True)
    bogus = tmp_path / "NotSteam"
    bogus.mkdir()
    monkeypatch.setenv("STEAM_PATH", str(valid))

    assert steam_locator.find_steam_path(valid) == valid
    # A bad explicit --steam-path must not fall through to env/registry detection.
    assert steam_locator.find_steam_path(bogus) is None
    assert steam_locator.find_steam_path(tmp_path / "missing") is None
    assert steam_locator.find_steam_path() == valid


def test_discover_installed_games_skips_uninstalled_and_uninstalling_manifests(tmp_path):
    steam = tmp_path / "Steam"
    steamapps = steam / "steamapps"
    steamapps.mkdir(parents=True)
    cases = [
        ("100", "Installed", 4),
        ("101", "Updating", 6),
        ("102", "Uninstalled", 1),
        ("103", "Uninstalling", 1024),
        ("104", "RemovedWhileUpdating", 1025),
    ]
    for appid, name, flags in cases:
        (steamapps / f"appmanifest_{appid}.acf").write_text(
            '"AppState"\n{\n'
            f' "appid" "{appid}"\n "name" "{name}"\n "installdir" "{name}"\n'
            f' "StateFlags" "{flags}"\n'
            '}\n',
            encoding="utf-8",
        )

    games = steam_locator.discover_installed_games(steam)
    assert set(games) == {"100", "101"}
