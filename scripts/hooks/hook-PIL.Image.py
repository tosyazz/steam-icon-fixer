"""Include only the Pillow plugins needed to display official Steam ICO files.

ICO entries may contain either a PNG or a Windows bitmap, so BmpImagePlugin and
PngImagePlugin stay next to IcoImagePlugin.  Other format plugins are excluded
in scripts/build_exe.py (see _EXCLUDED_MODULES).
"""

hiddenimports = [
    "PIL.BmpImagePlugin",
    "PIL.IcoImagePlugin",
    "PIL.PngImagePlugin",
]
