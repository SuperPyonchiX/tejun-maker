"""確認用の窓。見本の値だけが入った、ふつうの Windows の部品（入力欄・パスワード欄・ボタンなど）を並べる。

    python tests/form.py <題名>

「消えるボタン」、メニュー、一覧、「知らせを出す」で出る窓は、押すとすぐ無くなる。押す前に写せているかを見るため。
"""

import ctypes
import os
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tejun.win import WNDCLASSW, WNDPROC, make_window, user32

SIZE = 620, 500
CHILD, STOPS = 0x50000000, 0x00010000        # 子の窓で、見える。Tab で移れる
PARTS = (("STATIC", "ユーザー名(&U)", 0, (30, 24, 180, 24)), ("EDIT", "sample-user", 0x00800000, (30, 50, 400, 30)),
         ("STATIC", "パスワード(&P)", 0, (30, 96, 180, 24)), ("EDIT", "sample-secret", 0x00800020, (30, 122, 400, 30)),
         ("BUTTON", "つなぐ(&C)...", 0, (30, 180, 160, 38)),
         ("BUTTON", "次から自動でつなぐ", 0x3, (30, 240, 260, 28)), ("BUTTON", "表示", 0, (450, 122, 90, 30)),
         ("BUTTON", "知らせを出す", 0, (390, 180, 150, 38)), ("STATIC", "種類(&K)", 0, (320, 242, 70, 24)),
         ("COMBOBOX", "種類の一覧", 0x00200003, (392, 238, 170, 200)),
         ("BUTTON", "組み立てる", 0, (30, 290, 160, 38)),
         ("BUTTON", "キャンセル", 0xB, (210, 290, 160, 38)), ("BUTTON", "", 0xB, (390, 290, 50, 38)),
         ("STATIC", "連絡(&R)", 0, (30, 344, 60, 24)), ("EDIT", "下書き", 0x00800000, (92, 340, 180, 30)),
         ("TejunHollow", "見えない欄", 0x00800000, (450, 340, 130, 30)),
         ("STATIC", "届いた文字", 0, (30, 384, 560, 60)),
         ("BUTTON", "消えるボタン", 0, (210, 180, 160, 38)))      # 無くなると後ろがずれるので、最後に置く
# 名乗る名前とは違う文字が書いてあるボタンと、名前が無く、指すと説明が出る絵だけのボタン
MEMO, HOLLOW, CAME = "下書き", "見えない欄", "届いた文字"         # Enter で送ると空になる欄と、中身も名前も答えない欄
DRAWN, TIP = {"キャンセル": "コンパイル", "": "＋"}, "新しく作る (Ctrl+N)"
STOP, BUSY_SECONDS = "やめる", 0.6            # 「組み立てる」は、押したとたんにこの名前になり、その間は返事をしない
KINDS = "普通便", "定期便", "速達"
FILE_MENU, SEND_MENU = ("開く(&O)...", "閉じる(&C)"), ("圧縮フォルダー", "メールの相手")
RIGHT_MENU = "名前を変える(&M)", "写しを作る(&D)"      # この後ろに「送る」の下の階層が付く
PASTE_MENU, PASTED = ("元に戻す(&U)", "貼り付け(&P)"), "貼った文字"    # 「連絡」の欄を右クリックすると出る。クリップボードは使わない
NOTICE = "確認用の知らせ"


def menu(*items) -> int:
    """items は文字か、(文字, 下の階層のメニュー)。"""
    made = api.CreatePopupMenu()
    for number, item in enumerate(items, 100):
        text, inner = item if isinstance(item, tuple) else (item, None)
        api.AppendMenuW(w.HMENU(made), 0x10 if inner else 0, ctypes.c_size_t(inner or number), text)
    return made


class DRAWITEM(ctypes.Structure):
    _fields_ = [(name, w.UINT) for name in ("kind", "id", "item", "action", "state")] + [
        ("window", w.HWND), ("dc", w.HDC), ("rect", w.RECT), ("data", ctypes.c_size_t)]


class TOOLINFO(ctypes.Structure):
    _fields_ = [("size", w.UINT), ("flags", w.UINT), ("window", w.HWND), ("id", ctypes.c_size_t), ("rect", w.RECT),
                ("module", w.HINSTANCE), ("text", w.LPWSTR), ("data", w.LPARAM)]


class NOTIFY(ctypes.Structure):
    _fields_ = [("window", w.HWND), ("id", ctypes.c_size_t), ("code", w.UINT)]


def add_tip(window, button, text: str) -> None:
    """button を指していると、少しして text が出るようにする。出る所は、ボタンの下のほうに重ねる（main の TTN_SHOW）。"""
    ctypes.windll.comctl32.InitCommonControls()
    tip = user32.CreateWindowExW(0x8, "tooltips_class32", None, 0x80000003, 0, 0, 0, 0, window, None, None, None)
    tool = TOOLINFO(ctypes.sizeof(TOOLINFO), 0x11, window, button, text=text)
    api.SendMessageW(w.HWND(tip), 0x0432, 0, ctypes.byref(tool))


api = ctypes.WinDLL("user32")
api.CreatePopupMenu.restype = api.CreateMenu.restype = ctypes.c_size_t
api.BeginPaint.restype = api.GetNextDlgTabItem.restype = ctypes.c_size_t
api.AppendMenuW.argtypes = w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR


def main() -> int:
    user32.SetProcessDPIAware()
    children = {}

    def message(window, number, wparam, lparam):
        if number == 0x0111 and lparam == children.get("消えるボタン"):
            user32.DestroyWindow(lparam)
        if number == 0x0111 and lparam == children.get("表示"):      # 伏せ字をやめる
            ctypes.windll.user32.SendMessageW(w.HWND(children["sample-secret"]), 0x00CC, 0, 0)
            ctypes.windll.user32.InvalidateRect(w.HWND(children["sample-secret"]), None, True)
        if number == 0x0111 and lparam == children.get("知らせを出す"):
            user32.MessageBoxW(window, "これは確認用の知らせです。", NOTICE, 0x1)
        if number == 0x007B and wparam == window:                    # 右クリック
            api.TrackPopupMenu(w.HMENU(right), 0, ctypes.c_short(lparam & 0xFFFF).value,
                               ctypes.c_short(lparam >> 16 & 0xFFFF).value, 0, w.HWND(window), None)
            return 0
        if number == 0x002B:                                         # 自分で絵を描くボタン
            item = ctypes.cast(lparam, ctypes.POINTER(DRAWITEM)).contents
            name = next(text for text, child in children.items() if child == item.window)
            api.FillRect(w.HDC(item.dc), ctypes.byref(item.rect), w.HANDLE(16))
            ctypes.windll.gdi32.SetBkMode(w.HDC(item.dc), 1)
            api.DrawTextW(w.HDC(item.dc), w.LPCWSTR(DRAWN[name]), -1, ctypes.byref(item.rect), 0x25)
            return 1
        if number == 0x004E:
            notice = ctypes.cast(lparam, ctypes.POINTER(NOTIFY)).contents
            if notice.code == 0xFFFFFFFF - 520:                      # 説明が出る（TTN_SHOW）
                rect = w.RECT()
                user32.GetWindowRect(children[""], ctypes.byref(rect))
                user32.SetWindowPos(notice.window, None, rect.left + 4, rect.bottom - 12, 0, 0, 0x0001 | 0x0004 | 0x0010)
                return 1
        if number == 0x0002:
            ctypes.windll.user32.PostQuitMessage(0)
        return user32.DefWindowProcW(window, number, wparam, lparam)

    def change(button) -> None:
        """押した瞬間に名前が変わるボタン（コンパイル → キャンセル など）。もう1度押すと戻る。"""
        text = ctypes.create_unicode_buffer(40)
        ctypes.windll.user32.GetWindowTextW(w.HWND(button), text, 40)
        ctypes.windll.user32.SetWindowTextW(w.HWND(button), "組み立てる" if text.value == STOP else STOP)
        ctypes.windll.user32.UpdateWindow(w.HWND(button))
        time.sleep(BUSY_SECONDS)

    typed = []

    def hollow(window, number, wparam, lparam):
        """自分で文字を描く欄。MetaEditor の本文のように、中身を答えない。"""
        if number == 0x0102 and wparam >= 32:
            typed.append(chr(wparam))
            api.InvalidateRect(w.HWND(window), None, True)
        if number == 0x0201:
            api.SetFocus(w.HWND(window))
        if number == 0x000F:
            item, area = (ctypes.c_byte * 80)(), w.RECT(0, 0, 130, 30)
            dc = api.BeginPaint(w.HWND(window), item)
            api.FillRect(w.HDC(dc), ctypes.byref(area), w.HANDLE(6))
            api.DrawTextW(w.HDC(dc), w.LPCWSTR("".join(typed)), -1, ctypes.byref(area), 0x24)
            api.EndPaint(w.HWND(window), item)
            return 0
        return user32.DefWindowProcW(window, number, wparam, lparam)
    inside = WNDPROC(hollow)
    kind_of = WNDCLASSW(lpfnWndProc=inside, lpszClassName="TejunHollow")
    user32.RegisterClassW(ctypes.byref(kind_of))
    procedure = WNDPROC(message)
    window = make_window("TejunForm", procedure, style=0x00CA0000, size=SIZE)
    right = menu(*RIGHT_MENU, ("送る(&N)", menu(*SEND_MENU)))
    bar = api.CreateMenu()
    api.AppendMenuW(w.HMENU(bar), 0x10, menu(*FILE_MENU), "ファイル(&F)")
    api.SetMenu(w.HWND(window), w.HMENU(bar))
    ctypes.windll.user32.SetWindowTextW(w.HWND(window), sys.argv[1])
    for kind, text, style, (x, y, wide, tall) in PARTS:
        children[text] = user32.CreateWindowExW(0, kind, text, CHILD | style | (kind != "STATIC") * STOPS, x, y,
                                               wide, tall, window, None, None, None)
    for name in MEMO, CAME:
        api.SetWindowTextW(w.HWND(children[name]), None)
    paste = menu(*PASTE_MENU)
    add_tip(window, children[""], TIP)
    for kind in KINDS:
        api.SendMessageW(w.HWND(children["種類の一覧"]), 0x0143, 0, w.LPCWSTR(kind))
    user32.SetWindowPos(window, None, *map(int, os.environ.get("TEJUN_FORM_AT", "20,10").split(",")), 0, 0, 0x0001 | 0x0004)
    user32.ShowWindow(window, 5)
    user32.SetForegroundWindow(window)
    item = w.MSG()
    while user32.GetMessageW(ctypes.byref(item), None, 0, 0) > 0:
        if item.message == 0x0201 and item.hWnd == children["組み立てる"]:
            change(item.hWnd)
        if item.message == 0x0100 and item.wParam == 0x09:                       # Tab
            api.SetFocus(w.HWND(api.GetNextDlgTabItem(w.HWND(window), w.HWND(item.hWnd), False)))
            continue
        if item.message == 0x0100 and item.wParam == 0x0D and item.hWnd == children[MEMO]:      # Enter
            text = ctypes.create_unicode_buffer(80)
            api.GetWindowTextW(w.HWND(item.hWnd), text, 80)
            api.SetWindowTextW(w.HWND(children[CAME]), w.LPCWSTR(f"「{text.value}」が届きました。" * 8))
            api.SetWindowTextW(w.HWND(item.hWnd), None)
            continue
        if item.message == 0x0205 and item.hWnd == children[MEMO]:                                # 右クリック
            if api.TrackPopupMenu(w.HMENU(paste), 0x100, item.pt.x, item.pt.y, 0, w.HWND(window), None) == 101:
                api.SetWindowTextW(w.HWND(item.hWnd), w.LPCWSTR(PASTED))
            continue
        ctypes.windll.user32.TranslateMessage(ctypes.byref(item))
        ctypes.windll.user32.DispatchMessageW(ctypes.byref(item))
    return 0


if __name__ == "__main__":
    sys.exit(main())
