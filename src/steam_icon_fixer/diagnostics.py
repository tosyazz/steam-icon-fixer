"""Check and repair native Steam shortcut icons without a resident helper."""

from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .app_dirs import directory_is_writable
from .icon_converter import is_valid_ico_bytes
from .models import ShortcutEntry
from .native_cache import CachePlan, fill_cache, inspect_cache
from .safe_files import read_regular
from .service import SteamIconFixerService
from .steam_hosts import HostsPlan, apply_confirmed_hosts, inspect_hosts
from .url_shortcut import parse_shortcut_file
from .winhttp_client import OFFICIAL_ICON_HOSTS, fetch_official_icon


@dataclass
class Diagnosis:
    cache: CachePlan
    writable: bool
    hosts: HostsPlan | None
    network: dict[str, bool]
    online: bool
    targets: list[ShortcutEntry] = field(default_factory=list)
    originals: dict[Path, bytes] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def broken(self) -> int:
        return sum(item.needs_fix for item in self.targets)


@dataclass
class Outcome:
    total: int
    online: bool
    host_count: int = 0
    saved: int = 0
    repaired: int = 0
    host_backup: Path | None = None
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    network: dict[str, bool] = field(default_factory=dict)


def _probe_downloads(cache: CachePlan) -> dict[str, bool]:
    # Check actual ICO responses using normal system resolution and certificate checks.
    # Failure to retrieve samples is not proof that the entire network is offline.
    samples = list(cache.identifiers.items())[:2]
    if not samples:
        return {}

    def check(host):
        for appid, key in samples:
            url = f"https://{host}/steamcommunity/public/images/apps/{appid}/{key}.ico"
            try:
                data = fetch_official_icon(url, 4.0)
                if data and is_valid_ico_bytes(data):
                    return True
            except OSError:
                pass
        return False

    with ThreadPoolExecutor(max_workers=len(OFFICIAL_ICON_HOSTS)) as pool:
        return dict(zip(OFFICIAL_ICON_HOSTS, pool.map(check, OFFICIAL_ICON_HOSTS)))


def _tool_icon(path: Path, cache: CachePlan, appid: str) -> bool:
    # Also recognize a shortcut made by a previous copy of the portable application.
    if not (path.name.lower() == f"steamiconfixer_{appid}.ico"
            or re.fullmatch(r"(?:steamiconfixer_original_)?[a-f0-9]{40}\.ico", path.name, re.I)):
        return False
    return (
        path.parent in cache.sources[1:]
        or (path.parent.name.lower() == "icons"
            and path.parent.parent.name.lower() in {"steamiconfixer", "steamiconfixer-data"})
        or (path.parent == cache.directory and (
            path.name.lower() == f"steamiconfixer_{appid}.ico"
            or path.name.lower().startswith("steamiconfixer_original_")
        ))
    )


def diagnose(service: SteamIconFixerService, folders: list[Path], *, recursive: bool, online: bool) -> Diagnosis:
    entries = service.scan_shortcuts(folders, recursive=recursive)
    cache = inspect_cache(service, include_library=False, extra_ids={e.appid for e in entries})
    writable = cache.directory.is_dir() and directory_is_writable(cache.directory)
    plan = Diagnosis(cache, writable, None, {}, online)
    try:
        plan.hosts = inspect_hosts()
    except OSError as exc:
        plan.errors.append(f"hosts · {exc}")
    for entry in entries:
        path = Path(os.path.expandvars(entry.icon_file or ""))
        if not entry.needs_fix and not _tool_icon(path, cache, entry.appid):
            continue
        plan.targets.append(entry)
        key = cache.identifiers.get(entry.appid)
        if not key:
            plan.errors.append(f"{entry.name} · AppID {entry.appid} · clienticon unavailable")
            continue
        if (not entry.needs_fix and path.name.lower() in (f"{key}.ico", f"steamiconfixer_original_{key}.ico")
                and not str(path).startswith(("\\\\", "//"))):
            cache.copies[key] = path
        try:
            original = read_regular(entry.path)
            if original is not None and parse_shortcut_file(entry.path) == entry:
                plan.originals[entry.path] = original
            else:
                plan.errors.append(f"{entry.name} · Shortcut changed")
        except OSError as exc:
            plan.errors.append(f"{entry.name} · {exc}")
    if online:
        plan.network = _probe_downloads(cache)
    return plan


def repair_diagnosis(
    service: SteamIconFixerService, plan: Diagnosis, *, fix_hosts: bool, auto_refresh: bool, progress=None,
) -> Outcome:
    cache = plan.cache
    result = Outcome(len(plan.targets), plan.online, errors=plan.errors.copy(), network=plan.network)
    if not service.steam_path or cache.directory != service.steam_path / "steam" / "games":
        raise FileExistsError("Steam folder changed")
    if plan.hosts and plan.hosts.domains:
        if not fix_hosts:
            result.warnings.append("diag_hosts_skipped")
        else:
            try:
                result.host_backup = apply_confirmed_hosts(plan.hosts)
                result.host_count = len(plan.hosts.domains)
            except PermissionError:
                result.warnings.append("hosts_admin")
            except FileExistsError:
                result.warnings.append("hosts_changed")
            except OSError as exc:
                result.errors.append(f"hosts · {exc}")
            if result.host_backup and plan.online:
                result.network = _probe_downloads(cache)

    if cache.unidentified:
        result.warnings.append("diag_missing_ids")
    if not plan.writable:
        result.warnings.append("diag_read_only")
    elif cache.pending:
        try:
            filled = fill_cache(cache, allow_online=plan.online, auto_refresh=False, progress=progress)
            result.saved = filled.saved
            result.notes.extend(map(str, filled.backups))
            result.errors.extend(filled.errors)
        except OSError as exc:
            result.errors.append(str(exc))
            result.errors.extend(cache.errors)
    if not cache.pending or not plan.writable:
        result.errors.extend(cache.errors)

    required = {appid: cache.directory / f"{key}.ico" for appid, key in cache.identifiers.items()}
    rewrite = []
    for item in plan.targets:
        target = required.get(item.appid)
        if target is None:
            continue
        try:
            if item.path not in plan.originals or read_regular(item.path) != plan.originals[item.path]:
                raise OSError("Shortcut changed")
            if not is_valid_ico_bytes(read_regular(target) or b""):
                raise OSError("Steam ICO unavailable")
            # Filling a missing file may already have repaired the original shortcut.
            current = parse_shortcut_file(item.path)
            if current and not current.needs_fix and Path(os.path.expandvars(current.icon_file or "")) == target:
                result.repaired += 1
            else:
                rewrite.append(item)
        except OSError as exc:
            result.errors.append(f"{item.name} · {exc}")

    if rewrite:
        rows = service.repair_shortcuts(
            rewrite, force=True, allow_online=False, auto_refresh=False, required_icons=required,
            before_write=lambda path: read_regular(path) == plan.originals[path],
        )
        for row in rows:
            item = row.shortcut
            current = parse_shortcut_file(item.path)
            if (row.action == "repaired" and current and not current.needs_fix
                    and current.url == item.url and Path(current.icon_file or "") == required[item.appid]):
                result.repaired += 1
            else:
                result.errors.append(f"{item.name} · {row.message}")
    if auto_refresh:
        ok, reason = service.refresh_cache(deep=False)
        if not ok:
            result.errors.append(reason)
    return result
