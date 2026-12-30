"""画面を写す。座標はどれも、拡大率を掛ける前の実際の画素。"""

import ctypes
import functools
import math
import os
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

from .draw import RGB32, Surface
from .win import (BITMAPINFOHEADER, ENUMPROC, GUITHREADINFO, MONITORINFO, dwmapi, gdi32, imm32, kernel32, process_of,
                  user32, version)

SRCCOPY = 0x00CC0020
BARE = {"Progman", "WorkerW"}                # デスクトップ
# 日本語の変換の候補を出す窓。(種類, プログラム)。題は、Windows の言語によって違う
CHOICES = (("Microsoft.IME.UIManager.CandidateWindow.Host", ""), ("Microsoft.IME.CandidateWindow.View", ""),
           ("Windows.UI.Core.CoreWindow", "textinputhost.exe"))
ROUND = sys.getwindowsversion().build >= 22000    # Windows 11 の窓は、角が丸い


def see_real_pixels() -> None:
    """このスレッドだけ、モニターごとの拡大率をそのまま扱う。"""
    try:
        change = user32.SetThreadDpiAwarenessContext
        change.restype, change.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
        change(-4)
    except AttributeError:
        pass                                 # Windows 10 1607 より前


class Prompt:
    """記録している間だけ、スレッドの順番待ちを短くする。

    Python は、1本のスレッドが計算を続けている間、ほかを待たせる。待つ長さは switchinterval で決まるが、
    Windows の時計の刻み（ふつう 15.6 ミリ秒）より短くはならないので、刻みも細かくしてもらう。
    """

    def __init__(self):
        self.on = False

    def start(self) -> None:
        if not self.on:
            self.on, self.usual = True, sys.getswitchinterval()
            ctypes.WinDLL("winmm").timeBeginPeriod(1)
            sys.setswitchinterval(0.001)

    def stop(self) -> None:
        if self.on:
            self.on = False
            sys.setswitchinterval(self.usual)
            ctypes.WinDLL("winmm").timeEndPeriod(1)


def hook_limit() -> float:
    """マウスのフックが、Windows に外されずに使える秒数。設定が無ければ 0.3 秒とみなす。"""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            return min(1.0, int(winreg.QueryValueEx(key, "LowLevelHooksTimeout")[0]) / 1000)
    except (OSError, ValueError):
        return 0.3


class Shot:
    """画面の一部の写し。rect は (左, 上, 右, 下)。"""

    def __init__(self, rect: tuple):
        self.rect = rect
        self.width, self.height = rect[2] - rect[0], rect[3] - rect[1]
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), self.width, -self.height, 1, 32)
        bits, source = ctypes.c_void_p(), user32.GetDC(None)
        target = gdi32.CreateCompatibleDC(source)
        self.bitmap = gdi32.CreateDIBSection(target, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        if not self.bitmap:
            gdi32.DeleteDC(target)
            user32.ReleaseDC(None, source)
            raise ctypes.WinError(ctypes.get_last_error())
        old = gdi32.SelectObject(target, self.bitmap)
        copied = gdi32.BitBlt(target, 0, 0, self.width, self.height, source, rect[0], rect[1], SRCCOPY)
        gdi32.SelectObject(target, old)
        gdi32.DeleteDC(target)
        user32.ReleaseDC(None, source)
        self.address = bits.value
        if not copied:
            raise ctypes.WinError(ctypes.get_last_error())

    def only(self, parts: list) -> None:
        """parts の中だけを残し、ほかは白くする。parts は (左, 上, 右, 下, 角の丸み) で、画面での位置。"""
        if not parts:
            return
        size, row = self.width * self.height * 4, self.width * 4
        old = ctypes.string_at(self.address, size)
        ctypes.memset(self.address, 0xFF, size)
        for left, top, right, bottom, radius in parts:
            for y in range(max(top, self.rect[1]), min(bottom, self.rect[3])):
                near = min(y - top, bottom - 1 - y)          # 上か下の辺からの近さ
                cut = 0
                if near < radius:
                    up = radius - near - 0.5
                    cut = math.ceil(radius - math.sqrt(radius * radius - up * up))
                begin = max(left + cut, self.rect[0]) - self.rect[0]
                end = min(right - cut, self.rect[2]) - self.rect[0]
                if end > begin:
                    at = (y - self.rect[1]) * row + begin * 4
                    ctypes.memmove(self.address + at, old[at:at + (end - begin) * 4], (end - begin) * 4)

    def bytes(self) -> bytes:
        return ctypes.string_at(self.address, self.width * self.height * 4)

    def paste(self, other: "Shot") -> None:
        """other が写している所を、その中身に置き換える。"""
        left, top = max(self.rect[0], other.rect[0]), max(self.rect[1], other.rect[1])
        right, bottom = min(self.rect[2], other.rect[2]), min(self.rect[3], other.rect[3])
        for y in range(top, bottom if right > left else top):
            ctypes.memmove(self.address + ((y - self.rect[1]) * self.width + left - self.rect[0]) * 4,
                           other.address + ((y - other.rect[1]) * other.width + left - other.rect[0]) * 4,
                           (right - left) * 4)

    def surface(self) -> Surface:
        """この写しに直接描く面。使い終わるまで、Shot を手放さないこと。"""
        return Surface(self.width, self.height, self.address, form=RGB32)

    def __del__(self):
        if getattr(self, "bitmap", None):
            gdi32.DeleteObject(self.bitmap)


class Frame:
    """Reel から取り出した1枚。Shot.paste に渡せる。"""

    def __init__(self, at: float, rect: tuple, pixels: bytes):
        self.at, self.rect, self.pixels = at, rect, pixels
        self.width, self.height = rect[2] - rect[0], rect[3] - rect[1]
        self.address = ctypes.cast(ctypes.c_char_p(pixels), ctypes.c_void_p).value

    def bytes(self) -> bytes:
        return self.pixels


class Reel:
    """画面の同じ所を、短い間隔で写し続けるための帯。

    Shot を何枚も作ると、1枚ごとに何度も Windows を呼び、そのたびにほかのスレッドに待たされる。
    写す先を先に全部作っておき、1枚を1回の呼び出しで写す。作るのも、写すのも、片付けるのも同じスレッドで。
    """

    def __init__(self, rect: tuple, frames: int):
        self.rect, self.times, self.next = rect, [0.0] * frames, 0
        self.width, self.height = rect[2] - rect[0], rect[3] - rect[1]
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), self.width, -self.height * frames, 1, 32)
        bits, self.source = ctypes.c_void_p(), user32.GetDC(None)
        gdi32.GdiSetBatchLimit(1)            # ためずに、すぐ写す
        self.target = gdi32.CreateCompatibleDC(self.source)
        self.bitmap = gdi32.CreateDIBSection(self.target, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        self.old = gdi32.SelectObject(self.target, self.bitmap) if self.bitmap else None
        self.address = bits.value

    def add(self) -> None:
        at, slot = time.monotonic(), self.next % len(self.times)
        if self.bitmap and gdi32.BitBlt(self.target, 0, slot * self.height, self.width, self.height,
                                        self.source, self.rect[0], self.rect[1], SRCCOPY):
            self.times[slot], self.next = at, self.next + 1

    def frames(self, since: float) -> list[Frame]:
        """since から後に写した分。古い順。"""
        size, slots = self.width * self.height * 4, len(self.times)
        order = [at % slots for at in range(max(0, self.next - slots), self.next)]
        return [Frame(self.times[slot], self.rect, ctypes.string_at(self.address + slot * size, size))
                for slot in order if self.times[slot] >= since]

    def close(self) -> None:
        if self.old:
            gdi32.SelectObject(self.target, self.old)
        if self.bitmap:
            gdi32.DeleteObject(self.bitmap)
        gdi32.DeleteDC(self.target)
        user32.ReleaseDC(None, self.source)


def cut(shot: Shot, rect: tuple) -> Frame:
    """shot の中の、rect の所。"""
    pixels, row = shot.bytes(), shot.width * 4
    left, wide = (rect[0] - shot.rect[0]) * 4, (rect[2] - rect[0]) * 4
    return Frame(0.0, rect, b"".join(pixels[y * row + left:y * row + left + wide]
                                     for y in range(rect[1] - shot.rect[1], rect[3] - shot.rect[1])))


CARET = 3                                    # 文字の印（カーソル）の幅。これより狭い違いは、文字の違いとみなさない


def gap(one, two) -> int:
    """同じ大きさの2枚で、違う画素の数。文字の印が付いたり消えたりしただけなら 0。"""
    first, second, row = one.bytes(), two.bytes(), one.width * 4
    found, left, right = 0, one.width, 0
    for at in range(0, len(first), row):
        if first[at:at + row] != second[at:at + row]:
            places = [x for x, (a, b) in enumerate(zip(memoryview(first)[at:at + row].cast("I"),
                                                       memoryview(second)[at:at + row].cast("I"))) if a != b]
            found, left, right = found + len(places), min(left, places[0]), max(right, places[-1])
    return found if right - left >= CARET else 0


def before_cleared(frames: list, since: float):
    """続けて写した中で、最後の文字まで写った1枚。frames の最後の1枚は、もう空になっているもの。

    since は、最後の文字が見えた時刻。それより後の写しがどれも空なら、その前の、文字のある1枚にする。
    文字のあるものが無ければ None。
    """
    full = None
    for frame in reversed(frames[:-1]):
        size = gap(frame, frames[-1])
        if full and (frame.at < since or size <= full[0]):
            break                            # 消えかけを写したときだけ、その前の1枚を使う
        if size:
            again, full = bool(full), (size, frame)
            if again:
                break
    return full[1] if full else None


def differ(first: bytes, second: bytes, width: int, most: int) -> bool:
    """同じ大きさの2枚で、違う画素が most より多いか。"""
    if len(first) != len(second):
        return True
    row, found = width * 4, 0
    for at in range(0, len(first), row):
        one, two = first[at:at + row], second[at:at + row]
        if one != two:
            found += sum(a != b for a, b in zip(memoryview(one).cast("I"), memoryview(two).cast("I")))
            if found > most:
                return True
    return False


def moved(old: Shot, new: Shot, hole: tuple, most: int) -> bool:
    """同じ所の2枚で、hole の外の画素が most より多く変わったか。"""
    first, second, row, found, edge = old.bytes(), new.bytes(), old.width * 4, 0, 8
    left, top, right, bottom = old.rect
    near = max(0, hole[0] - edge - left) * 4, min(old.width, max(0, hole[2] + edge - left)) * 4
    for y in range(old.height):
        at, inside = y * row, hole[1] - edge <= y + top < hole[3] + edge
        for begin, end in ((at, at + min(near[0], row)), (at + near[1], at + row)) if inside else ((at, at + row),):
            one, two = first[begin:end], second[begin:end]
            if one != two:
                found += sum(a != b for a, b in zip(memoryview(one).cast("I"), memoryview(two).cast("I")))
                if found > most:
                    return True
    return False


def class_of(window) -> str:
    name = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(window, name, len(name))
    return name.value


def title_of(window) -> str:
    name = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(window, name, len(name))
    return name.value


def over(window, area: tuple, near: tuple, scale: float, own: int) -> list:
    """window の上に重なっている窓。変換の候補や、入力の候補の一覧など。[(場所, 窓)]

    候補の窓は、EnumWindows にも出てこないことがある。near（打っている欄）のまわりの点ごとに、そこにある窓を聞く。
    """
    step, reach = round(40 * scale), round(420 * scale)
    left, top, right, bottom = (max(area[0], near[0] - reach), max(area[1], near[1] - reach),
                                min(area[2], near[2] + reach), min(area[3], near[3] + reach))
    found = [((x, y), root_at((x, y))) for y in range(top + 4, bottom, step) for x in range(left + 4, right, step)]
    return [(point, one) for point, one in found if one and one != window and process_of(one) != own]


def gone(places: list) -> bool:
    """over で見つけた窓のどれかが、もうその場所に無いか。"""
    return any(root_at(point) != one for point, one in places)


def changed(old: Shot, new: Shot) -> float:
    """同じ所の2枚で、違う画素の割合。4行に1行だけを見る。"""
    first, second, row, found = old.bytes(), new.bytes(), old.width * 4, 0
    for at in range(0, len(first), row * 4):
        one, two = first[at:at + row], second[at:at + row]
        if one != two:
            found += sum(a != b for a, b in zip(memoryview(one).cast("I"), memoryview(two).cast("I")))
    return found * 4 / (old.width * old.height)


def kana() -> bool:
    """いま打っている所で、日本語入力が使える状態か。変換中かを答えないアプリで使う。"""
    info, answer = GUITHREADINFO(ctypes.sizeof(GUITHREADINFO)), ctypes.c_size_t()
    user32.GetGUIThreadInfo(0, ctypes.byref(info))
    window = info.focus and imm32.ImmGetDefaultIMEWnd(info.focus)
    return bool(window and user32.SendMessageTimeoutW(window, 0x0283, 5, None, 0x2, 50, ctypes.byref(answer))
                and answer.value)


def _seen(window) -> bool:
    """見える窓か。別の仮想デスクトップの窓や、休んでいるストアのアプリは、見えない扱いになっている。"""
    hidden = w.DWORD()
    dwmapi.DwmGetWindowAttribute(window, 14, ctypes.byref(hidden), 4)
    return bool(user32.IsWindowVisible(window)) and not hidden.value


def choosing() -> bool:
    """日本語の変換の候補が出ているか。"""
    for kind, program in CHOICES:            # 同じ種類の窓がいくつもあり、見えないものが先に見つかることがある
        window = None
        while window := user32.FindWindowExW(None, window, kind, None):
            if _seen(window) and program in ("", program_of(process_of(window))):
                return True
    return False


def _see_through(window) -> bool:
    """画面の上に重ねて、後ろを見せる窓か（変換の候補、印を付ける道具など）。"""
    return bool(user32.GetWindowLongPtrW(window, -20) & 0x00080020) or any(
        class_of(window) == kind and program in ("", program_of(process_of(window))) for kind, program in CHOICES)


def is_tip(window) -> bool:
    return "tooltip" in class_of(window).lower()


def tip_near(point: tuple, own: int) -> str:
    """指していると出る説明の文字。point の近くに出ていなければ空。"""
    window, near = user32.WindowFromPoint(w.POINT(*point)), 60 * scale_at(point)
    for tip, (left, top, right, bottom) in layers(own):
        if is_tip(tip) and process_of(tip) == process_of(window) \
                and left - near <= point[0] <= right + near and top - near <= point[1] <= bottom + near:
            text, size = ctypes.create_unicode_buffer(300), ctypes.c_size_t()
            user32.SendMessageTimeoutW(tip, 0x000D, len(text), text, 0x2, 50, ctypes.byref(size))     # WM_GETTEXT
            return text.value
    return ""


def root_at(point: tuple):
    """その場所にある、いちばん外側の窓。"""
    window = user32.WindowFromPoint(w.POINT(*point))
    return user32.GetAncestor(window, 2) if window else None


def rect_of(window) -> tuple:
    """影を除いた、見た目どおりの窓の範囲。"""
    rect = w.RECT()
    if dwmapi.DwmGetWindowAttribute(window, 9, ctypes.byref(rect), ctypes.sizeof(rect)):
        user32.GetWindowRect(window, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def monitor_at(point: tuple) -> tuple:
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(user32.MonitorFromPoint(w.POINT(*point), 2), ctypes.byref(info))
    area = info.rcMonitor
    return area.left, area.top, area.right, area.bottom


def scale_at(point: tuple) -> float:
    """その場所のモニターの拡大率。"""
    try:
        x, y = w.UINT(96), w.UINT(96)
        monitor = user32.MonitorFromPoint(w.POINT(*point), 2)
        ctypes.WinDLL("shcore").GetDpiForMonitor(w.HMONITOR(monitor), 0, ctypes.byref(x), ctypes.byref(y))
        return max(1.0, x.value / 96)
    except (AttributeError, OSError):
        return 1.0


def layers(own: int) -> list[tuple]:
    """いま見えている窓の (窓, 範囲)。手前から順。own はこのアプリのプロセスで、含めない。"""
    found = []

    def each(window, _):
        if not user32.IsIconic(window) and _seen(window):
            rect = rect_of(window)
            if rect[2] - rect[0] > 8 and rect[3] - rect[1] > 8 and process_of(window) != own:
                found.append((window, rect))
        return True
    user32.EnumWindows(ENUMPROC(each), 0)
    return found


def _covers(outer: tuple, inner: tuple) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and outer[2] >= inner[2] and outer[3] >= inner[3]


def showing(stack: list[tuple], areas: list[tuple]) -> list:
    """areas のどこかに写っている窓。パスワード欄を探す相手。手前の1つに丸ごと隠れている窓は除く。"""
    found, solid = [], []                    # solid は、手前にあって後ろを見せない窓の範囲
    for window, rect in stack:
        parts = [part for part in ((max(rect[0], area[0]), max(rect[1], area[1]), min(rect[2], area[2]),
                                    min(rect[3], area[3])) for area in areas) if part[2] > part[0] and part[3] > part[1]]
        if any(not any(_covers(front, part) for front in solid) for part in parts):
            found.append(window)
        if not _see_through(window):
            solid.append(rect)
    return found


def _popups(window, front, stack: list[tuple]) -> list:
    """window と一緒に開いているメニューなど。下の階層の項目を押したときに、上の階層も写すため。"""
    thread = user32.GetWindowThreadProcessId(window, None)
    return [one for one, _ in stack if one not in (window, front)
            and user32.GetWindowThreadProcessId(one, None) == thread
            and (class_of(one) == "#32768" or user32.GetWindow(one, 4) in (window, front))]


def range_for(point: tuple, window, whole: bool, stack: list[tuple]) -> tuple[tuple, list]:
    """(写す範囲, 残す所の並び)。残す所は (左, 上, 右, 下, 角の丸み) で、空なら全部残す。

    窓だけなら、使っている窓と、押した窓（メニューなど）を合わせた所。そのすき間には後ろの画面が写るので、
    残す所のほかは Shot.only で消す。
    """
    screen, scale = monitor_at(point), scale_at(point)
    if whole or not window or class_of(window) in BARE:
        return screen, []
    windows = [window]
    front = user32.GetForegroundWindow()
    # 開いたメニューや一覧は別の窓なので、元の窓と一緒に写す。別のアプリなら、押した窓だけ
    if front and front != window and process_of(front) == process_of(window) and class_of(front) not in BARE:
        windows += [front, *_popups(window, front, stack)]
    kept, edge = [], max(1, round(scale))    # 窓のふちは半透明で、後ろの画面が透ける
    for one in windows:
        left, top, right, bottom = rect_of(one)
        part = (max(left + edge, screen[0]), max(top + edge, screen[1]),
                min(right - edge, screen[2]), min(bottom - edge, screen[3]))
        if part[2] - part[0] >= 16 and part[3] - part[1] >= 16:
            kept.append((*part, round(8 * scale) if ROUND and not user32.IsZoomed(one) else 0))
    if not kept:
        return screen, []
    return (min(part[0] for part in kept), min(part[1] for part in kept),
            max(part[2] for part in kept), max(part[3] for part in kept)), kept


# --- アプリの名前 ---

@functools.lru_cache(256)
def _app_name(path: str) -> str:
    """ファイルに書かれた説明。「エクスプローラー」「メモ帳」など。"""
    size = version.GetFileVersionInfoSizeW(path, None)
    data = ctypes.create_string_buffer(size or 1)
    if size and version.GetFileVersionInfoW(path, 0, size, data):
        found, length = ctypes.c_void_p(), w.UINT()
        codes = []
        if version.VerQueryValueW(data, r"\VarFileInfo\Translation", ctypes.byref(found), ctypes.byref(length)):
            pairs = ctypes.cast(found, ctypes.POINTER(w.WORD))
            codes = [f"{pairs[n]:04x}{pairs[n + 1]:04x}" for n in range(0, length.value // 2, 2)]
        for code in [*codes, "041104b0", "040904b0"]:
            if version.VerQueryValueW(data, rf"\StringFileInfo\{code}\FileDescription", ctypes.byref(found),
                                      ctypes.byref(length)) and length.value > 1:
                text = ctypes.wstring_at(found.value).strip()
                if text:
                    return text
    return Path(path).stem


def _path_of(process_id: int) -> str:
    """プログラムのファイル。分からなければ空。"""
    process = kernel32.OpenProcess(0x1000, False, process_id) if process_id else None
    if not process:
        return ""
    try:
        text, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        return text.value if kernel32.QueryFullProcessImageNameW(process, 0, text, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(process)


@functools.lru_cache(maxsize=64)
def program_of(process_id: int) -> str:
    """プログラムのファイル名。小文字。"""
    return os.path.basename(_path_of(process_id)).lower()


def app_name(window) -> str:
    path = _path_of(process_of(window)) if window else ""
    # ストアのアプリは、この入れ物の中で動く。窓の題のほうが分かりやすい
    if os.path.basename(path).lower() == "applicationframehost.exe":
        return title_of(window)
    return _app_name(path) if path else ""


def system_name() -> str:
    build = sys.getwindowsversion().build
    return f"Windows {11 if build >= 22000 else 10}（ビルド {build}）"
