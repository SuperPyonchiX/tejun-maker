"""Win32 API の宣言。ここ以外では ctypes の型を書かない。"""

import ctypes
import time
from ctypes import wintypes as w
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
imm32 = ctypes.WinDLL("imm32")
uxtheme = ctypes.WinDLL("uxtheme")
version = ctypes.WinDLL("version")

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HICON),
                ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
                ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT),
                ("dwFlags", w.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG),
                ("biPlanes", w.WORD), ("biBitCount", w.WORD), ("biCompression", w.DWORD),
                ("biSizeImage", w.DWORD), ("biXPelsPerMeter", w.LONG),
                ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("mouseData", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD)] + [
        (name, w.HWND) for name in ("active", "focus", "capture", "menu", "move", "caret")] + [("rect", w.RECT)]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.UINT), ("dwTime", w.DWORD)]


def _declare(dll, name, result, *arguments):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, arguments


P = ctypes.POINTER
for name, result, *arguments in [
    ("SetWindowsHookExW", w.HHOOK, ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD),
    ("CallNextHookEx", LRESULT, w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM),
    ("UnhookWindowsHookEx", w.BOOL, w.HHOOK),
    ("GetMessageW", ctypes.c_int, P(w.MSG), w.HWND, w.UINT, w.UINT),
    ("PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
    ("DefWindowProcW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
    ("RegisterClassW", w.ATOM, P(WNDCLASSW)),
    ("CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID),
    ("DestroyWindow", w.BOOL, w.HWND),
    ("SetTimer", ULONG_PTR, w.HWND, ULONG_PTR, w.UINT, ctypes.c_void_p),
    ("GetForegroundWindow", w.HWND),
    ("GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
    ("SetForegroundWindow", w.BOOL, w.HWND),
    ("SetWindowPos", w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, w.UINT),
    ("ShowWindow", w.BOOL, w.HWND, ctypes.c_int),
    ("UpdateLayeredWindow", w.BOOL, w.HWND, w.HDC, P(w.POINT), P(w.SIZE), w.HDC, P(w.POINT),
     w.COLORREF, P(BLENDFUNCTION), w.DWORD),
    ("LoadCursorW", w.HANDLE, w.HINSTANCE, ctypes.c_void_p),
    ("SetCursor", w.HANDLE, w.HANDLE),
    ("SetCapture", w.HWND, w.HWND),
    ("ReleaseCapture", w.BOOL),
    ("FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR),
    ("FindWindowExW", w.HWND, w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR),
    ("SetProcessDPIAware", w.BOOL),
    ("IsWindow", w.BOOL, w.HWND),
    ("IsWindowVisible", w.BOOL, w.HWND),
    ("IsZoomed", w.BOOL, w.HWND),
    ("IsIconic", w.BOOL, w.HWND),
    ("GetWindow", w.HWND, w.HWND, w.UINT),
    ("EnumWindows", w.BOOL, ENUMPROC, w.LPARAM),
    ("GetWindowThreadProcessId", w.DWORD, w.HWND, P(w.DWORD)),
    ("GetAncestor", w.HWND, w.HWND, w.UINT),
    ("GetWindowLongPtrW", LRESULT, w.HWND, ctypes.c_int),
    ("SetWindowLongPtrW", LRESULT, w.HWND, ctypes.c_int, LRESULT),
    ("MonitorFromWindow", w.HMONITOR, w.HWND, w.DWORD),
    ("GetMonitorInfoW", w.BOOL, w.HMONITOR, P(MONITORINFO)),
    ("GetCursorPos", w.BOOL, P(w.POINT)),
    ("GetLastInputInfo", w.BOOL, P(LASTINPUTINFO)),
    ("WindowFromPoint", w.HWND, w.POINT),
    ("MonitorFromPoint", w.HMONITOR, w.POINT, w.DWORD),
    ("GetWindowRect", w.BOOL, w.HWND, P(w.RECT)),
    ("GetWindowTextW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
    ("SendMessageTimeoutW", LRESULT, w.HWND, w.UINT, w.WPARAM, ctypes.c_void_p, w.UINT, w.UINT, P(ULONG_PTR)),
    ("GetDC", w.HDC, w.HWND),
    ("ReleaseDC", ctypes.c_int, w.HWND, w.HDC),
    ("GetDoubleClickTime", w.UINT),
    ("RegisterHotKey", w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT),
    ("UnregisterHotKey", w.BOOL, w.HWND, ctypes.c_int),
    ("PostThreadMessageW", w.BOOL, w.DWORD, w.UINT, w.WPARAM, w.LPARAM),
    ("SetWindowDisplayAffinity", w.BOOL, w.HWND, w.DWORD),
    ("MessageBoxW", ctypes.c_int, w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT),
    ("OpenClipboard", w.BOOL, w.HWND),
    ("CloseClipboard", w.BOOL),
    ("GetClipboardData", w.HANDLE, w.UINT),
]:
    _declare(user32, name, result, *arguments)

for name, result, *arguments in [
    ("GetModuleHandleW", w.HMODULE, w.LPCWSTR),
    ("CreateMutexW", w.HANDLE, ctypes.c_void_p, w.BOOL, w.LPCWSTR),
    ("WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD),
    ("CloseHandle", w.BOOL, w.HANDLE),
    ("OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD),
    ("GetCurrentProcess", w.HANDLE),
    ("GetCurrentProcessId", w.DWORD),
    ("GetCurrentThreadId", w.DWORD),
    ("QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, P(w.DWORD)),
    ("GlobalLock", ctypes.c_void_p, w.HANDLE),
    ("GlobalUnlock", w.BOOL, w.HANDLE),
    ("GlobalSize", ctypes.c_size_t, w.HANDLE),
]:
    _declare(kernel32, name, result, *arguments)

for name, result, *arguments in [
    ("CreateCompatibleDC", w.HDC, w.HDC),
    ("CreateDIBSection", w.HBITMAP, w.HDC, P(BITMAPINFOHEADER), w.UINT, P(ctypes.c_void_p),
     w.HANDLE, w.DWORD),
    ("SelectObject", w.HGDIOBJ, w.HDC, w.HGDIOBJ),
    ("DeleteDC", w.BOOL, w.HDC),
    ("DeleteObject", w.BOOL, w.HGDIOBJ),
    ("GdiSetBatchLimit", w.DWORD, w.DWORD),
    ("BitBlt", w.BOOL, w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HDC,
     ctypes.c_int, ctypes.c_int, w.DWORD),
]:
    _declare(gdi32, name, result, *arguments)

_declare(imm32, "ImmGetDefaultIMEWnd", w.HWND, w.HWND)
_declare(user32, "GetGUIThreadInfo", w.BOOL, w.DWORD, ctypes.c_void_p)
_declare(dwmapi, "DwmSetWindowAttribute", ctypes.c_long, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD)
_declare(uxtheme, "SetWindowThemeAttribute", ctypes.c_long, w.HWND, ctypes.c_int, ctypes.c_void_p,
         w.DWORD)
_declare(dwmapi, "DwmGetWindowAttribute", ctypes.c_long, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD)
_declare(version, "GetFileVersionInfoSizeW", w.DWORD, w.LPCWSTR, P(w.DWORD))
_declare(version, "GetFileVersionInfoW", w.BOOL, w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p)
_declare(version, "VerQueryValueW", w.BOOL, ctypes.c_void_p, w.LPCWSTR, P(ctypes.c_void_p), P(w.UINT))
_declare(advapi32, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, P(w.HANDLE))
_declare(advapi32, "GetTokenInformation", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p,
         w.DWORD, P(w.DWORD))
_declare(shell32, "SetCurrentProcessExplicitAppUserModelID", ctypes.c_long, w.LPCWSTR)
_declare(shell32, "DragQueryFileW", w.UINT, w.HANDLE, w.UINT, w.LPWSTR, w.UINT)


def make_window(class_name: str, procedure, message_only: bool = False, style: int = 0,
                extended: int = 0, size: tuple[int, int] = (0, 0)):
    """見えないウィンドウを作る。procedure は呼び出し側が保持しておくこと。"""
    instance = kernel32.GetModuleHandleW(None)
    definition = WNDCLASSW(lpfnWndProc=procedure, hInstance=instance, lpszClassName=class_name)
    user32.RegisterClassW(ctypes.byref(definition))
    parent = w.HWND(-3) if message_only else None
    window = user32.CreateWindowExW(extended, class_name, class_name, style, 0, 0, *size,
                                    parent, None, instance, None)
    if not window:
        raise ctypes.WinError(ctypes.get_last_error())
    return window


def _set_frame(window, attribute: int, value: int) -> None:
    """窓の枠の設定。古い Windows に無いものは、何も起きない。"""
    box = w.DWORD(value)
    dwmapi.DwmSetWindowAttribute(window, attribute, ctypes.byref(box), ctypes.sizeof(box))


def _colorref(color: str) -> int:
    red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return blue << 16 | green << 8 | red


def dress_title_bar(window, dark: bool, color: str) -> None:
    """タイトルバーを color にし、題名とアイコンを描かせない（タスクバーには出る）。"""
    _set_frame(window, 20, dark)
    _set_frame(window, 35, _colorref(color))
    options = (w.DWORD * 2)(0x3, 0x3)
    uxtheme.SetWindowThemeAttribute(window, 1, options, ctypes.sizeof(options))


def round_corners(window, line: str) -> None:
    """枠の無い窓の角を丸くする。"""
    _set_frame(window, 33, 2)
    _set_frame(window, 34, _colorref(line))


def uses_dark_apps() -> bool:
    """Windows の「アプリ モード」がダークか。"""
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def is_elevated(process) -> bool | None:
    token = w.HANDLE()
    if not advapi32.OpenProcessToken(process, 0x0008, ctypes.byref(token)):
        return None
    try:
        value, size = w.DWORD(), w.DWORD()
        done = advapi32.GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(size))
        return bool(value.value) if done else None
    finally:
        kernel32.CloseHandle(token)


def process_of(window) -> int:
    """window を持つプロセスの番号。"""
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    return pid.value


def out_of_reach(window) -> bool:
    """管理者権限の画面での操作は、普通の権限からは見えない（UIPI）。"""
    if is_elevated(kernel32.GetCurrentProcess()):
        return False
    process = kernel32.OpenProcess(0x1000, False, process_of(window))
    if not process:
        return False
    try:
        elevated = is_elevated(process)
        denied = elevated is None and ctypes.get_last_error() == 5
        return bool(elevated) or denied
    finally:
        kernel32.CloseHandle(process)


def work_area(window) -> tuple[int, int, int, int]:
    """window があるモニターの、タスクバーを除いた範囲。"""
    return _area_of(user32.MonitorFromWindow(window, 1)) or (0, 0, 1280, 720)


def area_at(x: int, y: int) -> tuple | None:
    """その点のあるモニターの、タスクバーを除いた範囲。画面の外なら None。"""
    return _area_of(user32.MonitorFromPoint(w.POINT(x, y), 0))


def _area_of(monitor) -> tuple | None:
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    area = info.rcWork
    return area.left, area.top, area.right, area.bottom


def copied_picture(folder: Path) -> Path | None:
    """コピーしてある画像のファイル。画面の写しなど、まだファイルでないものは、folder に置く。無ければ None。"""
    for _ in range(20):                      # ほかのアプリが使っている間は、少し待つ
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return None
    try:
        if files := user32.GetClipboardData(15):             # エクスプローラーでコピーしたファイル
            name = ctypes.create_unicode_buffer(1024)
            shell32.DragQueryFileW(files, 0, name, len(name))
            return Path(name.value)
        memory = user32.GetClipboardData(8)                  # 画像。どの形でコピーされていても、Windows がこの形に直す
        start = memory and kernel32.GlobalLock(memory)
        if not start:
            return None
        try:
            data = ctypes.string_at(start, kernel32.GlobalSize(memory))
        finally:
            kernel32.GlobalUnlock(memory)
    finally:
        user32.CloseClipboard()
    from .picture import bitmap_file
    path = folder / "copied.bmp"
    path.write_bytes(bitmap_file(data))
    return path
