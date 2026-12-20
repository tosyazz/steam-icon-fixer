"""Read Steam library titles and icon identifiers from the local AppInfo cache without network requests."""

from __future__ import annotations

import mmap
import re
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path

from .i18n import detect_system_language


def client_language() -> str:
    """Steam's UI language is independent of the game's install language and our UI."""
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                value, _ = winreg.QueryValueEx(key, "Language")
                if isinstance(value, str) and value.strip():
                    return value.strip().lower()
        except (ImportError, OSError):
            pass
    return "schinese" if detect_system_language() == "zh" else "english"


def _shard(appid: int) -> int:
    """Low byte of Steam's 32-bit MurmurHash3 finalizer."""
    n = ((appid ^ (appid >> 16)) * 0x85EBCA6B) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 0xC2B2AE35) & 0xFFFFFFFF
    return (n ^ (n >> 16)) & 255


@dataclass(frozen=True, slots=True)
class AppInfo:
    title: str = ""
    clienticon: str | None = None
    icon: str | None = None


def _common(blob: bytes, keys: list[bytes], language: bytes) -> AppInfo:
    """Read only appinfo/common, ignoring localized strings in unrelated sections."""
    pos = 0
    path: list[bytes] = []
    default = localized = b""
    icons = {}
    while pos < len(blob):
        kind = blob[pos]
        pos += 1
        if kind == 8:
            if not path or path == [b"appinfo", b"common"]:
                break
            path.pop()
            continue
        key = keys[struct.unpack_from("<I", blob, pos)[0]]
        pos += 4
        if kind == 0:
            if len(path) >= 64:
                break
            path.append(key)
        elif kind == 1:
            end = blob.index(b"\0", pos)
            if path == [b"appinfo", b"common"]:
                if key == b"name":
                    default = blob[pos:end]
                elif key in (b"clienticon", b"icon") and re.fullmatch(rb"[0-9a-fA-F]{40}", blob[pos:end]):
                    icons[key] = blob[pos:end].decode("ascii").lower()
            elif path == [b"appinfo", b"common", b"name_localized"] and key == language:
                localized = blob[pos:end].strip()
            pos = end + 1
        elif kind in (2, 3, 4, 6):
            pos += 4
        elif kind in (7, 10):
            pos += 8
        else:
            break
    title = (localized or default).decode("utf-8").strip()
    return AppInfo(title, icons.get(b"clienticon"), icons.get(b"icon"))


def _records(data: mmap.mmap, wanted: set[int]):
    """Yield only requested apps. AppInfo layout: https://github.com/xPaw/SteamAppInfo"""
    magic = struct.unpack_from("<I", data)[0]
    if magic == 0x0756442A:  # v42: shard header, variable index, key table, app data
        count, index_len, key_count, table_len, payload_len, checksum = struct.unpack_from("<6I", data, 16)
        pos = len(data) - index_len - table_len - payload_len
        if pos not in (40, 44) or count > index_len // 16:
            return
        table = pos + index_len
        payload = table + table_len
        if zlib.crc32(data[pos:payload]) != checksum:
            return
        keys = data[table:payload].split(b"\0")
        if len(keys) != key_count + 1:
            return
        for _ in range(count):
            if pos + 16 > table:
                return
            appid, offset, size, summary = struct.unpack_from("<4I", data, pos)
            pos += 16 + summary
            if pos > table:
                return
            if appid in wanted and 20 < size <= 16 * 1024 * 1024 and offset + size <= payload_len:
                start = payload + offset
                yield appid, keys, data[start + 20:start + size]
    elif magic == 0x07564429:  # v41: shared key table at end of appinfo.vdf
        table = struct.unpack_from("<Q", data, 8)[0]
        if not 16 <= table <= len(data) - 4:
            return
        key_count = struct.unpack_from("<I", data, table)[0]
        keys = data[table + 4:].split(b"\0")
        if len(keys) != key_count + 1:
            return
        pos = 16
        while pos + 8 <= table:
            appid, size = struct.unpack_from("<II", data, pos)
            if not appid or size < 60 or pos + 8 + size > table:
                return
            if appid in wanted and size <= 16 * 1024 * 1024:
                yield appid, keys, data[pos + 68:pos + 8 + size]
            pos += 8 + size


def library_info(steam: Path, appids: set[str]) -> dict[str, AppInfo]:
    """Read relevant shards once per discovery; missing/busy caches keep manifest names."""
    wanted = {int(a) for a in appids if a.isascii() and a.isdigit() and len(a) <= 10}
    if not wanted:
        return {}
    cache = steam / "appcache"
    language = client_language().encode("utf-8")
    paths = []
    if (cache / "appinfo").is_dir():
        paths.extend(cache / "appinfo" / f"appinfo_{i:02x}.vdf" for i in {_shard(a) for a in wanted})
    paths.append(cache / "appinfo.vdf")
    result = {}
    for path in paths:
        if not wanted:
            break
        try:
            with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for appid, keys, blob in _records(data, wanted):
                    try:
                        info = _common(blob, keys, language)
                    except (ValueError, IndexError, struct.error):
                        continue
                    if info.title or info.clienticon or info.icon:
                        result[str(appid)] = info
                        wanted.discard(appid)
        except (OSError, ValueError, OverflowError, struct.error):
            continue
    return result


def library_titles(steam: Path, appids: set[str]) -> dict[str, str]:
    return {a: info.title for a, info in library_info(steam, appids).items() if info.title}
