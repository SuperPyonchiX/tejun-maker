"""導入用のファイル（手順書メーカーセットアップ.cmd）を作る。

    python tools/build_setup.py

先頭はバッチ、後ろはアプリ一式の zip。Python は zip を後ろから読むので、1つのファイルのまま動く。
先頭に日本語を書くと、cmd.exe が行の途中から読んで失敗することがあるので、英数字だけにする。
圧縮はしない。同じソースからはどの PC でも同じファイルができ、git に残る差分も小さくて済む。
"""

import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "手順書メーカーセットアップ.cmd"
FILES = ["LICENSE", "app.pyw", "downloads.json", "tejun/*.py"]
MAIN = "import sys\nfrom tejun.setup import main\nsys.exit(main())\n"

BATCH = r"""@echo off
setlocal
title Tejun Maker setup
set "TM_PYTHON=%LOCALAPPDATA%\Programs\tejun-maker\runtime-{version}"
set "TM_ZIP=%TEMP%\tejun-maker-python.zip"
if exist "%TM_PYTHON%\ready.txt" goto start

echo.
echo   Tejun Maker setup
echo.
echo   Downloading Python from python.org ({size} MB).
echo   The app opens when this is done.
echo.
curl.exe -fL# --retry 3 -o "%TM_ZIP%" {url}
if errorlevel 1 goto offline
certutil -hashfile "%TM_ZIP%" SHA256 | findstr /i {sha256} >nul
if errorlevel 1 goto damaged
if exist "%TM_PYTHON%" rd /s /q "%TM_PYTHON%"
md "%TM_PYTHON%"
tar.exe -xf "%TM_ZIP%" -C "%TM_PYTHON%"
if errorlevel 1 goto damaged
del "%TM_ZIP%"
echo ok>"%TM_PYTHON%\ready.txt"

:start
if "%~1"=="--quiet" goto quiet
start "" "%TM_PYTHON%\pythonw.exe" -E -s "%~f0" %*
exit /b 0

:quiet
"%TM_PYTHON%\python.exe" -E -s -X utf8 "%~f0" %*
exit /b %ERRORLEVEL%

:offline
echo.
echo   Could not download Python. Please check the internet connection.
goto failed

:damaged
echo.
echo   Could not unpack Python. Please try again.

:failed
del "%TM_ZIP%" 2>nul
if not "%~1"=="--quiet" pause
exit /b 1
"""


def build() -> bytes:
    python = json.loads((ROOT / "downloads.json").read_text(encoding="utf-8"))["python"]
    batch = BATCH.format(**{**python, "size": round(python["size"] / 1e6)}).replace("\n", "\r\n")
    entries = {"__main__.py": MAIN.encode()}
    for pattern in FILES:
        for path in sorted(ROOT.glob(pattern)):
            entries[path.relative_to(ROOT).as_posix()] = path.read_bytes().replace(b"\r\n", b"\n")
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            info.create_system, info.external_attr = 0, 0
            archive.writestr(info, data)
    return batch.encode("ascii") + packed.getvalue()


def main() -> int:
    OUTPUT.write_bytes(build())
    print(f"{OUTPUT.name}: {OUTPUT.stat().st_size:,} バイト")
    return 0


if __name__ == "__main__":
    sys.exit(main())
