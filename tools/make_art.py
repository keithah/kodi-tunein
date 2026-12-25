"""Draw the addon's icon and fanart: a teal play mark between radio waves, on navy.

    python3 tools/make_art.py

The icon needs only the standard library. The fanart is a JPEG if Pillow is
installed; otherwise a PNG is written (then point addon.xml at fanart.png).
"""
import math
import struct
import zlib
from pathlib import Path

RESOURCES = Path(__file__).resolve().parent.parent / "plugin.audio.tuneinradio" / "resources"
NAVY = (0x0B, 0x1B, 0x2B)
TEAL = (0x14, 0xD8, 0xCC)

# The mark, in units where the outer wave has radius 1.
TRIANGLE = ((-0.20, -0.30), (0.33, 0.0), (-0.20, 0.30))
ROUNDING = 0.06
WAVES = ((0.66, 1.0), (1.0, 0.55))  # (radius, strength)
STROKE = 0.065  # half the width of a wave
SPREAD = math.radians(46)  # how far each wave reaches above and below the middle


def _triangle(x, y):
    """Signed distance to the triangle: negative inside."""
    nearest, inside = float("inf"), True
    for (ax, ay), (bx, by) in zip(TRIANGLE, TRIANGLE[1:] + TRIANGLE[:1]):
        ex, ey, px, py = bx - ax, by - ay, x - ax, y - ay
        t = max(0.0, min(1.0, (px * ex + py * ey) / (ex * ex + ey * ey)))
        nearest = min(nearest, math.hypot(px - ex * t, py - ey * t))
        inside = inside and ex * py - ey * px > 0
    return -nearest if inside else nearest


def _wave(x, y, radius):
    """Distance to an arc on both sides, with round ends."""
    x, y = abs(x), abs(y)
    if math.atan2(y, x) <= SPREAD:
        return abs(math.hypot(x, y) - radius)
    return math.hypot(x - radius * math.cos(SPREAD), y - radius * math.sin(SPREAD))


def _strength(x, y, pixel):
    """How much teal belongs at (x, y), anti-aliased over one pixel."""
    def cover(distance):
        return max(0.0, min(1.0, 0.5 - distance / pixel))

    value = cover(_triangle(x, y) - ROUNDING)
    for radius, strength in WAVES:
        value = max(value, strength * cover(_wave(x, y, radius) - STROKE))
    return value


def render(width, height, centre_x, centre_y, scale):
    """RGB rows of the mark with its outer wave `scale` pixels out from the centre."""
    background = bytes(NAVY) * width
    reach = int(scale * (1 + STROKE)) + 2
    rows = []
    for row in range(height):
        line = bytearray(background)
        y = (row + 0.5 - centre_y) / scale
        if abs(row - centre_y) <= reach:
            for column in range(max(0, centre_x - reach), min(width, centre_x + reach)):
                value = _strength((column + 0.5 - centre_x) / scale, y, 1.0 / scale)
                if value:
                    line[3 * column:3 * column + 3] = bytes(
                        round(n + (t - n) * value) for n, t in zip(NAVY, TEAL))
        rows.append(bytes(line))
    return rows


def write_png(path, rows):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    header = struct.pack(">IIBBBBB", len(rows[0]) // 3, len(rows), 8, 2, 0, 0, 0)
    pixels = b"".join(b"\0" + row for row in rows)  # 0: each row is unfiltered
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(pixels, 9)) + chunk(b"IEND", b""))


def main():
    RESOURCES.mkdir(parents=True, exist_ok=True)
    write_png(RESOURCES / "icon.png", render(512, 512, 256, 256, 200))
    # Off to the right, so that lists drawn over the fanart stay readable.
    rows = render(1920, 1080, 1380, 540, 330)
    try:
        from PIL import Image
    except ImportError:
        write_png(RESOURCES / "fanart.png", rows)
    else:
        image = Image.frombytes("RGB", (1920, 1080), b"".join(rows))
        image.save(RESOURCES / "fanart.jpg", quality=90)


if __name__ == "__main__":
    main()
