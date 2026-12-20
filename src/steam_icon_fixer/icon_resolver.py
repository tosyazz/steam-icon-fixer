"""Multi-level Steam icon resolver (local cache -> librarycache -> Steam CDN -> .exe extraction)."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .icon_converter import convert_image_bytes_to_ico, convert_image_file_to_ico, is_valid_ico_bytes
from .models import IconSource, SteamGame
from .pe_icon import extract_ico_from_pe, find_game_executables

_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SteamIconFixer/1.0"
_APPHUB_ICON_RE = re.compile(
    r'class=["\']apphub_AppIcon["\'][^>]*>.*?<img[^>]+src=["\']([^"\']+)["\']',
    re.IGNORECASE | re.DOTALL,
)
_CDN_ICON_HASH_RE = re.compile(
    r"/steamcommunity/public/images/apps/(\d+)/([0-9a-fA-F]{40})\.(?:jpg|png|ico)",
    re.IGNORECASE,
)

FetcherFn = Callable[[str, float], bytes | None]


def default_http_fetch(url: str, timeout: float = 8.0) -> bytes | None:
    """Download raw bytes from a URL with a conservative timeout."""
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            return resp.read()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def _default_fallback_icon_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "SteamIconFixer" / "icons"
    return Path.home() / ".steam_icon_fixer" / "icons"


class IconResolver:
    """Resolves and saves valid .ico files for Steam games using a 4-tier fallback strategy."""

    def __init__(
        self,
        steam_path: Path | None,
        *,
        icon_output_dir: Path | None = None,
        allow_online: bool = True,
        allow_exe_fallback: bool = True,
        http_timeout: float = 8.0,
        fetcher: FetcherFn | None = None,
    ) -> None:
        self.steam_path = steam_path
        self.icon_output_dir = icon_output_dir
        self.allow_online = allow_online
        self.allow_exe_fallback = allow_exe_fallback
        self.http_timeout = http_timeout
        self._fetch: FetcherFn = fetcher or default_http_fetch

    def _get_output_dir(self) -> Path:
        if self.icon_output_dir is not None:
            self.icon_output_dir.mkdir(parents=True, exist_ok=True)
            return self.icon_output_dir

        if self.steam_path is not None:
            steam_games_dir = self.steam_path / "steam" / "games"
            try:
                steam_games_dir.mkdir(parents=True, exist_ok=True)
                probe = steam_games_dir / ".steamiconfixer_write_test"
                probe.write_bytes(b"")
                probe.unlink(missing_ok=True)
                return steam_games_dir
            except OSError:
                pass

        fallback = _default_fallback_icon_dir()
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

    def _target_ico_path(self, appid: str, icon_hash: str | None = None) -> Path:
        out_dir = self._get_output_dir()
        if icon_hash:
            return out_dir / f"{icon_hash.lower()}.ico"
        return out_dir / f"steamiconfixer_{appid}.ico"

    def resolve(
        self,
        appid: str,
        *,
        expected_hash: str | None = None,
        game: SteamGame | None = None,
    ) -> tuple[Path | None, int, IconSource]:
        """Resolve an icon for `appid`.

        Returns (icon_path, icon_index, IconSource).
        """
        # Tier 1: Local Steam steam/games/<hash>.ico
        hit = self._try_local_steam_games_cache(appid, expected_hash)
        if hit is not None:
            return hit, 0, IconSource.STEAM_GAMES_CACHE

        # Tier 2: Local Steam appcache/librarycache
        hit = self._try_local_library_cache(appid, expected_hash)
        if hit is not None:
            return hit, 0, IconSource.LIBRARY_CACHE

        # Tier 3: Online Steam CDN / Community / Store API
        if self.allow_online:
            hit = self._try_steam_cdn(appid, expected_hash)
            if hit is not None:
                return hit, 0, IconSource.STEAM_CDN

        # Tier 4: Extract from installed game executable (.exe)
        if self.allow_exe_fallback and game is not None:
            hit, source = self._try_game_exe(appid, game)
            if hit is not None:
                return hit, 0, source

        return None, 0, IconSource.NONE

    def _try_local_steam_games_cache(self, appid: str, expected_hash: str | None) -> Path | None:
        candidates: list[Path] = []
        if self.steam_path is not None:
            games_dir = self.steam_path / "steam" / "games"
            if expected_hash:
                candidates.append(games_dir / f"{expected_hash}.ico")
            candidates.append(games_dir / f"steamiconfixer_{appid}.ico")

        if self.icon_output_dir is not None:
            if expected_hash:
                candidates.append(self.icon_output_dir / f"{expected_hash}.ico")
            candidates.append(self.icon_output_dir / f"steamiconfixer_{appid}.ico")

        for candidate in candidates:
            if candidate.is_file():
                try:
                    if is_valid_ico_bytes(candidate.read_bytes()):
                        return candidate
                except OSError:
                    continue
        return None

    def _try_local_library_cache(self, appid: str, expected_hash: str | None) -> Path | None:
        if self.steam_path is None:
            return None
        lib_cache = self.steam_path / "appcache" / "librarycache"
        if not lib_cache.is_dir():
            return None

        candidates: list[Path] = []

        # Classic flat layout: <appid>_icon.jpg / .png / .ico
        for ext in (".ico", ".png", ".jpg", ".jpeg", ".webp"):
            p = lib_cache / f"{appid}_icon{ext}"
            if p.is_file():
                candidates.append(p)

        # Modern nested layout (Steam 2024+): librarycache/<appid>/*
        nested_dir = lib_cache / appid
        if nested_dir.is_dir():
            nested_files = [f for f in sorted(nested_dir.iterdir()) if f.is_file()]
            # 1) Exact expected hash match
            if expected_hash:
                for f in nested_files:
                    if f.stem.lower() == expected_hash.lower():
                        candidates.append(f)
            # 2) Filenames containing "icon"
            for f in nested_files:
                if "icon" in f.stem.lower() and f.suffix.lower() in (".ico", ".png", ".jpg", ".jpeg", ".webp"):
                    candidates.append(f)
            # 3) 40-char SHA1 hashed small/square icon images (excluding portrait covers)
            for f in nested_files:
                if (
                    re.fullmatch(r"[0-9a-fA-F]{40}", f.stem)
                    and f.suffix.lower() in (".ico", ".png", ".jpg", ".jpeg")
                    and self._is_square_image(f)
                ):
                    candidates.append(f)
            # 4) Fallback to header.jpg if nothing square exists
            for name in ("header.jpg", "header.png"):
                p = nested_dir / name
                if p.is_file():
                    candidates.append(p)

        # Legacy flat header fallback
        for ext in (".jpg", ".png"):
            p = lib_cache / f"{appid}_header{ext}"
            if p.is_file():
                candidates.append(p)

        seen: set[Path] = set()
        for src in candidates:
            if src in seen:
                continue
            seen.add(src)
            out_path = self._target_ico_path(appid, expected_hash)
            if convert_image_file_to_ico(src, out_path):
                return out_path
        return None

    @staticmethod
    def _is_square_image(path: Path) -> bool:
        try:
            from PIL import Image

            with Image.open(path) as img:
                w, h = img.size
                return w > 0 and h > 0 and abs(w - h) <= max(2, int(max(w, h) * 0.1))
        except Exception:
            return False

    def _try_download_hash(self, appid: str, icon_hash: str) -> Path | None:
        hosts = (
            "https://shared.fastly.steamstatic.com",
            "https://cdn.cloudflare.steamstatic.com",
            "https://media.steampowered.com",
        )
        out_path = self._target_ico_path(appid, icon_hash)
        for ext in ("ico", "jpg", "png"):
            for host in hosts:
                url = f"{host}/steamcommunity/public/images/apps/{appid}/{icon_hash}.{ext}"
                data = self._fetch(url, self.http_timeout)
                if data and convert_image_bytes_to_ico(data, out_path):
                    return out_path
        return None

    def _try_steam_cdn(self, appid: str, expected_hash: str | None) -> Path | None:
        # Step 3a: Known hash direct download
        if expected_hash:
            hit = self._try_download_hash(appid, expected_hash)
            if hit is not None:
                return hit

        # Step 3b: Discover official square icon hash from Steam Community app hub
        hub_bytes = self._fetch(f"https://steamcommunity.com/app/{appid}", self.http_timeout)
        if hub_bytes:
            html = hub_bytes.decode("utf-8", errors="ignore")
            match = _APPHUB_ICON_RE.search(html)
            if match:
                img_url = match.group(1)
                hash_match = _CDN_ICON_HASH_RE.search(img_url)
                if hash_match:
                    discovered_hash = hash_match.group(2).lower()
                    hit = self._try_download_hash(appid, discovered_hash)
                    if hit is not None:
                        return hit
                data = self._fetch(img_url, self.http_timeout)
                if data:
                    out_path = self._target_ico_path(appid, expected_hash)
                    if convert_image_bytes_to_ico(data, out_path):
                        return out_path

        # Step 3c: Fallback to Steam Store API header_image
        api_bytes = self._fetch(
            f"https://store.steampowered.com/api/appdetails?appids={appid}",
            self.http_timeout,
        )
        if api_bytes:
            try:
                payload = json.loads(api_bytes.decode("utf-8", errors="ignore"))
                app_entry = payload.get(str(appid), {})
                if app_entry.get("success") and isinstance(app_entry.get("data"), dict):
                    header_url = app_entry["data"].get("header_image")
                    if isinstance(header_url, str) and header_url.startswith("http"):
                        img_data = self._fetch(header_url, self.http_timeout)
                        if img_data:
                            out_path = self._target_ico_path(appid, expected_hash)
                            if convert_image_bytes_to_ico(img_data, out_path):
                                return out_path
            except (json.JSONDecodeError, AttributeError, TypeError):
                pass

        return None

    def _try_game_exe(self, appid: str, game: SteamGame) -> tuple[Path | None, IconSource]:
        candidates = find_game_executables(game.game_dir, game.name)
        if not candidates:
            return None, IconSource.NONE

        out_path = self._target_ico_path(appid, None)
        for exe_path in candidates[:5]:
            if extract_ico_from_pe(exe_path, out_path):
                return out_path, IconSource.GAME_EXE_EXTRACTED

        # If PE resource parsing couldn't extract (e.g., packed exe), Windows can still read the exe directly
        return candidates[0], IconSource.GAME_EXE_DIRECT
