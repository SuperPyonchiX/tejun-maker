"""文字の入力を見つけて、打ち終わった画面と文字を1つの手順にする。

どのキーを押したかは見ない。使うのは次の2つだけ。
- いま文字を打つ所（フォーカスのある欄）と、その中身。UI Automation に聞く
- 最後にマウス以外の操作があった時刻。欄の中身が、アプリの都合で変わったのか、打って変わったのかを分ける

欄によって、見方を4つに分ける。
- 中身を答える欄: 中身が変わるたびに画面を写し直し、欄を離れたときの中身を文に書く
- 表のセル（Excel など）: 打っている間は中身が古いままなので、離れたときの中身を、入ったときと比べる
- パスワード欄: 中身は聞かない。打ったことだけを手順にする
- 中身を答えない所（MetaEditor の本文など）: 何度か打って、見た目が変わったら、画面だけの手順にする

欄が空になったときは、Enter で送ったのか、消したのかを分ける。送ったのなら手順に残し、消したのなら残さない。
決め手が無いときは残す。余分な手順は1回で消せるが、無くした手順は取り戻せない。
"""

import ctypes
import logging
import queue
import re
import threading
import time
from dataclasses import dataclass, replace

from . import screen
from .win import LASTINPUTINFO, kernel32, process_of, user32
from .words import COMBO, DATA_ITEM, DOCUMENT, EDIT, SPINNER, Target, written

log = logging.getLogger("typist")

IDLE, BUSY = 0.2, 0.05           # 中身を見る間隔。打っている間は細かく見る
PEEK = 0.02                      # 打ったかどうかだけを見る間隔。打ったら、上の間隔を待たずに中身を見る
BUSY_FOR = 1.0
TYPED_WITHIN = 1.5               # 打ってからこの間に変わった中身は、打って変わったものとみなす
SHOT_EVERY, SHOT_SHARE = 0.04, 3 # 写し直す間隔。写すのにかかる時間の、この倍は空ける
CALM = 0.12                      # 続けて打っている間は、窓の全部は写し直さない。写している間、次の操作を見られないため
SETTLE = 0.25                    # 欄に移った直後は、移るために押したキーを数えない
SECRET_KEYS, BLIND_KEYS = 2, 6   # 中身を見られない所で、打ったとみなす回数。押すと離すで2回
BLIND_PIXELS = 60                # 文字の印（カーソル）の点滅より多い画素の変化
PATCHES = 2                      # 中身が変わった後に、欄の所だけを写し足す回数。画面に出るのが少し遅れるため
ERASING = 0.2                    # 文字が減ってからこの間に空になったら、消し続けていたとみなす
SENT_WITHIN = 1.2                # 1文字を送ったとき、送った文字がほかの所に出るのを待つ長さ
SENT_PIXELS = 1200               # それより変わらなければ、送ったのではなく消したとみなす（ボタンの色が変わる分より多く）
SENT_FEW = 120                   # 打つ前の写しと比べられるとき。消したのなら元に戻るので、少しの違いで分かる
PASTED_WITHIN = 2.0
QUIET = 0.25                     # 打つ手が止まってからこれだけ経った、空の欄の窓を写しておく
QUIET_AGAIN = 3.0                # その後も、届いた知らせなどで変わるので、ときどき写し直す
FILM_EVERY, FILM_AFTER = 0.01, 0.08      # 打っている欄を写し続ける間隔と、空になった後も写す長さ
FILM_KEEP, FILM_BYTES = 0.6, 30_000_000  # さかのぼる長さと、持っておく写しの大きさの上限
FILM_LEAST = 8                   # これだけの枚数を持てない大きな欄は、写し続けない
FILM_LEAD = 0.05                 # 中身が変わったと分かる、少し前から見る
AGAIN, FEW = 0.3, 0.2            # 変換を決めたらしい操作の後に写し直すまでの長さと、それで変わる画面の割合の上限
EAR_EVERY, EAR_FOR = 0.008, 0.3  # 打っている間に、中身だけを聞き続ける間隔と、打つ手が止まった後も聞く長さ
COMMITTED = 2                    # 変換中に、中身の変わらない操作がこの回数あれば、変換は確定している（押すと離すで2回）
PASTE = re.compile(r"貼り?付け|ペースト|paste", re.I)
BLIND = {EDIT, DOCUMENT, 50020, 50025, 50026, 50033}     # 文字・独自の部品・まとまり・区画
VALUED = {EDIT, DOCUMENT, COMBO, SPINNER}


@dataclass(eq=False)
class Field:
    """いま文字を打っている所。"""
    thing: object
    window: int
    target: Target
    kind: str                    # value / cell / secret / blind / 空（文字を打つ所ではない）
    since: float
    base: str = ""               # 手順にし終えた中身
    value: str = ""
    keys: int = 0
    dirty: bool = False          # 写した後に、中身が変わった
    shot_at: float = 0.0         # 次に写してよい時刻
    hurry: bool = False          # 打っている途中でも写し直す。候補の一覧が写っているとき
    before: bytes = b""          # 打つ前の見た目
    patches: int = 0             # あと何回、欄の所だけを写し足すか
    picked: bool = False         # 前に見たとき、中身が全部選ばれていた
    composing: bool = False      # 前に見たとき、日本語の変換の途中だった
    shrunk_at: float = 0.0       # 最後に文字が減った時刻
    changed_at: float = 0.0      # 最後に中身が変わった時刻
    grown_at: float = 0.0        # 後ろに足すだけの変わり方が始まった時刻
    still: int = 0               # 中身が変わってから、中身を変えない操作があった回数
    quiet: object = None         # 打ち始める前の、窓の写し（Shot）。1文字を送ったのか消したのかを、これと比べる
    quiet_at: float = 0.0
    answers: bool = False        # 変換の途中かを答えたことがある
    again: float = 0.0           # この時刻に、候補の一覧が消えていないかを見直す
    cell: object = None          # 表のセルの中で打っているとき、そのセル（Field）


def rested() -> float:
    """最後にマウスかキーボードに触ってからの秒数。"""
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO))
    user32.GetLastInputInfo(ctypes.byref(info))
    return ctypes.c_uint32(kernel32.GetTickCount() - info.dwTime).value / 1000


class Film:
    """打っている欄だけを、短い間隔で写し続ける。Enter ですぐ空になる欄で、最後の文字まで写った1枚を選ぶため。"""

    def __init__(self):
        self.rect = self.loaded = None       # 写したい所と、いま写している所
        self.reel, self.lock, self.stopped = None, threading.Lock(), False
        threading.Thread(target=self._run, name="film", daemon=True).start()

    def aim(self, rect: tuple | None) -> None:
        self.rect = rect

    def _run(self) -> None:
        screen.see_real_pixels()
        checked, typing = 0.0, False
        while not self.stopped:
            rect, now = self.rect, time.monotonic()
            if rect != self.loaded:
                self._load(rect)
            if now - checked > (BUSY if typing else 0):      # Windows を呼ぶ回数を減らす。呼ぶたびに、順番を待たされる
                checked, typing = now, self._typing()
            if not self.reel or not typing:
                time.sleep(PEEK)
                continue
            with self.lock:
                self.reel.add()
            time.sleep(FILM_EVERY)
        self._load(None)

    def _load(self, rect: tuple | None) -> None:
        with self.lock:
            if self.reel:
                self.reel.close()
            frames = rect and min(round((FILM_KEEP + FILM_AFTER) / FILM_EVERY),
                                  FILM_BYTES // ((rect[2] - rect[0]) * (rect[3] - rect[1]) * 4))
            self.reel = screen.Reel(rect, frames) if frames and frames >= FILM_LEAST else None
        self.loaded = rect

    @staticmethod
    def _typing() -> bool:
        return rested() < BUSY_FOR

    def frames(self, since: float) -> list:
        with self.lock:
            return self.reel.frames(since) if self.reel else []


class Ear:
    """打っている間、欄の中身だけを短い間隔で聞き続ける。最後の1文字を打ってすぐ Enter を押しても、聞き逃さないため。"""

    def __init__(self):
        self.asked, self.heard, self.stopped = None, [], False       # asked は (Looker, Field)
        threading.Thread(target=self._run, name="ear", daemon=True).start()

    def follow(self, looker, field: Field | None) -> None:
        """パスワード欄と、長くなる文書は聞かない。"""
        if not field or field.kind != "value" or field.target.role == DOCUMENT:
            self.asked, self.heard = None, []
        elif not self.asked or self.asked[1] is not field:
            self.asked, self.heard = (looker, field), []

    def take(self) -> list:
        """前に受け取ってから聞こえた (時刻, 中身)。"""
        heard, self.heard = self.heard, []
        return heard

    def _run(self) -> None:
        last = None
        while not self.stopped:
            asked = self.asked
            if not asked or rested() > EAR_FOR:
                time.sleep(PEEK / 2)
                continue
            at = time.monotonic()
            value = Typist._value(*asked)
            if self.asked is asked and isinstance(value, str) and (asked, value) != last:
                last = asked, value
                self.heard.append((at, value))
            time.sleep(EAR_EVERY)


class Typist:
    """recorder の1本のスレッドで動く。打ち終わった分は pending に置き、take で渡す。"""

    def __init__(self, recorder, eyes):
        self.recorder, self.eyes = recorder, eyes
        self.asks: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        self.pending = None                  # まだ手順にしていない入力（Click）
        self.turn = 0                        # flush のたびに増える。調べている途中で画面が変わったと分かる
        self.taken = False                   # pending を渡したので、ここまでの中身を済みにする
        self.field: Field | None = None
        self.left: Field | None = None       # 1つ前の、中身を答える欄。メニューの「貼り付け」から戻ったときに比べる
        self.late = None                     # 打った文字が決まる前に渡した、表のセルの手順（Click）
        self.film, self.ear = Film(), Ear()
        self.doubt: tuple | None = None      # 送ったのか消したのか、まだ分からない1文字。(Click, 期限, 打つ前の写し)
        self.tick, self.keyed_at = 0, 0.0

    # --- ほかのスレッドから ---

    def flush(self, until: float) -> None:
        """打ち終わった分を、いまの順番で手順にする。until まで、最後の中身を調べるのを待つ。"""
        done = threading.Event()
        self.asks.put(done)
        done.wait(max(0, until - time.monotonic()))
        with self.lock:
            self.turn += 1
        self._emit()

    def stop(self) -> None:
        self.film.stopped = self.ear.stopped = True
        self.asks.put(None)

    def _emit(self, sent: bool = False) -> None:
        self._decide(True)
        with self.lock:
            click, self.pending = self.pending, None
            if click:
                self.taken = True
        if click:
            click.sent, field = sent, self.field
            if field and not click.typed and (field.kind == "cell" or field.cell and field.kind == "blind"):
                click.settled, self.late = threading.Event(), click
            self.recorder.clicks.put(click)

    # --- 見張るスレッド ---

    def run(self) -> None:
        screen.see_real_pixels()
        looked = 0.0
        while True:
            looker = self.eyes.get()
            try:
                ask = self.asks.get(timeout=PEEK)
                if ask is None:
                    return
            except queue.Empty:
                ask = None
            keyed, now = self._keyed(), time.monotonic()
            soon = self.field and self.field.patches
            if not ask and not keyed and not soon \
                    and now - looked < (BUSY if now - self.keyed_at < BUSY_FOR else IDLE):
                continue
            looked = now
            try:
                if looker:
                    self._look(looker, keyed, bool(ask))
            except OSError:
                pass                         # 見ている間に、窓や欄が無くなった
            except Exception:
                log.exception("入力を調べられませんでした")
            if ask:
                ask.set()

    def _keyed(self) -> bool:
        """前に見てから、マウス以外の操作があったか。どのキーかは分からない。"""
        info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO))
        user32.GetLastInputInfo(ctypes.byref(info))
        if info.dwTime == self.tick:
            return False
        self.tick = info.dwTime
        if abs(ctypes.c_int32(info.dwTime - self.recorder.moused).value) <= 32:
            return False
        self.keyed_at = time.monotonic()
        return True

    def _pasted(self, now: float) -> bool:
        """メニューの「貼り付け」を押した直後か。"""
        last = self.recorder.last
        return bool(last and now - last.at < PASTED_WITHIN and last.target and PASTE.match(last.target.name.strip()))

    def _look(self, looker, keyed: bool, last: bool) -> None:
        """last なら、この後すぐに画面が変わる。"""
        turn = self.turn
        now, window = time.monotonic(), user32.GetForegroundWindow()
        self._decide(False)
        if self.recorder.paused or not window or process_of(window) == self.recorder.own:
            self._leave(looker)
            self.field = None
            self.film.aim(None)
            self.ear.follow(looker, None)
            return
        thing, target = looker.focused()
        field = self.field
        if not field or not thing or not looker.same(field.thing, thing) \
                or field.kind == "cell" and field.target.name != target.name:     # 同じ部品が、隣のセルを指すことがある
            inner = thing and self._cell_around(target, window)
            if inner and field and field.cell is inner:
                field = self._enter(looker, thing, target, window, now)    # 同じセルの中で、打つ所が入れ替わった。続きとみなす
                self.field = field
                self.film.aim(None)
                self.ear.follow(looker, None)
                return
            self._leave(looker)
            if field and field.kind in ("value", "cell") and not field.cell:
                self.left = field
            self.field = None
            self.field = self._enter(looker, thing, target, window, now) if thing else None
            field = self.field
            self.film.aim(self._visible(target.rect) if field and field.kind == "value" else None)
            self.ear.follow(looker, field)
            return
        with self.lock:
            if self.taken:                   # 手順にしたので、ここからは新しい入力
                self.taken, field.base, field.keys, field.dirty = False, field.value, 0, False
                field.before, field.patches = b"", 0
        field.target = self._in_cell(target, field.cell)
        field.keys += keyed and now - field.since > SETTLE
        if field.kind in ("blind", "cell") and not field.before:
            field.before = screen.Shot(self._visible(target.rect)).bytes()
        if field.kind == "value":
            self._watch(looker, field, keyed, now)
        elif field.kind == "secret" and keyed and field.keys >= SECRET_KEYS:
            field.dirty = True
        elif field.kind in ("blind", "cell") and keyed and field.keys >= BLIND_KEYS:
            field.dirty = True
        if field.dirty and (last or field.hurry or not self.pending or now >= max(field.shot_at, self.keyed_at + CALM)):
            self._shoot(looker, field, turn)

    def _enter(self, looker, thing, target: Target, window: int, now: float) -> Field:
        left, cell = self.left, self._cell_around(target, window)
        field = Field(thing, window, self._in_cell(target, cell), self._kind(looker, thing, target, window), now,
                      cell=cell)
        if field.kind in ("value", "cell"):
            field.base = field.value = looker.value(thing, target)
            if cell:                         # 最初の1文字を打ってから出るので、打つ前のセルの中身と比べる
                field.base = field.value = cell.base
            elif left and left.kind == "value" and self._pasted(now) and looker.same(left.thing, thing):
                field.base = field.value = left.value
        if cell:                             # 欄が出たことが、打ち始めたしるし。回数は数えない
            field.keys, field.since, field.dirty = BLIND_KEYS, 0.0, field.kind == "blind"
        with self.lock:
            self.taken = False
        return field

    def _cell_around(self, target: Target, window: int) -> Field | None:
        """target が、直前にいた表のセルの中の欄なら、そのセル。

        Excel は、打ち始めるとセルの所に別の欄が出る。「セルの編集」という入力欄が出て、すぐに名前の無い区画に
        替わることもある。
        """
        left = self.left
        return left if left and left.kind == "cell" and left.window == window and target.role in BLIND and target.rect \
            and all(abs(one - two) < 9 for one, two in zip(left.target.rect[:2], target.rect)) else None

    @staticmethod
    def _in_cell(target: Target, cell: Field | None) -> Target:
        """セルの中の欄は、セルの名前と場所で呼ぶ。長く打つと右へ広がるので、広がった分も入れる。"""
        if not cell or not target.rect:
            return target
        one, two = cell.target.rect, target.rect
        return replace(target, name=cell.target.name, role=DATA_ITEM, rect=(one[0], one[1], max(one[2], two[2]), max(one[3], two[3])))

    def _kind(self, looker, thing, target: Target, window: int) -> str:
        if not target.rect or target.rect[2] - target.rect[0] < 8 or target.rect[3] - target.rect[1] < 8:
            return ""
        if target.password or self.recorder.is_secret(target.rect, [window]):
            return "secret"
        if target.role in VALUED and (value := looker.value(thing, target)) is not None:
            return "value" if value is not False else ""
        if target.role == DATA_ITEM:
            return "cell" if isinstance(looker.value(thing, target), str) else ""
        return "blind" if target.role in BLIND else ""

    def _watch(self, looker, field: Field, keyed: bool, now: float) -> None:
        if self.recorder.is_secret(field.target.rect, [field.window]):
            field.kind, field.value, field.base = "secret", "", ""     # 途中でパスワード欄と分かった
            with self.lock:
                self.pending = self.doubt = None
            self.film.aim(None)
            self.ear.follow(looker, None)
            return
        self.film.aim(self._visible(field.target.rect))
        self.ear.follow(looker, field)
        patch = None
        if field.patches and self.pending and self.pending.target.rect == field.target.rect:
            patch = screen.Shot(self._visible(field.target.rect))
        value = looker.value(field.thing, field.target)      # 写した後に聞く。同じなら、写しにもその中身が出ている
        if not isinstance(value, str):
            field.patches = 0
            return
        heard = self.ear.take()
        if not value.strip():                # 見る間に、最後の文字が入って、送られて空になったか
            missed = next(((at, one) for at, one in reversed(heard) if one.strip()), None)
            if missed and missed[1] != field.value and missed[1].startswith(field.value):
                self._changed(looker, field, missed[1], missed[0], True)
                if not self.pending:
                    self._shoot(looker, field, self.turn)
        if value == field.value:
            if not value.strip() and not self.pending and not self.doubt and now - self.keyed_at > QUIET \
                    and (field.quiet_at <= self.keyed_at or now - field.quiet_at > QUIET_AGAIN):
                field.quiet, field.quiet_at = self._snap(field).shot, now
            field.still += keyed
            field.patches = max(0, field.patches - 1)
            with self.lock:
                if patch and self.pending:
                    self.pending.shot.paste(patch)
            field.picked = bool(value.strip()) and looker.selected(field.thing) == value.strip()
            pending = self.pending
            if pending and value.strip() and screen.gone(pending.over):
                pending.over, field.dirty, field.hurry = [], True, True          # 重なっていた候補の一覧が消えた
            if keyed and pending and value.strip() and not field.answers and screen.kana():
                field.again = now + AGAIN    # 変換を決めたのかもしれない。このアプリは、変換中かを答えない
            elif pending and field.again and now >= field.again:
                field.again = 0.0
                if 0 < screen.changed(pending.shot, screen.Shot(pending.shot.rect)) < FEW:
                    field.dirty = field.hurry = True
            if field.composing or pending and pending.composing:
                field.composing = looker.composing(field.thing)
                if pending and pending.composing and value.strip():
                    done = not (screen.choosing() or field.composing and field.still < COMMITTED)
                    field.dirty, field.hurry = field.dirty or done, field.hurry or done     # 変換が終わった。候補の消えた画面を写し直す
            return
        self._changed(looker, field, value, next((at for at, one in heard if one == value), now), False)

    def _changed(self, looker, field: Field, value: str, now: float, missed: bool) -> None:
        """欄の中身が value に変わった。now は、変わったと分かった時刻。missed なら、もう次の中身に変わっている。"""
        before, field.value = field.value, value
        picked, field.picked = field.picked, False
        composing = field.composing
        if not missed:
            field.composing = looker.composing(field.thing)
            field.answers |= field.composing
        composing, field.still = composing and field.still < COMMITTED, 0
        erasing, seen, field.changed_at = now - field.shrunk_at < ERASING, field.changed_at, now
        grown = field.grown_at
        if picked or not before.strip() or not value.startswith(before):
            field.grown_at = now - FILM_LEAD * (not picked)
        field.shrunk_at = now if len(value) < len(before) else 0.0
        if now - self.keyed_at > TYPED_WITHIN and not self._pasted(now):
            if not self.pending:
                field.base = value           # アプリが書き換えた
            return
        if not value.strip() and before.strip() and self.pending and not (picked or composing or erasing):
            self._complete(looker, field, seen, max(grown, now - FILM_KEEP))
            if len(before.strip()) > 1:
                self._emit(sent=True)        # Enter で送ると、欄が空になる
            else:
                with self.lock:
                    self.doubt, self.pending = (self.pending, now + SENT_WITHIN, field.quiet), None
            with self.lock:
                self.taken = False
            field.base, field.dirty, field.patches = value, False, 0
        elif value.strip() == field.base.strip():
            with self.lock:
                self.pending = None
            field.dirty = False
        else:
            field.dirty, field.patches = True, PATCHES
            with self.lock:
                if self.pending:             # 写し直す前に欄が無くなっても、文には最後の文字まで入れる
                    self.pending.typed, self.pending.cleared = written(field.base, value), not value.strip()

    def _complete(self, looker, field: Field, seen: float, since: float) -> None:
        """送って空になった欄の画像を、最後の文字まで写ったものにする。

        seen は最後の文字が見えた時刻、since はそこへ1文字ずつ増え始めた時刻。
        """
        click, rect = self.pending, self._visible(field.target.rect)
        if click.target.rect != field.target.rect:
            return
        time.sleep(FILM_AFTER)               # 画面の上で空になるのは、少し遅れることがある
        frames = self.film.frames(since)
        if not frames or frames[0].rect != rect or self._value(looker, field) != field.value:
            return                           # もう次の文字を打っている
        last = screen.before_cleared(frames, seen)
        log.info("送った欄の写し: %d 枚のうち、最後の文字より後が %d 枚、%s", len(frames),
                 sum(frame.at >= seen for frame in frames),
                 f"使ったのは {(last.at - seen) * 1000:+.0f} ミリ秒" if last else "文字のあるものは無い")
        with self.lock:
            # 最後の文字より前の写しは、いまの画像より多く写っているときだけ使う
            if last and (last.at >= seen or screen.gap(last, frames[-1]) > screen.gap(
                    screen.cut(click.shot, rect), frames[-1])):
                click.shot.paste(last)

    def _decide(self, now: bool) -> None:
        """1文字だけ打って空になった欄。ほかの所が大きく変わっていれば送った、変わらなければ消したとみなす。"""
        with self.lock:
            doubt = self.doubt
        if not doubt:
            return
        click, until, quiet = doubt
        most = SENT_FEW
        if not quiet or quiet.rect != click.shot.rect:
            quiet, most = click.shot, round(SENT_PIXELS * click.scale ** 2)
        moved = screen.moved(quiet, screen.Shot(click.shot.rect), click.target.rect, most)
        if moved or now or time.monotonic() > until:
            with self.lock:
                if self.doubt is not doubt:
                    return
                self.doubt = None
            if moved:
                click.sent = True
                self.recorder.clicks.put(click)

    def _snap(self, field: Field):
        left, top, right, bottom = field.target.rect
        return self.recorder.snap("type", ((left + right) // 2, (top + bottom) // 2),
                                  user32.GetAncestor(field.window, 2) or field.window)

    def _shoot(self, looker, field: Field, turn: int) -> None:
        start = time.monotonic()
        composing = field.kind == "value" and (looker.composing(field.thing) and field.still < COMMITTED or screen.choosing())
        click = self._snap(field)
        click.target, click.composing = field.target, composing
        if field.target.role == DATA_ITEM:
            click.keyed = self.keyed_at      # セルの中身は離れてから分かるので、次のクリックより後に届くことがある
        if field.kind == "value":
            click.over = screen.over(click.window, click.shot.rect, field.target.rect, click.scale, self.recorder.own)
        if field.kind == "value":
            click.typed, click.cleared = written(field.base, field.value), not field.value.strip()
            if field.value.strip() and self.pending and not field.cell and self._value(looker, field) == "":
                return                       # 写す間に Enter で送られて、空の欄が写った。前に写した分を使う
        if field.kind in ("blind", "cell") and not field.cell:
            area = self._visible(field.target.rect)
            if not screen.differ(field.before, screen.Shot(area).bytes(), area[2] - area[0], BLIND_PIXELS):
                return
        with self.lock:
            if turn != self.turn:
                return                       # 写している間に、次の操作に進んだ
            self.pending = click
        now = time.monotonic()
        field.hurry, field.dirty, field.shot_at = False, False, now + max(SHOT_EVERY, (now - start) * SHOT_SHARE)

    def _leave(self, looker) -> None:
        """欄を離れた。最後の1文字は見る前に離れることがあるので、もう1度だけ聞く。"""
        field = self.field
        if field and field.kind == "value" and not field.cell:
            value = self._value(looker, field)
            # 移った先に合わせて、アプリが中身を書き換えることもある（アドレス欄など）
            if isinstance(value, str) and value.startswith(field.value) and 0 < len(value) - len(field.value) <= 3 \
                    and time.monotonic() - self.keyed_at < TYPED_WITHIN:
                field.value, field.dirty = value, True
            pending = self.pending
            field.dirty |= bool(pending and pending.typed and screen.gone(pending.over))
        cell = field and (field.cell or field.kind == "cell" and field)
        if cell:
            self._leave_cell(looker, field, cell)
        if field and field.dirty and user32.IsWindow(field.window):
            left, top, right, bottom = field.target.rect
            if screen.root_at(((left + right) // 2, (top + bottom) // 2)) == user32.GetAncestor(field.window, 2):
                self._shoot(looker, field, self.turn)
        self._emit()

    def _leave_cell(self, looker, field: Field, cell: Field) -> None:
        """表のセルを離れた。中身が入ったときと同じなら、打つのをやめた（Esc）か、通り過ぎただけ。"""
        late, self.late = self.late, None
        until = time.monotonic() + 0.15      # 決まった中身がセルに入るまで、少しかかることがある
        while (value := self._cell_value(looker, cell)) == cell.base and (self.pending or late) \
                and time.monotonic() < until:
            time.sleep(0.02)
        changed = isinstance(value, str) and value != cell.base
        if late:                             # ほかの所を押して決めた。手順はもう渡してあるので、文字だけを足す
            late.typed = written(cell.base, value) if changed else ""
            late.settled.set()
        if late or value == cell.base:
            field.dirty = False
            with self.lock:
                self.pending = None
        elif changed and not self.taken and time.monotonic() - self.keyed_at < TYPED_WITHIN and (
                field.kind != "value" or value != field.value and (not self.pending or value.startswith(field.value))):
            field.kind, field.base, field.value, field.dirty = "value", cell.base, value, True

    def _cell_value(self, looker, cell: Field):
        try:
            thing = looker.cell(cell.thing, cell.target)
            return looker.value(thing, cell.target) if thing else None
        except OSError:
            return None

    @staticmethod
    def _value(looker, field: Field):
        try:
            return looker.value(field.thing, field.target)
        except OSError:
            return None

    @staticmethod
    def _visible(rect: tuple) -> tuple:
        """rect のうち、そのモニターに入っている所。"""
        left, top, right, bottom = screen.monitor_at(((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2))
        left, top = max(left, rect[0]), max(top, rect[1])
        return left, top, max(left + 1, min(right, rect[2])), max(top + 1, min(bottom, rect[3]))
