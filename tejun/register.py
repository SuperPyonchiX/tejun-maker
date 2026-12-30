"""Windows への登録。スタートメニューと「インストールされているアプリ」の一覧。

どれもサインインしている人の分だけで、管理者の権限は要らない。
"""

import ctypes
import os
import uuid
import winreg
from ctypes import wintypes as w
from pathlib import Path

from . import APP_ID, APP_NAME, VERSION

LIST_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}"


def arguments_for(folder: Path) -> str:
    """folder のアプリを動かすときの、pythonw.exe への引数。

    -E と -s は、この人の環境変数や、あとから足した部品の影響を受けないため。
    """
    return f'-E -s "{folder / "app.pyw"}"'


# --- 「インストールされているアプリ」 ---

def list_app(python: Path, folder: Path, icon: Path, size: int) -> None:
    remove_command = f'"{python}" {arguments_for(folder)} --remove'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, LIST_KEY) as key:
        for name, value in (("DisplayName", APP_NAME), ("DisplayVersion", VERSION),
                            ("DisplayIcon", str(icon)), ("InstallLocation", str(folder)),
                            ("UninstallString", remove_command),
                            ("QuietUninstallString", f"{remove_command} --quiet")):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name, number in (("EstimatedSize", size // 1024), ("NoModify", 1), ("NoRepair", 1)):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, number)


def unlist_app() -> None:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, LIST_KEY)
    except FileNotFoundError:
        pass


# --- スタートメニュー。作り方は COM の IShellLink だけなので、関数の番号で直接呼ぶ ---

def shortcut_path() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs" / f"{APP_NAME}.lnk"


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("group", ctypes.c_ubyte * 16), ("number", w.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("kind", w.WORD), ("reserved", w.WORD * 3), ("text", w.LPCWSTR),
                ("rest", ctypes.c_void_p)]


def _guid(text: str):
    return (ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le)


def _call(thing, number: int, *arguments, types=()) -> None:
    """COM の部品の、number 番目の関数を呼ぶ。失敗すると OSError。"""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[number])(thing, *arguments)


def _ask(thing, interface: str):
    found = ctypes.c_void_p()
    _call(thing, 0, _guid(interface), ctypes.byref(found), types=(ctypes.c_void_p, ctypes.c_void_p))
    return found


def make_shortcut(python: Path, folder: Path, icon: Path) -> None:
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx(None, 2)
    link = ctypes.c_void_p()
    create = ole32.CoCreateInstance
    create.restype = ctypes.HRESULT
    create(_guid("00021401-0000-0000-C000-000000000046"), None, 1,
           _guid("000214F9-0000-0000-C000-000000000046"), ctypes.byref(link))
    text = (w.LPCWSTR,)
    _call(link, 20, str(python), types=text)
    _call(link, 11, arguments_for(folder), types=text)
    _call(link, 9, str(folder), types=text)
    _call(link, 17, str(icon), 0, types=(w.LPCWSTR, ctypes.c_int))
    try:                             # これがあると、タスクバーに留めたときも正しく起動する
        store = _ask(link, "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")
        key = PROPERTYKEY(_guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), 5)
        value = PROPVARIANT(31, (0, 0, 0), APP_ID, None)
        _call(store, 6, ctypes.byref(key), ctypes.byref(value), types=(ctypes.c_void_p,) * 2)
        _call(store, 7)
    except OSError:
        pass
    path = shortcut_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _call(_ask(link, "0000010B-0000-0000-C000-000000000046"), 6, str(path), True,
          types=(w.LPCWSTR, w.BOOL))
