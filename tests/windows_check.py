"""Windows の画面で、記録から書き出しまでを本物のマウス操作で確かめる。2分ほど、マウスに触らない。

    python tests/windows_check.py <結果を置くフォルダー> [--slow] [--wait 秒] [--typing]

--wait を付けると、画面を操作できるようになるまで待ってから始める（リモートデスクトップを開き直すときなど）。

--typing を付けると、文字の入力に関わる所だけを確かめる（1分ほど）。

確認用の窓（form.py）とアプリの窓だけを押す。ほかの窓が重なっていたら、押さずに中止する。
アプリの設定と手順書は、いつもの場所ではなく結果のフォルダーに作る。
終了コードは、0 が全部合格、1 が不合格あり、2 が途中で中止（マウスが動かされた・画面がつながっていない・ほかの窓が重なった）。
"""

import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TITLE = "確認用の窓"
HOME, ESCAPE = "\x01", "\x1b"               # Driver.type に渡す、文字ではない操作
results: list[bool] = []


def check(name: str, passed: bool, note: object = "") -> None:
    results.append(bool(passed))
    print(f"{'合格' if passed else '不合格'}  {name}  {note}", flush=True)


class Moved(Exception):
    pass


class Driver:
    def __init__(self, app):
        from tejun.win import user32
        self.app, self.user32, self.at = app, user32, None
        self.only = None                     # この窓が前に出ているときだけ、文字を打つ
        self.mine = {os.getpid()}            # 押してよい窓を出しているプロセス

    def lift(self, window) -> None:
        """確認用に開いた窓を、押してよい窓にする。ほかの窓の後ろに開いていれば、上に重ねる。"""
        from tejun.win import process_of
        self.mine |= {process_of(window)} - {0}
        for level in -1, -2:                 # 前に出す許しが無くても、いちばん上にしてから戻すと、上に来る
            self.user32.SetWindowPos(window, level, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        self.pump(0.2)

    def button(self, flag: int) -> None:
        """マウスのボタンを押す・離す。矢印の下が確認用の窓でなければ、押さずに中止する。"""
        from tejun.screen import class_of, root_at
        from tejun.win import process_of
        if flag in (2, 8) and process_of(under := root_at(self._here())) not in self.mine:
            raise Moved(f"押す所に、ほかの窓（{class_of(under)}）があったので、押しませんでした")
        ctypes.windll.user32.mouse_event(flag, 0, 0, 0, 0)

    def pump(self, seconds: float) -> None:
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            self.app.root.update()
            time.sleep(0.005)

    def wait(self, ready, seconds: float = 8) -> bool:
        until = time.monotonic() + seconds
        while not ready() and time.monotonic() < until:
            self.pump(0.05)
        return bool(ready())

    def _here(self) -> tuple:
        point = w.POINT()
        if not self.user32.GetCursorPos(ctypes.byref(point)):
            raise Moved("画面がつながっていません")
        return point.x, point.y

    def move(self, x: int, y: int, rest: float = 0.45) -> None:
        here = self._here()
        if self.at and max(abs(a - b) for a, b in zip(self.at, here)) > 3:
            raise Moved(f"マウスが動かされました（{self.at} → {here}）")
        for _ in range(5):                   # メニューが開いた直後は、動かしても戻されることがある
            if not ctypes.windll.user32.SetCursorPos(x, y):
                raise Moved("画面がつながっていません")
            if self._here() == (x, y):
                break
            self.pump(0.03)
        self.at = self._here()
        self.pump(rest)

    def press(self, down: int = 2, up: int = 4) -> None:
        for flag in (down, up):
            self.button(flag)
            self.pump(0.04)

    def click(self, x: int, y: int, right: bool = False, twice: bool = False, rest: float = 0.45) -> None:
        self.move(x, y, rest)
        for _ in range(2 if twice else 1):
            self.press(*((8, 16) if right else (2, 4)))
        self.pump(0.7)

    def tap(self, x: int, y: int) -> None:
        """指で触る画面のように、動かした直後に押す。指している間に名前を調べる時間を与えない。"""
        if not ctypes.windll.user32.SetCursorPos(x, y):
            raise Moved("画面がつながっていません")
        for flag in (2, 4):
            self.button(flag)
        self.at = self._here()
        self.pump(0.7)

    def type(self, text: str, gap: float = 0.03) -> None:
        """1文字ずつ打つ。\\t・\\n・\\b・ESCAPE・HOME は、Tab・Enter・Backspace・Esc・全部選ぶ。"""
        for letter in text:
            if self.only and self.user32.GetForegroundWindow() != self.only:
                raise Moved("確認用の窓が前にないので、打つのをやめました")
            if letter == HOME:               # 欄の中身を全部選ぶ（Shift + Home）
                for code, flag in (0x10, 0), (0x24, 1), (0x24, 3), (0x10, 2):
                    ctypes.windll.user32.keybd_event(code, 0, flag, 0)
                    self.pump(gap)
                continue
            code = {"\t": 0x09, "\n": 0x0D, "\b": 0x08, ESCAPE: 0x1B}.get(letter) or \
                ctypes.windll.user32.VkKeyScanW(w.WCHAR(letter)) & 0x1FF
            shift = [(0x10, 0)], [(0x10, 2)]     # 日本語の配列では「=」などに Shift が要る
            for key, flag in [*shift[0][:code >> 8], (code & 0xFF, 0), (code & 0xFF, 2), *shift[1][:code >> 8]]:
                ctypes.windll.user32.keybd_event(key, 0, flag, 0)
                self.pump(gap)


def wait_for_screen(seconds: float) -> bool:
    """マウスの場所を聞ければ、画面を操作できる。続けて2秒聞けるまで待つ。"""
    from tejun.win import user32
    until, steady = time.monotonic() + seconds, 0
    while steady < 4:
        if time.monotonic() > until:
            return False
        steady = steady + 1 if user32.GetCursorPos(ctypes.byref(w.POINT())) else 0
        time.sleep(0.5)
    return True


def part_list(window) -> list[tuple]:
    """窓の中の部品の、画面での範囲。作った順。"""
    from tejun.win import ENUMPROC, user32
    found = []

    def each(child, _):
        rect = w.RECT()
        user32.GetWindowRect(child, ctypes.byref(rect))
        found.append((rect.left, rect.top, rect.right, rect.bottom))
        return True
    ctypes.windll.user32.EnumChildWindows(w.HWND(window), ENUMPROC(each), 0)
    return found


def part_rects(window) -> dict:
    """確認用の窓の {文字: 範囲}。"""
    from form import PARTS
    return {name: rect for (_, name, *_), rect in zip(PARTS, part_list(window))}


def popup(kind: str, title: str | None = None, but: tuple = ()):
    """いま見えている、その種類の窓。but に挙げた窓は除く。"""
    from tejun.screen import class_of, layers, title_of
    return next((window for window, _ in layers(os.getpid()) if window not in but and class_of(window) == kind
                 and (title is None or title_of(window) == title)), None)


def row_of(window, number: int, count: int) -> tuple:
    """同じ高さの項目が並ぶ窓の、number 番目（0 から）の真ん中。"""
    from tejun.screen import rect_of
    left, top, right, bottom = rect_of(window)
    return left + min(60, (right - left) // 2), round(top + 3 + (bottom - top - 6) * (number + 0.5) / count)


def pixels(path: Path, places: list) -> list[str]:
    from tejun.draw import Image, Surface
    image = Image(path)
    surface = Surface(image.width, image.height)
    surface.picture(image, 0, 0, image.width, image.height)
    data = surface.straight()
    colors = []
    for x, y in places:
        at = (int(y) * image.width + int(x)) * 4
        blue, green, red = data[at:at + 3]
        colors.append(f"#{red:02x}{green:02x}{blue:02x}")
    return colors


class Ime:
    """いま打っている所の日本語入力を、ひらがなで使えるようにする（want が偽なら、切る）。with を抜けると、元に戻す。"""

    def __init__(self, drive: Driver, want: bool = True):
        self.drive, self.want, self.on = drive, want, False

    def __enter__(self):
        class INFO(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("flags", w.DWORD)] + [
                (name, w.HWND) for name in ("active", "focus", "capture", "menu", "move", "caret")] + [("rect", w.RECT)]
        info = INFO(ctypes.sizeof(INFO))
        ctypes.windll.user32.GetGUIThreadInfo(0, ctypes.byref(info))
        imm = ctypes.WinDLL("imm32")
        imm.ImmGetDefaultIMEWnd.restype = w.HWND
        self.manager = imm.ImmGetDefaultIMEWnd(w.HWND(info.focus)) if info.focus else None
        if self.manager:
            self.old = self._ask(5), self._ask(1)
            self._ask(6, int(self.want))
            if self.want:
                self._ask(2, 0x9)            # ローマ字で、ひらがな
            self.drive.pump(0.4)
            self.on = bool(self._ask(5))
        return self

    def __exit__(self, *_):
        if self.manager:
            if self.want:
                self._ask(2, self.old[1])
            self._ask(6, self.old[0])
            self.drive.pump(0.2)

    def _ask(self, what: int, value: int = 0) -> int:
        answer = ctypes.c_size_t()
        self.drive.user32.SendMessageTimeoutW(self.manager, 0x0283, what, ctypes.c_void_p(value), 0x2, 500,
                                              ctypes.byref(answer))
        return answer.value

    def convert(self, letters: str) -> None:
        """打って、変換して、候補の一覧を出してから決める。"""
        for text, rest in ((letters, 0.5), (" ", 0.5), (" ", 0.8), ("\n", 0.6)):
            self.drive.type(text, 0.05)
            self.drive.pump(rest)

    def give_up(self, letters: str) -> None:
        self.drive.type(letters, 0.05)
        for _ in range(3):
            self.drive.type(ESCAPE, 0.05)
        self.drive.pump(0.4)


def japanese(drive: Driver, app, box: tuple, away: tuple) -> None:
    """日本語入力で「連絡」の欄に打つ。"""
    from form import MEMO, PARTS
    from tejun.win import ENUMPROC, user32
    children, steps = [], app.guide.steps
    window = user32.FindWindowW("TejunForm", TITLE)
    ctypes.windll.user32.EnumChildWindows(w.HWND(window), ENUMPROC(lambda child, _: children.append(child) or True), 0)
    field = children[[name for _, name, *_ in PARTS].index(MEMO)]

    def inside() -> str:
        text = ctypes.create_unicode_buffer(200)
        ctypes.windll.user32.SendMessageW(w.HWND(field), 0x000D, 200, text)
        return text.value
    drive.click(*box)
    drive.type(f"{HOME}\b")
    with Ime(drive) as ime:
        if not ime.on:
            print("日本語入力を使えないので、変換の確認は飛ばします", flush=True)
            return
        before = len(steps)
        ime.convert("kaigi")
        text = inside()
        drive.click(*away)
        drive.wait(lambda: len(steps) >= before + 2, 4)
        check("変換して確定した文字が、手順になる", any(ord(c) > 0x2FF for c in text)
              and steps[-2]["text"].endswith(f"「連絡」に「{text}」と入力する"), (text, [s["text"] for s in steps[before:]]))
        drive.click(*box)
        drive.type(f"{HOME}\b")
        drive.pump(0.3)
        before = len(steps)
        ime.give_up("aiueo")
        drive.type("ka\n", 0.05)
        drive.pump(0.6)
        text = inside()
        drive.click(*away)
        drive.wait(lambda: len(steps) >= before + 1, 4)
        drive.pump(0.4)
        made = [step["text"] for step in steps[before - 1:]]
        check("やめた変換は、手順に残らない", not any("あいう" in one for one in made)
              and any(one.endswith(f"「連絡」に「{text}」と入力する") for one in made), (text, made))


def main() -> int:
    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    os.environ["TEJUN_DATA"], os.environ["TEJUN_OUTPUT"] = str(output / "data"), str(output / "書き出し")
    import logging
    from tejun import recorder, screen
    from tejun.app import App
    from tejun.picture import MASK
    from tejun.win import user32
    logging.basicConfig(level=logging.INFO, filename=output / "check.log", encoding="utf-8")
    user32.SetProcessDPIAware()
    if "--wait" in sys.argv:
        print("画面を操作できるようになるのを待っています", flush=True)
        if not wait_for_screen(float(sys.argv[sys.argv.index("--wait") + 1])):
            print("時間内に、画面を操作できるようになりませんでした")
            return 2
        print("始めます", time.strftime("%H:%M:%S"), flush=True)
    held, down = [], recorder.Recorder._down

    def timed(*arguments) -> None:
        start = time.monotonic()
        down(*arguments)
        held.append(time.monotonic() - start)
    recorder.Recorder._down = timed
    typing = "--typing" in sys.argv          # 文字の入力だけを確かめる
    form = subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "tests/form.py"), TITLE])
    app = App()
    drive = Driver(app)
    eyes = [recorder.Eyes() for _ in range(16)]
    for pair in zip(eyes[::2], eyes[1::2]):  # 記録を始めるときと同じく、2つのスレッドで同時に
        threads = [threading.Thread(target=one.get) for one in pair]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    check("部品を調べる仕組みが、いつも使える", all(one.ready.is_set() for one in eyes),
          sum(one.ready.is_set() for one in eyes))
    del eyes
    try:
        drive.pump(0.5)
        begun = time.monotonic()
        app.record(None)
        check("記録が始まり、本体の窓が隠れる", app.recorder and app.main.window.state() == "withdrawn",
              f"{time.monotonic() - begun:.2f} 秒")
        check("バーは、撮った画面に写らない設定になった", app.overlay.unseen)
        check("確認用の窓が出る", drive.wait(lambda: user32.FindWindowW("TejunForm", TITLE)))
        window = user32.FindWindowW("TejunForm", TITLE)
        drive.lift(window)
        user32.SetForegroundWindow(window)
        drive.only = window
        drive.pump(1.2)
        parts, steps = part_rects(window), app.guide.steps
        middle = {name: ((r[0] + r[2]) // 2, (r[1] + r[3]) // 2) for name, r in parts.items()}

        def press(name: str, wanted: str, tap: bool = False, **how) -> dict:
            before = len(steps)
            if tap:
                drive.tap(*middle[name])
            else:
                drive.click(*middle[name], **how)
            came = drive.wait(lambda: len(steps) > before)
            text = steps[-1]["text"] if came else "（手順が増えない）"
            check(f"{name} の文", came and wanted in text, text)
            return steps[-1] if came else {}

        press("sample-user", "「ユーザー名」に入力する")
        again = len(steps)
        drive.click(*middle["sample-user"])
        drive.pump(0.8)
        check("同じ欄をもう1度押しても、手順は増えない", len(steps) == again, len(steps))
        secret = press("sample-secret", "「パスワード」に入力する")
        press("つなぐ(&C)...", "「つなぐ」をクリックする")
        press("次から自動でつなぐ", "「次から自動でつなぐ」のチェックを切り替える")
        press("つなぐ(&C)...", "をクリックする")
        press("sample-user", "を右クリックする", right=True)
        ctypes.windll.user32.keybd_event(0x1B, 0, 0, 0)          # 出たメニューを閉じる
        ctypes.windll.user32.keybd_event(0x1B, 0, 2, 0)
        drive.pump(0.5)
        press("消えるボタン", "「消えるボタン」をクリックする")
        count = len(steps)
        drive.click(*middle["つなぐ(&C)..."], twice=True)
        check("ダブルクリックが1つの手順になる", len(steps) == count + 1 and "ダブルクリック" in steps[-1]["text"],
              steps[-1]["text"])
        press("表示", "をクリックする")
        shown = press("つなぐ(&C)...", "をクリックする")

        # 押すと、その場で消える画面。開いてすぐ押し、指している間に名前を調べる時間を与えない
        from form import NOTICE

        def vanish(name: str, window, at: tuple, wanted: str, rest: float = 0.0) -> None:
            if not window:
                check(f"{name}が開く", False)
                return
            before = steps[-1]
            drive.click(*at, rest=rest)
            came = drive.wait(lambda: steps[-1] is not before)
            text = steps[-1]["text"] if came else "（手順が増えない）"
            check(f"{name}の文", came and wanted in text, text)
            if came:
                box = steps[-1]["box"]
                colors = set(pixels(app.guide.picture(steps[-1]), [
                    (box[0] + dx, box[1] + dy) for dx in range(6, box[2] - 6, 2) for dy in range(6, box[3] - 6, 2)]))
                check(f"{name}が、消える前の姿で写る", len(colors) > 1 and not user32.IsWindowVisible(window),
                      f"{len(colors)} 色")

        away = middle["種類(&K)"]
        apart = []                           # 確認用の窓そのものは写っていない手順
        if not typing:
            # 押したとたんに、同じ場所の名前が変わるボタン
            from form import STOP
            for wanted in ("組み立てる", STOP, "組み立てる", STOP):
                drive.move(*away, 0.8)
                press("組み立てる", f"「{wanted}」をクリックする", tap=True)
            drive.move(*away, 0.8)
            press("組み立てる", "「組み立てる」をクリックする", rest=1.2)     # 指してから押す
            press("組み立てる", f"「{STOP}」をクリックする", tap=True)        # そのまま、続けて押す

            # 書いてある文字と違う名前を答えるボタンと、名前を答えない絵だけのボタン
            press("キャンセル", "「コンパイル」をクリックする")
            tipped = press("", "「新しく作る」をクリックする", rest=1.8)
            check("説明が重なっていても、余分な「確かめて」が付かない", not tipped.get("read"), tipped.get("read"))
            drive.move(*away, 0.8)
            press("キャンセル", "「コンパイル」をクリックする", tap=True)

        # 文字の入力。打ち終わった画面と文字が、欄のクリックと1つの手順になる
        def enter(name: str, text: str, wanted: str, more: int, away=away) -> dict:
            before = -1
            while before != len(steps):      # 前に押した分が、手順になるのを待つ
                before = len(steps)
                drive.pump(0.5)
            drive.type(text)
            if away:
                drive.click(*away)           # 何も起きない所を押すと、打ち終わったとみなす
            drive.wait(lambda: len(steps) >= before + more + bool(away)
                       and steps[-1 - bool(away)]["text"].endswith(wanted), 4)
            drive.pump(0.3)
            step = steps[-1 - bool(away)]
            check(f"{name}を打った文", step["text"].endswith(wanted) and len(steps) == before + more + bool(away),
                  f"{step['text']}  {len(steps) - before}")
            return step

        def colors_in(step: dict) -> int:
            x, y, wide, tall = step["box"]
            return len(set(pixels(app.guide.picture(step), [(x + dx, y + tall // 2 + dy) for dx in range(8, wide - 8)
                                                            for dy in (-3, 0, 3)])))

        def reach(step: dict) -> int:
            """欄の中で、いちばん右の文字が、左からどこまで来ているか。"""
            x, y, wide, tall = step["box"]
            columns, rows = range(8, wide - 8), range(10, tall - 10, 2)
            seen = pixels(app.guide.picture(step), [(x + dx, y + dy) for dx in columns for dy in rows])
            back = max(set(seen), key=seen.count)
            return max((at // len(rows) for at, color in enumerate(seen) if color != back), default=0)
        from form import HOLLOW, MEMO
        drive.click(*middle[MEMO])
        note = enter("名前と中身を答える欄", "abc 123", "「連絡」に「abc 123」と入力する", 0)
        check("打ち終わった文字が写る", colors_in(note) > 1, colors_in(note))
        drive.click(*middle[MEMO])
        sent = [enter("Enter で空になる欄", "4\n", "「連絡」に「abc 1234」と入力する", 0, away=None),
                enter("続けて打った次の分", "xyz\n", "「連絡」に「xyz」と入力する", 1, away=None)]
        check("Enter で空になる前の画面が写る", all(colors_in(step) > 1 for step in sent), [colors_in(step) for step in sent])
        drive.click(*middle[MEMO])
        again = enter("消して打ち直した欄", f"abc{HOME}\bxyz", "「連絡」に「xyz」と入力する", 0)
        far = [reach(step) for step in (note, sent[0], again, sent[1])]
        check("Enter ですぐ送っても、最後の文字まで写る", far[1] > far[0] + 3 and abs(far[2] - far[3]) < 7, far)
        drive.click(*middle[MEMO])
        one = enter("1文字だけ送った欄", f"{HOME}\by\n", "「連絡」に「y」と入力する", 0, away=None)
        check("1文字だけ送った欄も、空になる前の画面が写る", reach(one) > 2, reach(one))
        before = len(steps)
        drive.type("y\b")
        drive.pump(1.6)
        check("1文字打って消しただけなら、手順は増えない", len(steps) == before, steps[-1]["text"])
        from form import PASTE_MENU, PASTED
        drive.click(*middle[MEMO], right=True)
        drive.pump(0.2)
        found = popup("#32768")
        before = len(steps)
        if found:
            drive.click(*row_of(found, 1, len(PASTE_MENU)), rest=0.3)
        drive.click(*away)
        drive.wait(lambda: len(steps) >= before + 3, 4)
        check("メニューから貼り付けた文字も手順になる", [step["text"] for step in steps[before:]][1:2] == [
            f"「連絡」に「{PASTED}」と入力する"], [step["text"] for step in steps[before:]])
        japanese(drive, app, middle[MEMO], away)
        drive.click(*middle["sample-user"])
        enter("Tab で移る前の欄", "7\t", "と入力する", 0, away=None)
        hidden = enter("Tab で移ったパスワード欄", "secret9", "「パスワード」に入力する", 1)
        check("Tab で移ったパスワード欄は、塗られている", colors_in(hidden) == 1 and hidden["hidden"], colors_in(hidden))
        drive.click(*middle[HOLLOW])
        hollow = enter("中身を答えない欄", "hello", "赤い枠の所に文字を入力する", 1)
        check("中身を答えない欄に、打った文字が写る", colors_in(hollow) > 1, colors_in(hollow))
        saved = "".join(path.read_text("utf-8") for path in output.glob("data/**/*.json"))
        check("パスワードの文字は、どのファイルにも残らない", "secret" not in saved)

        if not typing:
            origin = screen.rect_of(window)
            blank = origin[0] + 330, origin[3] - 40
            opened = drive.wait(lambda: not popup("#32768"), 2)
            press_blank = lambda: (drive.click(*blank, right=True), drive.pump(0.1))
            press_blank()
            found = popup("#32768")
            vanish("右クリックメニューの項目", found, found and row_of(found, 0, 3), "「名前を変える」をクリックする")
            press_blank()
            found = popup("#32768")
            if found:
                drive.move(*row_of(found, 2, 3), 0.9)
                inner = popup("#32768", but=(found,))
                vanish("下の階層の項目", inner, inner and row_of(inner, 0, 2), "「圧縮フォルダー」をクリックする")
            client = parts["ユーザー名(&U)"][1] - 24      # メニューバーは、この1段上
            before = len(steps)
            drive.click(origin[0] + 36, client - 10)
            drive.wait(lambda: len(steps) > before)
            check("メニューバーの文", "「ファイル」をクリックする" in steps[-1]["text"], steps[-1]["text"])
            found = popup("#32768")
            vanish("メニューバーの項目", found, found and row_of(found, 0, 2), "「開く」をクリックする")
            press("種類の一覧", "「種類」の一覧を開く")
            found = popup("ComboLBox")
            vanish("一覧の項目", found, found and row_of(found, 1, 3), "「種類」で「定期便」を選ぶ")
            drive.pump(1)
            chosen = [step["text"] for step in steps[-3:] if "定期便" in step["text"]]
            check("一覧から選んだ手順は1つで、一覧の名前も入る",
                  len(chosen) == 1 and "「種類」で「定期便」を選ぶ" in chosen[0], chosen)
            press("知らせを出す", "をクリックする")
            found = popup("#32770", NOTICE)
            ok = screen.rect_of(ctypes.windll.user32.GetDlgItem(w.HWND(found), 1)) if found else (0, 0, 0, 0)
            vanish("知らせの OK", found, ((ok[0] + ok[2]) // 2, (ok[1] + ok[3]) // 2), "「OK」をクリックする")
            apart.append(len(steps) - 1)
            check("ここまでにメニューが残っていない", opened and not popup("#32768"))

        # パスワード欄は、どの画像でも塗られているか
        left, top, right, bottom = parts["sample-secret"]
        covered = []
        for step in [step for at, step in enumerate(steps) if at not in apart]:
            x, y = screen.rect_of(window)[:2]
            places = [(left - x + dx, (top + bottom) // 2 - y - 1) for dx in range(12, right - left - 12, 7)]
            covered.append(set(pixels(app.guide.picture(step), places)) == {MASK})
        check("パスワード欄が、すべての画像で塗られている（「表示」で文字が見えた後も）", all(covered), covered)
        # 後ろの画面が、窓のふちと丸い角に残っていないか
        first = steps[0]
        wide, tall = first["size"]
        near = pixels(app.guide.picture(first), [(0, 0), (wide - 1, 0), (0, tall - 1), (wide - 1, tall - 1)])
        check("窓の角は白く消える（Windows 11）", set(near) == {"#ffffff"} or not screen.ROUND, near)
        edge = pixels(app.guide.picture(first), [(x, 0) for x in range(40, wide - 40, 5)])
        check("上のふちに、後ろの画面が写らない", len(set(edge)) == 1, sorted(set(edge))[:4])
        check("塗った印が付く", secret.get("hidden") and shown.get("hidden"), [s["hidden"] for s in steps])
        check("確かめきれなかった手順は無い", not any(s["unsure"] for s in steps), [s["unsure"] for s in steps])

        check("クリックを待たせるのは、Windows の上限より十分に短い", max(held) < screen.hook_limit() * 0.85,
              f"最長 {max(held) * 1000:.0f} ミリ秒、真ん中 {sorted(held)[len(held) // 2] * 1000:.0f} ミリ秒")

        # バーが写らないか。画面全体を撮って、バーのあった所だけを残す
        x, y = app.overlay.at
        bar = app.overlay.bar
        shot = screen.Shot((x, y, x + bar.width, y + bar.height))
        shot.surface().save(output / "バーの場所の写し.png")
        dot = pixels(output / "バーの場所の写し.png", [((14 + 42) * bar.scale, (14 + 27) * bar.scale)])
        check("バーが写らない", dot != [app.overlay.bar.skin.record], dot)

        def button(name: str) -> tuple:
            """バーのボタンの真ん中。"""
            (x, y), (left, top, wide, tall) = app.overlay.at, bar.spots[name]
            return round(x + left + wide / 2), round(y + top + tall / 2)
        count = len(steps)
        grip = x + round((14 + 20) * bar.scale), y + round((14 + 27) * bar.scale)
        drive.move(*grip)
        drive.button(2)
        for turn in range(1, 6):
            drive.move(grip[0] + 24 * turn, grip[1] - 16 * turn, 0.05)
        drive.button(4)
        drive.pump(0.4)
        moved = app.overlay.at
        check("バーを、つまんで動かせる", (moved[0] - x, moved[1] - y) == (120, -80) and len(app.config["bar"]) == 2,
              (moved[0] - x, moved[1] - y, app.config["bar"]))
        drive.click(*button("pause"))
        check("バーの一時停止が効く", app.recorder.paused)
        drive.click(*middle["つなぐ(&C)..."])
        check("止めている間は記録しない", len(steps) == count)
        drive.click(*button("pause"))
        user32.SetForegroundWindow(window)
        for _ in range(2):
            drive.click(*button("camera"))
        drive.wait(lambda: len(steps) > count + 1)
        check("バーのカメラで、押さずに撮れる", len(steps) == count + 2, steps[-1]["text"])
        extra = steps[-1]["image"]
        drive.click(*button("undo"))
        check("バーで、直前の手順を取り消せる", len(steps) == count + 1 and not (app.guide.folder / extra).exists(), len(steps) - count)
        guide = app.guide
        drive.move(*button("done"))
        begun = time.monotonic()
        drive.press()
        back = drive.wait(lambda: app.main.page == "edit" and app.main.window.state() == "normal")
        check("完了を押すと、編集の画面に戻る", back and not app.recorder, f"{time.monotonic() - begun:.2f} 秒")
        drive.pump(0.8)

        # 途中への追加・撮り直し・打った文字を書かない設定
        texts = [step["text"] for step in guide.steps]
        desk = app.main.desk
        desk.select(0)
        desk.insert()
        user32.SetForegroundWindow(window)
        drive.pump(1.2)
        drive.click(*middle["次から自動でつなぐ"])
        drive.wait(lambda: len(guide.steps) > len(texts))
        app.finish()
        now = [step["text"] for step in guide.steps]
        check("途中に足した手順は、選んでいた手順の後に入る", now[:1] + now[2:] == texts and "次から自動でつなぐ" in now[1], now[:3])
        check("足した手順が選ばれている", desk.at == 1, desk.at)
        old = dict(guide.steps[1])
        desk.retake()
        user32.SetForegroundWindow(window)
        drive.pump(1.2)
        drive.click(*middle["つなぐ(&C)..."])
        check("1回の操作で、撮り直しが終わる", drive.wait(lambda: not app.recorder), desk.at)
        new = guide.steps[1]
        check("撮り直すと、画面だけが変わる", new["image"] != old["image"] and new["text"] == old["text"]
              and new["box"] != old["box"] and len(guide.steps) == len(now), (old["box"], new["box"]))
        desk.undo(None, "undo")
        check("撮り直しを、元に戻せる", guide.steps[1]["image"] == old["image"] and guide.picture(old).exists())
        app.change(typed="hide")
        desk.more()
        user32.SetForegroundWindow(window)
        drive.pump(1.2)
        drive.click(*middle[MEMO])
        drive.type("himitsu")
        app.finish()
        check("書かない設定では、打った文字が文に入らない", guide.steps[-1]["text"].endswith("「連絡」に入力する")
              and guide.steps[-1]["kind"] == "type", guide.steps[-1]["text"])
        app.change(typed="write")
        drive.pump(0.5)
        x, y = screen.rect_of(window)[:2]
        places = [(left - x + dx, (top + bottom) // 2 - y - 1) for dx in range(12, right - left - 12, 7)]
        bare = [at for at, step in enumerate(guide.steps, 1) if at - 2 not in apart
                and set(pixels(guide.picture(step), places)) != {MASK}]
        check("「表示」で見えたまま記録し直しても、パスワード欄が塗られている", not bare, bare)
        guide.title = "確認用の手順書"
        made = app.export(guide)
        check("書き出せる", len(list(made[0].parent.iterdir())) == 3 and len(made) == 2, [path.name for path in made])
        for number, step in enumerate(guide.steps, 1):
            print(f"  {number}. {step['text']}  枠 {step['box']}  番号 {step['side']}  大きさ {step['size']}  拡大率 {step['scale']}")
        if "--slow" in sys.argv:             # 目で見るために、開いたままにする
            drive.pump(6)
    except Moved as error:
        print(f"中止しました: {error}")
        return 2
    finally:
        form.kill()
        if app.recorder:
            app.finish(show=False)
        app.root.destroy()
    print(f"{sum(results)} / {len(results)} 合格")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
