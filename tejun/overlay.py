"""記録中のバーを出すウィンドウ。使っているアプリの前面を奪わず、撮った画面にも写らない。

1画素ごとに透けるウィンドウ（UpdateLayeredWindow）へ、bar.py の絵をそのまま渡す。
"""

import ctypes
import itertools
import logging
from ctypes import wintypes as w

from .bar import MARGIN, Bar
from .draw import Surface
from .style import Skin
from .win import (BITMAPINFOHEADER, BLENDFUNCTION, WNDPROC, gdi32, make_window, user32)

log = logging.getLogger("overlay")

EDGE = 22                        # 画面の下の端からバーまで（拡大率 1 のとき）
TICK_MS = 60
LIT = 5                          # 撮れたことを、縁の色で知らせる長さ（TICK_MS の何回分）
WS_POPUP, WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x80000000, 0x20, 0x80000
# 最前面・タスクバーに出さない・前面にならない・透ける
EX_STYLE = 0x8 | 0x80 | 0x08000000 | WS_EX_LAYERED | WS_EX_TRANSPARENT
WM_SETCURSOR, WM_MOUSEACTIVATE, MA_NOACTIVATE = 0x0020, 0x0021, 3
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_CAPTURECHANGED = 0x0200, 0x0201, 0x0202, 0x0215
GWL_EXSTYLE, EXCLUDE_FROM_CAPTURE = -20, 0x11
serial = itertools.count(1)       # 窓の種類の名前は、作るたびに変える。同じ名前だと、前の窓の消えた関数が呼ばれる


class Overlay:
    """tkinter のスレッドだけで使う。pressed(名前) は done / pause / camera / undo。

    share は、前に動かした所（動ける範囲の中での割合 [横, 縦]）。動かしたら、moved(share) で知らせる。
    """

    def __init__(self, root, scale: float, skin: Skin, area: tuple, pressed, share: list, moved):
        self.root, self.pressed, self.area, self.moved = root, pressed, area, moved
        self.bar = Bar(scale, skin)
        width, height = self.bar.width, self.bar.height
        self.size = w.SIZE(width, height)
        self.at = self._start(share)
        self.held = None                     # つまんだ所（バーの左上から）
        self.dropped, self.lit = False, 0
        self.hand, self.arrow, self.cross = (user32.LoadCursorW(None, number) for number in (32649, 32512, 32646))
        self.procedure = WNDPROC(self._message)  # 窓より先に消えると落ちるので、持っておく
        self.window = make_window(f"TejunBar{next(serial)}", self.procedure, style=WS_POPUP, extended=EX_STYLE,
                                  size=(width, height))
        # Windows 10 2004 より前では効かない。そのときは、バーが画面に写り込む
        self.unseen = bool(user32.SetWindowDisplayAffinity(self.window, EXCLUDE_FROM_CAPTURE))
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32)
        bits = ctypes.c_void_p()
        self.dc = gdi32.CreateCompatibleDC(None)
        self.bitmap = gdi32.CreateDIBSection(self.dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        if not self.bitmap:
            raise ctypes.WinError(ctypes.get_last_error())
        self.old = gdi32.SelectObject(self.dc, self.bitmap)
        self.surface = Surface(width, height, bits.value)
        self.through, self.clicks, self.pushed, self.job = True, [], "", None
        self.update()
        user32.ShowWindow(self.window, 4)
        user32.SetWindowPos(self.window, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        self._tick()

    def _limits(self) -> tuple:
        """バーの左上を置ける範囲。影の分は、画面の外に出てよい。"""
        (left, top, right, bottom), edge = self.area, round(MARGIN * self.bar.scale)
        return left - edge, top - edge, right - self.bar.width + edge, bottom - self.bar.height + edge

    def _start(self, share: list) -> tuple[int, int]:
        left, top, right, bottom = self._limits()
        if len(share) == 2 and all(isinstance(value, (int, float)) and 0 <= value <= 1 for value in share):
            return round(left + (right - left) * share[0]), round(top + (bottom - top) * share[1])
        return (left + right) // 2, bottom - round(EDGE * self.bar.scale)

    def light(self) -> None:
        """1枚撮れたことを知らせる。次の update で描く。"""
        self.lit, self.bar.lit = LIT, True

    def update(self, **values) -> None:
        for name, value in values.items():
            setattr(self.bar, name, value)
        self.bar.paint(self.surface)
        self.surface.flush()
        user32.UpdateLayeredWindow(
            self.window, None, ctypes.byref(w.POINT(*self.at)), ctypes.byref(self.size), self.dc,
            ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(BLENDFUNCTION(0, 0, 255, 1)), 2)

    def _tick(self) -> None:
        self.job = self.root.after(TICK_MS, self._tick)
        point = w.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        x, y = point.x - self.at[0], point.y - self.at[1]
        through = not self.bar.inside(x, y) and not self.held
        if through != self.through:          # バーの外側の影では、下のアプリを押せるようにする
            self.through = through
            style = user32.GetWindowLongPtrW(self.window, GWL_EXSTYLE)
            user32.SetWindowLongPtrW(self.window, GWL_EXSTYLE, style | WS_EX_TRANSPARENT if through else
                                     style & ~WS_EX_TRANSPARENT)
        self.lit -= self.lit > 0
        hover = "grip" if self.held else self.bar.hit(x, y)
        if hover != self.bar.hover or self.bar.lit and not self.lit:
            self.update(hover=hover, lit=self.lit > 0)
        if self.dropped:
            self.dropped = False
            left, top, right, bottom = self._limits()
            self.moved([round((self.at[0] - left) / max(1, right - left), 4),
                        round((self.at[1] - top) / max(1, bottom - top), 4)])
        clicks, self.clicks = self.clicks, []
        for name in clicks:
            self.pressed(name)

    def close(self) -> None:
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
            user32.DestroyWindow(self.window)
            del self.surface
            gdi32.SelectObject(self.dc, self.old)
            gdi32.DeleteObject(self.bitmap)
            gdi32.DeleteDC(self.dc)

    # Windows から呼ばれる。ここから tkinter を呼ぶと落ちるので、印だけ残す
    def _message(self, window, message, wparam, lparam) -> int:
        try:
            if message == WM_MOUSEACTIVATE:
                return MA_NOACTIVATE
            if message in (WM_LBUTTONDOWN, WM_MOUSEMOVE, WM_LBUTTONUP):
                x, y = (ctypes.c_short(lparam >> shift & 0xFFFF).value for shift in (0, 16))
                if message == WM_LBUTTONDOWN:
                    self.pushed = self.bar.hit(x, y)
                    if self.pushed == "grip":
                        self.held = x, y
                        user32.SetCapture(window)
                elif message == WM_MOUSEMOVE:
                    if self.held:
                        self._slide()
                elif self.held:
                    self._drop()
                    user32.ReleaseCapture()
                elif (name := self.bar.hit(x, y)) and name == self.pushed != "grip":
                    self.clicks.append(name)
                return 0
            if message == WM_CAPTURECHANGED and self.held:
                self._drop()
            if message == WM_SETCURSOR:
                hover = self.bar.hover
                user32.SetCursor(self.cross if hover == "grip" else self.hand if hover else self.arrow)
                return 1
        except Exception:
            log.exception("バーの処理に失敗しました")
        return user32.DefWindowProcW(window, message, wparam, lparam)

    def _slide(self) -> None:
        """つまんだまま動かした。画面の外へは出さない。"""
        point = w.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        left, top, right, bottom = self._limits()
        self.at = (max(left, min(point.x - self.held[0], right)), max(top, min(point.y - self.held[1], bottom)))
        user32.SetWindowPos(self.window, None, *self.at, 0, 0, 0x0001 | 0x0004 | 0x0010)

    def _drop(self) -> None:
        self.held, self.dropped = None, True
