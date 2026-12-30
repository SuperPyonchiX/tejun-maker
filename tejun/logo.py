"""アプリの印。角丸の四角に、番号の付いた手順の並びを描く。"""

import struct

from .draw import Surface

BACK = ("#4aa8ff", "#23c9ae")
SIZES = (16, 20, 24, 32, 40, 48, 64, 256)


def paint(surface: Surface, side: float) -> None:
    unit = side / 32
    surface.round_rect(0, 0, side, side, side * 0.27, BACK)
    rows = ((11, 13), (21, 9)) if side < 28 else ((9, 12), (16, 9), (23, 12))
    dot = 2.6 if side < 28 else 2.1
    for number, (y, long) in enumerate(rows):
        surface.circle(8.6 * unit, y * unit, dot * unit, "#ffffff" if number else "#ff5d5d")
        surface.round_rect(13.4 * unit, (y - dot * 0.62) * unit, long * unit, dot * 1.24 * unit,
                           dot * 0.62 * unit, "#ffffff")


def ico(sizes: tuple = SIZES) -> bytes:
    """いろいろな大きさを1つに入れた .ico。"""
    entries, images = b"", b""
    offset = 6 + 16 * len(sizes)
    for size in sizes:
        surface = Surface(size, size)
        paint(surface, size)
        image = surface.png() if size == 256 else _dib(surface)
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image),
                               offset + len(images))
        images += image
    return struct.pack("<HHH", 0, 1, len(sizes)) + entries + images


def _dib(surface: Surface) -> bytes:
    size, data = surface.width, surface.straight()
    rows = [data[y * size * 4:(y + 1) * size * 4] for y in range(size - 1, -1, -1)]
    mask = b"\0" * ((size + 31) // 32 * 4 * size)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    return header + b"".join(rows) + mask
