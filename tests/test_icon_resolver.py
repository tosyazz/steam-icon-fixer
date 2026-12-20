"""Tests for the 4-tier IconResolver fallback pipeline."""

import json
from io import BytesIO
from pathlib import Path

from PIL import Image

from steam_icon_fixer.icon_converter import is_valid_ico_bytes
from steam_icon_fixer.icon_resolver import IconResolver
from steam_icon_fixer.models import IconSource, SteamGame
from tests.test_pe_icon import _build_minimal_pe64_with_icon, _make_png_bytes


def _make_jpg_bytes(size: tuple[int, int] = (64, 64)) -> bytes:
    img = Image.new("RGB", size, (40, 120, 220))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _make_ico_bytes() -> bytes:
    img = Image.new("RGBA", (32, 32), (80, 200, 120, 255))
    buf = BytesIO()
    img.save(buf, format="ICO", sizes=[(32, 32)])
    return buf.getvalue()


def test_tier1_local_steam_games_cache(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    h = "a" * 40
    ico_path = steam / "steam" / "games" / f"{h}.ico"
    ico_path.parent.mkdir(parents=True)
    ico_path.write_bytes(_make_ico_bytes())

    resolver = IconResolver(steam, allow_online=False, allow_exe_fallback=False)
    resolved, idx, source = resolver.resolve("730", expected_hash=h)
    assert resolved == ico_path
    assert idx == 0
    assert source == IconSource.STEAM_GAMES_CACHE


def test_tier2_library_cache_flat_and_nested(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    # Flat layout
    flat_img = steam / "appcache" / "librarycache" / "730_icon.jpg"
    flat_img.parent.mkdir(parents=True)
    flat_img.write_bytes(_make_jpg_bytes((64, 64)))

    # Modern nested layout
    nested_dir = steam / "appcache" / "librarycache" / "1145360"
    nested_dir.mkdir(parents=True)
    (nested_dir / f"{'b' * 40}.jpg").write_bytes(_make_jpg_bytes((128, 128)))

    resolver = IconResolver(steam, allow_online=False, allow_exe_fallback=False)
    out1, _, src1 = resolver.resolve("730")
    assert out1 is not None and out1.is_file()
    assert src1 == IconSource.LIBRARY_CACHE
    assert is_valid_ico_bytes(out1.read_bytes())

    out2, _, src2 = resolver.resolve("1145360")
    assert out2 is not None and out2.is_file()
    assert src2 == IconSource.LIBRARY_CACHE
    assert is_valid_ico_bytes(out2.read_bytes())


def test_tier3_steam_cdn_community_and_store_fallback(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    steam.mkdir()
    discovered_hash = "c" * 40
    valid_ico = _make_ico_bytes()
    header_jpg = _make_jpg_bytes((460, 215))

    def fake_fetch(url: str, _timeout: float) -> bytes | None:
        if "steamcommunity.com/app/570" in url:
            html = (
                f'<div class="apphub_AppIcon">'
                f'<img src="https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/570/{discovered_hash}.jpg">'
                f"</div>"
            )
            return html.encode("utf-8")
        if f"/570/{discovered_hash}.ico" in url:
            return valid_ico
        if "store.steampowered.com/api/appdetails?appids=999" in url:
            return json.dumps(
                {"999": {"success": True, "data": {"header_image": "https://cdn.example/999_header.jpg"}}}
            ).encode("utf-8")
        if url == "https://cdn.example/999_header.jpg":
            return header_jpg
        return None

    resolver = IconResolver(steam, allow_online=True, allow_exe_fallback=False, fetcher=fake_fetch)

    out_570, _, src_570 = resolver.resolve("570")
    assert out_570 is not None and src_570 == IconSource.STEAM_CDN
    assert is_valid_ico_bytes(out_570.read_bytes())

    out_999, _, src_999 = resolver.resolve("999")
    assert out_999 is not None and src_999 == IconSource.STEAM_CDN
    assert is_valid_ico_bytes(out_999.read_bytes())


def test_tier4_game_exe_extraction_fallback(tmp_path: Path) -> None:
    steam = tmp_path / "Steam"
    game_dir = steam / "steamapps" / "common" / "SpaceGame"
    game_dir.mkdir(parents=True)
    exe_path = game_dir / "SpaceGame.exe"
    exe_path.write_bytes(_build_minimal_pe64_with_icon(_make_png_bytes(64)))

    game = SteamGame(
        appid="424242",
        name="SpaceGame",
        install_dir="SpaceGame",
        library_path=steam,
    )
    resolver = IconResolver(steam, allow_online=False, allow_exe_fallback=True)
    out, _, src = resolver.resolve("424242", game=game)
    assert out is not None and out.is_file()
    assert src == IconSource.GAME_EXE_EXTRACTED
    assert is_valid_ico_bytes(out.read_bytes())
