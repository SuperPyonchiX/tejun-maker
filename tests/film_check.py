"""速く打って、すぐ Enter で送ったときに、最後の文字まで文と画像に残るかを、実機の画面で確かめる。2分ほど。

    python tests/film_check.py

画面の左上に小さな窓を出し、欄の文字を x・xy・xyz・空 と短い間隔で変える。キーを打つ代わりに、窓に直接頼むので、
マウスもキーボードも使わず、窓は前に出ない（ほかの作業をしていてもよい）。画面がつながっていないと写せない。
終了コードは、0 が合格、1 が不合格、2 が写せない。
"""

import ctypes
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
NAME, STEP, TIMES = "TejunFilm", 0.06, 10     # STEP は、1文字ずつの間隔。速く打つ人の、1つのキーを押している長さ


def show_window() -> int:
    """確認用の窓。上が打つ欄、下は届いた文字。"""
    from tejun.win import WNDPROC, make_window, user32
    user32.SetProcessDPIAware()

    def message(window, number, wparam, lparam):
        if number == 0x0002:
            ctypes.windll.user32.PostQuitMessage(0)
        return user32.DefWindowProcW(window, number, wparam, lparam)
    procedure = WNDPROC(message)
    window = make_window(NAME, procedure, style=0x80800000, extended=0x08000088, size=(420, 120))
    for kind, extended, top, tall in ("EDIT", 0x200, 15, 28), ("STATIC", 0, 52, 60):
        user32.CreateWindowExW(extended, kind, "", 0x50000000, 10, top, 390, tall, window, None, None, None)
    user32.SetWindowPos(window, -1, 30, 30, 0, 0, 0x0001 | 0x0010)
    user32.ShowWindow(window, 4)
    item = w.MSG()
    while user32.GetMessageW(ctypes.byref(item), None, 0, 0) > 0:
        ctypes.windll.user32.TranslateMessage(ctypes.byref(item))
        ctypes.windll.user32.DispatchMessageW(ctypes.byref(item))
    return 0


def main() -> int:
    from tejun import look, recorder, screen, typist
    from tejun.win import user32
    from tejun.words import EDIT, Target
    user32.SetProcessDPIAware()
    screen.see_real_pixels()
    child = subprocess.Popen([sys.executable, "-X", "utf8", __file__, "--window"])
    until = time.monotonic() + 10
    while not ((window := user32.FindWindowW(NAME, None)) and user32.IsWindowVisible(window)) and time.monotonic() < until:
        time.sleep(0.1)
    api = ctypes.WinDLL("user32")
    api.FindWindowExW.restype, api.FindWindowExW.argtypes = w.HWND, (w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR)
    field, below = (api.FindWindowExW(window, None, kind, None) for kind in ("EDIT", "STATIC"))

    def put(child_window, text: str) -> None:
        api.SendMessageW(w.HWND(child_window), 0x000C, 0, w.LPCWSTR(text))

    def show(text: str, seconds: float) -> float:
        put(field, text)
        changed = time.monotonic()
        time.sleep(seconds)
        return changed

    busy, stop, prompt = threading.Event(), threading.Event(), screen.Prompt()

    def work() -> None:
        """記録中の、画像の保存や文の用意の代わり。"""
        while not stop.is_set():
            if busy.is_set():
                sum(at * at for at in range(20000))
            else:
                time.sleep(0.02)

    def film(rect: tuple, full) -> bool:
        """打っている欄を写し続ける仕組みだけを見る。"""
        passed = True
        for name, load in ("空いているとき", False), ("ほかの処理が忙しいとき", True):
            busy.set() if load else busy.clear()
            good, after, gaps, made = 0, [], [], typist.Film()
            made.aim(rect)
            for _ in range(TIMES):
                show("", 0.2)
                begin = show("x", STEP)
                show("xy", STEP)
                seen = show("xyz", STEP)
                cleared = show("", typist.FILM_AFTER)
                frames = made.frames(begin)
                last = screen.before_cleared(frames, seen) if frames else None
                good += bool(last and not screen.gap(last, full))
                after.append(sum(seen <= frame.at < cleared for frame in frames))
                gaps += [b.at - a.at for a, b in zip(frames, frames[1:])] or [9]
            made.stopped = True
            print(f"写し方、{name}: 最後の文字まで写ったもの {good} / {TIMES}、最後の文字が出ている間の枚数 {after}")
            print(f"    間隔 真ん中 {sorted(gaps)[len(gaps) // 2] * 1000:.0f}・最長 {max(gaps) * 1000:.0f} ミリ秒", flush=True)
            passed = passed and good >= TIMES - 1
        return passed

    def whole(rect: tuple, shots: dict) -> bool:
        """見張り方の全部。いま打っている所の代わりに、確認用の欄を見せる。"""
        class Looker(look.Looker):
            def focused(self):
                super().focused()            # かかる時間は同じにする
                return self.main.thing(6, field, types=(w.HWND,)), Target("連絡", EDIT, rect)

        class Front:
            def __getattr__(self, name):
                return (lambda: window) if name == "GetForegroundWindow" else getattr(user32, name)
        maker = recorder.Recorder(Path(tempfile.mkdtemp(prefix="tejun-film-")), False, lambda what, value: None)
        watcher, keys, lookers = maker.typist, [0, 0], []

        def looker():
            if not lookers:
                lookers.append(Looker())
            return lookers[0]

        def keyed() -> bool:
            if keys[0] == keys[1]:
                return False
            keys[1], watcher.keyed_at = keys[0], time.monotonic()
            return True
        watcher.eyes, watcher._keyed = type("Eyes", (), {"get": staticmethod(looker)}), keyed
        typist.user32 = Front()
        threading.Thread(target=watcher.run, daemon=True).start()
        time.sleep(1)
        passed = True
        for load in False, True:
            busy.set() if load else busy.clear()
            for word in "xyz", "y", "y（消す）":       # 「消す」では、下の表示が変わらない。手順が増えないのが正しい
                erase, word = "消す" in word, word[:3 if word[0] == "x" else 1]
                texts, whole_pictures = [], 0
                for turn in range(TIMES):
                    show("", 0.8)
                    while not maker.clicks.empty():
                        maker.clicks.get()
                    for at in range(len(word) + 1):
                        keys[0] += 1
                        if at == len(word) and not erase:
                            put(below, "W."[turn % 2] * 90)
                        put(field, word[:at + 1] if at < len(word) else "")
                        time.sleep(STEP / 2)
                        keys[0] += 1         # キーを離す
                        time.sleep(STEP / 2)
                    try:
                        click = maker.clicks.get(timeout=2)
                    except recorder.queue.Empty:
                        texts.append(f"（{turn + 1} 回めは、手順が増えない）")
                        continue
                    texts.append(click.typed)
                    whole_pictures += not screen.gap(screen.cut(click.shot, rect), shots[word])
                if erase:
                    extra = texts.count(word)
                    print(f"見張り方、{'忙しいとき' if load else '空いているとき'}、「{word}」を消す: 余分な手順 {extra} / {TIMES}", flush=True)
                    passed = passed and extra <= 1
                    continue
                good = texts.count(word)
                print(f"見張り方、{'忙しいとき' if load else '空いているとき'}、「{word}」: 文 {good} / {TIMES}、"
                      f"画像 {whole_pictures} / {TIMES}  {sorted(set(texts) - {word})}", flush=True)
                passed = passed and good >= TIMES - 1 and whole_pictures >= TIMES - 1
        watcher.stop()
        return passed

    try:
        if not field:
            print("確認用の窓が開きませんでした")
            return 2
        place = w.RECT()
        user32.GetWindowRect(field, ctypes.byref(place))
        rect = place.left, place.top, place.right, place.bottom
        try:
            shots = {}
            for text in "", "y", "xyz":
                show(text, 0.5)
                shots[text] = screen.Shot(rect)
        except OSError:
            shots = None
        if not shots or not screen.gap(shots["xyz"], shots[""]):
            print("写せません。画面がつながっていないか、窓が隠れています")
            return 2
        prompt.start()                       # 記録している間と同じ
        typist.rested = lambda: 0.0
        threading.Thread(target=work, daemon=True).start()
        passed = all([film(rect, shots["xyz"]), whole(rect, shots)])
        print("合格" if passed else "不合格")
        return 0 if passed else 1
    finally:
        stop.set()
        prompt.stop()
        child.terminate()


if __name__ == "__main__":
    sys.exit(show_window() if "--window" in sys.argv else main())
