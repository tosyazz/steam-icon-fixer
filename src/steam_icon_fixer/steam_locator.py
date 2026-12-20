"""Steam installation discovery, library folders, and installed games."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .models import SteamGame
from .vdf_parser import VDFParseError, get_ci, parse_vdf_file

# Known Steam redistributables & runtime AppIDs (non-game tools)
KNOWN_TOOL_APPIDS = {
    "228980",  # Steamworks Common Redistributables
    "1070560",  # Steam Linux Runtime
    "1391110",  # Steam Linux Runtime - Soldier
    "1628350",  # Steam Linux Runtime - Sniper
    "1493710",  # Proton Experimental
    "1887720",  # Proton 7.0
    "2348590",  # Proton 8.0
    "2805730",  # Proton 9.0
    "2180100",  # Proton Hotfix
    "250820",  # SteamVR
}

_TOOL_NAME_MARKERS = (
    "steamworks common redistributables",
    "steam linux runtime",
    "dedicated server",
    "proton ",
)

_COMMON_STEAM_PATHS = (
    r"C:\Program Files (x86)\Steam",
    r"C:\Program Files\Steam",
    r"D:\Steam",
    r"D:\Program Files (x86)\Steam",
    r"D:\Program Files\Steam",
    r"E:\Steam",
    r"F:\Steam",
)


def _query_windows_registry_steam_paths() -> list[Path]:
    if sys.platform != "win32":
        return []
    try:
        import winreg
    except ImportError:
        return []

    candidates: list[Path] = []
    registry_targets = [
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamExe"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ]

    for root, subkey, value_name in registry_targets:
        try:
            with winreg.OpenKey(root, subkey) as key:
                value, _ = winreg.QueryValueEx(key, value_name)
                if isinstance(value, str) and value.strip():
                    p = Path(value.strip())
                    if value_name == "SteamExe":
                        p = p.parent
                    candidates.append(p)
        except OSError:
            continue
    return candidates


def is_valid_steam_dir(path: Path) -> bool:
    """Check whether a directory looks like a valid Steam installation root."""
    if not path.is_dir():
        return False
    return (
        (path / "steamapps").is_dir()
        or (path / "steam.exe").is_file()
        or (path / "steam" / "games").is_dir()
    )


def find_steam_path(override: Path | str | None = None) -> Path | None:
    """Locate the Steam installation directory."""
    if override is not None:
        p = Path(override).expanduser()
        if p.exists():
            return p

    env_override = os.environ.get("STEAM_PATH")
    if env_override:
        p = Path(env_override).expanduser()
        if is_valid_steam_dir(p):
            return p

    for candidate in _query_windows_registry_steam_paths():
        if is_valid_steam_dir(candidate):
            return candidate

    for raw in _COMMON_STEAM_PATHS:
        candidate = Path(raw)
        if is_valid_steam_dir(candidate):
            return candidate

    return None


def _normalize_path_key(path: Path) -> str:
    try:
        resolved = str(path.resolve())
    except OSError:
        resolved = str(path)
    return os.path.normcase(os.path.normpath(resolved))


def get_library_folders(steam_path: Path | None) -> list[Path]:
    """Return all Steam library root folders by reading libraryfolders.vdf."""
    if steam_path is None or not steam_path.exists():
        return []

    libraries: list[Path] = []
    seen: set[str] = set()

    def add_lib(p: Path) -> None:
        key = _normalize_path_key(p)
        if key not in seen and p.is_dir():
            seen.add(key)
            libraries.append(p)

    add_lib(steam_path)

    for vdf_rel in (Path("steamapps") / "libraryfolders.vdf", Path("config") / "libraryfolders.vdf"):
        vdf_path = steam_path / vdf_rel
        if not vdf_path.is_file():
            continue
        try:
            data = parse_vdf_file(vdf_path)
        except (OSError, VDFParseError):
            continue

        root = get_ci(data, "libraryfolders") or get_ci(data, "LibraryFolders") or data
        if not isinstance(root, dict):
            continue

        for key, value in root.items():
            if not str(key).isdigit():
                continue
            if isinstance(value, str):
                add_lib(Path(value))
            elif isinstance(value, dict):
                lib_path_str = get_ci(value, "path")
                if isinstance(lib_path_str, str) and lib_path_str.strip():
                    add_lib(Path(lib_path_str.strip()))

    return libraries


def _is_likely_tool(appid: str, name: str) -> bool:
    if appid in KNOWN_TOOL_APPIDS:
        return True
    lower = name.lower()
    return any(marker in lower for marker in _TOOL_NAME_MARKERS)


def discover_installed_games(
    steam_path: Path | None,
    *,
    include_tools: bool = False,
) -> dict[str, SteamGame]:
    """Scan all Steam libraries for installed games via appmanifest_*.acf."""
    games: dict[str, SteamGame] = {}
    for lib_path in get_library_folders(steam_path):
        steamapps_dir = lib_path / "steamapps"
        if not steamapps_dir.is_dir():
            continue

        for acf_path in sorted(steamapps_dir.glob("appmanifest_*.acf")):
            try:
                data = parse_vdf_file(acf_path)
            except (OSError, VDFParseError):
                continue

            app_state = get_ci(data, "AppState")
            if not isinstance(app_state, dict):
                continue

            appid = str(get_ci(app_state, "appid", "")).strip()
            name = str(get_ci(app_state, "name", "")).strip()
            install_dir = str(get_ci(app_state, "installdir", "")).strip()
            raw_flags = str(get_ci(app_state, "StateFlags", "0")).strip()
            try:
                state_flags = int(raw_flags)
            except ValueError:
                state_flags = 0

            if not appid or not name:
                continue

            is_tool = _is_likely_tool(appid, name)
            if is_tool and not include_tools:
                continue

            games[appid] = SteamGame(
                appid=appid,
                name=name,
                install_dir=install_dir,
                library_path=lib_path,
                state_flags=state_flags,
                is_tool=is_tool,
            )

    return games
