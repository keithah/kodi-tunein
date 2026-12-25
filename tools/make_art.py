"""Draw the addon's artwork.

The icon and fanart are a teal play mark between radio waves, on navy. The TuneIn
interface's textures are white shapes on nothing, which the skin XML tints.

    python3 tools/make_art.py

The icon needs only the standard library. The fanart is a JPEG if Pillow is
installed; otherwise a PNG is written (then point addon.xml at fanart.png).
"""
import math
import struct
import zlib
from pathlib import Path

RESOURCES = Path(__file__).resolve().parent.parent / "plugin.audio.tuneinradio" / "resources"
MEDIA = RESOURCES / "skins" / "Default" / "media"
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


def write_png(path, rows, alpha=False):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    header = struct.pack(">IIBBBBB", len(rows[0]) // (4 if alpha else 3), len(rows), 8,
                         6 if alpha else 2, 0, 0, 0)
    pixels = b"".join(b"\0" + row for row in rows)  # 0: each row is unfiltered
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(pixels, 9)) + chunk(b"IEND", b""))


# Shapes for the interface. Each is a function (x, y) -> signed distance, negative
# inside, with x and y running from -1 to 1 (left to right, top to bottom).

def circle(cx, cy, r):
    return lambda x, y: math.hypot(x - cx, y - cy) - r


def box(cx, cy, w, h, r=0.0):
    """A rectangle w by h (half sizes) with corners of radius r."""
    def distance(x, y):
        dx, dy = abs(x - cx) - w + r, abs(y - cy) - h + r
        return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - r
    return distance


def line(ax, ay, bx, by, half=0.085):
    def distance(x, y):
        ex, ey = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey)))
        return math.hypot(x - ax - ex * t, y - ay - ey * t) - half
    return distance


def polygon(*points):
    def distance(x, y):
        nearest, inside = float("inf"), False
        for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
            nearest = min(nearest, line(ax, ay, bx, by, 0)(x, y))
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                inside = not inside
        return -nearest if inside else nearest
    return distance


def squeezed(shape, kx):
    """shape made narrower; near enough a distance for thin outlines."""
    return lambda x, y: shape(x / kx, y) * kx


def outline(shape, half=0.085):
    return lambda x, y: abs(shape(x, y)) - half


def join(*shapes):
    return lambda x, y: min(shape(x, y) for shape in shapes)


def cut(shape, *holes):
    return lambda x, y: max(shape(x, y), *(-hole(x, y) for hole in holes))


def within(shape, area):
    return lambda x, y: max(shape(x, y), area(x, y))


BELOW = box(0, 1.0, 2, 1)  # the lower half
HEART = join(circle(-0.40, -0.25, 0.42), circle(0.40, -0.25, 0.42),
             polygon((-0.40, -0.25), (0, -0.38), (0.40, -0.25), (0.713, 0.03),
                     (0, 0.80), (-0.713, 0.03)))
BALL = [(0.36 * math.sin(math.radians(72 * i)), -0.36 * math.cos(math.radians(72 * i)))
        for i in range(5)]
RING = outline(circle(0, 0, 0.78))
ICONS = {
    "home": cut(polygon((0, -0.82), (0.88, -0.02), (0.64, -0.02), (0.64, 0.74),
                        (-0.64, 0.74), (-0.64, -0.02), (-0.88, -0.02)),
                box(0, 0.5, 0.17, 0.3)),
    "search": join(outline(circle(-0.18, -0.18, 0.52)), line(0.22, 0.22, 0.74, 0.74, 0.11)),
    "favorites": HEART,
    "recents": join(RING, line(0, -0.42, 0, 0.03), line(0, 0.03, 0.32, 0.22)),
    "local": join(circle(0, -0.2, 0.15), line(0, -0.2, 0, 0.8),
                  *(within(outline(circle(0, -0.2, r)),
                           lambda x, y: (abs(y + 0.2) - abs(x)) * 0.7) for r in (0.42, 0.76))),
    "music": join(circle(-0.48, 0.55, 0.24), circle(0.46, 0.40, 0.24),
                  line(-0.31, 0.5, -0.31, -0.55, 0.07), line(0.63, 0.38, 0.63, -0.70, 0.07),
                  polygon((-0.38, -0.60), (0.70, -0.77), (0.70, -0.45), (-0.38, -0.28))),
    "sports": join(RING, polygon(*BALL),
                   *(line(x, y, x * 2.1, y * 2.1, 0.05) for x, y in BALL)),
    "talk": cut(join(box(0, -0.12, 0.80, 0.56, 0.2),
                     polygon((-0.45, 0.35), (0.0, 0.35), (-0.45, 0.84))),
                line(-0.42, -0.28, 0.42, -0.28, 0.06), line(-0.42, 0.04, 0.16, 0.04, 0.06)),
    "podcasts": join(line(0, -0.52, 0, -0.08, 0.28),
                     within(outline(circle(0, -0.08, 0.54), 0.07), BELOW),
                     line(0, 0.5, 0, 0.78, 0.07), line(-0.3, 0.78, 0.3, 0.78, 0.07)),
    "location": cut(join(circle(0, -0.25, 0.56), polygon((-0.51, 0.0), (0.51, 0.0), (0, 0.85))),
                    circle(0, -0.25, 0.22)),
    "language": join(RING, within(outline(squeezed(circle(0, 0, 0.78), 0.45), 0.06),
                                  circle(0, 0, 0.8)),
                     line(-0.75, 0, 0.75, 0, 0.06)),
    "account": join(circle(0, -0.38, 0.36),
                    within(circle(0, 0.86, 0.72), box(0, 0.3, 0.8, 0.46))),
    # A phone, for signing in with a code.
    "link": join(outline(box(0, 0, 0.42, 0.78, 0.14)), line(-0.1, 0.55, 0.1, 0.55, 0.06)),
    "close": join(line(-0.5, -0.5, 0.5, 0.5, 0.1), line(-0.5, 0.5, 0.5, -0.5, 0.1)),
    "heart-outline": outline(HEART, 0.07),
    "play": polygon((-0.42, -0.62), (0.68, 0), (-0.42, 0.62)),
    "pause": join(box(-0.28, 0, 0.16, 0.58, 0.05), box(0.28, 0, 0.16, 0.58, 0.05)),
    "stop": box(0, 0, 0.50, 0.50, 0.1),
    "playing": join(*(box(x, 0.6 - h, 0.12, h, 0.05)
                      for x, h in ((-0.54, 0.32), (-0.18, 0.58), (0.18, 0.42), (0.54, 0.24)))),
}


def write_shape(name, size, strength):
    """A white texture whose opacity at each pixel is strength(x, y), from 0 to 1."""
    rows = []
    for row in range(size):
        line_ = bytearray()
        for column in range(size):
            line_ += bytes((255, 255, 255, round(255 * strength(column + 0.5, row + 0.5))))
        rows.append(bytes(line_))
    write_png(MEDIA / (name + ".png"), rows, alpha=True)


def filled(shape, size):
    """The strength function of a shape drawn across size pixels, anti-aliased."""
    half = size / 2
    return lambda px, py: max(0.0, min(1.0, 0.5 - half * shape(px / half - 1, py / half - 1)))


def draw_interface():
    MEDIA.mkdir(parents=True, exist_ok=True)
    write_shape("white", 8, lambda x, y: 1.0)
    # Cards are 220 pixels square; panel and focus are stretched by their borders.
    write_shape("card", 220, filled(box(0, 0, 1, 1, 18 / 110), 220))
    write_shape("panel", 64, filled(box(0, 0, 1, 1, 20 / 32), 64))
    write_shape("focus", 64, filled(outline(box(0, 0, 0.92, 0.92, 21 / 32), 2.5 / 32), 64))
    write_shape("circle", 96, filled(circle(0, 0, 0.98), 96))
    ring = filled(outline(circle(0, 0, 0.86), 0.09), 128)
    write_shape("spinner", 128, lambda x, y: ring(x, y) * (
        (math.atan2(y - 64, x - 64) / math.tau) % 1.0))
    for name, shape in ICONS.items():
        write_shape("icon-" + name, 96, filled(shape, 96))


def main():
    draw_interface()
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
