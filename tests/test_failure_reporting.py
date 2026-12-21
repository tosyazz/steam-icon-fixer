"""Failure summaries name every affected game instead of only giving a count."""

from __future__ import annotations

from pathlib import Path

import pytest

from steam_icon_fixer import cli, service as service_module
from steam_icon_fixer.gui import SteamIconFixerApp
from steam_icon_fixer.i18n import Translator
from steam_icon_fixer.models import (
    CreateShortcutResult,
    IconSource,
    RepairResult,
    ShortcutEntry,
    ShortcutStatus,
    SteamGame,
)


def _game(appid: str, name: str) -> SteamGame:
    return SteamGame(appid, name, f"game-{appid}", Path("C:/Steam"))


def _entry(appid: str, name: str) -> ShortcutEntry:
    return ShortcutEntry(
        Path(f"C:/Desktop/{name}.url"),
        appid,
        name,
        f"steam://rungameid/{appid}",
        None,
        0,
        ShortcutStatus.MISSING_ICON_FILE,
    )


class _GuiStub:
    def __init__(self, lang: str, page: str) -> None:
        self.tr = Translator(lang)
        self.t = self.tr.t
        self.page = page
        self.logs: list[str] = []
        self.notices: list[tuple[str, bool]] = []
        self.invalidated: list[str] = []
        self.repaired: dict[Path, IconSource] = {}
        self.issues_only = True
        self.scanned = False
        self.found_games = False

    def _log(self, text: str) -> None:
        self.logs.append(text)

    def _notify(self, text: str, warning: bool = False) -> None:
        self.notices.append((text, warning))

    def _invalidate(self, *pages: str) -> None:
        self.invalidated.extend(pages)

    def scan(self) -> None:
        self.scanned = True

    def find_games(self) -> None:
        self.found_games = True


@pytest.mark.parametrize(
    ("lang", "page", "expected_first", "expected_last"),
    [
        ("zh", "create", "3 个失败：恋爱，我就借走咯、樱之诗、樱花，萌放", "已创建 1 个快捷方式"),
        ("en", "create", "3 failed: Making Lovers, NUKITASHI, NUKITASHI 2", "Added 1 shortcuts"),
        ("zh", "repair", "2 个失败：ATRI、eden*", "已修复 1 个图标"),
        ("en", "repair", "2 failed: ATRI, eden*", "Repaired 1"),
    ],
)
def test_gui_batch_notice_names_failed_games(lang, page, expected_first, expected_last):
    stub = _GuiStub(lang, page)
    if page == "create":
        names = (
            ["恋爱，我就借走咯", "樱之诗", "樱花，萌放"] if lang == "zh" else ["Making Lovers", "NUKITASHI", "NUKITASHI 2"]
        )
        results = [
            CreateShortcutResult(
                _game(str(100 + i), name),
                Path(f"C:/Desktop/{name}.url"),
                success=False,
                message="No official icon is available.",
            )
            for i, name in enumerate(names)
        ]
        results.append(
            CreateShortcutResult(
                _game("999", "Healthy game"),
                Path("C:/Desktop/Healthy game.url"),
                success=True,
                source=IconSource.STEAM_CDN,
            )
        )
    else:
        names = ["ATRI", "eden*"]
        results = [
            RepairResult(_entry(str(100 + i), name), False, "failed", message="No official icon is available.")
            for i, name in enumerate(names)
        ]
        results.append(RepairResult(_entry("999", "Healthy game"), True, "repaired", IconSource.STEAM_GAMES_CACHE))

    SteamIconFixerApp.batch_done(stub, results)

    message, warning = stub.notices[-1]
    assert warning is True
    assert message.startswith(expected_first) and message.endswith(expected_last)
    assert all(name in message for name in names)
    assert all(name in "\n".join(stub.logs) for name in names)
    assert stub.invalidated == ["repair", "create"]
    if page == "repair":
        assert stub.scanned and not stub.found_games and not stub.issues_only
    else:
        assert stub.found_games and not stub.scanned


class _FakeService:
    fix_results: list[RepairResult] = []
    create_results: list[CreateShortcutResult] = []

    def __init__(self, steam_path=None, **kwargs):
        self.steam_path = Path("C:/Steam")

    def scan_shortcuts(self, *args, **kwargs):
        return [result.shortcut for result in type(self).fix_results]

    def repair_shortcuts(self, entries, **kwargs):
        return type(self).fix_results

    def list_installed_games(self, **kwargs):
        return {result.game.appid: result.game for result in type(self).create_results}

    def create_missing_shortcuts(self, targets, dest, **kwargs):
        return type(self).create_results


@pytest.mark.parametrize(
    ("lang", "expected"),
    [("zh", "失败的游戏：失败甲、失败乙"), ("en", "Failed games: Alpha, Beta")],
)
def test_cli_text_summaries_name_failed_games(monkeypatch, capsys, lang, expected):
    names = ["失败甲", "失败乙"] if lang == "zh" else ["Alpha", "Beta"]
    _FakeService.fix_results = [
        RepairResult(_entry(str(i), name), False, "failed", message="No official icon is available.")
        for i, name in enumerate(names)
    ] + [RepairResult(_entry("999", "Healthy"), True, "repaired", IconSource.STEAM_GAMES_CACHE)]
    _FakeService.create_results = [
        CreateShortcutResult(_game(str(i), name), Path(f"C:/Desktop/{name}.url"), False, message="No icon.")
        for i, name in enumerate(names)
    ] + [CreateShortcutResult(_game("999", "Healthy"), Path("C:/Desktop/Healthy.url"), True)]
    monkeypatch.setattr(service_module, "SteamIconFixerService", _FakeService)

    assert cli.main(["--lang", lang, "fix", "--no-refresh"]) == 1
    fix_output = capsys.readouterr().out
    assert expected in fix_output
    for name in names:
        assert f"[FAILED] {name}" in fix_output

    assert cli.main(["--lang", lang, "create", "--appids", "100", "--dest", "C:/Desktop", "--no-refresh"]) == 1
    create_output = capsys.readouterr().out
    assert expected in create_output
    for name in names:
        assert f"[FAILED] {name}" in create_output
