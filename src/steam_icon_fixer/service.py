"""High-level orchestration service shared by both GUI and CLI."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .backup_manager import BackupManager
from .icon_resolver import FetcherFn, IconResolver
from .models import (
    BackupSnapshot,
    CreateShortcutResult,
    IconSource,
    RepairResult,
    ShortcutEntry,
    SteamGame,
)
from .steam_locator import discover_installed_games, find_steam_path
from .url_shortcut import create_url_shortcut, scan_steam_shortcuts, update_url_shortcut_icon
from .windows_shell import (
    get_default_scan_dirs,
    get_user_desktop_dir,
    refresh_icon_cache,
    touch_shortcut_files,
)

ProgressCallback = Callable[[int, int, str], None]


class SteamIconFixerService:
    """Facade combining Steam discovery, scanning, icon resolution, backups, and cache refresh."""

    def __init__(
        self,
        steam_path: Path | str | None = None,
        *,
        backup_root: Path | None = None,
        icon_output_dir: Path | None = None,
        fetcher: FetcherFn | None = None,
    ) -> None:
        self.steam_path: Path | None = find_steam_path(steam_path)
        self.backup_manager = BackupManager(backup_root=backup_root)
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

    def find_missing_shortcuts(
        self,
        dest_dir: Path | None = None,
        *,
        include_tools: bool = False,
    ) -> tuple[list[SteamGame], int]:
        """Return (installed_games_without_shortcut_in_dest_dir, total_installed_count)."""
        target_dir = dest_dir or self.default_desktop_dir()
        games = self.list_installed_games(include_tools=include_tools)
        existing_shortcuts = scan_steam_shortcuts([target_dir], recursive=False)
        existing_appids = {entry.appid for entry in existing_shortcuts}
        missing = [game for appid, game in games.items() if appid not in existing_appids]
        missing.sort(key=lambda g: g.name.lower())
        return missing, len(games)

    def _make_resolver(self, *, allow_online: bool, allow_exe_fallback: bool) -> IconResolver:
        return IconResolver(
            self.steam_path,
            icon_output_dir=self.icon_output_dir,
            allow_online=allow_online,
            allow_exe_fallback=allow_exe_fallback,
            fetcher=self._fetcher,
        )

    def repair_shortcuts(
        self,
        shortcuts: list[ShortcutEntry],
        *,
        allow_online: bool = True,
        allow_exe_fallback: bool = True,
        force: bool = False,
        dry_run: bool = False,
        auto_refresh: bool = True,
        progress_cb: ProgressCallback | None = None,
    ) -> tuple[list[RepairResult], BackupSnapshot | None]:
        """Repair the provided Steam shortcuts, backing up originals before editing."""
        games_map = self.list_installed_games(include_tools=True)
        resolver = self._make_resolver(
            allow_online=allow_online,
            allow_exe_fallback=allow_exe_fallback,
        )
        session = None if dry_run else self.backup_manager.start_session(action="fix")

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

            game = games_map.get(entry.appid)
            icon_path, icon_index, source = resolver.resolve(
                entry.appid,
                expected_hash=entry.expected_hash,
                game=game,
            )

            if icon_path is None:
                results.append(
                    RepairResult(
                        shortcut=entry,
                        success=False,
                        action="failed",
                        source=IconSource.NONE,
                        message="No valid icon found across all sources",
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
                if session is not None:
                    session.record_before_modify(entry.path)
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
            except OSError as exc:
                results.append(
                    RepairResult(
                        shortcut=entry,
                        success=False,
                        action="failed",
                        source=source,
                        message=str(exc),
                    )
                )

        snapshot = session.commit() if session is not None else None
        if touched and not dry_run:
            touch_shortcut_files(touched)
            if auto_refresh:
                refresh_icon_cache(deep=False)

        return results, snapshot

    def create_missing_shortcuts(
        self,
        games: list[SteamGame],
        dest_dir: Path | None = None,
        *,
        allow_online: bool = True,
        allow_exe_fallback: bool = True,
        dry_run: bool = False,
        auto_refresh: bool = True,
        progress_cb: ProgressCallback | None = None,
    ) -> tuple[list[CreateShortcutResult], BackupSnapshot | None]:
        """Batch-create Steam .url shortcuts with resolved icons."""
        target_dir = dest_dir or self.default_desktop_dir()
        resolver = self._make_resolver(
            allow_online=allow_online,
            allow_exe_fallback=allow_exe_fallback,
        )
        session = None if dry_run else self.backup_manager.start_session(action="create")

        results: list[CreateShortcutResult] = []
        touched: list[Path] = []
        total = len(games)

        for idx, game in enumerate(games, start=1):
            if progress_cb:
                progress_cb(idx, total, game.name)

            icon_path, icon_index, source = resolver.resolve(game.appid, game=game)

            if dry_run:
                results.append(
                    CreateShortcutResult(
                        game=game,
                        target_path=target_dir / f"{game.name}.url",
                        success=True,
                        source=source,
                        icon_file=str(icon_path) if icon_path else None,
                        message="Dry run",
                    )
                )
                continue

            try:
                created_path = create_url_shortcut(
                    target_dir,
                    game,
                    icon_file=icon_path,
                    icon_index=icon_index,
                )
                if session is not None:
                    session.record_created(created_path)
                touched.append(created_path)
                results.append(
                    CreateShortcutResult(
                        game=game,
                        target_path=created_path,
                        success=True,
                        source=source,
                        icon_file=str(icon_path) if icon_path else None,
                        message=f"Created via {source.value}",
                    )
                )
            except OSError as exc:
                results.append(
                    CreateShortcutResult(
                        game=game,
                        target_path=target_dir / f"{game.name}.url",
                        success=False,
                        source=source,
                        message=str(exc),
                    )
                )

        snapshot = session.commit() if session is not None else None
        if touched and not dry_run:
            touch_shortcut_files(touched)
            if auto_refresh:
                refresh_icon_cache(deep=False)

        return results, snapshot

    def list_backups(self) -> list[BackupSnapshot]:
        return self.backup_manager.list_backups()

    def restore_backup(
        self,
        backup_id: str,
        *,
        auto_refresh: bool = True,
    ) -> tuple[int, int]:
        restored, removed, touched = self.backup_manager.restore_backup(backup_id)
        if touched:
            touch_shortcut_files(touched)
        if auto_refresh and (restored > 0 or removed > 0):
            refresh_icon_cache(deep=False)
        return restored, removed

    def delete_backup(self, backup_id: str) -> bool:
        return self.backup_manager.delete_backup(backup_id)

    def refresh_cache(self, *, deep: bool = False) -> tuple[bool, str]:
        return refresh_icon_cache(deep=deep)
