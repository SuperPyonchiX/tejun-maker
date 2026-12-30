"""操作の記録。5本のスレッドに分ける。

- hook: クリックを受け、押した物が動く前の画面をその場で写す。ここが遅れるとマウスが重くなるので、写すだけにする
- look: 指している物と、押した物の名前を調べる。保存している間も答えられるように、保存とは分ける
- keep: パスワード欄を塗りつぶしてから、画像を保存する
- type: 文字の入力を見つける（typist.py）
- scan: いま使っている窓のパスワード欄を探し続ける。大きな窓では時間がかかるので、名前とは分ける

名前は、押す前に分かったものだけを使う。押した後に聞くと、「コンパイル」が「キャンセル」に変わった後の名前が返ることがある。
そのため hook は、名前が分かるまで少しだけ（HOLD_SECONDS まで）、クリックをアプリに渡さずに待つ。

アプリが違う名前を答えることもある（MetaEditor の「コンパイル」は「キャンセル」と答える）。そのため keep は、
写した画像の文字も読み、まったく違えば画像のほうを使う。決め方は words.settle。

どのキーを押したかは見ない。撮るためのショートカットだけを Windows に登録する。
"""

import ctypes
import logging
import queue
import threading
import time
import uuid
from ctypes import wintypes as w
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import screen
from .look import Looker
from .picture import hide, quiet_side
from .typist import Typist
from .win import HOOKPROC, MSLLHOOKSTRUCT, kernel32, out_of_reach, process_of, user32
from .words import COMBO, EDIT, LABELED, LIST_ITEM, UNREADABLE, Target, frame_for, sentence, settle, tidy, typed

log = logging.getLogger("recorder")

DOWNS = {0x0201: "click", 0x0204: "right"}
UPS = {0x0202, 0x0205}
WM_QUIT, WM_TIMER, WM_HOTKEY = 0x0012, 0x0113, 0x0312
SHOT_KEY = (0x2 | 0x4 | 0x4000, 0x78)    # Ctrl + Shift + F9
SHOT_LABEL = "Ctrl+Shift+F9"
REHOOK_MS = 5000
HOVER_SECONDS = 0.04
SCAN_SECONDS = 0.8
SCAN_WAIT = 2.5                  # 押した後に、パスワード欄の確認を待つ長さ
LOOK_AGAIN = 0.5                 # 同じ所を指したままのときに、調べ直す間隔
FRESH = 1.0                      # 押したときに聞いて間に合わなければ、指していた間の名前を使う。その古さの上限
HOLD_SECONDS = 0.18              # クリックを待たせる長さ。Windows の上限（ふつう 0.3 秒）を超えると、フックを外される
TALLEST = 60                     # これより高い物は、文字を読まない（ボタンや一覧の1行より大きい）
DRAG = 12
CELL_WAIT = 1.2                  # ほかの所を押して決めるセルで、中身が決まるのを待つ長さ
HANDS_REST, HANDS_WAIT = 0.3, 2.0         # 打つ手が止まったとみなす長さと、待つ上限
RETRY_SECONDS = 1.0
EYES_WAIT = 4.0                  # 記録を始める前に、部品を調べる準備を待つ長さ


@dataclass(eq=False)
class Ask:
    """押した所の名前を、アプリがクリックを受け取る前に聞く。"""
    point: tuple
    window: int
    target: Target | None = None
    done: threading.Event = field(default_factory=threading.Event)


@dataclass(eq=False)
class Click:
    kind: str
    point: tuple
    at: float
    window: int
    windows: list                    # 写っている窓。どれにパスワード欄があっても塗る
    shot: screen.Shot
    parts: list                      # 写しの中で残す所（screen.range_for）
    scale: float
    tips: list                       # 出ている説明の範囲。文字を読むときに除く
    target: Target | None = None     # 押した物
    ask: Ask | None = None           # 間に合わなかった問い合わせ
    typed: str = ""                  # 打った文字
    cleared: bool = False            # もとからあった文字を消した
    composing: bool = False          # 日本語の変換の途中を写した
    keyed: float = 0.0               # 最後に打った時刻
    over: list = field(default_factory=list)      # 上に重なって、一緒に写っている窓（screen.over）
    settled: threading.Event | None = None    # 表のセルに打った文字が決まるのを待つとき
    clean: screen.Shot | None = None # 説明が重なる前の、押した物の写し
    sent: bool = False               # 打った後に、欄が空になった
    secrets: set = field(default_factory=set)
    dragged: threading.Event = field(default_factory=threading.Event)
    up: threading.Event = field(default_factory=threading.Event)


class Recorder:
    """found(出来事, 値) は、別のスレッドから呼ばれる。出来事は step / merge / problem。"""

    def __init__(self, folder: Path, whole: bool, found, write: bool = True, known: dict | None = None):
        self.folder, self.whole, self.found, self.write = folder, whole, found, write     # write は、打った文字を文に書くか
        self.paused = False
        self.stopping = threading.Event()
        self.clicks: queue.Queue = queue.Queue()
        self.named: queue.Queue = queue.Queue()
        self.requests: queue.Queue = queue.Queue()
        self.known: dict[int, tuple] = {} if known is None else known    # 窓: (窓の範囲, パスワード欄の場所の集まり)
        self.pointed: tuple | None = None    # (見た時刻, 窓, 物)
        self.clean: tuple | None = None      # 指した物の、説明が重なる前の写し。(窓, Shot)
        self.pointing, self.presses = threading.Lock(), 0
        self.hold = min(HOLD_SECONDS, screen.hook_limit() * 0.6)
        self.last: Click | None = None
        self.last_app = ""
        self.combo = Target()                # 直前に押した、一覧から選ぶ欄
        self.warned: set[int] = set()
        self.ready, self.error = threading.Event(), None
        self.own = kernel32.GetCurrentProcessId()
        self.hook_id = 0
        self.namer, self.finder = Eyes(), Eyes()     # 名前を調べる目と、パスワード欄を探す目
        self.moused = 0                      # 最後にマウスが動いた時刻（Windows の刻み）
        self.typist = Typist(self, Eyes())
        self.prompt = screen.Prompt()
        self.reader = None                   # 画像の文字を読む仕組み。使えない Windows では False
        self.threads = [threading.Thread(target=run, name=name, daemon=True) for name, run in (
            ("hook", self._run_hook), ("look", self._run_look), ("keep", self._run_keep), ("scan", self._run_scan),
            ("type", self.typist.run))]

    def start(self) -> None:
        """部品を調べる準備ができてから、クリックを受け始める。最初の1枚でパスワード欄を見落とさないため。"""
        self.prompt.start()
        hook, *others = self.threads
        for thread in others:
            thread.start()
        until = time.monotonic() + EYES_WAIT
        if not all(eyes.ready.wait(max(0, until - time.monotonic())) for eyes in (self.namer, self.finder)):
            self.found("problem", "部品を調べられません。パスワード欄は塗られません")
        hook.start()
        self.ready.wait(5)
        if self.error:
            self.stop()
            raise self.error

    def stop(self) -> None:
        """押した分を保存し終えるまで待つ。"""
        self.stopping.set()
        self.prompt.stop()
        self.typist.flush(time.monotonic() + 1)
        self.typist.stop()
        if self.hook_id:
            user32.PostThreadMessageW(self.hook_id, WM_QUIT, 0, 0)
        self.clicks.put(None)
        self.threads[2].join(8)
        self.requests.put(None)

    def take(self) -> None:
        """押さずに、いまの画面を1枚撮る。"""
        self.typist.flush(time.monotonic() + self.hold)
        point = w.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        self._shoot("shot", (point.x, point.y), user32.GetForegroundWindow())

    # --- hook ---

    def _run_hook(self) -> None:
        screen.see_real_pixels()
        self.hook_id = kernel32.GetCurrentThreadId()
        self.procedure, self.hook = HOOKPROC(self._mouse), None
        try:
            self._set_hook()
        except OSError as error:
            self.error = error
            self.ready.set()
            return
        if not user32.RegisterHotKey(None, 1, *SHOT_KEY):
            log.warning("%s は、ほかのアプリが使っています", SHOT_LABEL)
        user32.SetTimer(None, 0, REHOOK_MS, None)
        self.ready.set()
        message = w.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_TIMER and self.last_up():
                self._set_hook()             # 応答が遅れたフックは、Windows に黙って外される
            elif message.message == WM_HOTKEY and not self.paused:
                try:
                    self.take()
                except OSError:
                    log.exception("撮れませんでした")
        user32.UnhookWindowsHookEx(self.hook)
        user32.UnregisterHotKey(None, 1)

    def last_up(self) -> bool:
        return not self.last or self.last.up.is_set()

    def _set_hook(self) -> None:
        if self.hook:
            user32.UnhookWindowsHookEx(self.hook)
        self.hook = user32.SetWindowsHookExW(14, self.procedure, kernel32.GetModuleHandleW(None), 0)
        if not self.hook:
            raise ctypes.WinError(ctypes.get_last_error())

    def _mouse(self, code: int, message: int, pointer: int) -> int:
        try:
            if code == 0:
                self.moused = ctypes.cast(pointer, ctypes.POINTER(MSLLHOOKSTRUCT)).contents.time
            if code == 0 and (message in DOWNS or message in UPS) and not self.stopping.is_set():
                mouse = ctypes.cast(pointer, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                point = mouse.pt.x, mouse.pt.y
                if message in UPS:
                    self._up(point)
                elif not self.paused:
                    self._down(DOWNS[message], point)
        except Exception:                    # 失敗しても、クリックそのものは止めない
            log.exception("クリックの処理に失敗しました")
        return user32.CallNextHookEx(None, code, message, pointer)

    def _up(self, point: tuple) -> None:
        last = self.last
        if last and not last.up.is_set():
            if max(abs(point[0] - last.point[0]), abs(point[1] - last.point[1])) > DRAG * last.scale:
                last.dragged.set()
            last.up.set()

    def _down(self, kind: str, point: tuple) -> None:
        now, last, window = time.monotonic(), self.last, screen.root_at(point)
        if not window or process_of(window) == self.own:
            return
        if last and last.kind == kind == "click" and now - last.at < user32.GetDoubleClickTime() / 1000 \
                and max(abs(point[0] - last.point[0]), abs(point[1] - last.point[1])) <= 4 * last.scale:
            last.at = 0                      # 3回目を、また2回目とみなさない
            self.clicks.put("double")
            return
        ask = Ask(point, window)
        self.clicks.put(ask)                 # 写している間に調べてもらう
        try:
            self.typist.flush(now + self.hold * 0.6)
            self._shoot(kind, point, window, ask, now + self.hold)
        finally:
            with self.pointing:              # この後に届く答えは、押した後の画面のものかもしれない
                self.presses += 1
                self.pointed = self.clean = None

    def snap(self, kind: str, point: tuple, window) -> Click:
        """いまの画面を写す。"""
        if not window or process_of(window) == self.own:
            window = None
        center = point
        if kind == "shot" and window:        # 前にある窓のモニターを撮る
            left, top, right, bottom = screen.rect_of(window)
            center = (left + right) // 2, (top + bottom) // 2
        stack = screen.layers(self.own)
        area, parts = screen.range_for(center, window, self.whole, stack)
        shot = screen.Shot(area)
        click = Click(kind, point, time.monotonic(), window or 0,
                      screen.showing(stack, [part[:4] for part in parts] or [area]), shot, parts,
                      screen.scale_at(center), [rect for one, rect in stack if screen.is_tip(one)])
        click.secrets = self._secrets_in(click.windows)
        if kind in ("shot", "type"):
            click.up.set()
        return click

    def _shoot(self, kind: str, point: tuple, window, ask=None, until=0.0) -> None:
        click = self.snap(kind, point, window)
        answered = ask and ask.done.wait(max(0, until - time.monotonic()))
        seen = self.pointed
        if answered and ask.target:
            click.target = ask.target
        elif seen and seen[1] == click.window and click.at - seen[0] < FRESH and _inside(point, seen[2].rect):
            click.target = seen[2]
        elif ask:
            click.ask = ask
        clean = self.clean
        if clean and click.target and clean[0] == click.window and clean[1].rect == click.target.rect:
            click.clean = clean[1]
        if kind != "shot":
            self.last = click
        self.clicks.put(click)

    # --- look ---

    def _run_look(self) -> None:
        screen.see_real_pixels()
        spot, still = None, 0.0
        while True:
            looker = self.namer.get()
            try:
                click = self.clicks.get(timeout=HOVER_SECONDS)
            except queue.Empty:
                spot, still = self._hover(looker, spot, still)
                continue
            spot = None                      # 押すと画面が変わるので、同じ所でも調べ直す
            if isinstance(click, Ask):
                click.target = self._name(looker, click) if looker else None
                click.done.set()
                continue
            if isinstance(click, Click) and click.ask:
                # 押した後に届いた答え。変わっているかもしれないので、名前だけは使わない
                click.target = replace(click.ask.target or Target(), name="")
                log.info("押す前に、名前の返事が届きませんでした（%s）", screen.app_name(click.window))
            self.named.put(click)
            if click is None:
                return

    def _name(self, looker, ask: Ask) -> Target | None:
        try:
            found = looker.at(ask.point)
        except OSError:
            return None
        if screen.root_at(ask.point) != ask.window or not _inside(ask.point, found.rect):
            return None
        return self._with_tip(found, ask.point)

    def _with_tip(self, found: Target, point: tuple) -> Target:
        """名前の無い物は、指していると出る説明を添える。絵だけのボタンに多い。"""
        if found.name.strip() or found.password or found.role in UNREADABLE:
            return found
        return replace(found, tip=screen.tip_near(point, self.own))

    def _hover(self, looker, spot, still):
        """押される前に、指している物を調べておく。押した後では、もう消えていることがある。"""
        point = w.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        here, now = (point.x, point.y), time.monotonic()
        if here == spot and now - still < LOOK_AGAIN:
            return spot, still
        window = screen.root_at(here)
        if looker and not self.paused and window and process_of(window) != self.own:
            presses = self.presses
            try:
                seen = time.monotonic(), window, self._with_tip(looker.at(here), here)
                clean = self._clean(window, seen[2])
            except OSError:
                seen = clean = None
            with self.pointing:              # 調べている間に押されていたら、押した後の名前かもしれないので捨てる
                self.pointed, self.clean = (seen, clean) if presses == self.presses else (None, None)
        return here, now

    def _clean(self, window, target: Target) -> tuple | None:
        """指した物を、説明が重なる前に写しておく。重なった後では、書いてある文字を読めない。"""
        old = self.clean
        if old and old[0] == window and old[1].rect == target.rect:
            return old
        if target.role not in LABELED or not target.rect or target.password \
                or not 4 < target.rect[3] - target.rect[1] <= TALLEST * screen.scale_at(target.rect[:2]) \
                or not 4 < target.rect[2] - target.rect[0] < 2000 \
                or any(screen.is_tip(one) and _cross(rect, target.rect) for one, rect in screen.layers(self.own)):
            return None
        return window, screen.Shot(target.rect)

    # --- keep ---

    def _run_keep(self) -> None:
        screen.see_real_pixels()
        while (click := self.named.get()) is not None:
            try:
                if click == "double":
                    self.found("merge", None)
                else:
                    self._keep(click)
            except Exception as error:
                log.exception("手順を保存できませんでした")
                self.found("problem", f"1つ保存できませんでした（{error}）")

    def _keep(self, click: Click) -> None:
        target = click.target or Target()
        checked = self._ask_secrets(click)
        if click.settled:
            click.settled.wait(CELL_WAIT)
        click.up.wait(1.5)
        self._wait_for_hands()
        kind = "drag" if click.dragged.is_set() else click.kind

        shot, hidden = click.shot, 0
        secrets = click.secrets | self._secrets_in(click.windows)
        if target.password and target.rect:
            secrets.add(target.rect)
        if kind == "type" and _within(target.rect, secrets):
            target, click.typed = replace(target, password=True), ""     # 「表示」で文字が見えているときなど
        shot.only(click.parts)
        surface = shot.surface()
        for rect in secrets:
            left, top = max(rect[0], shot.rect[0]), max(rect[1], shot.rect[1])
            right, bottom = min(rect[2], shot.rect[2]), min(rect[3], shot.rect[3])
            if right - left > 2 and bottom - top > 2:
                hide(surface, left - shot.rect[0], top - shot.rect[1], right - left, bottom - top)
                hidden += 1
        if click.kind not in ("shot", "type"):
            target = self._read(click, target, surface)
        name = f"{time.strftime('%H%M%S')}-{uuid.uuid4().hex[:6]}.png"
        surface.save(self.folder / name)
        box = None if click.kind == "shot" else frame_for(
            target.rect, click.point, shot.rect, click.scale, big=kind == "type")
        place = {"size": [shot.width, shot.height], "scale": click.scale, "box": box}
        place["side"] = quiet_side(place, surface)
        del surface

        app = screen.app_name(click.window)
        moved = app if app != self.last_app else ""
        self.last_app = app or self.last_app
        if click.window and click.window not in self.warned and out_of_reach(click.window):
            self.warned.add(click.window)
            self.found("problem", "管理者権限の画面です。押した所の名前は分かりません")
        combo, self.combo = self.combo, target if kind == "click" and target.role == COMBO else Target()
        text = typed(target, click.typed if self.write else "", moved, click.cleared) \
            if kind == "type" else typed(combo, tidy(target.name), moved) \
            if kind == "click" and target.role == LIST_ITEM and combo.name and target.name else sentence(kind, target, moved)
        self.found("step", {
            "image": name, "kind": kind, "app": app, "text": text, "read": text if target.guessed else "",
            **place, "hidden": hidden, "unsure": not checked,
            "when": click.keyed,             # 0 でなければ、これより後に押した手順の前に入れる
            "at": click.at,
            # 二度押しと分かったときに、文を作り直すための材料
            "double": sentence("double", target, moved) if kind == "click" else "",
            # 同じ欄のクリックと入力を、1つの手順にまとめるための材料
            "field": [click.window, *target.rect[:2]] if target.rect else None, "sent": click.sent,
            # 一覧から選んだときに、欄の中身の変化とクリックを1つにまとめるための材料
            "choice": click.typed if kind == "type" and target.role == COMBO else tidy(target.name)
            if kind == "click" and target.role == LIST_ITEM else ""})

    def _wait_for_hands(self) -> None:
        """続けて打っている間は、画像の仕事を待つ。重なると、打っている欄を細かく見られず、最後の文字を写し損ねる。"""
        until = time.monotonic() + HANDS_WAIT
        while time.monotonic() < min(until, self.typist.keyed_at + HANDS_REST) and not self.stopping.is_set():
            time.sleep(0.03)

    def _read(self, click: Click, target: Target, surface) -> Target:
        """押した物に書いてある文字を画像から読み、名前を確かめる。パスワード欄は、もう塗ってある。"""
        if not target.rect or target.role in UNREADABLE or target.password \
                or target.rect[3] - target.rect[1] > TALLEST * click.scale:
            return target
        left, top, right, bottom = click.shot.rect
        rect = (max(target.rect[0], left) - left, max(target.rect[1], top) - top,
                min(target.rect[2], right) - left, min(target.rect[3], bottom) - top)
        covers = [(tip[0] - left, tip[1] - top, tip[2] - left, tip[3] - top) for tip in click.tips
                  if _cross(tip, target.rect)]
        seen, x = [], click.point[0] - left
        if covers and click.clean:
            shot, covers = click.clean, []
            surface, rect, x = shot.surface(), (0, 0, shot.width, shot.height), click.point[0] - shot.rect[0]
        try:
            if self.reader is None:
                from .read import Reader
                self.reader = False
                self.reader = Reader()
            if self.reader:
                seen = self.reader.readings(surface, rect, covers)
        except OSError as error:
            log.warning("画像の文字を読めませんでした（%s）", error)
        found = settle(target, seen, x)
        # 説明が文字に重なっていて、名前が合っているかを確かめられない
        return replace(found, guessed=True) if covers and not any(seen) and found.role in LABELED else found

    # --- scan ---

    def _secrets_in(self, windows: list) -> set[tuple]:
        return {rect for window in windows for rect in self.known.get(window, ((), ()))[1]}

    def is_secret(self, rect: tuple, windows: list) -> bool:
        return _within(rect, self._secrets_in(windows))

    def _ask_secrets(self, click: Click) -> bool:
        """写っている窓を、もう1度調べてもらう。待ちきれない窓があれば False。"""
        asked, until = [], time.monotonic() + SCAN_WAIT
        for window in click.windows:
            asked.append(({"found": False}, threading.Event()))
            self.requests.put((window, *asked[-1]))
        return all(event.wait(max(0, until - time.monotonic())) and done["found"] for done, event in asked)

    def _run_scan(self) -> None:
        screen.see_real_pixels()
        pause = 0.01                         # 始めた直後の窓は、すぐに調べる
        while True:
            looker = self.finder.get()
            try:
                request = self.requests.get(timeout=pause)
            except queue.Empty:
                pause = SCAN_SECONDS
                window = user32.GetForegroundWindow()
                if looker and window and not self.paused and process_of(window) != self.own:
                    self._scan(looker, window)
                continue
            if request is None:
                return
            window, done, event = request
            done["found"] = bool(looker) and self._scan(looker, window)
            event.set()

    def _scan(self, looker: Looker, window) -> bool:
        if not user32.IsWindow(window):
            self.known.pop(window, None)
            return True                      # 押して閉じた窓。押す前に調べた分で足りる
        try:
            before = screen.rect_of(window)
            rects = looker.secrets(window)
        except Exception as error:           # ここで止まると、この後のパスワード欄をどれも探せなくなる
            if not user32.IsWindow(window):
                return True                  # 調べている間に閉じたメニューなどは、もう要らない
            log.warning("パスワード欄を探せませんでした（%s）", error)
            return False
        place, old = self.known.get(window, ((), ()))
        kept = set(rects)
        if place == before:                  # 窓が動いていたら、覚えた場所はもう違う
            kept |= {rect for rect in old if rect not in kept and self._still_field(looker, window, rect)}
        self.known[window] = before, frozenset(kept)
        return True

    @staticmethod
    def _still_field(looker: Looker, window, rect: tuple) -> bool:
        """「表示」を押すと、欄がパスワード用でなくなって見つからなくなる。同じ所に入力欄があるなら、同じ欄とみなす。"""
        center = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
        if screen.root_at(center) != window:
            return True                      # メニューなどに隠れていて、分からない
        try:
            now = looker.at(center)
        except OSError:
            return True
        return now.role == EDIT and all(abs(a - b) <= 3 for a, b in zip(now.rect, rect))


class Eyes:
    """1つのスレッドで使う Looker。作れなかったら、作れるまで時々やり直す。"""

    making = threading.Lock()                # 2つのスレッドで同時に作ると、片方がよく失敗する

    def __init__(self):
        self.looker, self.next, self.ready = None, 0.0, threading.Event()

    def get(self) -> Looker | None:
        if not self.looker and time.monotonic() >= self.next:
            try:
                with Eyes.making:
                    self.looker = Looker()
                self.ready.set()
            except OSError as error:
                if not self.next:
                    log.warning("画面の部品を調べる仕組みを、まだ使えません（%s）", error)
                self.next = time.monotonic() + RETRY_SECONDS
        return self.looker


def _within(rect: tuple, secrets: set) -> bool:
    """rect の真ん中が、パスワード欄のどれかに入っているか。"""
    return bool(rect) and any(_inside(((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2), one) for one in secrets)


def _cross(one: tuple, two: tuple) -> bool:
    return one[0] < two[2] and one[2] > two[0] and one[1] < two[3] and one[3] > two[1]


def _inside(point: tuple, rect: tuple) -> bool:
    return bool(rect) and rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]
