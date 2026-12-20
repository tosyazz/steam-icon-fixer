from pathlib import Path

from PIL import Image

from steam_icon_fixer.icon_converter import is_valid_ico_bytes

ICON = Path(__file__).parents[1] / "src" / "steam_icon_fixer" / "app.ico"


def test_app_icon_ships_all_windows_sizes_as_a_valid_ico():
    data = ICON.read_bytes()

    assert is_valid_ico_bytes(data)
    with Image.open(ICON) as image:
        assert image.format == "ICO"
        assert image.size == (256, 256)
        assert {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)} <= image.ico.sizes()


def test_app_icon_has_transparent_tile_corners():
    with Image.open(ICON) as image:
        pixels = image.convert("RGBA")
        assert pixels.getpixel((0, 0))[3] == 0
        assert pixels.getpixel((255, 255))[3] == 0
        assert pixels.getpixel((128, 128))[3] == 255


def test_app_icon_has_prohibition_sign_and_shortcut_arrow():
    with Image.open(ICON) as image:
        pixels = image.convert("RGB")
        # Top of the red prohibition ring.
        red, green, blue = pixels.getpixel((157, 106))
        assert red > 220 and green < 130 and blue < 140
        # Blue shortcut badge at lower-left with a white arrow inside.
        red, green, blue = pixels.getpixel((25, 215))
        assert blue > 180 and red < 80
        assert min(pixels.getpixel((70, 200))) > 235
        # Pale blue folded corner at the top-right of the blank page.
        red, green, blue = pixels.getpixel((160, 50))
        assert blue > red and 190 < blue < 255
