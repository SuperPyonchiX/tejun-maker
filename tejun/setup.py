"""入れる・入れ替える・消す。手順書メーカーセットアップ.cmd（tools/build_setup.py で作る）から起動する。

    手順書メーカーセットアップ.cmd            入れて（入れ替えて）、アプリを開く
    手順書メーカーセットアップ.cmd --quiet    入れるだけで、開かない
    app.pyw --remove [--quiet]                消す（手順書は残す。--quiet でなければ、消すかを尋ねる）

終了コードは、0 が完了、1 が失敗か取りやめ。書き込むのは、入れる先のフォルダーと、サインインしている人の登録だけ。
"""

import json
import logging
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import APP_NAME, VERSION
from .guide import data_dir

log = logging.getLogger("setup")
NO_WINDOW = 0x08000000
WAIT = 10                        # 前の版が使っているファイルを放すまで待つ長さ


def home() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "tejun-maker"


def install(source: Path, target: Path) -> Path:
    """source は、後ろに zip がつながった .cmd。動かすための Python のフォルダーを返す。"""
    with zipfile.ZipFile(source) as archive:
        version = json.loads(archive.read("downloads.json"))["python"]["version"]
        runtime = target / f"runtime-{version}"          # .cmd の先頭と同じ名前
        fresh = target / "new"
        shutil.rmtree(fresh, ignore_errors=True)
        archive.extractall(fresh, [name for name in archive.namelist() if name != "__main__.py"])
    for item in list(fresh.iterdir()):       # 前の版にだけあったファイルは残さない
        replace(item, target / item.name)
    fresh.rmdir()
    for old in target.glob("runtime-*"):
        if old != runtime:
            shutil.rmtree(old, ignore_errors=True)
    return runtime


def prepare(folder: Path) -> None:
    """Python が読むときに作る控え（.pyc）を、先に作る。無いと、入れた後の最初の起動が数秒延びる。"""
    def one(path: Path) -> None:
        try:
            py_compile.compile(str(path), quiet=2)
        except OSError as error:
            log.warning("%s の控えを作れませんでした（%s）", path.name, error)
    with ThreadPoolExecutor(8) as pool:      # 1つずつだと、書くたびにウイルス対策の検査を待たされる
        list(pool.map(one, folder.glob("*.py")))


def replace(new: Path, old: Path) -> None:
    aside, until = old.with_name(old.name + ".old"), time.monotonic() + WAIT
    while True:
        try:
            _delete(aside)
            if old.exists():
                os.replace(old, aside)
            break
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.3)
    os.replace(new, old)
    try:
        _delete(aside)
    except OSError:
        pass                                 # 次に入れ替えるときに消す


def _delete(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def folder_size(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def stop_app() -> None:
    """動いているアプリを閉じる。記録中なら、撮った分は保存される。"""
    from .app import running_window
    from .win import kernel32, process_of, user32
    window = running_window()
    if not window:
        return
    process = kernel32.OpenProcess(0x00100000, False, process_of(window))
    user32.PostMessageW(window, 0x0010, 0, 0)
    if not process or kernel32.WaitForSingleObject(process, WAIT * 1000):
        raise OSError(f"動いている{APP_NAME}を閉じられませんでした。閉じてから、もう一度試してください")
    kernel32.CloseHandle(process)


def _start_log() -> None:
    logging.basicConfig(filename=data_dir() / "setup.log", encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    log.info("%s %s", VERSION, sys.argv[1:])


def _ask(text: str, kind: int) -> int:
    """kind は 0x10 が失敗の知らせ、0x23 が「はい・いいえ・キャンセル」。"""
    from .win import user32
    return user32.MessageBoxW(None, text, APP_NAME, kind | 0x50000)


def main() -> int:
    quiet = "--quiet" in sys.argv
    _start_log()
    try:
        from . import logo
        from .register import list_app, make_shortcut
        target = home()
        stop_app()
        runtime = install(Path(sys.argv[0]).resolve(), target)
        prepare(target / "tejun")
        python, icon = runtime / "pythonw.exe", target / "app.ico"
        icon.write_bytes(logo.ico())
        make_shortcut(python, target, icon)
        list_app(python, target, icon, folder_size(target))
        if not quiet:
            subprocess.Popen([python, "-E", "-s", target / "app.pyw"], cwd=target, close_fds=True)
    except Exception as error:
        log.exception("失敗しました")
        if not quiet:
            _ask(f"入れられませんでした。\n{error}\n\n記録: {data_dir() / 'setup.log'}", 0x10)
        return 1
    log.info("終わりました")
    if sys.stdout:
        print("終わりました", flush=True)
    return 0


def remove() -> int:
    quiet, with_data = "--quiet" in sys.argv, False
    _start_log()
    if not quiet:
        answer = _ask(f"{APP_NAME}を消します。記録した手順書も一緒に消しますか？\n\n"
                      "「いいえ」なら残ります。書き出したファイルは、どちらでも残ります。", 0x23 | 0x100)
        if answer == 2:
            return 1
        with_data = answer == 6
    try:
        from .register import shortcut_path, unlist_app
        stop_app()
        shortcut_path().unlink(missing_ok=True)
        unlist_app()
    except Exception as error:
        log.exception("失敗しました")
        if not quiet:
            _ask(f"消せませんでした。\n{error}", 0x10)
        return 1
    log.info("終わりました")
    if with_data:
        logging.shutdown()                   # 記録のファイルも、この中にある
        shutil.rmtree(data_dir(), ignore_errors=True)
    target = home()
    if (target / "app.pyw").is_file() and Path(sys.executable).is_relative_to(target):
        # いま動いている Python もこの中にあるので、終わったころに消す
        subprocess.Popen(f'cmd /d /c "ping -n 4 127.0.0.1 >nul & rd /s /q "{target}""',
                         cwd=tempfile.gettempdir(), creationflags=NO_WINDOW)
    return 0
