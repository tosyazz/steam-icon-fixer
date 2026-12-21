"""Offline release smoke test. Run after building both Windows executables."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from steam_icon_fixer.url_shortcut import parse_shortcut_file
from tests.test_service_and_cli import _setup_mock_steam_env


@pytest.mark.skipif(not os.getenv("SIF_TEST_DIST"), reason="Requires packaged Windows executables")
def test_standalone_repair_and_cleanup(tmp_path):
    dist = Path(os.environ["SIF_TEST_DIST"]).resolve()
    for name in ("SteamIconFixer.exe", "SteamIconFixer-CLI.exe"):
        expected = (dist / (name + ".sha256")).read_text(encoding="utf-8").split()[0]
        assert hashlib.sha256((dist / name).read_bytes()).hexdigest() == expected

    working = tmp_path / "launch folder"
    temporary = tmp_path / "Temp"
    working.mkdir()
    temporary.mkdir()
    steam, desktop = _setup_mock_steam_env(tmp_path)
    before = set(tmp_path.rglob("*"))
    exe = working / "SteamIconFixer-CLI.exe"
    shutil.copyfile(dist / exe.name, exe)
    env = dict(os.environ, TEMP=str(temporary), TMP=str(temporary),
               APPDATA=str(tmp_path), LOCALAPPDATA=str(tmp_path))
    env.pop("PYTHONPATH", None)

    def run(*args):
        result = subprocess.run(
            [exe, "--steam-path", steam, *args, "--json"],
            cwd=working, env=env, capture_output=True, timeout=30,
        )
        assert result.returncode == 0, (result.stderr, result.stdout)
        assert list(working.iterdir()) == [exe]
        assert not list(temporary.iterdir())
        return json.loads(result.stdout)

    assert run("scan", "--dirs", desktop)["broken"] == 1
    fix = ("fix", "--dirs", desktop, "--no-online", "--no-refresh")
    assert run(*fix, "--dry-run")["repaired"] == 1
    assert run("scan", "--dirs", desktop)["broken"] == 1
    assert run(*fix)["repaired"] == 1
    assert run("create", "--dest", desktop, "--all", "--no-online", "--no-refresh")["created"] == 1
    assert run("scan", "--dirs", desktop)["healthy"] == 2
    exe.unlink()
    assert set(tmp_path.rglob("*")) == before | {desktop / "Dota 2.url"}
    for shortcut in desktop.glob("*.url"):
        entry = parse_shortcut_file(shortcut)
        assert entry and not entry.needs_fix
        assert Path(entry.icon_file).parent == steam / "steam" / "games"
