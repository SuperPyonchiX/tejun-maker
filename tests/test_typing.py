"""文字の入力の見分け方（typist.py）のテスト。Windows の部品と画面と時計を、どれも代役にして動かす。

    python tests/test_typing.py

1つの欄は Box、画面は World。欄の中身の移り変わりを与えて、できた手順の文と、画像に写った中身を見る。
"""

import importlib.util
import queue
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tejun.words import DATA_ITEM, EDIT, Target, typed

WINDOW, KEY = 1, 0.03            # 窓は1つ。KEY は、打ってから次に見るまでの時間


def load():
    """本物の Windows の部品を呼ばない typist。"""
    parts = {f"tejun.{name}": types.ModuleType(name) for name in ("win", "screen")}
    vars(parts["tejun.win"]).update(LASTINPUTINFO=None, kernel32=None, process_of=lambda window: 0, user32=None)
    spec = importlib.util.spec_from_file_location("tejun.typist_in_test", ROOT / "tejun/typist.py")
    made = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, parts):
        spec.loader.exec_module(made)
    return made


class NoFilm:
    """写し続ける仕事は、画面が要るので使わない。選び方は test_screen.py で確かめる。"""

    def aim(self, rect):
        pass

    def frames(self, since):
        return []


class ToldEar:
    """聞こえた分を、テストから与える。"""

    def __init__(self):
        self.heard = []

    def follow(self, looker, field):
        pass

    def take(self):
        heard, self.heard = self.heard, []
        return heard


typist = load()
typist.Film, typist.Ear = NoFilm, ToldEar


class Box:
    """画面にある欄。shown は画面に出ている中身で、value は部品が答える中身。"""

    def __init__(self, name="件名", role=EDIT, rect=(10, 10, 210, 40), value="", password=False):
        self.name, self.role, self.rect, self.value, self.password = name, role, rect, value, password
        self.picked = self.composing = False


class Picture:
    """画面の写し。写っている欄の中身と、欄の外の様子だけを持つ。"""

    def __init__(self, world, rect):
        self.rect, self.world = rect, world
        self.shown = {box: box.value for box in world.boxes}
        self.outside, self.popup = world.outside, world.popup

    def paste(self, other):
        for box, value in other.shown.items():
            if box.rect == other.rect:
                self.shown[box] = value

    def bytes(self):
        return repr(sorted(self.shown.values())).encode()


class World:
    def __init__(self, *boxes):
        self.boxes, self.at, self.time = boxes, boxes[0], 100.0
        self.outside, self.popup, self.kana, self.hit = 0, False, False, True
        self.recorder = SimpleNamespace(paused=False, own=9, moused=0, last=None, clicks=queue.Queue(), snap=self.snap,
                                        is_secret=lambda rect, windows: any(
                                            box.password and box.rect == rect for box in self.boxes))
        typist.time = SimpleNamespace(monotonic=lambda: self.time, sleep=self.sleep)
        typist.user32 = SimpleNamespace(GetForegroundWindow=lambda: WINDOW, GetAncestor=lambda window, kind: window,
                                        IsWindow=lambda window: True)
        typist.process_of = lambda window: 0
        typist.screen = SimpleNamespace(
            gone=lambda windows: any(not one.popup for one in windows), kana=lambda: self.kana,
            over=lambda window, area, near, scale, own: [self] * (self.popup and self.hit), changed=lambda old, new: 0.1,
            Shot=lambda rect: Picture(self, rect), choosing=lambda: self.popup, root_at=lambda point: WINDOW,
            monitor_at=lambda point: (0, 0, 1000, 1000), differ=lambda one, two, width, most: one != two,
            moved=lambda old, new, hole, most: old.outside != new.outside)
        self.typist = typist.Typist(self.recorder, None)
        self.look(1.0)

    def sleep(self, seconds):
        self.time += seconds

    def snap(self, kind, point, window):
        return SimpleNamespace(kind=kind, shot=Picture(self, (0, 0, 1000, 1000)), target=None, typed="", scale=1.0,
                               cleared=False, sent=False, composing=False, settled=None, keyed=0.0, over=[], window=window)

    # Looker の代役
    def focused(self):
        box = self.at
        return box, Target(box.name, box.role, box.rect, box.password)

    def same(self, one, two):
        return one is two

    def value(self, box, target):
        return None if box.password or box.role == 50033 else box.value

    def selected(self, box):
        return box.value.strip() if box.picked else ""

    def composing(self, box):
        return box.composing

    def cell(self, box, target):
        return next(one for one in self.boxes if one.name == target.name)

    # 操作
    def look(self, seconds=KEY, keyed=False):
        if keyed:
            self.typist.keyed_at = self.time
        self.typist._look(self, keyed, False)
        self.time += seconds

    def key(self, value=None, looks=3, **state):
        """1つ打つ。value は、打った後の中身。"""
        if value is not None:
            self.at.value = value
        for name, one in state.items():
            setattr(self.at, name, one)
        self.look(keyed=True)
        self.look(keyed=True)                # キーを離す
        for _ in range(looks - 2):
            self.look()

    def type(self, text, base=""):
        for at in range(len(text)):
            self.key(base + text[:at + 1])

    def go(self, box):
        self.at = box
        self.look(keyed=True)
        self.look(0.4)

    def steps(self):
        """できた手順の (文, 画像に写った中身)。"""
        self.typist._look(self, False, True)
        self.typist._emit()
        found = []
        while not self.recorder.clicks.empty():
            click = self.recorder.clicks.get()
            boxes = [box for box in click.shot.shown if box.name in ("", click.target.name)]
            shown = click.shot.shown[boxes[-1]]              # セルの上に出る欄があれば、そちらが見える
            found.append((typed(click.target, click.typed, "", click.cleared), shown))
        return found


class TypingTest(unittest.TestCase):
    def test_plain(self):
        world = World(Box())
        world.type("abc")
        self.assertEqual(world.steps(), [("「件名」に「abc」と入力する", "abc")])

    def test_sent_with_enter(self):
        world = World(Box())
        world.type("abc")
        world.key("")
        world.type("xyz")
        self.assertEqual(world.steps(), [("「件名」に「abc」と入力する", "abc"), ("「件名」に「xyz」と入力する", "xyz")])

    def test_erased_and_typed_again(self):
        """全部選んで消して打ち直したら、消した文字は手順にしない。"""
        world = World(Box())
        world.type("abc")
        world.key(picked=True)
        world.key("", picked=False)
        world.type("xyz")
        self.assertEqual(world.steps(), [("「件名」に「xyz」と入力する", "xyz")])

    def test_backspace_held_down(self):
        world = World(Box())
        world.type("abcd")
        for left in "abc", "ab", "":         # 速いので、1文字の所は見えないことがある
            world.key(left, looks=1)
        world.type("xyz")
        self.assertEqual(world.steps(), [("「件名」に「xyz」と入力する", "xyz")])

    def test_fixed_and_sent(self):
        """1文字直してから送ったものは、消したのとは違う。"""
        world = World(Box())
        world.type("abcd")
        world.key("abc", looks=8)
        world.key("")
        self.assertEqual(world.steps(), [("「件名」に「abc」と入力する", "abc")])

    def test_one_letter_sent(self):
        world = World(Box())
        world.key("y")
        world.at.value, world.outside = "", 1
        world.look(keyed=True)
        self.assertEqual(world.steps(), [("「件名」に「y」と入力する", "y")])

    def test_erased_then_sent_quickly(self):
        world = World(Box(value="xyz"))
        world.key(picked=True, looks=1)
        world.key("", picked=False, looks=1)
        world.key("y", looks=1)
        world.at.value, world.outside = "", 1
        world.look(keyed=True)
        self.assertEqual([text for text, _ in world.steps()], ["「件名」に「y」と入力する"])

    def test_one_letter_sent_and_shown_later(self):
        world = World(Box())
        world.key("y")
        world.key("", looks=10)
        world.outside = 1
        world.type("ok")
        self.assertEqual([text for text, _ in world.steps()], ["「件名」に「y」と入力する", "「件名」に「ok」と入力する"])

    def test_one_letter_erased(self):
        world = World(Box())
        world.key("y")
        world.key("")
        world.look(2)
        self.assertEqual(world.steps(), [])

    def test_conversion_cancelled(self):
        world = World(Box())
        for value in "う", "うち", "うちあ":
            world.key(value, composing=True)
        world.key("", composing=False)
        for value in "か", "かい", "会議":
            world.key(value, composing=True)
        world.key(composing=False)
        self.assertEqual(world.steps(), [("「件名」に「会議」と入力する", "会議")])

    def test_conversion_finished_then_sent(self):
        """確定の Enter の後に、送る Enter。候補の出ていない画面を残す。"""
        world = World(Box())
        world.popup = True
        for value in "か", "かい", "会議":
            world.key(value, composing=True)
        world.popup = False
        world.key(composing=False)
        self.assertFalse(world.typist.pending.shot.popup)
        world.key("")
        self.assertEqual(world.steps(), [("「件名」に「会議」と入力する", "会議")])

    def test_sent_while_still_said_to_be_converting(self):
        """Edge は、確定した後も変換中と答え続ける。"""
        world = World(Box())
        for value in "か", "会議":
            world.key(value, composing=True)
        world.key()                          # 確定
        world.key("")                        # 送る
        self.assertEqual(world.steps(), [("「件名」に「会議」と入力する", "会議")])

    def test_candidates_leave_without_an_answer(self):
        """変換中かを答えない欄でも、候補が消えたら写し直す。"""
        world = World(Box())
        world.popup = True
        world.key("会議")
        world.popup = False
        world.key()
        self.assertFalse(world.typist.pending.shot.popup)

    def test_unknown_window_over_the_field(self):
        """候補の窓だと分からない窓（Word など）でも、重なっていたものが消えたら写し直す。"""
        for leave in False, True:
            world = World(Box(), Box("次"))
            with mock.patch.object(typist.screen, "choosing", lambda: False):
                world.popup = True
                world.key("会議")
                world.popup = False
                if leave:
                    world.go(world.boxes[1])
                    pending = world.recorder.clicks.get()
                else:
                    world.key()
                    pending = world.typist.pending
            self.assertFalse(pending.shot.popup)

    def test_window_that_cannot_be_found(self):
        """候補の窓を、どの方法でも見つけられないアプリ。変換を決めたらしい操作の後に、写し直す。"""
        world = World(Box())
        world.kana, world.hit = True, False
        with mock.patch.object(typist.screen, "choosing", lambda: False):
            world.popup = True
            world.key("会議")
            self.assertTrue(world.typist.pending.shot.popup)
            world.popup = False
            world.key(looks=20)
        self.assertFalse(world.typist.pending.shot.popup)

    def hear(self, world, *values):
        world.typist.ear.heard = [(world.time - 0.01 * (len(values) - at), value) for at, value in enumerate(values)]

    def test_last_letter_between_two_looks(self):
        """最後の文字を打ってすぐ Enter を押し、見たときにはもう空。"""
        world = World(Box())
        world.type("xy")
        self.hear(world, "xy", "xyz", "")
        world.key("")
        self.assertEqual([text for text, _ in world.steps()], ["「件名」に「xyz」と入力する"])

    def test_only_letter_between_two_looks(self):
        world = World(Box())
        self.hear(world, "", "y", "")
        world.key("")
        world.outside = 1
        self.assertEqual([text for text, _ in world.steps()], ["「件名」に「y」と入力する"])

    def test_only_letter_seen_after_the_answer(self):
        """1文字を送った先の画面が、写す前にもう変わっている。打つ前の写しと比べる。"""
        world = World(Box())
        world.look(1)
        self.hear(world, "", "y", "")
        world.outside = 1
        world.key("")
        self.assertEqual([text for text, _ in world.steps()], ["「件名」に「y」と入力する"])

    def test_only_letter_erased_between_two_looks(self):
        world = World(Box())
        self.hear(world, "", "y", "")
        world.key("")
        world.look(2)
        self.assertEqual(world.steps(), [])

    def test_fast_letters_are_in_the_picture(self):
        """全体を写し直す間が無いほど速く打っても、最後の文字が写る。"""
        world = World(Box())
        world.key("a", looks=1)
        world.typist.field.shot_at = world.time + 9
        world.key("ab", looks=1)
        world.key("abc", looks=2)
        world.key("")
        self.assertEqual(world.steps(), [("「件名」に「abc」と入力する", "abc")])

    def test_cleared(self):
        world = World(Box(value="下書き"))
        world.key(picked=True)
        world.key("", picked=False)
        self.assertEqual(world.steps(), [("「件名」の文字を消す", "")])

    def test_changed_by_the_app(self):
        world = World(Box())
        world.time += 5
        world.at.value = "自動で入った"
        world.look()
        self.assertEqual(world.steps(), [])

    def test_pasted_from_a_menu(self):
        """右クリックのメニューから貼り付ける。メニューが開いている間は、打つ所がメニューに移る。"""
        for named, wanted in (("貼り付け(P)", [("「件名」に「https://example.com」と入力する", "https://example.com")]),
                              ("元に戻す", [])):
            item = Box("メニュー", 50011, (300, 300, 400, 320))
            world = World(Box(), item)
            field = world.at
            world.time += 5
            world.at = item
            world.look()
            world.recorder.last = SimpleNamespace(at=world.time, target=Target(named))
            field.value, world.at = "https://example.com", field
            world.look()
            world.look()
            world.look()
            self.assertEqual(world.steps(), wanted)

    def test_secret(self):
        world = World(Box("名前"), Box("合言葉", rect=(10, 60, 210, 90), password=True))
        world.go(world.boxes[1])
        world.type("secret")
        (text, _), = world.steps()
        self.assertIn(text, ("「合言葉」に入力する",))


class CellTest(unittest.TestCase):
    """Excel の表。打っている間は、セルの上に名前の無い所が出て、中身は答えない。セルの中身は決まるまで変わらない。"""
    role = 50033

    def sheet(self, value=""):
        first = Box("A1", DATA_ITEM, (0, 0, 60, 20), value)
        return World(first, Box("A2", DATA_ITEM, (0, 20, 60, 40)), Box("", self.role, (0, 0, 60, 19))), first

    def edit(self, world, *values):
        world.at = world.boxes[2]
        world.look(keyed=True)
        world.time += 0.3
        for value in values:
            world.key(value)

    def texts(self, world):
        found = []
        for click in self.clicks(world):
            found.append(typed(click.target, click.typed))
        return found

    def clicks(self, world):
        world.typist._look(world, False, True)
        world.typist._emit()
        while not world.recorder.clicks.empty():
            yield world.recorder.clicks.get()

    def test_typed_and_entered(self):
        world, first = self.sheet("古い")
        self.edit(world, "売", "売上", "売上高")
        first.value = "売上高"
        world.go(world.boxes[1])
        self.assertEqual(self.texts(world), ["「A1」に「売上高」と入力する"])

    def test_short_text_in_a_row(self):
        """1文字ずつ、続けて下のセルへ入れる。"""
        world, first = self.sheet()
        self.edit(world, "1")
        first.value = "1"
        world.go(world.boxes[1])
        world.boxes[2].rect, world.boxes[2].value = (0, 20, 60, 39), ""
        self.edit(world, "2")
        world.boxes[1].value = "2"
        world.go(first)
        self.assertEqual(self.texts(world), ["「A1」に「1」と入力する", "「A2」に「2」と入力する"])

    def test_two_parts_in_a_cell(self):
        """実機の Excel。「セルの編集」という入力欄が先に出て、すぐに名前の無い区画に替わる。"""
        for leave_at_once in False, True:
            world, first = self.sheet()
            world.boxes += Box("セルの編集", EDIT, (3, 0, 59, 20)),
            world.at = world.boxes[3]
            world.key("a", looks=1)
            self.edit(world, *["ab", "abc"][:0 if leave_at_once else 2])
            first.value = "abc"
            world.go(world.boxes[1])
            self.assertEqual(self.texts(world), ["「A1」に「abc」と入力する"])

    def test_last_letters_before_the_click(self):
        """短く打ってから、ほかのセルを押す。最後の文字まで打った後に写す。"""
        world, first = self.sheet()
        world.at = world.boxes[2]
        for value in "la", "las", "last":
            world.key(value)
        world.look(0.3)
        world.look()
        click, = self.clicks(world)
        self.assertEqual(click.shot.shown[world.boxes[2]], "last")

    def test_given_up(self):
        world, first = self.sheet("古い")
        self.edit(world, "売", "売上", "売上高")
        world.go(first)
        world.go(world.boxes[1])
        self.assertEqual(self.texts(world), [])

    def test_walked_through(self):
        world, first = self.sheet("古い")
        for _ in range(4):
            world.go(world.boxes[1])
            world.go(first)
        self.assertEqual(self.texts(world), [])

    def test_clicked_away(self):
        """ほかの所を押して決める。クリックが届く前に手順を渡し、文字は決まってから足す。"""
        world, first = self.sheet()
        self.edit(world, "売", "売上", "売上高")
        click, = self.clicks(world)
        first.value = "売上高"
        world.go(world.boxes[1])
        self.assertTrue(self.role == EDIT or click.settled.is_set())
        self.assertEqual(typed(click.target, click.typed), "「A1」に「売上高」と入力する")
        self.assertEqual(self.texts(world), [])

    def test_clicked_away_at_once(self):
        """打ってすぐ、ほかのセルを押す。押す前の画面が残り、押した手順より先に渡る。"""
        if self.role == EDIT:
            return                           # 中身を答える欄なら、最初の1文字で写している
        world, first = self.sheet()
        world.at = world.boxes[2]
        world.look(keyed=True)
        click, = self.clicks(world)
        first.value = "売"
        world.go(world.boxes[1])
        self.assertEqual(typed(click.target, click.typed), "「A1」に「売」と入力する")
        self.assertEqual(self.texts(world), [])

    def test_one_part_for_every_cell(self):
        """選んでいるセルを、いつも同じ部品で答えるアプリ。"""
        world, first = self.sheet()
        with mock.patch.object(World, "same", lambda self, one, two: one.role == two.role):
            self.test_short_text_in_a_row()

    def test_cell_that_keeps_the_focus(self):
        """打っている間も、セルのままのアプリ。離れたときの中身で分かる。"""
        world, first = self.sheet()
        world.look(0.5)
        for _ in range(4):
            world.key()
        first.value = "売上"
        world.go(world.boxes[1])
        self.assertEqual(self.texts(world), ["「A1」に「売上」と入力する"])


class CellWithTextTest(CellTest):
    """セルの所に出る欄が、中身も答える版の Excel。"""
    role = EDIT

    def test_formula_keeps_what_was_typed(self):
        world, first = self.sheet()
        self.edit(world, "=1", "=1+2")
        first.value = "3"
        world.go(world.boxes[1])
        self.assertEqual(self.texts(world), ["「A1」に「=1+2」と入力する"])


if __name__ == "__main__":
    unittest.main()
