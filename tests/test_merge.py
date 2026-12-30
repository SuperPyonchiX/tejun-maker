"""記録した手順のまとめ方と、足す所（app.py）のテスト。窓と記録の仕組みは代役で、手順だけを渡す。

    python tests/test_merge.py
"""

import importlib.util
import sys
import tempfile
import types
import unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tejun.guide import Library

PARTS = {"logo": (), "style": ("skin_for",), "window": ("MainWindow",),
         "win": ("area_at", "kernel32", "shell32", "user32", "uses_dark_apps", "work_area")}


def load():
    parts = {"tkinter": types.ModuleType("tkinter")}
    for name, values in PARTS.items():
        parts[f"tejun.{name}"] = types.ModuleType(name)
        vars(parts[f"tejun.{name}"]).update({value: mock.MagicMock() for value in values})
    spec = importlib.util.spec_from_file_location("tejun.app_in_test", ROOT / "tejun/app.py")
    made = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, parts):
        spec.loader.exec_module(made)
    return made


app = load()


class MergeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = app.App.__new__(app.App)
        self.app.guide = Library(Path(folder.name) / "guides").new()
        self.app.events, self.app.overlay, self.app.recorder = deque(), None, None
        self.app.first, self.app.at, self.app.redo = 0, 0, None
        self.app.root = SimpleNamespace(after_idle=lambda run: None)
        self.count = 0

    def add(self, kind, text, field=None, **more):
        self.count += 1
        image = f"{self.count}.png"
        (self.app.guide.folder / image).write_bytes(b"x")
        self.app.events.append(("step", {"image": image, "kind": kind, "text": text, "field": field, "sent": False,
                                      "choice": "", "when": 0, "at": self.count, "read": "", "double": "", "app": "", "size": [9, 9], "scale": 1.0,
                                      "box": [self.count, 0, 1, 1], "side": "", "hidden": 0, "unsure": False, **more}))
        self.app._drain()

    def steps(self):
        """(文, 画像)。使わなくなった画像が残っていないことも確かめる。"""
        steps = self.app.guide.steps
        self.assertEqual({path.name for path in self.app.guide.folder.glob("*.png")}, {step["image"] for step in steps})
        return [(step["text"], step["image"]) for step in steps]

    def test_click_and_typing_in_a_field(self):
        self.add("click", "メモ帳で「件名」に入力する", [1, 2, 3])
        self.add("type", "「件名」に「a」と入力する", [1, 2, 3])
        self.add("click", "「件名」に入力する", [1, 2, 3])
        self.add("type", "「件名」に「ab」と入力する", [1, 2, 3], sent=True)
        self.add("type", "「件名」に「c」と入力する", [1, 2, 3])
        self.assertEqual(self.steps(), [("メモ帳で「件名」に「ab」と入力する", "4.png"), ("「件名」に「c」と入力する", "5.png")])

    def test_cell(self):
        self.add("click", "「A1」を選ぶ", [1, 0, 0])
        self.add("type", "「A1」に「売上」と入力する", [1, 0, 0])
        self.add("type", "「A2」に「12」と入力する", [1, 0, 20])
        self.assertEqual(self.steps(), [("「A1」に「売上」と入力する", "2.png"), ("「A2」に「12」と入力する", "3.png")])

    def test_cell_typed_before_the_click(self):
        """セルの中身は、ほかのセルを押した後に分かることがある。打った順に並べる。"""
        self.add("click", "「A4」を選ぶ", [1, 0, 60])
        self.add("click", "「A9」を選ぶ", [1, 0, 160])
        self.add("type", "「A4」に「last」と入力する", [1, 0, 60], when=1.5)
        self.add("click", "「保存」をクリックする")
        self.assertEqual([text for text, _ in self.steps()],
                         ["「A4」に「last」と入力する", "「A9」を選ぶ", "「保存」をクリックする"])

    def test_choice_from_a_list(self):
        """欄の中身の変化とクリックは、どちらが先に届いても1つにする。画像は、押した項目に枠の付いたほう。"""
        change = "type", "「種類」で「定期便」を選ぶ", [1, 5, 5]
        press = "click", "「定期便」を選ぶ", [2, 5, 9]
        self.add(*change, choice="定期便")
        self.add(*press, choice="定期便")
        self.add("click", "「OK」をクリックする", [1, 8, 8])
        self.add(*press, choice="定期便")
        self.add(*change, choice="定期便")
        self.assertEqual(self.steps(), [("「種類」で「定期便」を選ぶ", "2.png"), ("「OK」をクリックする", "3.png"),
                                        ("「種類」で「定期便」を選ぶ", "4.png")])
        self.assertEqual([step["box"][0] for step in self.app.guide.steps], [2, 3, 4])

    def test_insert(self):
        for text in "一", "二", "三":
            self.add("click", text)
        self.app.first = self.app.at = 1     # 1つめの後に足す
        self.add("click", "あ")
        self.add("click", "い", double="いを2度")
        self.app.events.append(("merge", None))
        self.app._drain()
        self.assertEqual([text for text, _ in self.steps()], ["一", "あ", "いを2度", "二", "三"])

    def test_take_back(self):
        """間違えた操作は、画像ごと取り消せる。前からあった手順には触らない。"""
        self.add("click", "前からある手順")
        self.app.first = self.app.at = 1
        self.add("click", "一")
        self.add("click", "「件名」に入力する", [1, 2, 3])
        self.add("type", "「件名」に「a」と入力する", [1, 2, 3])
        self.app._pressed("undo")
        self.assertEqual([text for text, _ in self.steps()], ["前からある手順", "一"])
        self.add("click", "二")
        for _ in range(4):
            self.app._pressed("undo")
        self.assertEqual([text for text, _ in self.steps()], ["前からある手順"])
        self.assertEqual(self.app.at, 1)

    def test_picture_for_a_written_step(self):
        """文だけの手順に画面を足す。書いてある文は残し、空なら記録した文を入れる。"""
        self.app.guide.put(0, text="書いた文")
        self.app.guide.put(1)
        for at, wanted in (0, "書いた文"), (1, "「OK」をクリックする"):
            self.app.redo = self.app.first = self.app.at = at
            self.add("click", "「OK」をクリックする")
            self.assertEqual((self.app.guide.steps[at]["text"], self.app.guide.steps[at]["image"]), (wanted, f"{at + 1}.png"))

    def test_retake(self):
        self.add("click", "一")
        self.add("click", "二")
        step = self.app.guide.steps[0]
        self.app.guide.change(step, text="直した文", note="補足", masks=[[0, 0, 1, 1]], crop=[0, 0, 5, 5])
        self.app.redo = 0
        self.add("click", "撮り直し")
        self.add("click", "余分")
        step = self.app.guide.steps[0]
        self.assertEqual([step[name] for name in ("text", "note", "image", "masks", "crop")],
                         ["直した文", "補足", "3.png", [], None])
        self.assertFalse((self.app.guide.folder / "4.png").exists())
        self.app.guide.undo()
        self.assertEqual(self.app.guide.steps[0]["image"], "1.png")
        self.assertTrue((self.app.guide.folder / "1.png").exists())


if __name__ == "__main__":
    unittest.main()
