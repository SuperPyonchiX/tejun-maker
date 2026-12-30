"""押した物の名前と、パスワード欄の場所を、Windows の UI Automation に聞く。

COM の部品の関数は番号で呼ぶ。番号は UIAutomationClient.h の並び（先頭の3つは IUnknown）。
1つの Looker は、作ったスレッドだけで使う。
"""

import ctypes
import logging
import re
import uuid
from ctypes import wintypes as w

from .words import DATA_ITEM, DOCUMENT, EDIT, PRESSABLE, Target

log = logging.getLogger("look")
P, OUT = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
IS_PASSWORD, IS_VALUE, VALUE, READ_ONLY = 30019, 30043, 30045, 30046
CONTROL_TYPE = 30003
TEXT_PATTERN, TEXT_EDIT_PATTERN = 10014, 10032
MOST_TEXT = 20000                # これより長い文書は、中身を比べない
CLIMB = 5
MOST = 60                        # 1つの窓で調べるパスワード欄の上限
MOST_FIELDS = 100                # 名前を見る入力欄の上限
# 「表示」を押した欄は、パスワード欄と名乗らなくなる。名前でも見分ける
SECRET_NAME = re.compile(r"パス(ワード|コード|フレーズ)|暗証|合言葉|pass(word|code|phrase|wd)|\bPIN\b", re.I)
FORMULA = "E244641A-2785-41E9-A4A7-5BE5FE531507"         # Excel がセルの数式を答える問い合わせ

ole32, oleaut32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("oleaut32")
oleaut32.SysFreeString.argtypes, oleaut32.SysFreeString.restype = (P,), None
ole32.CoCreateInstance.argtypes = (P, P, w.DWORD, P, OUT)
ole32.CoCreateInstance.restype = ctypes.HRESULT


class VARIANT(ctypes.Structure):
    _fields_ = [("kind", w.WORD), ("reserved", w.WORD * 3), ("value", ctypes.c_longlong), ("rest", P)]


def _guid(text: str):
    return (ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le)


class PROPERTY(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_ubyte * 16), ("name", w.LPCWSTR), ("kind", ctypes.c_int)]


class Thing:
    """COM の部品。手放すと Release する。"""

    def __init__(self, pointer):
        self.pointer = pointer

    def call(self, number: int, *arguments, types=()) -> None:
        table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(P))).contents
        ctypes.WINFUNCTYPE(ctypes.HRESULT, P, *types)(table[number])(self.pointer, *arguments)

    def get(self, number: int, kind):
        value = kind()
        self.call(number, ctypes.byref(value), types=(P,))
        return value

    def thing(self, number: int, *arguments, types=()) -> "Thing | None":
        found = P()
        self.call(number, *arguments, ctypes.byref(found), types=(*types, OUT))
        return Thing(found) if found.value else None

    def text(self, number: int) -> str:
        return _taken(self.get(number, P))

    def __del__(self):
        if self.pointer:
            table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(P))).contents
            ctypes.WINFUNCTYPE(w.ULONG, P)(table[2])(self.pointer)


def _taken(text) -> str:
    """受け取った文字（BSTR）を写して、手放す。"""
    if not text.value:
        return ""
    try:
        return ctypes.wstring_at(text.value)
    finally:
        oleaut32.SysFreeString(text)


def _rect(thing: Thing) -> tuple:
    rect = thing.get(43, w.RECT)
    return rect.left, rect.top, rect.right, rect.bottom


class Looker:
    def __init__(self):
        ole32.CoInitializeEx(None, 0)
        found = P()
        try:                                 # 応答しないアプリを、いつまでも待たない
            ole32.CoCreateInstance(_guid("E22AD333-B25F-460C-83D0-0581107395C9"), None, 1,
                                   _guid("34723AFF-0C9D-49D0-9896-7AB52DF8CD8A"), ctypes.byref(found))
            self.main = Thing(found)
            self.main.call(61, 1500, types=(w.DWORD,))
            self.main.call(63, 1500, types=(w.DWORD,))
        except OSError:
            found = P()
            ole32.CoCreateInstance(_guid("FF48DBA4-60EF-4201-AA87-54103EEF594E"), None, 1,
                                   _guid("30CBE57D-D9D0-452A-AB13-7AC5AC4825EE"), ctypes.byref(found))
            self.main = Thing(found)
        self.walker = self.main.thing(14)
        self.secret, self.edits = (
            self.main.thing(23, number, VARIANT(kind, (0, 0, 0), value, None), types=(ctypes.c_int, VARIANT))
            for number, kind, value in ((IS_PASSWORD, 11, 0xFFFF), (CONTROL_TYPE, 3, EDIT)))
        self.formula = 0                     # 数式を聞く番号。Excel のセルに初めて聞くときに調べる

    def at(self, point: tuple) -> Target:
        """その場所にある物。文字や絵の部分に当たったら、それを含むボタンなどまでさかのぼる。"""
        thing = self.main.thing(7, w.POINT(*point), types=(w.POINT,))
        first = None
        for _ in range(CLIMB):
            if not thing:
                break
            one = Target(thing.text(23), thing.get(21, ctypes.c_int).value, _rect(thing),
                         bool(thing.get(35, w.BOOL).value))
            first = first or one
            if one.password or one.role in PRESSABLE:
                # 名前の無いボタンは、中に書いてある文字の名前を借りる
                return one if one.name.strip() or not first.name.strip() else Target(
                    first.name, one.role, one.rect, one.password)
            thing = self.walker.thing(3, thing.pointer, types=(P,))
        return first or Target()

    def focused(self) -> tuple:
        """(いま文字を打つ所の部品, その Target)。無ければ (None, Target())。"""
        thing = self.main.thing(8)
        if not thing:
            return None, Target()
        return thing, Target(thing.text(23), thing.get(21, ctypes.c_int).value, _rect(thing),
                             bool(thing.get(35, w.BOOL).value))

    def same(self, first: Thing, second: Thing) -> bool:
        found = w.BOOL()
        try:
            self.main.call(3, first.pointer, second.pointer, ctypes.byref(found), types=(P, P, P))
        except OSError:
            return False                     # もう無くなった部品
        return bool(found.value)

    def value(self, thing: Thing, target: Target) -> str | None | bool:
        """欄の中身。答えない部品なら None、書き換えられない部品なら False。"""
        if target.password:
            return None
        if target.role == DATA_ITEM and (formula := self._formula(thing)):
            return formula
        if self._property(thing, IS_VALUE):
            if self._property(thing, READ_ONLY):
                return False
            if target.role != DOCUMENT:      # 文書の部品は、中身ではなく場所を答えることがある
                return (self._property(thing, VALUE) or "").replace("\r\n", "\n").replace("\r", "\n")
        pattern = thing.thing(16, TEXT_PATTERN, types=(ctypes.c_int,))
        whole = pattern.thing(7) if pattern else None
        if not whole:
            return None
        found = P()
        whole.call(12, MOST_TEXT, ctypes.byref(found), types=(ctypes.c_int, P))
        text = _taken(found)
        return text.replace("\r\n", "\n").replace("\r", "\n") if len(text) < MOST_TEXT else None

    def selected(self, thing: Thing) -> str:
        """選ばれている文字。前後の空きは除く。"""
        try:
            pattern = thing.thing(16, TEXT_PATTERN, types=(ctypes.c_int,))
            ranges = pattern.thing(5) if pattern else None
            if not ranges or not ranges.get(3, ctypes.c_int).value:
                return ""
            found = P()
            ranges.thing(4, 0, types=(ctypes.c_int,)).call(12, MOST_TEXT, ctypes.byref(found), types=(ctypes.c_int, P))
            return _taken(found).strip()
        except OSError:
            return ""

    def composing(self, thing: Thing) -> bool:
        """日本語の変換の途中か。答えない部品では、いつも False。"""
        try:
            pattern = thing.thing(14, TEXT_EDIT_PATTERN, _guid("17E21576-996C-4870-99D9-BFF323380C06"),
                                  types=(ctypes.c_int, P))
            found = pattern.thing(9) if pattern else None
            if not found:
                return False
            text = P()
            found.call(12, 2, ctypes.byref(text), types=(ctypes.c_int, P))
            return bool(_taken(text))
        except OSError:
            return False

    def cell(self, thing: Thing, target: Target) -> Thing | None:
        """表のセル。thing が、選び直した別のセルを指すようになっていたら、もとの場所から探す。"""
        try:
            if thing.text(23) == target.name:
                return thing
        except OSError:
            pass
        left, top, right, bottom = target.rect
        thing = self.main.thing(7, w.POINT((left + right) // 2, (top + bottom) // 2), types=(w.POINT,))
        for _ in range(CLIMB):
            if not thing or thing.get(21, ctypes.c_int).value == DATA_ITEM and thing.text(23) == target.name:
                return thing
            thing = self.walker.thing(3, thing.pointer, types=(P,))
        return None

    def _formula(self, thing: Thing) -> str:
        """セルの数式。数式でないか、答えない表なら空。"""
        try:
            if not self.formula:
                self.formula = -1
                made, number = P(), ctypes.c_int()
                ole32.CoCreateInstance(_guid("6E29FABF-9977-42D1-8D0E-CA7E61AD87E6"), None, 1,
                                       _guid("8609C4EC-4A1A-4D88-A357-5A66E060E1CF"), ctypes.byref(made))
                Thing(made).call(3, ctypes.byref(PROPERTY(_guid(FORMULA), "CellFormula", 3)), ctypes.byref(number),
                                 types=(P, P))
                self.formula = number.value
            found = self._property(thing, self.formula) if self.formula > 0 else ""
            return found if isinstance(found, str) and found.startswith("=") else ""
        except OSError:
            return ""

    def _property(self, thing: Thing, number: int):
        """真偽か文字の値。ほかの種類は None。"""
        found = VARIANT()
        thing.call(10, number, ctypes.byref(found), types=(ctypes.c_int, P))
        if found.kind == 11:
            return bool(found.value & 0xFFFF)
        return _taken(P(found.value)) if found.kind == 8 else None

    def secrets(self, window) -> list[tuple]:
        """窓の中の、パスワード欄の場所。名前からパスワードと分かる欄も入れる。"""
        root, rects = self.main.thing(6, window, types=(w.HWND,)), []
        for condition, most, named in (self.secret, MOST, False), (self.edits, MOST_FIELDS, True):
            found = root.thing(6, 4, condition.pointer, types=(ctypes.c_int, P)) if root else None
            for number in range(min(most, found.get(3, ctypes.c_int).value) if found else 0):
                thing = found.thing(4, number, types=(ctypes.c_int,))
                if not thing or named and not SECRET_NAME.search(thing.text(23)):
                    continue
                rect = _rect(thing)
                if rect[2] - rect[0] > 2 and rect[3] - rect[1] > 2 and rect not in rects:
                    rects.append(rect)
        return rects
