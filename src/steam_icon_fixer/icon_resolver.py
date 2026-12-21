"""Resolve Steam's official desktop clienticon ICO for shortcuts.

Steam's own "Manage -> Add desktop shortcut" action points at
``<Steam>/steam/games/<clienticon>.ico``, where ``clienticon`` is the 40-character
asset identifier named in the AppInfo cache.  Every shortcut this application
repairs or creates uses that same ICO.  When it is missing locally, the icon may
be downloaded from Steam's official CDN hosts.

The clienticon identifier is only a filename: Steam does not always rename an
asset when its artwork is updated, so its current bytes are not required to hash
back to the identifier.  Accept a structurally valid ICO from the Steam-managed
location or an allowlisted official CDN host instead.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable

from .app_dirs import default_data_dir, directory_is_writable, portable_data_dirs
from .icon_converter import is_valid_ico_bytes
from .models import IconSource
from .safe_files import install_file
from .steam_names import AppInfo, library_info
from .winhttp_client import (
    MAX_ICON_DOWNLOAD_BYTES as _MAX_ICON_DOWNLOAD_BYTES,
    OFFICIAL_ICON_HOSTS as _CDN_HOSTS,
    fetch_official_icon,
    is_official_steam_url,
)

FetcherFn = Callable[[str, float], bytes | None]


def default_http_fetch(url: str, timeout: float = 8.0) -> bytes | None:
    """Download an official Steam icon through Windows' native WinHTTP stack."""
    return fetch_official_icon(url, timeout)


_is_official_icon_url = is_official_steam_url


def _default_fallback_icon_dir() -> Path:
    return default_data_dir("icons")


def _portable_icon_dirs() -> list[Path]:
    """Only used to import legacy icons into Steam."""
    return portable_data_dirs("icons")


_directory_is_writable = directory_is_writable


class IconResolver:
    """Find or fetch the original desktop ICO registered by Steam's clienticon."""

    def __init__(
        self,
        steam_path: Path | None,
        *,
        icon_output_dir: Path | None = None,
        allow_online: bool = True,
        dry_run: bool = False,
        appids: set[str] | None = None,
        http_timeout: float = 8.0,
        fetcher: FetcherFn | None = None,
    ) -> None:
        self.steam_path = steam_path
        self._info = library_info(steam_path, appids) if steam_path and appids else {}
        self._indexed = set(appids or ())
        self._originals: dict[str, tuple[Path | None, IconSource]] = {}
        self._original_errors: dict[str, str | None] = {}
        self.icon_output_dir = icon_output_dir
        self.allow_online = allow_online
        self.dry_run = dry_run
        self._output_dir: Path | None = None
        self._output_resolved = False
        self.last_error: str | None = None
        self.http_timeout = http_timeout
        self._fetch: FetcherFn = fetcher or default_http_fetch

    @staticmethod
    def _unique_dirs(dirs: list[Path]) -> list[Path]:
        unique: list[Path] = []
        seen: set[str] = set()
        for directory in dirs:
            key = os.path.normcase(str(directory))
            if key not in seen:
                seen.add(key)
                unique.append(directory)
        return unique

    def lookup_dirs(self) -> list[Path]:
        """Folders searched for an already available official ICO."""
        dirs: list[Path] = []
        if self.steam_path is not None:
            dirs.append(self.steam_path / "steam" / "games")
        if self.icon_output_dir is not None:
            dirs.append(Path(self.icon_output_dir))
        else:
            dirs.append(_default_fallback_icon_dir())
            dirs.extend(_portable_icon_dirs())
        return self._unique_dirs(dirs)

    def _get_output_dir(self) -> Path | None:
        """Use the existing Steam cache only, unless a caller supplies a directory."""
        if not self._output_resolved:
            folder = self.icon_output_dir
            if folder is None and self.steam_path:
                folder = self.steam_path / "steam" / "games"
            if folder and (self.dry_run or (folder.is_dir() and _directory_is_writable(folder))):
                self._output_dir = folder
            self._output_resolved = True
        return self._output_dir

    def _store(self, digest: str, data: bytes, source: IconSource) -> tuple[Path | None, IconSource]:
        folder = self._get_output_dir()
        if folder:
            path = folder / f"{digest}.ico"
            if path.exists():
                path = folder / f"steamiconfixer_original_{digest}.ico"
            try:
                if not self.dry_run:
                    install_file(path, None, data)
            except OSError:
                pass
            else:
                self.last_error = None
                return self._remember(digest, (path, source))
        self.last_error = "save_failed"
        return self._remember(digest, (None, IconSource.NONE))

    def _client_icon(self, appid: str, digest: str) -> tuple[Path | None, IconSource]:
        """Find or fetch the clienticon ICO. Preserve existing files, even if invalid."""
        if digest in self._originals:
            # Restore the reason recorded with a cached failure so every shortcut
            # sharing this digest (or appid) gets the same explanation.
            self.last_error = self._original_errors.get(digest)
            return self._originals[digest]
        names = (f"{digest}.ico", f"steamiconfixer_original_{digest}.ico")
        native = self.steam_path / "steam" / "games" if self.steam_path else None
        for folder in self.lookup_dirs():
            for name in names:
                path = folder / name
                try:
                    if not path.is_file():
                        continue
                    data = path.read_bytes()
                except OSError:
                    continue
                if self._usable_ico(data):
                    if folder not in (native, self.icon_output_dir):
                        # Never make a shortcut depend on a removable legacy cache.
                        return self._store(digest, data, IconSource.STEAM_GAMES_CACHE)
                    self.last_error = None
                    return self._remember(digest, (path, IconSource.STEAM_GAMES_CACHE))

        if not self.allow_online:
            self.last_error = "offline"
            return self._remember(digest, (None, IconSource.NONE))

        self.last_error = "download_failed"
        for host in _CDN_HOSTS:
            url = f"https://{host}/steamcommunity/public/images/apps/{appid}/{digest}.ico"
            try:
                data = self._fetch(url, self.http_timeout)
            except OSError:
                continue
            if not data or not self._usable_ico(data):
                continue
            return self._store(digest, data, IconSource.STEAM_CDN)
        return self._remember(digest, (None, IconSource.NONE))

    def _remember(
        self, digest: str, result: tuple[Path | None, IconSource],
    ) -> tuple[Path | None, IconSource]:
        self._originals[digest] = result
        self._original_errors[digest] = self.last_error
        return result

    @staticmethod
    def _usable_ico(data: bytes) -> bool:
        return is_valid_ico_bytes(data)

    def resolve(self, appid: str) -> tuple[Path | None, int, IconSource]:
        """Resolve Steam's original desktop ICO for `appid`.

        Returns (icon_path, icon_index, IconSource); icon_path is None when the
        AppInfo clienticon identifier or a valid ICO file for it is unavailable.
        """
        self.last_error = None
        if self.steam_path and appid not in self._indexed:
            self._info.update(library_info(self.steam_path, {appid}))
            self._indexed.add(appid)
        info = self._info.get(appid, AppInfo())
        digest = (info.clienticon or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{40}", digest):
            self.last_error = "no_clienticon"
            return None, 0, IconSource.NONE
        path, source = self._client_icon(appid, digest)
        return path, 0, source
