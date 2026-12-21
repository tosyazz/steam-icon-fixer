"""High-level orchestration service shared by both GUI and CLI."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .icon_resolver import FetcherFn, IconResolver
from .models import (
    CreateShortcutResult,
    IconSource,
    RepairResult,
    ShortcutEntry,
    SteamGame,
)
from .shell_copy import copy_shortcuts_with_consent
from .steam_locator import discover_installed_games, find_steam_path
from .url_shortcut import (
    ShortcutAccessDenied,
    create_url_shortcut,
    existing_steam_appids,
    scan_steam_shortcuts,
    update_url_shortcut_icon,
)
from .windows_shell import (
    get_default_scan_dirs,
    get_public_desktop_dir,
    get_user_desktop_dir,
    refresh_icon_cache,
    touch_shortcut_files,
)

ProgressCallback = Callable[[int, int, str], None]


def _icon_unavailable_message(resolver: IconResolver, *, creating: bool = False) -> str:
    """Explain why Steam's original clienticon ICO could not be used."""
    reason = resolver.last_error
    if reason == "no_clienticon":
        detail = "Steam AppInfo has no clienticon identifier for this game"
    elif reason == "save_failed":
        detail = "the Steam icon directory is missing or not writable"
    elif reason == "download_failed":
        detail = (
            "downloading from Steam failed or did not return a valid ICO; "
            "check the network or let Steam download the game once"
        )
    elif reason == "offline":
        detail = "allow online download or start Steam once to cache it"
    else:
        detail = "allow online download or start Steam once to cache it"
    message = f"Steam's official desktop icon (clienticon ICO) is unavailable: {detail}"
    if creating:
        message += "; shortcut not created"
    return message


class SteamIconFixerService:
    """Facade combining Steam discovery, scanning, icon resolution, and cache refresh."""

    def __init__(
        self,
        steam_path: Path | str | None = None,
        *,
        icon_output_dir: Path | None = None,
        fetcher: FetcherFn | None = None,
    ) -> None:
        self.steam_path: Path | None = find_steam_path(steam_path)
        self.icon_output_dir = icon_output_dir
        self._fetcher = fetcher

    def set_steam_path(self, path: Path | str | None) -> Path | None:
        self.steam_path = find_steam_path(path)
        return self.steam_path

    def default_scan_dirs(self) -> list[Path]:
        return get_default_scan_dirs()

    def default_desktop_dir(self) -> Path:
        return get_user_desktop_dir()

    def scan_shortcuts(
        self,
        scan_dirs: list[Path] | None = None,
        *,
        recursive: bool = False,
    ) -> list[ShortcutEntry]:
        dirs = scan_dirs if scan_dirs is not None else self.default_scan_dirs()
        return scan_steam_shortcuts(dirs, recursive=recursive)

    def list_installed_games(self, *, include_tools: bool = False) -> dict[str, SteamGame]:
        return discover_installed_games(self.steam_path, include_tools=include_tools)

    @staticmethod
    def shortcut_ids(target_dir: Path, *, include_public: bool = False) -> set[str]:
        ids = existing_steam_appids(target_dir)
        if include_public:
            public = get_public_desktop_dir()
            if public and public != target_dir:
                ids.update(existing_steam_appids(public))
        return ids

    def list_shortcut_status(
        self, target_dir: Path, *, include_tools: bool = False, include_public: bool = False,
    ) -> tuple[list[SteamGame], set[str]]:
        """List installed games, missing shortcuts first, and the installed IDs already present."""
        games = self.list_installed_games(include_tools=include_tools)
        present = games.keys() & self.shortcut_ids(target_dir, include_public=include_public)
        ordered = sorted(games.values(), key=lambda game: (game.appid in present, game.name.casefold()))
        return ordered, present

    def find_missing_shortcuts(
        self,
        dest_dir: Path | None = None,
        *,
        include_tools: bool = False,
    ) -> tuple[list[SteamGame], int]:
        """Return (installed_games_without_shortcut_in_dest_dir, total_installed_count)."""
        target_dir = dest_dir or self.default_desktop_dir()
        games, present = self.list_shortcut_status(target_dir, include_tools=include_tools)
        return [game for game in games if game.appid not in present], len(games)

    def _make_resolver(
        self, *, allow_online: bool, dry_run: bool, appids: set[str],
    ) -> IconResolver:
        return IconResolver(
            self.steam_path,
            icon_output_dir=self.icon_output_dir,
            appids=appids,
            allow_online=allow_online,
            dry_run=dry_run,
            fetcher=self._fetcher,
        )

    def repair_shortcuts(
        self,
        shortcuts: list[ShortcutEntry],
        *,
        allow_online: bool = True,
        force: bool = False,
        dry_run: bool = False,
        auto_refresh: bool = True,
        progress_cb: ProgressCallback | None = None,
        before_write: Callable[[Path], bool] | None = None,
        required_icons: dict[str, Path] | None = None,
    ) -> list[RepairResult]:
        """Update shortcut icon fields, preserving the Steam launch URL."""
        resolver = self._make_resolver(
            allow_online=allow_online,
            dry_run=dry_run,
            appids={e.appid for e in shortcuts if force or e.needs_fix},
        )

        results: list[RepairResult] = []
        touched: list[Path] = []
        total = len(shortcuts)

        for idx, entry in enumerate(shortcuts, start=1):
            if progress_cb:
                progress_cb(idx, total, entry.name)

            if not entry.needs_fix and not force:
                results.append(
                    RepairResult(
                        shortcut=entry,
                        success=True,
                        action="skipped",
                        source=IconSource.NONE,
                        new_icon_file=entry.icon_file,
                        message="Already healthy",
                    )
                )
                continue

            try:
                icon_path, icon_index, source = resolver.resolve(entry.appid)
            except OSError as exc:
                results.append(
                    RepairResult(shortcut=entry, success=False, action="failed", message=str(exc))
                )
                continue

            if required_icons is not None and icon_path != required_icons.get(entry.appid):
                # A repair intended to survive uninstallation must never use a tool cache.
                icon_path = None
                resolver.last_error = "save_failed"
            if icon_path is None:
                results.append(
                    RepairResult(
                        shortcut=entry,
                        success=False,
                        action="failed",
                        source=IconSource.NONE,
                        message=_icon_unavailable_message(resolver),
                    )
                )
                continue

            if dry_run:
                results.append(
                    RepairResult(
                        shortcut=entry,
                        success=True,
                        action="dry_run",
                        source=source,
                        new_icon_file=str(icon_path),
                        message=f"Would set IconFile={icon_path}",
                    )
                )
                continue

            try:
                # A Steam download can take seconds. Do not overwrite a replaced shortcut.
                if before_write is not None and not before_write(entry.path):
                    results.append(RepairResult(
                        shortcut=entry, success=True, action="skipped", source=IconSource.NONE,
                        message="Shortcut changed during icon resolution",
                    ))
                    continue
                update_url_shortcut_icon(entry.path, icon_path, icon_index=icon_index)
                touched.append(entry.path)
                results.append(
                    RepairResult(
                        shortcut=entry,
                        success=True,
                        action="repaired",
                        source=source,
                        new_icon_file=str(icon_path),
                        message=f"Repaired via {source.value}",
                    )
                )
            except (OSError, UnicodeError) as exc:
                results.append(
                    RepairResult(
                        shortcut=entry,
                        success=False,
                        action="failed",
                        source=source,
                        message=str(exc),
                    )
                )

        if touched and not dry_run:
            touch_shortcut_files(touched)
            if auto_refresh:
                refresh_icon_cache(deep=False)

        return results

    def create_missing_shortcuts(
        self,
        games: list[SteamGame],
        dest_dir: Path | None = None,
        *,
        allow_online: bool = True,
        dry_run: bool = False,
        auto_refresh: bool = True,
        request_access: bool = False,
        progress_cb: ProgressCallback | None = None,
    ) -> list[CreateShortcutResult]:
        """Batch-create Steam .url shortcuts with resolved icons."""
        target_dir = dest_dir or self.default_desktop_dir()
        resolver = self._make_resolver(
            allow_online=allow_online,
            dry_run=dry_run,
            appids={g.appid for g in games},
        )

        results: list[CreateShortcutResult] = []
        touched: list[Path] = []
        total = len(games)
        planned: set[Path] = set()
        denied: dict[Path, bytes] = {}
        pending: dict[Path, CreateShortcutResult] = {}

        for idx, game in enumerate(games, start=1):
            if progress_cb:
                progress_cb(idx, total, game.name)

            source = IconSource.NONE
            icon_path = None
            try:
                icon_path, icon_index, source = resolver.resolve(game.appid)
                if icon_path is None:
                    results.append(
                        CreateShortcutResult(
                            game=game,
                            target_path=target_dir / f"{game.name}.url",
                            success=False,
                            source=IconSource.NONE,
                            message=_icon_unavailable_message(resolver, creating=True),
                        )
                    )
                    continue
                created_path = create_url_shortcut(
                    target_dir,
                    game,
                    icon_file=icon_path,
                    icon_index=icon_index,
                    dry_run=dry_run,
                    reserved=planned,
                )
                if dry_run:
                    planned.add(created_path)
                else:
                    touched.append(created_path)
                results.append(
                    CreateShortcutResult(
                        game=game,
                        target_path=created_path,
                        success=True,
                        source=source,
                        icon_file=str(icon_path) if icon_path else None,
                        message="Dry run" if dry_run else f"Created via {source.value}",
                    )
                )
            except OSError as exc:
                failed = CreateShortcutResult(
                    game=game, target_path=target_dir / f"{game.name}.url",
                    success=False, source=source, message=str(exc),
                )
                results.append(failed)
                if isinstance(exc, ShortcutAccessDenied):
                    failed.target_path = exc.target
                    failed.access_denied = True
                    if request_access and not dry_run:
                        planned.add(exc.target)
                        denied[exc.target] = exc.data
                        failed.icon_file = str(icon_path) if icon_path else None
                        pending[exc.target] = failed

        if pending and not dry_run:
            try:
                errors = copy_shortcuts_with_consent(denied)
            except OSError as exc:
                errors = {path: str(exc) for path in pending}
            for path, result in pending.items():
                if path in errors:
                    result.message = f"{result.message} ({errors[path]})"
                    continue
                touched.append(path)
                result.success = True
                result.access_denied = False
                result.message = f"Created via {result.source.value}"

        if touched and auto_refresh:
            refresh_icon_cache(deep=False)

        return results

    def refresh_cache(self, *, deep: bool = False) -> tuple[bool, str]:
        return refresh_icon_cache(deep=deep)
