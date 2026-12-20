"""Pure-Python Windows PE (.exe / .dll) RT_GROUP_ICON extractor & game executable finder."""

from __future__ import annotations

import mmap
import os
import re
import struct
from pathlib import Path

from .icon_converter import is_valid_ico_bytes

RT_ICON = 3
RT_GROUP_ICON = 14

_EXCLUDED_EXE_PATTERNS = (
    "unins",
    "uninst",
    "setup",
    "install",
    "redist",
    "vcredist",
    "vc_redist",
    "dxsetup",
    "directx",
    "dotnet",
    "crash",
    "bugreport",
    "report",
    "unitycrashhandler",
    "ue4prereq",
    "ueprereq",
    "easyanticheat",
    "battleye",
    "anticheat",
    "updater",
    "patcher",
    "helper",
    "cefprocess",
    "webhelper",
    "subprocess",
    "dedicatedserver",
    "server",
    "benchmark",
    "config",
    "settings",
)


class _PEParser:
    """Minimal read-only PE32 / PE32+ resource section parser."""

    def __init__(self, data: bytes | mmap.mmap) -> None:
        self.data = data
        self.sections: list[tuple[int, int, int, int]] = []  # (vaddr, vsize, raw_ptr, raw_size)
        self.res_rva = 0
        self.res_size = 0
        self.res_file_offset = 0

    def parse_headers(self) -> bool:
        data = self.data
        if len(data) < 0x40 or data[:2] != b"MZ":
            return False

        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        if e_lfanew + 24 > len(data) or data[e_lfanew : e_lfanew + 4] != b"PE\x00\x00":
            return False

        coff = e_lfanew + 4
        num_sections = struct.unpack_from("<H", data, coff + 2)[0]
        size_opt = struct.unpack_from("<H", data, coff + 16)[0]
        opt = coff + 20
        if opt + size_opt > len(data) or size_opt < 96:
            return False

        magic = struct.unpack_from("<H", data, opt)[0]
        if magic == 0x10B:  # PE32
            dd_offset = opt + 96
            num_dd = struct.unpack_from("<I", data, opt + 92)[0]
        elif magic == 0x20B and size_opt >= 112:  # PE32+
            dd_offset = opt + 112
            num_dd = struct.unpack_from("<I", data, opt + 108)[0]
        else:
            return False

        if num_dd <= 2 or dd_offset + 3 * 8 > opt + size_opt:
            return False

        self.res_rva, self.res_size = struct.unpack_from("<II", data, dd_offset + 2 * 8)
        if self.res_rva == 0 or self.res_size == 0:
            return False

        sec_start = opt + size_opt
        for i in range(num_sections):
            pos = sec_start + i * 40
            if pos + 40 > len(data):
                break
            vsize, vaddr, raw_size, raw_ptr = struct.unpack_from("<IIII", data, pos + 8)
            self.sections.append((vaddr, vsize, raw_ptr, raw_size))

        res_off = self.rva_to_offset(self.res_rva)
        if res_off is None:
            return False
        self.res_file_offset = res_off
        return True

    def rva_to_offset(self, rva: int) -> int | None:
        for vaddr, vsize, raw_ptr, raw_size in self.sections:
            span = max(vsize, raw_size)
            if vaddr <= rva < vaddr + span:
                off = raw_ptr + (rva - vaddr)
                if 0 <= off < len(self.data):
                    return off
        return None

    def _read_dir_entries(self, rel_offset: int) -> list[tuple[int, bool, int]]:
        """Return list of (id_or_name, is_subdir, child_rel_offset)."""
        base = self.res_file_offset + rel_offset
        if base + 16 > len(self.data):
            return []
        num_named, num_id = struct.unpack_from("<HH", self.data, base + 12)
        total = num_named + num_id
        entries: list[tuple[int, bool, int]] = []
        pos = base + 16
        for _ in range(total):
            if pos + 8 > len(self.data):
                break
            name_or_id, data_or_sub = struct.unpack_from("<II", self.data, pos)
            pos += 8
            is_sub = bool(data_or_sub & 0x80000000)
            child_off = data_or_sub & 0x7FFFFFFF
            entries.append((name_or_id, is_sub, child_off))
        return entries

    def _read_data_leaf(self, rel_offset: int) -> bytes | None:
        pos = self.res_file_offset + rel_offset
        if pos + 16 > len(self.data):
            return None
        data_rva, data_size = struct.unpack_from("<II", self.data, pos)
        file_off = self.rva_to_offset(data_rva)
        if file_off is None or file_off + data_size > len(self.data):
            return None
        return self.data[file_off : file_off + data_size]

    def _collect_resources_of_type(self, target_type: int) -> list[tuple[int, bytes]]:
        results: list[tuple[int, bytes]] = []
        for res_type, is_sub, type_off in self._read_dir_entries(0):
            if not is_sub or res_type != target_type:
                continue
            for res_id, is_sub2, name_off in self._read_dir_entries(type_off):
                if not is_sub2:
                    continue
                for _, is_sub3, lang_off in self._read_dir_entries(name_off):
                    if is_sub3:
                        continue
                    blob = self._read_data_leaf(lang_off)
                    if blob:
                        results.append((res_id, blob))
                        break  # first language per resource ID
        return results

    def extract_best_ico(self) -> bytes | None:
        if not self.parse_headers():
            return None

        icons_by_id: dict[int, bytes] = {}
        for icon_id, blob in self._collect_resources_of_type(RT_ICON):
            icons_by_id[icon_id] = blob

        if not icons_by_id:
            return None

        groups = self._collect_resources_of_type(RT_GROUP_ICON)
        best_ico: bytes | None = None
        best_score = -1

        for _, group_blob in groups:
            if len(group_blob) < 6:
                continue
            reserved, res_type, count = struct.unpack_from("<HHH", group_blob, 0)
            if reserved != 0 or res_type != 1 or not 1 <= count <= 256:
                continue

            entries: list[tuple[int, int, int, int, int, int, bytes]] = []
            max_dim = 0
            for idx in range(count):
                off = 6 + idx * 14
                if off + 14 > len(group_blob):
                    break
                b_w, b_h, b_cc, b_res, planes, bpp, _, icon_id = struct.unpack_from(
                    "<BBBBHHIH", group_blob, off
                )
                img = icons_by_id.get(icon_id)
                if not img:
                    continue
                dim = 256 if (b_w == 0 or b_h == 0) else max(b_w, b_h)
                max_dim = max(max_dim, dim)
                entries.append((b_w, b_h, b_cc, b_res, planes, bpp, img))

            if not entries:
                continue

            # Assemble standalone ICO binary
            header = struct.pack("<HHH", 0, 1, len(entries))
            dir_chunks: list[bytes] = []
            img_chunks: list[bytes] = []
            offset = 6 + len(entries) * 16
            for b_w, b_h, b_cc, b_res, planes, bpp, img in entries:
                dir_chunks.append(
                    struct.pack("<BBBBHHII", b_w, b_h, b_cc, b_res, planes, bpp, len(img), offset)
                )
                img_chunks.append(img)
                offset += len(img)

            candidate = header + b"".join(dir_chunks) + b"".join(img_chunks)
            if not is_valid_ico_bytes(candidate):
                continue

            # Prefer the first/primary group unless another has substantially better resolution
            score = max_dim * 100 + len(entries)
            if best_ico is None or score > best_score:
                best_ico = candidate
                best_score = score

        return best_ico


def extract_ico_bytes_from_pe(pe_path: Path) -> bytes | None:
    """Extract the highest-quality multi-resolution .ico bytes from a Windows .exe/.dll."""
    try:
        # Touch only headers and icon resource pages, even for multi-GB game binaries.
        with pe_path.open("rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return _PEParser(data).extract_best_ico()
    except (OSError, ValueError, OverflowError):
        return None


def extract_ico_from_pe(pe_path: Path, output_path: Path | None) -> bool:
    """Extract icon from a PE executable and write it to output_path."""
    ico_bytes = extract_ico_bytes_from_pe(pe_path)
    if not ico_bytes:
        return False
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(ico_bytes)
    return True


def _normalize_tokens(text: str) -> set[str]:
    return {tok for tok in re.split(r"[^a-z0-9]+", text.lower()) if len(tok) >= 2}


def find_game_executables(game_dir: Path, game_name: str = "", max_depth: int = 3) -> list[Path]:
    """Find and rank candidate main game executables inside a Steam game folder."""
    if not game_dir.is_dir():
        return []

    name_tokens = _normalize_tokens(game_name) | _normalize_tokens(game_dir.name)
    scored: list[tuple[float, Path]] = []

    def walk(current: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            with os.scandir(current) as entries:
                items = list(entries)
        except OSError:
            return

        for entry in items:
            try:
                directory = entry.is_dir(follow_symlinks=False)
                if not directory and not (entry.name.lower().endswith(".exe") and entry.is_file()):
                    continue
            except OSError:
                continue
            if directory:
                if depth == max_depth or entry.name.lower() in (
                    "_commonredist", "redist", "directx", "vcredist", "__pycache__"
                ):
                    continue
                walk(Path(entry.path), depth + 1)
            else:
                path = Path(entry.path)
                stem = path.stem.lower()
                if any(pat in stem for pat in _EXCLUDED_EXE_PATTERNS):
                    continue

                score = 0.0
                # Prefer executables closer to the game root
                score += max(0, (max_depth - depth)) * 20.0

                # Reward token overlap with game name / install folder
                exe_tokens = _normalize_tokens(stem)
                overlap = len(exe_tokens & name_tokens)
                score += overlap * 35.0
                if stem == game_dir.name.lower().replace(" ", ""):
                    score += 40.0

                # Penalize launchers slightly when a real game binary is next to it, but keep them eligible
                if "launcher" in stem:
                    score -= 10.0

                # Mild size preference (real game binaries are usually larger than tiny stubs)
                try:
                    size_mb = entry.stat().st_size / (1024 * 1024)
                    score += min(size_mb, 30.0)
                except OSError:
                    pass

                scored.append((score, path))

    walk(game_dir, 0)
    scored.sort(key=lambda item: item[0], reverse=True)
    return [path for _, path in scored]
