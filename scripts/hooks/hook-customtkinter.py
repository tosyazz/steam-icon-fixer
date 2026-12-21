"""Collect just the resources used by the Windows UI."""

from PyInstaller.utils.hooks import collect_data_files

# The app uses a Windows system font. Keep the glyph font for rounded controls.
datas = collect_data_files("customtkinter", includes=[
    "assets/themes/blue.json",
    "assets/fonts/CustomTkinter_shapes_font.otf",
    "assets/icons/CustomTkinter_icon_Windows.ico",
])
