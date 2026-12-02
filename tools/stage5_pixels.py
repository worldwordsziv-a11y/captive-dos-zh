"""Pixel typography shared by the Stage 5 build tools."""

from functools import lru_cache
from struct import unpack

from build_cappo_zh import FONT, ROOT, atlas

MEDIA = ROOT / "build/media_zh"


@lru_cache(maxsize=1)
def fonts():
    mono = FONT.read_text(encoding="utf-8")
    latin = FONT.with_name("fusion-pixel-10px-proportional-latin.bdf").read_text(encoding="utf-8")
    return mono, latin


@lru_cache(maxsize=None)
def glyph(char):
    """Return left-aligned rows and the advance for a single glyph."""
    mono, latin = fonts()
    if char.isascii():
        rows = unpack(">10H", atlas(latin, char, baseline=8))
        return rows, 8 if any(row & 0x03ff for row in rows) else 6
    return unpack(">10H", atlas(mono, char)), 10


def width(message):
    return sum(glyph(char)[1] for char in message)


def draw(image, message, center, y, color, *, scale=1, shadow=None, outline=None):
    x = center - width(message) * scale // 2
    pixels = set()
    for char in message:
        rows, advance = glyph(char)
        for row, bits in enumerate(rows):
            for column in range(advance):
                if bits & (0x8000 >> column):
                    for dy in range(scale):
                        for dx in range(scale):
                            pixels.add((x + column * scale + dx, y + row * scale + dy))
        x += advance * scale
    if outline is not None:
        for x, y in pixels:
            for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                image.putpixel((x + dx, y + dy), outline)
    if shadow is not None:
        for x, y in pixels:
            image.putpixel((x + 1, y + 1), shadow)
    for point in pixels:
        image.putpixel(point, color)
