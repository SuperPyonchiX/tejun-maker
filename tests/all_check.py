"""画面を使う確認を、1回でまとめて行う（6分ほど）。触らないでいると始まる。

    python tests/all_check.py <結果を置くフォルダー> [--wait 秒] [--idle 秒]

--wait は、画面がつながるのを待つ長さ（既定 9000）。--idle は、触らないでいたら始めるまでの長さ（既定 30）。
終了コードは、0 が全部合格、1 が不合格か中止あり、2 が始められなかった。
"""

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]


def option(name: str, usual: float) -> float:
    return float(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else usual


def rested() -> float:
    """最後にマウスかキーボードに触ってからの秒数。"""
    from tejun.win import LASTINPUTINFO, user32
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO))
    user32.GetLastInputInfo(ctypes.byref(info))
    return ctypes.c_uint32(ctypes.windll.kernel32.GetTickCount() - info.dwTime).value / 1000


def main() -> int:
    from windows_check import wait_for_screen
    output, until, idle = Path(sys.argv[1]).resolve(), time.monotonic() + option("--wait", 9000), option("--idle", 30)
    output.mkdir(parents=True, exist_ok=True)
    print("画面がつながって、触らない時間が続くのを待っています", flush=True)
    while True:
        if not wait_for_screen(until - time.monotonic()):
            print("時間内に始められませんでした")
            return 2
        if rested() >= idle:
            break
        time.sleep(1)
    print("始めます", time.strftime("%H:%M:%S"), flush=True)
    codes = {}
    for name in "windows_check", "app_check", "window_check":
        with open(output / f"{name}.txt", "w", encoding="utf-8") as log:
            codes[name] = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / f"tests/{name}.py"), str(output / name)],
                                         stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUTF8": "1"}).returncode
        print(f"{name}: 終了コード {codes[name]}  {time.strftime('%H:%M:%S')}", flush=True)
        for line in (output / f"{name}.txt").read_text("utf-8").splitlines():
            if line.startswith(("不合格", "中止", "Traceback")) or "合格" in line and "/" in line or "飛ばし" in line:
                print("  " + line, flush=True)
    return 0 if codes["windows_check"] == codes["window_check"] == 0 and codes["app_check"] in (0, 3) else 1


if __name__ == "__main__":
    sys.exit(main())
