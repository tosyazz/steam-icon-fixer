"""Resolve Steam's official desktop clienticon ICO for shortcuts.

Steam's own "Manage -> Add desktop shortcut" action points at
``<Steam>/steam/games/<clienticon>.ico``, where ``clienticon`` is the SHA-1 named in
the AppInfo cache.  Every shortcut this application repairs or creates uses that
same original ICO.  When it is missing locally, the exact file may be downloaded
from Steam's official CDN hosts and is accepted only if its SHA-1 matches.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Callable

from .app_dirs import default_data_dir, directory_is_writable, portable_data_dirs
from .icon_converter import is_valid_ico_bytes
from .models import IconSource
from .steam_names import AppInfo, library_info

_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SteamIconFixer/1.0"
_CDN_HOSTS = (
    "cdn.cloudflare.steamstatic.com",
    "media.steampowered.com",
    "shared.fastly.steamstatic.com",
)

FetcherFn = Callable[[str, float], bytes | None]
_MAX_ICON_DOWNLOAD_BYTES = 4 * 1024 * 1024


def _is_official_icon_url(url: str) -> bool:
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme.lower() == "https" and (parts.hostname or "").lower() in _CDN_HOSTS


def default_http_fetch(url: str, timeout: float = 8.0) -> bytes | None:
    """Download raw bytes from an official Steam CDN URL with conservative limits."""
    import urllib.error
    import urllib.request
    from http.client import HTTPException

    if not _is_official_icon_url(url):
        return None

    class _OfficialRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not _is_official_icon_url(newurl):
                raise urllib.error.URLError("redirect outside the official Steam CDN hosts")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    try:
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
        opener = urllib.request.build_opener(_OfficialRedirectHandler())
        with opener.open(req, timeout=timeout) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            if not _is_official_icon_url(resp.geturl()):
                return None
            data = resp.read(_MAX_ICON_DOWNLOAD_BYTES + 1)
            if len(data) > _MAX_ICON_DOWNLOAD_BYTES:
                return None
            return data
    except (HTTPException, urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def _default_fallback_icon_dir() -> Path:
    return default_data_dir("icons")


def _portable_icon_dirs() -> list[Path]:
    """Fallback folders used when the Steam folder and %LOCALAPPDATA% are not writable."""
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
        self._blocked_output_dirs: set[str] = set()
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

    def _lookup_dirs(self) -> list[Path]:
        """Folders searched for an already available verified official ICO."""
        dirs: list[Path] = []
        if self.steam_path is not None:
            dirs.append(self.steam_path / "steam" / "games")
        if self.icon_output_dir is not None:
            dirs.append(Path(self.icon_output_dir))
        else:
            dirs.append(_default_fallback_icon_dir())
            dirs.extend(_portable_icon_dirs())
        return self._unique_dirs(dirs)

    def _candidate_output_dirs(self) -> list[Path]:
        """Folders tried, in order, when a freshly downloaded ICO has to be saved."""
        if self.icon_output_dir is not None:
            return [Path(self.icon_output_dir)]
        dirs: list[Path] = []
        if self.steam_path is not None:
            dirs.append(self.steam_path / "steam" / "games")
        dirs.append(_default_fallback_icon_dir())
        dirs.extend(_portable_icon_dirs())
        return self._unique_dirs(dirs)

    def _get_output_dir(self) -> Path | None:
        """Pick (and probe) the first folder that may actually store the ICO."""
        if self._output_resolved:
            return self._output_dir
        candidates = self._candidate_output_dirs()
        self._output_resolved = True
        if self.dry_run:
            # Dry runs plan the first choice but must not create any folder.
            self._output_dir = next(
                (d for d in candidates if os.path.normcase(str(d)) not in self._blocked_output_dirs),
                None,
            )
            return self._output_dir
        for candidate in candidates:
            if os.path.normcase(str(candidate)) in self._blocked_output_dirs:
                continue
            try:
                candidate.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
            if _directory_is_writable(candidate):
                self._output_dir = candidate
                break
        return self._output_dir

    def _client_icon(self, appid: str, digest: str) -> tuple[Path | None, IconSource]:
        """Find or fetch the exact ICO. Preserve existing files, including modified Steam icons."""
        if digest in self._originals:
            # Restore the reason recorded with a cached failure so every shortcut
            # sharing this digest (or appid) gets the same explanation.
            self.last_error = self._original_errors.get(digest)
            return self._originals[digest]
        names = (f"{digest}.ico", f"steamiconfixer_original_{digest}.ico")
        for folder in self._lookup_dirs():
            for name in names:
                path = folder / name
                try:
                    if not path.is_file():
                        continue
                    data = path.read_bytes()
                except OSError:
                    continue
                if self._verified_ico(data, digest):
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
            if not data or not self._verified_ico(data, digest):
                continue
            folder = self._get_output_dir()
            if folder is None:
                self.last_error = "save_failed"
                continue
            path = folder / names[0]
            if path.exists():
                path = folder / names[1]
            if self.dry_run:
                self.last_error = None
                return self._remember(digest, (path, IconSource.STEAM_CDN))
            try:
                folder.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(data)
            except OSError:
                # Try the next writable folder (or host); the verified bytes are still valid.
                self.last_error = "save_failed"
                self._blocked_output_dirs.add(os.path.normcase(str(folder)))
                self._output_dir = None
                self._output_resolved = False
                continue
            self.last_error = None
            return self._remember(digest, (path, IconSource.STEAM_CDN))
        return self._remember(digest, (None, IconSource.NONE))

    def _remember(
        self, digest: str, result: tuple[Path | None, IconSource],
    ) -> tuple[Path | None, IconSource]:
        self._originals[digest] = result
        self._original_errors[digest] = self.last_error
        return result

    @staticmethod
    def _verified_ico(data: bytes, digest: str) -> bool:
        return is_valid_ico_bytes(data) and hashlib.sha1(data, usedforsecurity=False).hexdigest() == digest

    def resolve(self, appid: str) -> tuple[Path | None, int, IconSource]:
        """Resolve Steam's original desktop ICO for `appid`.

        Returns (icon_path, icon_index, IconSource); icon_path is None when the
        AppInfo clienticon identifier or the matching ICO file is unavailable.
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
