"""Small original application mark, rendered to PNG/ICO using the standard library."""
from functools import lru_cache
import math
from pathlib import Path
import struct
import zlib


def pixel(x, y):
    def rounded(x1, y1, x2, y2, r):
        return math.hypot(max(x1 + r - x, 0, x - x2 + r),
                          max(y1 + r - y, 0, y - y2 + r)) <= r

    if not rounded(0.5, 0.5, 63.5, 63.5, 15):
        return (0, 0, 0, 0)
    bg = (int(41 - y * .28), int(135 - y * .8), int(245 - y * .3), 255)
    white = (255, 255, 255, 255)
    if rounded(13, 18, 44, 50, 6):
        if not rounded(17.5, 22.5, 39.5, 45.5, 2):
            if x < 31 or y > 31:
                return white
        elif y > 32 + abs(x - 26) and x < 35:
            return (164, 224, 255, 255)
        elif (x - 24) ** 2 + (y - 29.5) ** 2 < 10:
            return white
    if (abs(x - 43) ** .62 + abs(y - 19) ** .62) < 12 ** .62:
        return white
    return bg


@lru_cache(maxsize=12)
def png(size):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            samples = [pixel((x + i) * 64 / size, (y + j) * 64 / size)
                       for i in (.25, .75) for j in (.25, .75)]
            rows.extend(sum(channel) // 4 for channel in zip(*samples))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def ico(sizes=(16, 24, 32, 48, 64, 128)):
    entries = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    body = bytearray()
    for size in sizes:
        image = png(size)
        entries.extend(struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(image),
                                   6 + 16 * len(sizes) + len(body)))
        body.extend(image)
    return entries + body


if __name__ == "__main__":
    Path("build").mkdir(exist_ok=True)
    Path("build/SteamIconFixer.ico").write_bytes(ico())
