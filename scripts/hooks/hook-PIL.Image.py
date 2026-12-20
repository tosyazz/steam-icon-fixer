"""Include Steam icon formats instead of collecting every Pillow plugin."""

# ICO entries may contain either a PNG or a Windows bitmap.
hiddenimports = [
    "PIL.BmpImagePlugin",
    "PIL.IcoImagePlugin",
    "PIL.JpegImagePlugin",
    "PIL.PngImagePlugin",
    "PIL.WebPImagePlugin",
]
