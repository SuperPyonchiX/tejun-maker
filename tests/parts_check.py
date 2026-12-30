"""部品への問い合わせ（look.py）を、画面がつながっていなくても確かめる。押したり打ったりはしない。

    python tests/parts_check.py [excel]

確認用の窓（form.py）を開き、「ユーザー名」の欄の中身・選ばれている文字・変換中かと、パスワード欄の場所を聞く。
コピーした画像の受け取り（win.py）も、使っている人のクリップボードとは別に作ったものを使って確かめる。
excel を付けると、確認用の表を Excel で開き、セルの中身と数式も聞く（Excel がもう開いていれば飛ばす）。
終了コードは、0 が合格、1 が不合格。
"""

import ctypes
import struct
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes as w
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
TITLE = "確認用の窓（部品）"


def clipboard() -> int:
    """コピーした画像の受け取り。別のウィンドウ ステーション（クリップボードを1つずつ持つ、窓の置き場）へ移ってから行う。

    移れたことを確かめられなければ、使っている人のクリップボードに触らないよう、何もせずに終える。
    """
    api, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    for function, result, *arguments in (
            (api.CreateWindowStationW, w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID),
            (api.SetProcessWindowStation, w.BOOL, w.HANDLE), (api.GetProcessWindowStation, w.HANDLE),
            (api.GetUserObjectInformationW, w.BOOL, w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPDWORD),
            (api.CreateDesktopW, w.HANDLE, w.LPCWSTR, w.LPCWSTR, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID),
            (api.SetThreadDesktop, w.BOOL, w.HANDLE), (api.OpenClipboard, w.BOOL, w.HWND), (api.EmptyClipboard, w.BOOL),
            (api.SetClipboardData, w.HANDLE, w.UINT, w.HANDLE), (api.CloseClipboard, w.BOOL),
            (kernel.GlobalAlloc, w.HANDLE, w.UINT, ctypes.c_size_t), (kernel.GlobalLock, w.LPVOID, w.HANDLE),
            (kernel.GlobalUnlock, w.BOOL, w.HANDLE)):
        function.restype, function.argtypes = result, arguments

    def place() -> str:
        name = ctypes.create_unicode_buffer(256)
        api.GetUserObjectInformationW(api.GetProcessWindowStation(), 2, name, ctypes.sizeof(name), None)
        return name.value
    before, station = place(), api.CreateWindowStationW(None, 0, 0x37F, None)
    if not (station and api.SetProcessWindowStation(station) and before and place() not in ("", before)):
        print("飛ばし  コピーした画像の受け取り（別の置き場を作れない）", before, place(), ctypes.get_last_error())
        return 0
    desktop = api.CreateDesktopW("tejun-check", None, None, 0, 0x1FF, None)
    print("  置き場", before, "から", place(), "へ。画面", bool(desktop and api.SetThreadDesktop(desktop)))
    from tejun import picture
    from tejun.win import copied_picture
    from test_core import colors
    folder = Path(tempfile.mkdtemp(prefix="tejun-copied-"))

    def put(kind: int = 0, data: bytes = b"") -> None:
        for _ in range(50):
            if api.OpenClipboard(None):
                break
            time.sleep(0.02)
        api.EmptyClipboard()
        if kind:
            memory = kernel.GlobalAlloc(2, len(data))
            ctypes.memmove(kernel.GlobalLock(memory), data, len(data))
            kernel.GlobalUnlock(memory)
            if not api.SetClipboardData(kind, memory):
                print("  置けません", kind, ctypes.get_last_error())
        api.CloseClipboard()

    def taken() -> list | None:
        """受け取った画像の、大きさと四すみの色。"""
        if not (path := copied_picture(folder)):
            return None
        size = picture.bring(path, folder / "a.png")
        at = colors(folder / "a.png")[2]
        return [size, at(0, 0), at(size[0] - 1, 0), at(0, size[1] - 1), at(size[0] - 1, size[1] - 1)]
    wide, tall, passed = 60, 40, True
    paint = lambda x, y: (b"\x00\x00\xff", b"\x00\xff\x00", b"\xff\x00\x00", b"\xff\xff\xff")[(x >= wide // 2) + 2 * (y >= tall // 2)]
    rows = [b"".join(paint(x, y) + b"\xff" for x in range(wide)) for y in reversed(range(tall))]        # 下の行から並ぶ
    head = struct.pack("<IiiHHIIiiII", 40, wide, tall, 1, 32, 0, 0, 0, 0, 0, 0)
    newer = struct.pack("<IiiHHIIiiIIIIII", 124, wide, tall, 1, 32, 3, wide * tall * 4, 0, 0, 0, 0,
                        0xFF0000, 0xFF00, 0xFF, 0xFF000000) + struct.pack("<I", 0x73524742) + bytes(36 + 12 + 16)
    wanted = [[wide, tall], "#ff0000", "#00ff00", "#0000ff", "#ffffff"]
    picture_file = folder / "写真 1.png"
    put(8, head + b"".join(rows))
    picture.bring(copied_picture(folder), picture_file)
    dropped = struct.pack("<IiiII", 20, 0, 0, 0, 1) + f"{picture_file}\0\0".encode("utf-16-le")
    for name, kind, data, answer in (
            ("何も無い", 0, b"", None), ("文字だけ", 13, "文字\0".encode("utf-16-le"), None),
            ("画像", 8, head + b"".join(rows), wanted), ("新しい形の画像", 17, newer + b"".join(rows), wanted),
            ("画像のファイル", 15, dropped, wanted)):
        put(kind, data)
        found = taken()
        passed = passed and found == answer
        print("合格" if found == answer else "不合格", " コピーした物の受け取り:", name, "" if found == answer else found)
    put()
    return 0 if passed else 1


def excel() -> bool:
    """セルの名前・中身・数式の答え方。"""
    from app_check import make_file, program
    from tejun.look import P, VARIANT, Looker, oleaut32
    from tejun.win import ENUMPROC, user32
    from tejun.words import DATA_ITEM, Target
    from windows_check import popup
    if popup("XLMAIN"):
        print("Excel が開いているので、飛ばします")
        return True
    folder = Path(tempfile.mkdtemp(prefix="tejun-excel-"))
    file = make_file(folder / "部品の確認.xlsx", '<row r="1"><c r="A1" t="inlineStr"><is><t>見本</t></is></c></row>'
                                             '<row r="2"><c r="A2"><f>1+2</f><v>3</v></c></row>')
    process = subprocess.Popen([program("excel.exe"), "/x", str(file)])
    found, window = {}, None
    try:
        until = time.monotonic() + 40
        while not window and time.monotonic() < until:
            time.sleep(0.5)
            window = popup("XLMAIN")
        time.sleep(4)
        sheets = []

        def each(child, _):
            name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(child, name, 64)
            print("  Excel の中の窓:", name.value)
            sheets.extend([child] if name.value == "EXCEL7" else [])
            return True
        ctypes.windll.user32.EnumChildWindows(w.HWND(window), ENUMPROC(each), 0)
        looker = Looker()
        oleaut32.SysAllocString.restype, oleaut32.SysAllocString.argtypes = P, (w.LPCWSTR,)
        root = looker.main.thing(6, sheets[0], types=(w.HWND,))
        for name in "A1", "A2", "A3":
            wanted = looker.main.thing(23, 30005, VARIANT(8, (0, 0, 0), oleaut32.SysAllocString(name), None),
                                       types=(ctypes.c_int, VARIANT))
            cell = root.thing(5, 4, wanted.pointer, types=(ctypes.c_int, P))
            role = cell and cell.get(21, ctypes.c_int).value
            found[name] = cell and (role == DATA_ITEM, looker.value(cell, Target(name, DATA_ITEM)))
            print("  セル", name, role, found[name], "同じ名前で探し直せる", cell and bool(looker.cell(cell, Target(
                name, DATA_ITEM, (0, 0, 9, 9)))))
        print("  数式を聞く番号", looker.formula)
    finally:
        if window:
            ctypes.windll.user32.PostMessageW(w.HWND(window), 0x0010, 0, 0)     # ふつうに閉じる
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()                   # 保存するかを聞かれている。確認用の表だけの Excel なので、捨ててよい
            print("  Excel が閉じないので、終わらせました")
    return found == {"A1": (True, "見本"), "A2": (True, "=1+2"), "A3": (True, "")}


def main() -> int:
    from form import PARTS
    from tejun.look import TEXT_EDIT_PATTERN, TEXT_PATTERN, Looker
    from tejun.win import ENUMPROC, user32
    from tejun.words import EDIT, Target
    form = subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "tests/form.py"), TITLE])
    try:
        until, window, children = time.monotonic() + 10, None, []
        while not window and time.monotonic() < until:
            time.sleep(0.2)
            window = user32.FindWindowW("TejunForm", TITLE)
        time.sleep(1)
        ctypes.windll.user32.EnumChildWindows(w.HWND(window), ENUMPROC(lambda child, _: children.append(child) or True), 0)
        looker, handle = Looker(), children[[name for _, name, *_ in PARTS].index("sample-user")]
        thing = looker.main.thing(6, handle, types=(w.HWND,))
        for number in TEXT_PATTERN, TEXT_EDIT_PATTERN:
            print("  答えられる問い合わせ", number, bool(thing.thing(16, number, types=(ctypes.c_int,))))
        found = [looker.value(thing, Target(role=EDIT)), looker.selected(thing)]
        ctypes.windll.user32.SendMessageW(w.HWND(handle), 0x00B1, 0, -1)         # 全部選ぶ
        found += [looker.selected(thing), looker.composing(thing)]
        secret = children[[name for _, name, *_ in PARTS].index("sample-secret")]
        hidden = looker.secrets(window)
        ctypes.windll.user32.SendMessageW(w.HWND(secret), 0x00CC, 0, 0)          # 伏せ字をやめる
        time.sleep(0.2)
        shown = looker.secrets(window)
        print("  パスワード欄", hidden, "見えたまま", shown)
    finally:
        form.kill()
    passed = len(hidden) == 1 and shown == hidden and found == ["sample-user", "", "sample-user", False]
    print("合格" if passed else "不合格", found, flush=True)
    passed = not subprocess.call([sys.executable, "-X", "utf8", __file__, "--clipboard"]) and passed
    if "excel" in sys.argv:
        answered = excel()
        print("合格" if answered else "不合格", "Excel")
        passed = passed and answered
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(clipboard() if "--clipboard" in sys.argv else main())
