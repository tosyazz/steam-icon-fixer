"""Tests for pure-Python PE icon extraction and game executable ranking."""

import struct
from io import BytesIO
from pathlib import Path

from PIL import Image

from steam_icon_fixer.icon_converter import is_valid_ico_bytes
from steam_icon_fixer.pe_icon import extract_ico_from_pe, find_game_executables


def _make_png_bytes(size: int = 64) -> bytes:
    img = Image.new("RGBA", (size, size), (220, 60, 60, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _build_minimal_pe64_with_icon(png_bytes: bytes) -> bytes:
    """Synthesize a valid minimal PE32+ executable with a .rsrc section containing 1 PNG icon."""
    rsrc_rva = 0x1000
    rsrc_raw_ptr = 0x200

    # Construct .rsrc tree:
    # Root dir (2 ID entries: RT_ICON=3, RT_GROUP_ICON=14) at off 0x00 (size 16 + 16 = 32)
    # Type3 dir (1 ID entry: id=1) at off 0x20 (size 24)
    # Type14 dir (1 ID entry: id=101) at off 0x38 (size 24)
    # Name dir for icon 1 (1 lang entry: 1033) at off 0x50 (size 24)
    # Name dir for group 101 (1 lang entry: 1033) at off 0x68 (size 24)
    # DataEntry for icon 1 at off 0x80 (size 16)
    # DataEntry for group 101 at off 0x90 (size 16)
    # Group blob at off 0xA0 (size 6 + 14 = 20)
    # PNG payload at off 0xC0

    grp_blob = struct.pack("<HHH", 0, 1, 1) + struct.pack(
        "<BBBBHHIH", 64, 64, 0, 0, 1, 32, len(png_bytes), 1
    )

    rsrc = bytearray(0xC0 + len(png_bytes))

    def put_dir(off: int, entries: list[tuple[int, int]]) -> None:
        struct.pack_into("<IIHHHH", rsrc, off, 0, 0, 0, 0, 0, len(entries))
        for idx, (entry_id, child) in enumerate(entries):
            struct.pack_into("<II", rsrc, off + 16 + idx * 8, entry_id, child)

    SUB = 0x80000000
    put_dir(0x00, [(3, SUB | 0x20), (14, SUB | 0x38)])
    put_dir(0x20, [(1, SUB | 0x50)])
    put_dir(0x38, [(101, SUB | 0x68)])
    put_dir(0x50, [(1033, 0x80)])
    put_dir(0x68, [(1033, 0x90)])

    # IMAGE_RESOURCE_DATA_ENTRY (OffsetToData RVA, Size, CodePage, Reserved)
    struct.pack_into("<IIII", rsrc, 0x80, rsrc_rva + 0xC0, len(png_bytes), 0, 0)
    struct.pack_into("<IIII", rsrc, 0x90, rsrc_rva + 0xA0, len(grp_blob), 0, 0)

    rsrc[0xA0 : 0xA0 + len(grp_blob)] = grp_blob
    rsrc[0xC0 : 0xC0 + len(png_bytes)] = png_bytes

    # DOS header + PE headers inside first 0x200 bytes
    headers = bytearray(rsrc_raw_ptr)
    headers[0:2] = b"MZ"
    e_lfanew = 0x80
    struct.pack_into("<I", headers, 0x3C, e_lfanew)
    headers[e_lfanew : e_lfanew + 4] = b"PE\x00\x00"

    coff = e_lfanew + 4
    size_opt = 0xF0  # Standard PE32+ optional header with 16 data directories
    struct.pack_into("<HHIIIHH", headers, coff, 0x8664, 1, 0, 0, 0, size_opt, 0x22)

    opt = coff + 20
    struct.pack_into("<H", headers, opt, 0x20B)  # PE32+
    struct.pack_into("<I", headers, opt + 108, 16)  # NumberOfRvaAndSizes
    # DataDirectory[2] = Resource Table
    struct.pack_into("<II", headers, opt + 112 + 2 * 8, rsrc_rva, len(rsrc))

    sec = opt + size_opt
    headers[sec : sec + 8] = b".rsrc\x00\x00\x00"
    struct.pack_into("<IIII", headers, sec + 8, len(rsrc), rsrc_rva, len(rsrc), rsrc_raw_ptr)

    return bytes(headers) + bytes(rsrc)


def test_extract_ico_from_synthetic_pe64(tmp_path: Path) -> None:
    exe_path = tmp_path / "MyGame.exe"
    exe_path.write_bytes(_build_minimal_pe64_with_icon(_make_png_bytes(64)))

    out_ico = tmp_path / "extracted.ico"
    assert extract_ico_from_pe(exe_path, out_ico) is True
    assert out_ico.is_file()
    assert is_valid_ico_bytes(out_ico.read_bytes()) is True


def test_find_game_executables_ranking(tmp_path: Path) -> None:
    game_dir = tmp_path / "Hollow Knight"
    (game_dir / "bin").mkdir(parents=True)
    (game_dir / "_CommonRedist").mkdir(parents=True)

    (game_dir / "UnityCrashHandler64.exe").write_bytes(b"MZ" + b"\x00" * 100)
    (game_dir / "unins000.exe").write_bytes(b"MZ" + b"\x00" * 100)
    (game_dir / "_CommonRedist" / "vcredist_x64.exe").write_bytes(b"MZ" + b"\x00" * 100)
    (game_dir / "HollowKnightLauncher.exe").write_bytes(b"MZ" + b"\x00" * 200)
    main_exe = game_dir / "hollow_knight.exe"
    main_exe.write_bytes(b"MZ" + b"\x00" * 5000)

    ranked = find_game_executables(game_dir, "Hollow Knight")
    assert ranked[0] == main_exe
    names = [p.name for p in ranked]
    assert "UnityCrashHandler64.exe" not in names
    assert "unins000.exe" not in names
    assert "vcredist_x64.exe" not in names


def test_pe_extraction_does_not_read_entire_binary(tmp_path, monkeypatch):
    from steam_icon_fixer.pe_icon import extract_ico_bytes_from_pe

    exe = tmp_path / "large.exe"
    exe.write_bytes(_build_minimal_pe64_with_icon(_make_png_bytes()))
    with exe.open("ab") as fh:
        fh.truncate(8 * 1024 * 1024)

    def unexpected_read(path):
        raise AssertionError(f"whole-file read of {path}")

    monkeypatch.setattr(Path, "read_bytes", unexpected_read)
    assert is_valid_ico_bytes(extract_ico_bytes_from_pe(exe))
    exe.write_bytes(b"")
    assert extract_ico_bytes_from_pe(exe) is None
    # PE32+ optional header truncated before NumberOfRvaAndSizes.
    malformed = bytearray(_build_minimal_pe64_with_icon(_make_png_bytes())[:0x98 + 96])
    struct.pack_into("<H", malformed, 0x80 + 4 + 16, 96)
    exe.write_bytes(malformed)
    assert extract_ico_bytes_from_pe(exe) is None
