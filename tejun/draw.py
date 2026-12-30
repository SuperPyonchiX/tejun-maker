"""なめらかな図形と文字を描く。Windows に入っている GDI+ を使う（追加の部品は要らない）。

色は "#RRGGBB" か "#RRGGBBAA"。座標は小数でよい。
"""

import ctypes
import functools
import math
import os
import re
import struct
import zlib

WINDOWS = os.name == "nt"
# 画面の見本を Linux で作るときだけ、同じ関数を持つ libgdiplus を使う
gdiplus = ctypes.WinDLL("gdiplus") if WINDOWS else ctypes.CDLL("libgdiplus.so.0")

PARGB = 0x000E200B               # 32 ビット、色にアルファを掛けた並び
RGB32 = 0x00022009               # 32 ビット、アルファは見ない（画面から写したもの）
PNG_ENCODER = (ctypes.c_ubyte * 16)(*bytes.fromhex("06F47C55 041A D311 9A73 0000F81EF32E"))     # 557CF406-1A04-11D3-…
CENTER = 0.38                    # 文字の足元から漢字の上下の真ん中まで（文字の大きさに対する割合）
UPRIGHT, TURNS = 0x0112, (0, 0, 4, 2, 6, 5, 1, 7, 3)     # 写真の「どちらが上か」の印（1〜8）と、正しい向きへの回し方
F, I, P = ctypes.c_float, ctypes.c_int, ctypes.c_void_p
OUT = ctypes.POINTER(ctypes.c_void_p)


class RectF(ctypes.Structure):
    _fields_ = [("x", F), ("y", F), ("width", F), ("height", F)]


class _Startup(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("callback", P), ("no_thread", I), ("no_codecs", I)]


class _Property(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint32), ("length", ctypes.c_uint32), ("type", ctypes.c_uint16), ("value", P)]


_SIGNATURES = {
    "GdiplusStartup": (ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(_Startup), P),
    "GdipCreateBitmapFromScan0": (I, I, I, I, P, OUT),
    "GdipDisposeImage": (P,),
    "GdipGetImageGraphicsContext": (P, OUT),
    "GdipDeleteGraphics": (P,),
    "GdipSetSmoothingMode": (P, I),
    "GdipSetPixelOffsetMode": (P, I),
    "GdipSetTextRenderingHint": (P, I),
    "GdipSetInterpolationMode": (P, I),
    "GdipDrawImageRectRect": (P, P, F, F, F, F, F, F, F, F, I, P, P, P),
    "GdipCreateImageAttributes": (OUT,),
    "GdipSetImageAttributesWrapMode": (P, I, ctypes.c_uint32, I),
    "GdipCreateBitmapFromFile": (P, OUT),
    "GdipSaveImageToFile": (P, P, P, P),
    "GdipGetImageWidth": (P, ctypes.POINTER(ctypes.c_uint32)),
    "GdipGetImageHeight": (P, ctypes.POINTER(ctypes.c_uint32)),
    "GdipGetPropertyItemSize": (P, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)),
    "GdipGetPropertyItem": (P, ctypes.c_uint32, ctypes.c_uint32, P),
    "GdipImageRotateFlip": (P, I),
    "GdipGraphicsClear": (P, ctypes.c_uint32),
    "GdipFlush": (P, I),
    "GdipSetClipPath": (P, P, I),
    "GdipResetClip": (P,),
    "GdipCreatePath": (I, OUT),
    "GdipDeletePath": (P,),
    "GdipStartPathFigure": (P,),
    "GdipClosePathFigure": (P,),
    "GdipAddPathArc": (P, F, F, F, F, F, F),
    "GdipAddPathLine": (P, F, F, F, F),
    "GdipAddPathBezier": (P, F, F, F, F, F, F, F, F),
    "GdipAddPathEllipse": (P, F, F, F, F),
    "GdipFillPath": (P, P, P),
    "GdipDrawPath": (P, P, P),
    "GdipCreateSolidFill": (ctypes.c_uint32, OUT),
    "GdipCreateLineBrushFromRect": (ctypes.POINTER(RectF), ctypes.c_uint32, ctypes.c_uint32, I, I,
                                    OUT),
    "GdipCreateTexture": (P, I, OUT),
    "GdipTranslateTextureTransform": (P, F, F, I),
    "GdipDeleteBrush": (P,),
    "GdipCreatePen2": (P, F, I, OUT),
    "GdipSetPenStartCap": (P, I),
    "GdipSetPenEndCap": (P, I),
    "GdipSetPenLineJoin": (P, I),
    "GdipDeletePen": (P,),
    "GdipCreateFontFamilyFromName": (P, P, OUT),
    "GdipCreateFont": (P, F, I, I, OUT),
    "GdipGetCellAscent": (P, I, ctypes.POINTER(ctypes.c_uint16)),
    "GdipGetCellDescent": (P, I, ctypes.POINTER(ctypes.c_uint16)),
    "GdipGetEmHeight": (P, I, ctypes.POINTER(ctypes.c_uint16)),
    "GdipStringFormatGetGenericTypographic": (OUT,),
    "GdipCloneStringFormat": (P, OUT),
    "GdipSetStringFormatFlags": (P, I),
    "GdipDrawString": (P, P, I, P, ctypes.POINTER(RectF), P, P),
    "GdipMeasureString": (P, P, I, P, ctypes.POINTER(RectF), P, ctypes.POINTER(RectF),
                          ctypes.POINTER(I), ctypes.POINTER(I)),
}
for _name, _arguments in _SIGNATURES.items():
    getattr(gdiplus, _name).argtypes = _arguments
    getattr(gdiplus, _name).restype = I


def _call(name: str, *arguments) -> None:
    status = getattr(gdiplus, name)(*arguments)
    if status:
        raise OSError(f"{name} が失敗しました（{status}）")


def _new(name: str, *arguments):
    handle = ctypes.c_void_p()
    _call(name, *arguments, ctypes.byref(handle))
    return handle


@functools.cache
def _start() -> int:
    token = ctypes.c_size_t()
    _call("GdiplusStartup", ctypes.byref(token), ctypes.byref(_Startup(1, None, 0, 0)), None)
    return token.value


@functools.lru_cache(512)
def argb(color: str) -> int:
    digits = color[1:]
    return int((digits[6:8] or "ff") + digits[:6], 16)


def alpha(color: str, opacity: float) -> str:
    base = int(color[7:9] or "ff", 16)
    return f"{color[:7]}{round(base * max(0.0, min(1.0, opacity))):02x}"


def mix(first: str, second: str, amount: float) -> str:
    """first に second を amount（0〜1）だけ混ぜた色。"""
    pairs = ((int(first[i:i + 2], 16), int(second[i:i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(a + (b - a) * amount):02x}" for a, b in pairs)


def _wide(text: str):
    data = text.encode("utf-16-le")
    return (ctypes.c_uint16 * (len(data) // 2 + 1)).from_buffer_copy(data + b"\0\0"), len(data) // 2


class Font:
    """size は画素。families は、入っているものを前から順に探す。"""

    def __init__(self, families: list[str], size: float, bold: bool = False):
        _start()
        for name in families:
            try:
                self.family = _new("GdipCreateFontFamilyFromName", _wide(name)[0], None)
                self.name = name
                break
            except OSError:
                continue
        else:
            raise OSError(f"フォントがありません: {families}")
        self.size = size
        self.handle = _new("GdipCreateFont", self.family, size, int(bold), 2)
        ascent, descent, em = (ctypes.c_uint16() for _ in range(3))
        _call("GdipGetCellAscent", self.family, 0, ctypes.byref(ascent))
        _call("GdipGetCellDescent", self.family, 0, ctypes.byref(descent))
        _call("GdipGetEmHeight", self.family, 0, ctypes.byref(em))
        self.ascent = size * ascent.value / em.value
        self.descent = size * descent.value / em.value

    @functools.lru_cache(2048)
    def measure(self, text: str) -> float:
        return _probe().text_width(text, self)


@functools.cache
def _probe() -> "Surface":
    return Surface(4, 4)


@functools.cache
def _format():
    layout = _new("GdipCloneStringFormat", _new("GdipStringFormatGetGenericTypographic"))
    # 折り返さない・はみ出しても切らない・末尾の空白も数える
    _call("GdipSetStringFormatFlags", layout, 0x1000 | 0x4000 | 0x0800)
    return layout


@functools.cache
def _mirrored():
    """画像を縮めるときに、端の外にも同じ絵が続いているとみなす。こうしないと、外の透明が混ざって、ふちに地の色の線が出る。"""
    attributes = _new("GdipCreateImageAttributes")
    _call("GdipSetImageAttributesWrapMode", attributes, 3, 0, 0)
    return attributes


class Path:
    def __init__(self):
        _start()
        self.handle = _new("GdipCreatePath", 0)

    def __del__(self):
        gdiplus.GdipDeletePath(self.handle)

    def round_rect(self, x, y, width, height, radius) -> "Path":
        r = max(0.01, min(radius, width / 2, height / 2)) * 2
        _call("GdipStartPathFigure", self.handle)
        for left, top, angle in ((x, y, 180), (x + width - r, y, 270),
                                 (x + width - r, y + height - r, 0), (x, y + height - r, 90)):
            _call("GdipAddPathArc", self.handle, left, top, r, r, angle, 90)
        _call("GdipClosePathFigure", self.handle)
        return self

    def circle(self, x, y, radius) -> "Path":
        _call("GdipAddPathEllipse", self.handle, x - radius, y - radius, 2 * radius, 2 * radius)
        return self

    def svg(self, data: str, x=0.0, y=0.0, scale=1.0) -> "Path":
        """SVG の path のうち、M L H V C Z（絶対座標）だけを読む。"""
        at = start = (0.0, 0.0)
        for command, numbers in re.findall(r"([MLHVCZ])([^MLHVCZ]*)", data):
            values = [float(n) for n in re.findall(r"-?[\d.]+", numbers)]
            if command == "Z":
                _call("GdipClosePathFigure", self.handle)
                at = start
                continue
            if command in "HV":
                points = [(v, at[1]) if command == "H" else (at[0], v) for v in values]
            else:
                points = list(zip(values[::2], values[1::2]))
            if command == "M":
                _call("GdipStartPathFigure", self.handle)
                at = start = points.pop(0)
            place = lambda p: (x + p[0] * scale, y + p[1] * scale)
            if command == "C":
                for i in range(0, len(points), 3):
                    a, b, c = points[i:i + 3]
                    _call("GdipAddPathBezier", self.handle, *place(at), *place(a), *place(b), *place(c))
                    at = c
            else:
                for point in points:
                    _call("GdipAddPathLine", self.handle, *place(at), *place(point))
                    at = point
        return self


class Surface:
    """描く先。1画素は BGRA の4バイト（アルファを掛けた値）。address を渡すと、そこへ直接描く。"""

    def __init__(self, width: int, height: int, address: int = 0, stride: int = 0, form: int = PARGB):
        _start()
        self.width, self.height = width, height
        if not address:
            self.buffer = (ctypes.c_ubyte * (width * height * 4))()
            address = ctypes.addressof(self.buffer)
        self.address = address
        self.bitmap = _new("GdipCreateBitmapFromScan0", width, height, stride or width * 4, form, address)
        self.handle = self.bitmap            # Image と同じように、picture で別の面へ写せる
        self.graphics = _new("GdipGetImageGraphicsContext", self.bitmap)
        _call("GdipSetSmoothingMode", self.graphics, 4)
        _call("GdipSetPixelOffsetMode", self.graphics, 4)
        _call("GdipSetInterpolationMode", self.graphics, 5)
        _call("GdipSetTextRenderingHint", self.graphics, 4)

    def __del__(self):
        if hasattr(self, "graphics"):
            gdiplus.GdipDeleteGraphics(self.graphics)
            gdiplus.GdipDisposeImage(self.bitmap)

    def clear(self, color: str = "#00000000") -> None:
        _call("GdipGraphicsClear", self.graphics, argb(color))

    def clip(self, path: Path | None) -> None:
        if path:
            _call("GdipSetClipPath", self.graphics, path.handle, 0)
        else:
            _call("GdipResetClip", self.graphics)

    def picture(self, image: "Image | Surface", x, y, width, height, part=None) -> None:
        """画像の part（左, 上, 幅, 高さ）を、(x, y) に width×height で置く。"""
        left, top, wide, tall = part or (0, 0, image.width, image.height)
        _call("GdipSetInterpolationMode", self.graphics, 5 if width == wide else 7)
        _call("GdipDrawImageRectRect", self.graphics, image.handle, x, y, width, height,
              left, top, wide, tall, 2, None if width == wide else _mirrored(), None, None)

    def save(self, path) -> None:
        """PNG にする。Windows の部品に任せるので、大きな画面でも待たせない。"""
        self.flush()
        _call("GdipSaveImageToFile", self.bitmap, _wide(str(path))[0], PNG_ENCODER, None)

    def _brush(self, fill, box):
        if isinstance(fill, str):
            return _new("GdipCreateSolidFill", argb(fill))
        first, second, *upright = fill       # (始まりの色, 終わりの色[, 縦なら True])
        x, y, width, height = box
        if any(upright):
            area = RectF(x - 0.5, y - 0.5, width + 1, height + 1)
            return _new("GdipCreateLineBrushFromRect", ctypes.byref(area), argb(first), argb(second), 1, 3)
        left = math.floor(x)                 # 横は長くて段が見えやすいので、段の無い帯を作って、その絵で塗る
        self.strip = Surface(math.ceil(x + width) - left, 8)
        self.strip.shade(first, second)
        _call("GdipSetInterpolationMode", self.graphics, 5)
        brush = _new("GdipCreateTexture", self.strip.bitmap, 1)
        _call("GdipTranslateTextureTransform", brush, left, 0, 0)
        return brush

    def fill(self, path: Path, color, box=None) -> None:
        """color は1色か、(始まり, 終わり[, 縦]) のグラデーション。後者には box が要る。"""
        brush = self._brush(color, box)
        try:
            _call("GdipFillPath", self.graphics, brush, path.handle)
        finally:
            gdiplus.GdipDeleteBrush(brush)

    def stroke(self, path: Path, color, width: float, box=None) -> None:
        brush = self._brush(color, box)
        pen = _new("GdipCreatePen2", brush, width, 2)
        try:
            _call("GdipSetPenStartCap", pen, 2)
            _call("GdipSetPenEndCap", pen, 2)
            _call("GdipSetPenLineJoin", pen, 2)
            _call("GdipDrawPath", self.graphics, pen, path.handle)
        finally:
            gdiplus.GdipDeletePen(pen)
            gdiplus.GdipDeleteBrush(brush)

    def round_rect(self, x, y, width, height, radius, color, line=None, line_width=1.0) -> None:
        if color:
            self.fill(Path().round_rect(x, y, width, height, radius), color, (x, y, width, height))
        if line:                             # 線は内側に収める
            half = line_width / 2
            inner = Path().round_rect(x + half, y + half, width - line_width, height - line_width,
                                      radius - half)
            self.stroke(inner, line, line_width, (x, y, width, height))

    def corners(self, x, y, width, height, radius, back) -> None:
        """描いたものの角を丸く見せる。角の外を back で塗る。"""
        edge = Path().round_rect(x - 1, y - 1, width + 2, height + 2, 0)
        self.fill(edge.round_rect(x, y, width, height, radius), back)     # 内側の角丸は、穴になる

    def shade(self, first: str, second: str) -> None:
        """全体を、左から右へ first から second に変わる色で塗る。広い所でも縞に見えないよう、間の色は細かい点で混ぜる。"""
        ends = [[int(color[at:at + 2], 16) for at in (5, 3, 1)] for color in (first, second)]
        rows = []
        for y in range(8):
            # 8×8 のどの点から明るくしていくか（0〜63）。隣どうしが続かない順
            order = [sum(((x ^ y) >> bit & 1) << 5 - 2 * bit | (y >> bit & 1) << 4 - 2 * bit for bit in range(3)) for x in range(8)]
            row = bytearray(b"\xff" * (4 * self.width))
            for channel, (begin, end) in enumerate(zip(*ends)):
                step = (end - begin) / max(1, self.width - 1)
                row[channel::4] = bytes(int(begin + step * x + (order[x % 8] + 0.5) / 64) for x in range(self.width))
            rows.append(bytes(row))
        self.flush()
        data = b"".join(rows[y % 8] for y in range(self.height))
        ctypes.memmove(self.address, data, len(data))

    def circle(self, x, y, radius, color) -> None:
        self.fill(Path().circle(x, y, radius), color,
                  (x - radius, y - radius, 2 * radius, 2 * radius))

    def shadow(self, x, y, width, height, radius, blur, color, strength, hidden=None) -> None:
        """ぼかした影。少しずつ小さい角丸を、薄く重ねて作る。hidden（左, 上, 幅, 高さ）は、物が載って見えない所。

        1枚ずつが薄いので、暗い地にじかに重ねると、色が1段も変わらず消える。透ける面に重ねてから写す。
        """
        veil, steps = Surface(self.width, self.height), max(4, min(48, round(2 * blur)))
        if hidden:
            veil.clip(Path().round_rect(0, 0, self.width, self.height, 0).round_rect(*hidden, 0))
        for step in range(steps):
            t = step / steps
            grow = blur * (1 - 2 * t)
            opacity = strength * (1.5 * (t * (1 - t)) + 0.12) / steps * 2.4
            veil.fill(Path().round_rect(x - grow, y - grow, width + 2 * grow, height + 2 * grow,
                                        max(1, radius + grow)), alpha(color, opacity))
        self.picture(veil, 0, 0, self.width, self.height)

    def text_width(self, text: str, font: Font) -> float:
        if not text:
            return 0.0
        data, length = _wide(text)
        found = RectF()
        _call("GdipMeasureString", self.graphics, data, length, font.handle,
              ctypes.byref(RectF(0, 0, 0, 0)), _format(), ctypes.byref(found), None, None)
        return found.width

    def text(self, x, middle, text: str, font: Font, color: str, anchor: str = "w") -> None:
        """middle は漢字の上下の真ん中。anchor は w（左端）・e（右端）・c（中央）。"""
        if not text:
            return
        if anchor != "w":
            width = font.measure(text)
            x -= width if anchor == "e" else width / 2
        data, length = _wide(text)
        top = round(middle + CENTER * font.size) - font.ascent      # 足元は、画素の境目にそろえる
        brush = self._brush(color, None)
        try:
            _call("GdipDrawString", self.graphics, data, length, font.handle,
                  ctypes.byref(RectF(x, top, 0, 0)), _format(), brush)
        finally:
            gdiplus.GdipDeleteBrush(brush)

    def flush(self) -> None:
        _call("GdipFlush", self.graphics, 1)

    def pixels(self) -> bytes:
        self.flush()
        return ctypes.string_at(self.address, self.width * self.height * 4)

    def ppm(self) -> bytes:
        """tkinter の PhotoImage に渡せる形。背景を塗りつぶした、透けない絵に使う。"""
        source = self.pixels()
        rgb = bytearray(self.width * self.height * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = source[2::4], source[1::4], source[0::4]
        return b"P6 %d %d 255\n" % (self.width, self.height) + bytes(rgb)

    def straight(self) -> bytes:
        """アルファを掛ける前の BGRA。アイコンと PNG はこの並びを使う。"""
        data = bytearray(self.pixels())
        for i in range(0, len(data), 4):
            if 0 < (a := data[i + 3]) < 255:
                data[i:i + 3] = (min(255, (c * 255 + a // 2) // a) for c in data[i:i + 3])
        return bytes(data)

    def png(self) -> bytes:
        source = self.straight()
        rgba = bytearray(len(source))
        rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = (source[i::4] for i in (2, 1, 0, 3))
        return png(self.width, self.height, rgba)


def png(width: int, height: int, rgba: bytes) -> bytes:
    """PNG ファイルの中身。"""
    step = width * 4
    rows = b"".join(b"\0" + rgba[y:y + step] for y in range(0, len(rgba), step))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    head = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows, 6))
            + chunk(b"IEND", b""))


class Image:
    """ファイルの画像。開いている間はファイルを消せないので、使い終わったら手放す。upright なら、写真の向きを直す。"""

    def __init__(self, path, upright: bool = False):
        _start()
        self.handle = _new("GdipCreateBitmapFromFile", _wide(str(path))[0])
        if upright and (turn := self._turn()):
            _call("GdipImageRotateFlip", self.handle, turn)
        width, height = ctypes.c_uint32(), ctypes.c_uint32()
        _call("GdipGetImageWidth", self.handle, ctypes.byref(width))
        _call("GdipGetImageHeight", self.handle, ctypes.byref(height))
        self.width, self.height = width.value, height.value

    def __del__(self):
        if hasattr(self, "handle"):
            gdiplus.GdipDisposeImage(self.handle)

    def _turn(self) -> int:
        """正しい向きにする回し方。印が無ければ 0（そのまま）。"""
        size = ctypes.c_uint32()
        if gdiplus.GdipGetPropertyItemSize(self.handle, UPRIGHT, ctypes.byref(size)) or size.value <= ctypes.sizeof(_Property):
            return 0
        data = ctypes.create_string_buffer(size.value)
        if gdiplus.GdipGetPropertyItem(self.handle, UPRIGHT, size, data):
            return 0
        value = ctypes.c_uint16.from_address(_Property.from_buffer(data).value).value
        return TURNS[value] if value < len(TURNS) else 0


# 24×24 の線の絵。(線の path, 塗る円や角丸)
ICONS = {
    "camera": ["M5.6 8 H8.2 L9.5 5.8 H14.5 L15.8 8 H18.4 C19.4 8 20 8.6 20 9.6 V16.8 C20 17.8 19.4 18.4 18.4 18.4 "
               "H5.6 C4.6 18.4 4 17.8 4 16.8 V9.6 C4 8.6 4.6 8 5.6 8 Z",
               "M12 10 C10.3 10 9 11.3 9 13 C9 14.7 10.3 16 12 16 C13.7 16 15 14.7 15 13 C15 11.3 13.7 10 12 10 Z"],
    "undo": ["M9 5.6 L4.6 10 L9 14.4", "M4.6 10 H14.4 C17.4 10 19.6 12 19.6 14.6 C19.6 17.2 17.4 19.2 14.4 "
             "19.2 H10.6"],
    "redo": ["M15 5.6 L19.4 10 L15 14.4", "M19.4 10 H9.6 C6.6 10 4.4 12 4.4 14.6 C4.4 17.2 6.6 19.2 9.6 "
             "19.2 H13.4"],
    "check": ["M5 12.8 L9.8 17.4 L19 7.2"],
    "close": ["M6.6 6.6 L17.4 17.4", "M17.4 6.6 L6.6 17.4"],
    "search": ["M10.6 4.2 C7 4.2 4.2 7 4.2 10.6 C4.2 14.2 7 17 10.6 17 C14.2 17 17 14.2 17 10.6 "
               "C17 7 14.2 4.2 10.6 4.2 Z", "M15.4 15.4 L19.8 19.8"],
    "trash": ["M4.8 6.8 H19.2", "M9.2 6.6 V4.4 H14.8 V6.6", "M6.6 7 L7.4 19.6 H16.6 L17.4 7",
              "M10.2 10.8 V15.8", "M13.8 10.8 V15.8"],
    "copy": ["M10.6 8.8 H18 C19 8.8 19.8 9.6 19.8 10.6 V18 C19.8 19 19 19.8 18 19.8 H10.6 "
             "C9.6 19.8 8.8 19 8.8 18 V10.6 C8.8 9.6 9.6 8.8 10.6 8.8 Z",
             "M5.8 15.2 C4.8 15.2 4.2 14.5 4.2 13.6 V6 C4.2 5 5 4.2 6 4.2 H13.6 C14.5 4.2 15.2 4.8 15.2 5.8"],
    "paste": ["M9 5.8 H7.2 C6.2 5.8 5.4 6.6 5.4 7.6 V18 C5.4 19 6.2 19.8 7.2 19.8 H16.8 C17.8 19.8 18.6 19 18.6 18 "
              "V7.6 C18.6 6.6 17.8 5.8 16.8 5.8 H15", "M9 4.2 H15 V7.6 H9 Z"],
    "pause": ["M8.6 6.4 V17.6", "M15.4 6.4 V17.6"],
    "play": ["M8 5.6 L18 12 L8 18.4 Z"],
    "alert": ["M12 4.4 L20.4 19 H3.6 Z", "M12 10 V14", "M12 16.4 V16.6"],
    "lock": ["M6.4 11 H17.6 V19.4 H6.4 Z", "M8.6 11 V8.2 C8.6 6.2 10 4.8 12 4.8 C14 4.8 15.4 6.2 15.4 8.2 V11"],
    "plus": ["M12 5.4 V18.6", "M5.4 12 H18.6"],
    "minus": ["M5.4 12 H18.6"],
    "up": ["M7 14.2 L12 9.2 L17 14.2"],
    "down": ["M7 9.8 L12 14.8 L17 9.8"],
    "arrow_up": ["M12 19 V5.4", "M6.4 11 L12 5.4 L17.6 11"],
    "arrow_down": ["M12 5 V18.6", "M6.4 13 L12 18.6 L17.6 13"],
    "back": ["M14.6 6.2 L8.8 12 L14.6 17.8"],
    "more": ["M5.8 12 H6", "M12 12 H12.2", "M18.2 12 H18.4"],
    "gear": ["M12 8.8 C10.2 8.8 8.8 10.2 8.8 12 C8.8 13.8 10.2 15.2 12 15.2 C13.8 15.2 15.2 13.8 15.2 12 "
             "C15.2 10.2 13.8 8.8 12 8.8 Z",
             "M10.6 3.8 H13.4 L13.9 6.1 L15.6 6.8 L17.6 5.5 L19.5 7.4 L18.2 9.4 L18.9 11.1 L21.2 11.6 V12.4 "
             "L18.9 12.9 L18.2 14.6 L19.5 16.6 L17.6 18.5 L15.6 17.2 L13.9 17.9 L13.4 20.2 H10.6 L10.1 17.9 "
             "L8.4 17.2 L6.4 18.5 L4.5 16.6 L5.8 14.6 L5.1 12.9 L2.8 12.4 V11.6 L5.1 11.1 L5.8 9.4 L4.5 7.4 "
             "L6.4 5.5 L8.4 6.8 L10.1 6.1 Z"],
    "frame": ["M6.4 5.6 H17.6 C18.6 5.6 19.4 6.4 19.4 7.4 V16.6 C19.4 17.6 18.6 18.4 17.6 18.4 H6.4 "
              "C5.4 18.4 4.6 17.6 4.6 16.6 V7.4 C4.6 6.4 5.4 5.6 6.4 5.6 Z", "M8.8 9.6 H15.2 V14.4 H8.8 Z"],
    "mask": ["M4.6 7 H19.4 V17 H4.6 Z", "M8.4 17 L15.4 7", "M4.6 13.6 L9.2 7", "M14.8 17 L19.4 10.4"],
    "crop": ["M7.4 3.8 V16.6 H20.2", "M3.8 7.4 H16.6 V20.2"],
    "near": ["M4.4 8.4 V4.4 H8.4", "M15.6 4.4 H19.6 V8.4", "M19.6 15.6 V19.6 H15.6", "M8.4 19.6 H4.4 V15.6",
             "M9 9 H15 V15 H9 Z"],
    "zoom": ["M10.6 4.2 C7 4.2 4.2 7 4.2 10.6 C4.2 14.2 7 17 10.6 17 C14.2 17 17 14.2 17 10.6 "
             "C17 7 14.2 4.2 10.6 4.2 Z", "M15.4 15.4 L19.8 19.8", "M10.6 7.8 V13.4", "M7.8 10.6 H13.4"],
    "whole": ["M10.6 4.2 C7 4.2 4.2 7 4.2 10.6 C4.2 14.2 7 17 10.6 17 C14.2 17 17 14.2 17 10.6 "
              "C17 7 14.2 4.2 10.6 4.2 Z", "M15.4 15.4 L19.8 19.8", "M7.8 10.6 H13.4"],
    "words": ["M4.8 6.4 H19.2", "M4.8 12 H19.2", "M4.8 17.6 H13"],
    "flag": ["M6.4 20 V4.4", "M6.4 5.2 H17.8 L15.2 9 L17.8 12.8 H6.4"],
    "folder": ["M5.4 5.8 H9.6 L11.6 8.2 H18.6 C19.4 8.2 20 8.8 20 9.6 V17 C20 17.8 19.4 18.4 18.6 18.4 H5.4 "
               "C4.6 18.4 4 17.8 4 17 V7.2 C4 6.4 4.6 5.8 5.4 5.8 Z"],
    "export": ["M12 14.6 V4.4", "M8 8.2 L12 4.2 L16 8.2", "M5 13.6 V17.8 C5 18.8 5.8 19.6 6.8 19.6 H17.2 "
               "C18.2 19.6 19 18.8 19 17.8 V13.6"],
    "globe": ["M12 3.8 C7.5 3.8 3.8 7.5 3.8 12 C3.8 16.5 7.5 20.2 12 20.2 C16.5 20.2 20.2 16.5 20.2 12 "
              "C20.2 7.5 16.5 3.8 12 3.8 Z", "M3.8 12 H20.2",
              "M12 3.8 C9.6 6 8.4 8.8 8.4 12 C8.4 15.2 9.6 18 12 20.2 C14.4 18 15.6 15.2 15.6 12 "
              "C15.6 8.8 14.4 6 12 3.8 Z"],
    "document": ["M7.4 3.8 H13.8 L18.2 8.2 V18.8 C18.2 19.6 17.6 20.2 16.8 20.2 H7.4 C6.6 20.2 6 19.6 6 18.8 V5.2 "
                 "C6 4.4 6.6 3.8 7.4 3.8 Z", "M13.6 4 V8.4 H18", "M9 12.4 H15.2", "M9 15.8 H13.4"],
    "slides": ["M4 5.2 H20", "M5.6 5.4 V15.6 H18.4 V5.4", "M12 15.8 V19.8", "M8.6 19.8 H15.4"],
}


def icon(surface: Surface, name: str, x, y, size, color, width: float = 1.7) -> None:
    """左上が (x, y)、一辺 size。width は 24×24 のときの線の太さ。"""
    path = Path()
    for data in ICONS[name]:
        path.svg(data, x, y, size / 24)
    surface.stroke(path, color, width * size / 24 * (1.5 if name == "more" else 1))        # 点は、線より太く
