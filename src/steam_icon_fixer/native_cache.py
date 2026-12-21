"""One-shot repair of Steam's own steam/games/<clienticon>.ico cache."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .app_dirs import directory_is_writable
from .icon_converter import is_valid_ico_bytes
from .icon_resolver import IconResolver
from .safe_files import install_file, read_regular
from .service import SteamIconFixerService
from .steam_names import library_info
from .winhttp_client import OFFICIAL_ICON_HOSTS, fetch_official_icon
from .windows_shell import refresh_icon_cache


@dataclass
class CachePlan:
    directory: Path
    sources: list[Path]
    pending: dict[str, list[str]] = field(default_factory=dict)
    identifiers: dict[str, str] = field(default_factory=dict)
    copies: dict[str, Path] = field(default_factory=dict)
    damaged: int = 0
    healthy: int = 0
    unidentified: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class CacheResult:
    saved: int = 0
    backups: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def inspect_cache(
    service: SteamIconFixerService, *, include_library: bool = True, extra_ids: set[str] | None = None,
) -> CachePlan:
    steam = service.steam_path
    if not steam:
        raise FileNotFoundError("Steam")
    installed = service.list_installed_games()
    ids = set(installed).union(extra_ids or ())
    # This is a local cache, not proof of ownership. It also covers uninstalled games.
    library = steam / "appcache" / "librarycache"
    if include_library and library.is_dir():
        for item in library.iterdir():
            # Both current per-app folders and older flat <appid>_icon.jpg layouts.
            match = re.fullmatch(r"([0-9]{1,10})(_(?:icon|header|library_600x900)\.(?:jpg|png))?",
                                 item.name, re.I)
            if match and (item.is_file() if match[2] else item.is_dir()):
                ids.add(match[1])
    info = library_info(steam, ids)
    resolver = IconResolver(steam, icon_output_dir=service.icon_output_dir, allow_online=False)
    directory = steam / "steam" / "games"
    plan = CachePlan(directory, resolver.lookup_dirs())
    grouped: dict[str, list[str]] = {}
    for appid in sorted(ids, key=lambda a: (a not in installed, a)):
        item = info.get(appid)
        if item and item.clienticon:
            plan.identifiers[appid] = item.clienticon
            grouped.setdefault(item.clienticon, []).append(appid)
        else:
            plan.unidentified += 1
    for key, apps in grouped.items():
        try:
            original = read_regular(directory / f"{key}.ico")
        except OSError as exc:
            plan.errors.append(f"{apps[0]} · {exc}")
            continue
        if original and is_valid_ico_bytes(original):
            plan.healthy += 1
        else:
            plan.damaged += int(original is not None)
            plan.pending[key] = apps
    return plan


def _find_icon(plan: CachePlan, key: str, allow_online: bool) -> bytes | None:
    for folder in plan.sources:
        for name in (f"{key}.ico", f"steamiconfixer_original_{key}.ico"):
            try:
                data = read_regular(folder / name)
            except OSError:
                continue
            if data and is_valid_ico_bytes(data):
                return data
    # A shortcut can point to a previous portable build's cache.
    if key in plan.copies:
        try:
            data = read_regular(plan.copies[key])
            if data and is_valid_ico_bytes(data):
                return data
        except OSError:
            pass
    if not allow_online:
        return None
    # Prefer the official media host, which many local accelerators leave untouched.
    hosts = sorted(OFFICIAL_ICON_HOSTS, key=lambda h: h != "media.steampowered.com")
    for appid in plan.pending[key]:
        for host in hosts:
            url = f"https://{host}/steamcommunity/public/images/apps/{appid}/{key}.ico"
            try:
                data = fetch_official_icon(url, 5.0)
            except OSError:
                continue
            if data and is_valid_ico_bytes(data):
                return data
    return None


def _fill_one(plan: CachePlan, key: str, allow_online: bool) -> tuple[bool, Path | None]:
    target = plan.directory / f"{key}.ico"
    original = read_regular(target)
    if original and is_valid_ico_bytes(original):
        return False, None
    data = _find_icon(plan, key, allow_online)
    if data is None:
        raise OSError("Official ICO unavailable" if allow_online else "No local ICO")
    backup = install_file(target, original, data)
    if read_regular(target) != data:
        raise OSError("ICO verification failed")
    return True, backup


def fill_cache(
    plan: CachePlan, *, allow_online: bool, auto_refresh: bool,
    progress: Callable[[int, int, str], None] | None = None,
) -> CacheResult:
    result = CacheResult(errors=plan.errors.copy())
    if not plan.pending:
        return result
    if not plan.directory.is_dir():
        raise FileNotFoundError(f"Steam icon folder does not exist: {plan.directory}")
    # Fail early on a read-only Steam drive instead of downloading unusable files.
    if not directory_is_writable(plan.directory):
        raise PermissionError(str(plan.directory))
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = {pool.submit(_fill_one, plan, k, allow_online): k for k in plan.pending}
        for count, task in enumerate(as_completed(tasks), 1):
            apps = ", ".join(plan.pending[tasks[task]])
            try:
                saved, backup = task.result()
                result.saved += int(saved)
                if backup:
                    result.backups.append(backup)
            except OSError as exc:
                result.errors.append(f"AppID {apps} · {exc}")
            if progress:
                progress(count, len(tasks), apps)
    if auto_refresh and result.saved:
        refresh_icon_cache(deep=False)
    return result
