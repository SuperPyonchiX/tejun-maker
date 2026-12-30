"""写す範囲と、写しの加工（screen.py）のテスト。窓とモニターは代役で、左に2つめのモニターを置く。

    python tests/test_screen.py
"""

import ctypes
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
MAIN, LEFT = (0, 0, 1920, 1080), (-1280, 100, 0, 820)
APP, MENU, OTHER, SHEER = 1, 2, 3, 4


def load():
    names = ("BITMAPINFOHEADER ENUMPROC GUITHREADINFO MONITORINFO dwmapi gdi32 imm32 kernel32 process_of user32 version").split()
    parts = {"tejun.win": types.ModuleType("win"), "tejun.draw": types.ModuleType("draw")}
    vars(parts["tejun.win"]).update({name: mock.MagicMock() for name in names})
    vars(parts["tejun.draw"]).update(RGB32=0, Surface=None)
    spec = importlib.util.spec_from_file_location("tejun.screen_in_test", ROOT / "tejun/screen.py")
    made = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, parts), mock.patch.object(
            sys, "getwindowsversion", lambda: SimpleNamespace(build=22631), create=True):
        spec.loader.exec_module(made)
    return made


screen = load()


def picture(rect: tuple, color) -> object:
    """color(x, y) の色で塗った写し。x と y は画面での位置。"""
    shot = screen.Shot.__new__(screen.Shot)
    shot.rect, shot.width, shot.height = rect, rect[2] - rect[0], rect[3] - rect[1]
    shot.memory = (ctypes.c_uint32 * (shot.width * shot.height))(
        *(color(x, y) for y in range(rect[1], rect[3]) for x in range(rect[0], rect[2])))
    shot.address, shot.bitmap = ctypes.addressof(shot.memory), None
    return shot


def color_at(shot, x: int, y: int) -> int:
    return shot.memory[(y - shot.rect[1]) * shot.width + x - shot.rect[0]]


class RangeTest(unittest.TestCase):
    def setUp(self):
        self.rects = {APP: (-1300, 90, 40, 700), MENU: (-300, 300, -100, 500), OTHER: (200, 200, 900, 800),
                      SHEER: MAIN}
        self.front = APP
        for name, value in {
                "monitor_at": lambda point: LEFT if point[0] < 0 else MAIN,
                "scale_at": lambda point: 1.5 if point[0] < 0 else 1.0,
                "class_of": lambda window: "#32768" if window == MENU else "App", "title_of": lambda window: "",
                "rect_of": self.rects.__getitem__, "process_of": lambda window: 8 if window == OTHER else 7}.items():
            patch = mock.patch.object(screen, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        screen.user32.GetForegroundWindow = lambda: self.front
        screen.user32.IsZoomed = lambda window: False
        screen.user32.GetWindowThreadProcessId = lambda window, _: 5
        screen.user32.GetWindow = lambda window, _: 0
        screen.user32.GetWindowLongPtrW = lambda window, _: 0x80020 if window == SHEER else 0

    def test_window_across_two_monitors(self):
        """2つのモニターにまたがる窓は、押したほうのモニターに入っている所だけを写す。"""
        area, parts = screen.range_for((-500, 400), APP, False, [])
        self.assertEqual(area, (-1280, 100, -2 + 2, 698))
        self.assertEqual(parts, [(-1280, 100, 0, 698, 12)])
        area, _ = screen.range_for((20, 400), APP, False, [])
        self.assertEqual(area, (0, 91, 39, 699))

    def test_menu_with_its_window(self):
        stack = [(MENU, self.rects[MENU]), (APP, self.rects[APP]), (OTHER, self.rects[OTHER])]
        area, parts = screen.range_for((-200, 400), MENU, False, stack)
        self.assertEqual(area, (-1280, 100, 0, 698))
        self.assertEqual(len(parts), 2)

    def test_whole_screen(self):
        self.assertEqual(screen.range_for((-500, 400), APP, True, []), (LEFT, []))
        self.assertEqual(screen.range_for((500, 400), OTHER, True, []), (MAIN, []))

    def test_see_through_window_does_not_hide_others(self):
        """画面の全部に重なる透けた窓の後ろも、パスワード欄を探す相手に入れる。"""
        stack = [(SHEER, MAIN), (OTHER, self.rects[OTHER])]
        self.assertEqual(screen.showing(stack, [MAIN]), [SHEER, OTHER])
        self.rects[APP] = MAIN
        self.assertEqual(screen.showing([(APP, MAIN), (OTHER, self.rects[OTHER])], [MAIN]), [APP])


class ShotTest(unittest.TestCase):
    def test_only_and_paste_left_of_the_origin(self):
        shot = picture((-40, -10, 0, 20), lambda x, y: 7)
        shot.paste(picture((-50, -20, -30, 0), lambda x, y: 9))
        self.assertEqual([color_at(shot, *at) for at in ((-40, -10), (-31, -1), (-30, -1), (-31, 0))], [9, 9, 7, 7])
        shot.only([(-35, -5, -5, 15, 0)])
        self.assertEqual([color_at(shot, *at) for at in ((-36, 0), (-35, -5), (-5, 0), (-6, 14))],
                         [0xFFFFFFFF, 9, 0xFFFFFFFF, 7])

    def test_the_one_before_cleared(self):
        """x・xy・xyz と打って空になる。文字の印（|）が点滅しても、空のものは選ばない。"""
        def frames(*all_letters):
            made = []
            for at, letters in enumerate(all_letters):
                made.append(picture((0, 0, 80, 10), lambda x, y: int(
                    x // 10 < len(letters) and (x % 10 < 1 if letters[x // 10] == "|" else x % 10 < 7) and 2 < y < 8)))
                made[-1].at = at
            return made

        def chosen(shots, since):
            return shots.index(found) if (found := screen.before_cleared(shots, since)) else None
        self.assertEqual(chosen(frames("x", "xy", "xyz", "xyz|", "", "|", ""), 2), 3)
        self.assertEqual(chosen(frames("x", "xy", "xyz", "x", "", ""), 2), 2)     # 消えかけ
        self.assertEqual(chosen(frames("abcde", "x", "", ""), 1), 1)              # 選んでいた文字を x に打ち直した
        self.assertEqual(chosen(frames("x", "xy", "", "|", ""), 2), 1)            # 最後の文字の写しが無い
        self.assertIsNone(chosen(frames("", "|", "", "|"), 0))
        self.assertIsNone(screen.before_cleared([], 0))

    def test_cut(self):
        shot = picture((10, 10, 40, 30), lambda x, y: x * 100 + y)
        part = screen.cut(shot, (20, 15, 25, 20))
        self.assertEqual(part.bytes(), picture((20, 15, 25, 20), lambda x, y: x * 100 + y).bytes())
        self.assertEqual(screen.gap(part, part), 0)

    def test_over(self):
        """候補の一覧（窓2）は (100, 130)〜(200, 260) に出て、消える。窓9はこのアプリ。"""
        listed = [True]

        def root_at(point):
            x, y = point
            return 9 if y < 20 else 2 if listed[0] and 100 <= x < 200 and 130 <= y < 260 else 1
        with mock.patch.multiple(screen, root_at=root_at, process_of=lambda window: window):
            found = screen.over(1, (0, 0, 800, 600), (90, 100, 400, 125), 1.0, 9)
            self.assertEqual({one for _, one in found}, {2})
            self.assertFalse(screen.gone(found))
            listed[0] = False
            self.assertTrue(screen.gone(found))
            self.assertEqual(screen.over(1, (0, 0, 800, 600), (90, 100, 400, 125), 1.0, 9), [])

    def test_choosing(self):
        """候補の窓は、同じ種類の見えない窓の後ろにあり、題は Windows の言語で違う。"""
        core = "Windows.UI.Core.CoreWindow"
        windows = {1: (core, False, "textinputhost.exe"), 2: (core, True, "startmenu.exe"),
                   3: (core, True, "textinputhost.exe")}

        def following(parent, last, kind, title):
            return next((one for one in sorted(windows) if one > (last or 0) and windows[one][0] == kind), None)
        with mock.patch.object(screen.user32, "FindWindowExW", following), mock.patch.multiple(
                screen, _seen=lambda one: windows[one][1], process_of=lambda one: one,
                program_of=lambda one: windows[one][2]):
            self.assertTrue(screen.choosing())
            del windows[3]
            self.assertFalse(screen.choosing())

    def test_changed(self):
        area = 0, 0, 40, 40
        white, part = picture(area, lambda x, y: 9), picture(area, lambda x, y: 1 if y >= 20 and x < 20 else 9)
        self.assertEqual(screen.changed(white, white), 0)
        self.assertAlmostEqual(screen.changed(white, part), 0.25)

    def test_moved_outside_the_field(self):
        area, hole = (-60, 0, 60, 60), (-20, 20, 20, 30)
        old = picture(area, lambda x, y: 0)
        inside = picture(area, lambda x, y: int(-28 <= x < 28 and 12 <= y < 38))
        outside = picture(area, lambda x, y: int(x >= 40))
        self.assertFalse(screen.moved(old, inside, hole, 0))
        self.assertTrue(screen.moved(old, outside, hole, 1000))
        self.assertFalse(screen.moved(old, outside, hole, 2000))


if __name__ == "__main__":
    unittest.main()
