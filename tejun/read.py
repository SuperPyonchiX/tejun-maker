"""撮った画像の文字を、Windows に入っている文字読み取り（Windows.Media.Ocr）で読む。PC の外には何も送らない。

部品の関数は番号で呼ぶ。番号は Windows SDK の並び（先頭の6つは IInspectable）。
1つの Reader は、作ったスレッドだけで使う。
"""

import ctypes
import time
from ctypes import wintypes as w

from .draw import Path, Surface
from .look import Thing, _guid

P, OUT = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
BGRA8 = 87
LONGEST_WAIT = 1.5
ZOOMS = 2, 4, 3
EDGE = 12                        # 文字が端に触れていると読み落とすので、まわりを空ける

combase = ctypes.WinDLL("combase")
combase.RoInitialize.argtypes = (ctypes.c_int,)
combase.WindowsCreateString.argtypes = (w.LPCWSTR, w.UINT, OUT)
combase.WindowsCreateString.restype = ctypes.HRESULT
combase.WindowsDeleteString.argtypes = (P,)
combase.WindowsGetStringRawBuffer.argtypes = (P, P)
combase.WindowsGetStringRawBuffer.restype = w.LPCWSTR
combase.RoGetActivationFactory.argtypes = (P, P, OUT)
combase.RoGetActivationFactory.restype = ctypes.HRESULT


class RectF(ctypes.Structure):
    _fields_ = [(name, ctypes.c_float) for name in ("x", "y", "width", "height")]


class _Text:
    """WinRT に渡す文字。"""

    def __init__(self, text: str):
        self.handle = P()
        combase.WindowsCreateString(text, len(text), ctypes.byref(self.handle))

    def __del__(self):
        combase.WindowsDeleteString(self.handle)


def _factory(name: str, interface: str) -> Thing:
    found, text = P(), _Text(name)
    combase.RoGetActivationFactory(text.handle, _guid(interface), ctypes.byref(found))
    return Thing(found)


def _text(thing: Thing, number: int) -> str:
    found = thing.get(number, P)
    try:
        return combase.WindowsGetStringRawBuffer(found, None) or ""
    finally:
        combase.WindowsDeleteString(found)


def _each(items: Thing):
    """IVectorView の中身。"""
    for number in range(items.get(7, w.UINT).value):
        yield items.thing(6, number, types=(w.UINT,))


class Reader:
    def __init__(self):
        combase.RoInitialize(1)
        self.buffers = _factory("Windows.Security.Cryptography.CryptographicBuffer",
                                "320b7e22-3cb0-4cdf-8663-1d28910065eb")
        self.bitmaps = _factory("Windows.Graphics.Imaging.SoftwareBitmap", "df0385db-672f-4a9d-806e-c2442f343e86")
        engines = _factory("Windows.Media.Ocr.OcrEngine", "5bffa85a-3384-3540-9940-699120d428a8")
        languages = _factory("Windows.Globalization.Language", "9b0252ac-0c27-44f8-b792-9793fb66c63e")
        japanese = _Text("ja")
        language = languages.thing(6, japanese.handle, types=(P,))
        self.engine = None
        try:
            self.engine = engines.thing(9, language.pointer, types=(P,))
        except OSError:
            pass                             # 日本語の読み取りが入っていない Windows
        self.engine = self.engine or engines.thing(10)
        if not self.engine:
            raise OSError("この Windows には、文字読み取りの言語が入っていません")

    def readings(self, surface: Surface, rect: tuple, covers=()) -> list[list]:
        """大きさを変えて読んだ結果。小さな文字は、大きさによって読めたり間違えたりする。

        covers は、上に重なっている説明の窓など、読まない所。
        """
        return [self.parts(surface, rect, zoom, covers) for zoom in ZOOMS]

    def parts(self, surface: Surface, rect: tuple, zoom: int, covers=()) -> list[tuple]:
        """surface の rect（左, 上, 右, 下）に見える文字。離れているものは分けて、(左, 右, 文字) の並びで返す。"""
        left, top, right, bottom = rect
        wide, tall = right - left, bottom - top
        if wide < 6 or tall < 6:
            return []
        paper = Surface(wide * zoom + 2 * EDGE, tall * zoom + 2 * EDGE)
        back = _color_at(surface, left + 2, top + 2)
        paper.clear(back)
        surface.flush()
        paper.picture(surface, EDGE, EDGE, wide * zoom, tall * zoom, (left, top, wide, tall))
        for cover in covers:
            x, y = max(cover[0], left), max(cover[1], top)
            across, down = min(cover[2], right) - x, min(cover[3], bottom) - y
            if across > 0 and down > 0:
                paper.fill(Path().round_rect(EDGE + (x - left) * zoom, EDGE + (y - top) * zoom,
                                             across * zoom, down * zoom, 0), back)
        data = paper.pixels()
        buffer = self.buffers.thing(9, len(data), data, types=(w.UINT, ctypes.c_char_p))
        bitmap = self.bitmaps.thing(9, buffer.pointer, BGRA8, paper.width, paper.height,
                                    types=(P, ctypes.c_int, ctypes.c_int, ctypes.c_int))
        result = _wait(self.engine.thing(6, bitmap.pointer, types=(P,)))
        found = []
        for line in _each(result.thing(6)):
            words = [(word.get(6, RectF), _text(word, 7)) for word in _each(line.thing(6))]
            found += _group([(left + (box.x - EDGE) / zoom, left + (box.x + box.width - EDGE) / zoom,
                              box.height / zoom, text) for box, text in words])
        return found


def _group(words: list[tuple]) -> list[tuple]:
    """(左, 右, 高さ, 文字) を、すき間の広い所で分けてつなぐ。日本語は1文字ずつ返ってくる。"""
    groups, size = [], max((word[2] for word in words), default=0)
    for left, right, _, text in words:
        if groups and left - groups[-1][1] < size * 0.7:
            begin, _, before = groups[-1]
            space = " " if before[-1:].isascii() and text[:1].isascii() else ""
            groups[-1] = begin, right, before + space + text
        else:
            groups.append((left, right, text))
    return groups


def _color_at(surface: Surface, x: int, y: int) -> str:
    at = surface.address + (y * surface.width + x) * 4
    blue, green, red = ctypes.string_at(at, 3)
    return f"#{red:02x}{green:02x}{blue:02x}"


def _wait(work: Thing) -> Thing:
    """終わるまで待って、結果を受け取る。"""
    state = Thing(P())
    work.call(0, _guid("00000036-0000-0000-c000-000000000046"), ctypes.byref(state.pointer), types=(P, OUT))
    until = time.monotonic() + LONGEST_WAIT
    while (status := state.get(7, ctypes.c_int).value) == 0:
        if time.monotonic() > until:
            state.call(9)
            raise OSError("文字の読み取りが終わりません")
        time.sleep(0.003)
    if status != 1:
        raise OSError("文字を読み取れませんでした")
    return work.thing(8)
