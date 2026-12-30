"""Windows に触らない部分のテスト。Linux では libgdiplus が要る。"""

import base64
import ctypes
import importlib.util
import json
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
WINE = sys.platform == "win32" and hasattr(ctypes.windll.ntdll, "wine_get_version")

import build_setup
import sample
from tejun import export, picture, setup, spell, style, words
from tejun.draw import Image, Surface
from tejun.guide import STEP, Config, Library
from tejun.words import Target


def colors(path) -> tuple:
    """(幅, 高さ, 場所の色を返す関数)"""
    image = Image(path)
    surface = Surface(image.width, image.height)
    surface.picture(image, 0, 0, image.width, image.height)
    data, width = surface.straight(), image.width

    def at(x, y):
        blue, green, red = data[(y * width + x) * 4:][:3]
        return f"#{red:02x}{green:02x}{blue:02x}"
    return image.width, image.height, at


class SpellTest(unittest.TestCase):
    def test_misread_words(self):
        """実機の文字読み取りが、実際に返した間違い。"""
        for readings, wanted in ((("コンバイル",) * 3, ("コンパイル", True)), (("コン爪イル", "コンバイル", ""), ("コンパイル", True)),
                                 (("新現作成", "新規作成", "新現作成"), ("新規作成", True)), (("SettingS",), ("Settings", True)),
                                 (("S秋朝n95", "Sett1ng5", "S朝"), ("", False)), (("", "", ""), ("", False)),
                                 (("見積書を送る", "見積書を送る", "見積薔を送る"), ("見積書を送る", False)),
                                 (("書を送る", "を送る", "見境きを送る"), ("書を送る", False)),
                                 (("画面設定",) * 3, ("画面設定", False)), (("力メラ",), ("カメラ", True))):
            self.assertEqual(spell.agreed(list(readings)), wanted, readings)

    def test_every_word_stays_itself(self):
        for word in spell.WORDS:
            self.assertEqual(spell.agreed([word]), (word, True))


@unittest.skipUnless(sys.platform == "win32", "文字読み取りは Windows だけ")
class ReadTest(unittest.TestCase):
    def test_name_of_a_button(self):
        """違う名前を答えるボタンの文字を読んで、手順に使う名前。"""
        from tejun.draw import Font
        from tejun.read import Reader
        try:
            reader = Reader()
        except OSError as error:
            self.skipTest(str(error))
        for size in 12, 16, 24:
            for back, ink in (("#1f1f1f", "#e8e8e8"), ("#ffffff", "#202020")):
                for text in "コンパイル", "新規作成", "登録する", "口座履歴", "見積書を送る":
                    font = Font(["Yu Gothic UI", "Meiryo UI", "MS UI Gothic"], size)
                    wide, tall = round(font.measure(text)) + 40, size * 2
                    button = Surface(wide + 60, tall + 40)
                    button.clear(back)
                    button.text(60, 20 + tall / 2, text, font, ink)
                    readings = reader.readings(button, (30, 20, 30 + wide, 20 + tall))
                    found = words.settle(Target("キャンセル", words.BUTTON), readings, 60)
                    with self.subTest(text=text, size=size, back=back, readings=[
                            [part[2] for part in one] for one in readings]):
                        if text in spell.WORDS:
                            self.assertEqual(found.name, text)
                        else:                # 一覧に無い言葉は、1文字ほどの間違いを許し、要確認の印を付ける
                            self.assertTrue(spell.alike(found.name, text) and found.guessed, found.name)


class WrapTest(unittest.TestCase):
    def test_lines_break_between_words(self):
        """言葉の途中や、「る」だけが次の行に残る所では折り返さない。"""
        measure = lambda text: sum(1 if ord(letter) < 128 else 2 for letter in text)
        for text, width, wanted in (
                ("「行き先」に「名古屋」と入力する", 26, ["「行き先」に「名古屋」と", "入力する"]),
                ("「新しい申請」をクリックする", 26, ["「新しい申請」を", "クリックする"]),
                ("「ユーザー名」に「sample-user」と入力する", 30, ["「ユーザー名」に", "「sample-user」と入力する"]),
                ("一行目\n二行目", 30, ["一行目", "二行目"]), ("", 10, [""])):
            self.assertEqual(style.wrap(text, measure, width), wanted)
        self.assertEqual(style.phrases("「割り当て」を選び、共有フォルダーに保存する"), ["「割り当て」を", "選び、", "共有フォルダーに", "保存する"])
        self.assertEqual("".join(style.phrases("")), "")
        for text in "あ" * 60, "https://example.com/" + "a" * 80, "「" * 5 + "漢字、" * 30:
            for width in range(8, 40, 5):
                lines = style.wrap(text, measure, width)
                self.assertEqual("".join(lines), text)
                self.assertTrue(all(measure(line) <= width + 2 for line in lines), (width, lines))


class FolderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


# 左上が赤、右上が緑、左下が青、右下が白の、16×16 の写真
FOUR = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHBwgHBgoICAgLCgoLDhgQDg0NDh0VFhEYIx8lJCIfIiEmKzcvJik0KSEiMEExNDk7Pj4+JS5ESUM8SDc9"
    "Pjv/2wBDAQoLCw4NDhwQEBw7KCIoOzs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozv/wAARCAAQABADAREAAhEB"
    "AxEB/8QAFgABAQEAAAAAAAAAAAAAAAAABgUI/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/EABcBAAMBAAAAAAAAAAAAAAAAAAIFBwb/xAAUEQEAAAAAAAAA"
    "AAAAAAAAAAAA/9oADAMBAAIRAxEAPwA6TqMqDQwfVM3aIYE2f//Z")


class BringTest(FolderTest):
    """手元の画像を、手順の画像にする。"""

    def near(self, color: str, wanted: str) -> None:
        for at in 1, 3, 5:
            self.assertLess(abs(int(color[at:at + 2], 16) - int(wanted[at:at + 2], 16)), 12, (color, wanted))

    @unittest.skipIf(WINE, "Wine の GDI+ は、写真の向きの印を読めない")
    def test_photo_stands_upright(self):
        """写真に付いている向きの印（1〜8）のとおりに、置き直す。印は、画像の1行目と1列目が、正しい向きではどの端かを表す。"""
        seen = {(0, 0): "#d02020", (0, 1): "#20a040", (1, 0): "#2040d0", (1, 1): "#f0f0f0"}      # (行, 列): 色
        ends = "上左", "上右", "下右", "下左", "左上", "右上", "右下", "左下"
        orders = {"<": b"II*\0", ">": b"MM\0*"}               # 数の並び。iPhone の写真は、大きい桁から
        if sys.platform != "win32":
            del orders[">"]                  # Linux の libgdiplus は、並びを直さない
        for order, mark in orders.items():
            for turn, (row_end, column_end) in enumerate(ends, 1):
                tag = b"Exif\0\0" + mark + struct.pack(order + "IHHHIHHI", 8, 1, 0x0112, 3, 1, turn, 0, 0)
                source = self.folder / "写真.jpg"
                source.write_bytes(FOUR[:2] + b"\xff\xe1" + struct.pack(">H", len(tag) + 2) + tag + FOUR[2:])
                self.assertEqual(picture.bring(source, self.folder / "a.png"), [16, 16])
                source.unlink()              # 使い終わったら、手放している
                at = colors(self.folder / "a.png")[2]
                for place, color in seen.items():
                    x = y = 0
                    for end, number in zip((row_end, column_end), place):
                        if end in "上下":
                            y = number if end == "上" else 1 - number
                        else:
                            x = number if end == "左" else 1 - number
                    with self.subTest(turn=turn, order=order, place=place):
                        self.near(at(4 + 8 * x, 4 + 8 * y), color)

    def test_large_picture_shrinks(self):
        surface = Surface(5120, 100)
        surface.clear("#336699")
        surface.save(self.folder / "大きい.png")
        self.assertEqual(picture.bring(self.folder / "大きい.png", self.folder / "a.png"), [2560, 50])
        self.near(colors(self.folder / "a.png")[2](1200, 25), "#336699")

    def test_copied_bitmaps(self):
        """コピーした画像の形は、アプリによって違う。下の行から並ぶ、2×2 の画像。"""
        head = lambda depth, packing=0, colors=0: struct.pack("<IiiHHIIiiII", 40, 2, 2, 1, depth, packing, 0, 0, 0, colors, 0)
        red, green, blue, white = b"\x00\x00\xff", b"\x00\xff\x00", b"\xff\x00\x00", b"\xff\xff\xff"
        forms = {"24ビット": head(24) + blue + white + b"\0\0" + red + green + b"\0\0",
                 "32ビット": head(32) + b"".join(color + b"\0" for color in (blue, white, red, green)),
                 "色の一覧つき": head(8, 0, 4) + b"".join(color + b"\0" for color in (red, green, blue, white))
                 + b"\x02\x03\0\0" + b"\x00\x01\0\0"}
        if sys.platform == "win32":          # Linux の libgdiplus は、この形を読めない
            masks = struct.pack("<IIII", 0xFF0000, 0xFF00, 0xFF, 0xFF000000)
            forms["並び順つき"] = head(32, 3) + masks[:12] + forms["32ビット"][40:]
            for size in 52, 56, 108, 124:    # 並び順までが説明に入っている、長い形
                forms[f"並び順つき{size}"] = struct.pack("<I", size) + head(32, 3)[4:] + masks[:size - 40].ljust(size - 40, b"\0") \
                    + forms["32ビット"][40:]
        for name, data in forms.items():
            with self.subTest(name):
                (self.folder / "copied.bmp").write_bytes(picture.bitmap_file(data))
                self.assertEqual(picture.bring(self.folder / "copied.bmp", self.folder / "a.png"), [2, 2])
                at = colors(self.folder / "a.png")[2]
                self.assertEqual([at(0, 0), at(1, 0), at(0, 1), at(1, 1)], ["#ff0000", "#00ff00", "#0000ff", "#ffffff"])

    def test_not_a_picture(self):
        (self.folder / "メモ.png").write_text("画像ではない", encoding="utf-8")
        for name in "メモ.png", "無い.png":
            with self.assertRaises(OSError):
                picture.bring(self.folder / name, self.folder / "a.png")
        self.assertFalse((self.folder / "a.png").exists())


class ShadeTest(unittest.TestCase):
    def test_colors_change_little_by_little(self):
        surface = Surface(400, 16)
        surface.shade("#102030", "#203050")
        data = surface.straight()
        mean = lambda x, channel: sum(data[(y * 400 + at) * 4 + channel] for y in range(16) for at in range(x, x + 8)) / 128
        for channel, begin, end in ((2, 0x10, 0x20), (1, 0x20, 0x30), (0, 0x30, 0x50)):
            values = [mean(x, channel) for x in range(0, 400, 8)]
            for x, value in zip(range(0, 400, 8), values):
                self.assertAlmostEqual(value, begin + (end - begin) * (x + 3.5) / 399, delta=0.15)
            self.assertEqual(values, sorted(values))

    def test_button_keeps_its_ends(self):
        """左から右への色は、置く場所が半端でも、端で反対側の色に戻らない。"""
        for x, wide in ((0, 368), (10.5, 99.5), (3, 41)):
            surface = Surface(400, 24)
            surface.round_rect(x, 2, wide, 20, 4, ("#4aa8ff", "#3fe0c5"))
            data = surface.straight()
            row = [data[(12 * 400 + at) * 4:][:4] for at in range(400)]
            row = [color for color in row if color[3] == 255]
            self.assertAlmostEqual(len(row), wide, delta=1)
            for color, wanted in ((row[0], b"\xff\xa8\x4a"), (row[-1], b"\xc5\xe0\x3f")):
                self.assertLessEqual(max(abs(a - b) for a, b in zip(color, wanted)), 3, (x, wide))
            for before, after in zip(row, row[1:]):
                self.assertLessEqual(max(abs(a - b) for a, b in zip(before, after)), max(2, 200 // wide + 1), (x, wide))

    def test_shadow_shows_on_dark(self):
        """薄い黒を重ねる影が、暗い地でも消えない。"""
        surface = Surface(120, 90)
        surface.clear("#11161f")
        surface.shadow(20, 24, 80, 40, 4, 16, "#000000", 0.5, (20, 20, 80, 40))
        data = surface.pixels()
        blue = lambda x, y: data[(y * 120 + x) * 4]
        below = [blue(60, y) for y in range(60, 90)]
        self.assertLess(below[0], 0x1a)
        self.assertEqual(below, sorted(below))
        self.assertEqual(below[-1], 0x1f)


class WordsTest(unittest.TestCase):
    def test_names_are_cleaned(self):
        for name, wanted in (("保存(&S)...\tCtrl+S", "保存"), ("&File", "File"), ("ファイル(F)", "ファイル"),
                             ("開く…", "開く"), ("  a \n b ", "a b"), ("解除, Ctrl+F5", "解除"),
                             ("リスト, Ctrl+Shift+-", "リスト"), ("Google+ アプリ", "Google+ アプリ"), ("F5", "F5"), ("R&D 部", "RD 部")):
            self.assertEqual(words.tidy(name), wanted)
        self.assertEqual(len(words.tidy("あ" * 100)), words.LONGEST)

    def test_sentences(self):
        button, edit = Target("保存", words.BUTTON), Target("名前", words.EDIT)
        for wanted, kind, target, app in (
                ("「保存」をクリックする", "click", button, ""),
                ("メモ帳で「保存」をクリックする", "click", button, "メモ帳"),
                ("「保存」を右クリックする", "right", button, ""),
                ("「名前」に入力する", "click", edit, ""),
                ("「名前」を右クリックする", "right", edit, ""),
                ("「名前」をドラッグする", "drag", edit, ""),
                ("「合言葉」に入力する", "click", Target("合言葉", words.EDIT, password=True), ""),
                ("赤い枠の所をクリックする", "click", Target(), ""),
                ("赤い枠の所に入力する", "click", Target(role=words.EDIT), ""),
                ("パスワードの欄に入力する", "click", Target(password=True), ""),
                ("赤い枠の所を右クリックする", "right", Target("窓の題名", 50032), ""),
                ("メモ帳の画面を確かめる", "shot", Target(), "メモ帳")):
            self.assertEqual(words.sentence(kind, target, app), wanted)

    def test_name_is_checked_against_the_picture(self):
        def name(told, role, *seen, x=0, tip=""):
            return words.settle(Target(told, role, tip=tip), [list(seen)] * 3, x).name
        # 違う名前を答えるボタンは、画面の文字にする
        self.assertEqual(name("キャンセル", words.SPLIT, (20, 90, "コンパイル")), "コンパイル")
        self.assertEqual(name("キャンセル", words.SPLIT, (0, 9, "国"), (20, 90, "コンバイル"), (95, 99, "7")), "コンパイル")
        # 読み違いや、絵を読んだだけのとき、中身が見える物は、アプリの答えのまま
        for told, role, seen in (("保存(&S)", words.BUTTON, "保在"), ("名前を変える(&M)\tF2", words.MENU_ITEM, "名前を変える(M) F2"),
                                 ("検索", words.BUTTON, "O"), ("設定", words.BUTTON, "12:30"), ("閉じる", words.BUTTON, "X"),
                                 ("種類", words.COMBO, "定期便"), ("ユーザー名", words.EDIT, "見本の値"),
                                 ("Experts", words.TREE_ITEM, "まったく違う文字")):
            self.assertEqual(name(told, role, (0, 50, seen)), told)
        self.assertEqual(name("キャンセル", words.SPLIT), "キャンセル")
        self.assertEqual(name("名前を付けて保存", words.BUTTON, (0, 50, "保存")), "名前を付けて保存")
        self.assertEqual(name("閉じる", words.BUTTON, (0, 50, "第しる")), "閉じる")
        self.assertEqual(name("Runtest", words.BUTTON, (0, 50, "Ru啾0気")), "Runtest")
        self.assertEqual(name("Cancel", words.BUTTON, (0, 50, "コンバイル")), "コンパイル")
        # 本物の MetaEditor の「コンパイル」を読んだ結果
        for seen, wanted in ((["コンバイル", "コンパイル", "コン/ (イル"], ("コンパイル", False)), (["見積書", "まるで違う", "別の文字"], ("キャンセル", True)), ([""] * 3, ("キャンセル", False)),
                             (["見積書を送る", "見積薔を送る", "積書を送"], ("見積書を送る", True))):
            found = words.settle(Target("キャンセル", words.BUTTON), [[(0, 50, one)] for one in seen], 0)
            self.assertEqual((found.name, found.guessed), wanted)
        # 名前の無い物は、画面の文字か、指していると出る説明
        row = (0, 300, "市場の見通し"), (400, 500, "統計と分析"), (600, 700, "2026.12.18")
        self.assertEqual(name("", words.LIST_ITEM, *row, x=120), "市場の見通し")
        self.assertEqual(name("", words.LIST_ITEM, *row, x=450), "統計と分析")
        for tip, wanted in (("開いているファイルをコンパイルする, F7", "開いているファイルをコンパイルする"),
                            ("保存 (Ctrl+S)", "保存"), ("元に戻す Ctrl + Z\n前の操作", "元に戻す"), ("PDF", "PDF"), ("", "")):
            self.assertEqual(name("", words.MENU_ITEM, tip=tip), wanted)
        self.assertEqual(name("", words.EDIT, (0, 50, "見本の値")), "")

    def test_typed_text(self):
        field = Target("件名(&S)", words.EDIT)
        for wanted, target, text, app in (
                ("「件名」に「打ち合わせの日程」と入力する", field, "打ち合わせの日程", ""),
                ("メールで「件名」に「a b」と入力する", field, " a\n b ", "メール"),
                ("「件名」に入力する", field, "", ""), ("赤い枠の所に「a」と入力する", Target("", words.EDIT), "a", ""),
                ("赤い枠の所に文字を入力する", Target("題名", 50033), "", ""),
                ("パスワードの欄に入力する", Target("", words.EDIT, password=True), "", ""),
                ("「種類」で「速達」を選ぶ", Target("種類", words.COMBO), "速達", "")):
            self.assertEqual(words.typed(target, text, app), wanted)
        self.assertIn("…」と入力する", words.typed(field, "あ" * 200))
        old = "むかしむかし、ある所におじいさんとおばあさんが住んでいました。" * 3
        for base, value, wanted in (("", "日程", "日程"), ("日程", "日程表", "日程表"), (old, old + "おしまい", "おしまい"),
                                    (old, "昔話\n" + old, "昔話"), (old, old[:-5], "")):
            self.assertEqual(words.written(base, value), wanted)

    def test_frame(self):
        screen = (100, 100, 1100, 900)
        self.assertEqual(words.frame_for((200, 200, 300, 240), (250, 220), screen, 1), [96, 96, 108, 48])
        around = [250 - 100 - 26, 220 - 100 - 26, 52, 52]
        for rect in ((), screen, (500, 500, 600, 540)):      # 分からない・大きすぎる・押した所を含まない
            self.assertEqual(words.frame_for(rect, (250, 220), screen, 1), around)
        self.assertEqual(words.frame_for((90, 90, 130, 130), (110, 110), screen, 1)[:2], [0, 0])


class GuideTest(FolderTest):
    def test_saved_and_loaded(self):
        library = Library(self.folder / "guides")
        guide = library.new()
        guide.add({"text": "一", "box": [1, 2, 3, 4]})
        again = library.guides()[0]
        self.assertEqual((again.title, again.steps), (guide.title, guide.steps))
        self.assertEqual(set(again.steps[0]), set(STEP))

    def test_undo_and_redo(self):
        guide = Library(self.folder / "guides").new()
        for text in "abc":
            guide.add({"text": text})
        texts = lambda: "".join(step["text"] for step in guide.steps)
        self.assertEqual(guide.move(0, 2), 2)
        guide.remove(0)
        guide.change(guide.steps[0], masks=[[1, 1, 5, 5]])
        self.assertEqual(texts(), "ca")
        self.assertTrue(guide.undo() and guide.undo())
        self.assertEqual(texts(), "bca")
        self.assertTrue(guide.undo())
        self.assertFalse(guide.undo())
        self.assertEqual(texts(), "abc")
        self.assertTrue(guide.redo() and guide.redo() and guide.redo())
        self.assertFalse(guide.redo())
        self.assertEqual((texts(), guide.steps[0]["masks"]), ("ca", [[1, 1, 5, 5]]))

    def test_unused_pictures_are_removed(self):
        guide = sample.make(self.folder / "guides")
        gone = guide.steps[1]["image"]
        guide.remove(1)
        guide.clean()
        self.assertFalse((guide.folder / gone).exists())
        self.assertEqual(len(list(guide.folder.glob("*.png"))), 4)

    def test_thrown_guide_comes_back_until_next_start(self):
        library = Library(self.folder / "guides")
        guide = library.new()
        back = library.throw(guide)
        self.assertEqual(library.guides(), [])
        back()
        self.assertEqual(len(library.guides()), 1)
        library.throw(guide)
        self.assertEqual(Library(self.folder / "guides").guides(), [])
        self.assertFalse((self.folder / "guides-trash").exists())

    def test_broken_file_is_kept_aside(self):
        path = self.folder / "config.json"
        path.write_text("{", encoding="utf-8")
        self.assertEqual(Config(path)["range"], "window")
        self.assertTrue((self.folder / "config.broken.json").exists())
        Config(path).update(range="screen")
        path.write_text(json.dumps({"range": 3, "theme": "light", "other": 1}), encoding="utf-8")
        self.assertEqual((Config(path)["range"], Config(path)["theme"]), ("window", "light"))


    def test_written_steps_and_masks_together(self):
        guide = sample.make(self.folder / "guides")
        guide.put(1, text="書いた文")
        first, written, second = guide.steps[:3]
        self.assertEqual((written["image"], written["text"]), ("", "書いた文"))
        guide.steps[3]["size"] = [10, 10]
        area = [1, 2, 30, 40]
        guide.change(first, masks=[area])
        others = guide.alike(first, area)
        self.assertEqual([step["image"] for step in others], ["s2.png", "s4.png", "s5.png"])      # 画像の無い手順と、大きさの違う画面は除く
        guide.hide_in(others, area)
        self.assertEqual([len(step["masks"]) for step in guide.steps], [1, 0, 1, 0, 1, 1])
        self.assertEqual(guide.alike(guide.steps[0], area), [])
        guide.undo()
        self.assertEqual([len(step["masks"]) for step in guide.steps], [1, 0, 0, 0, 0, 0])

    def test_names_and_search(self):
        library = Library(self.folder / "guides")
        guide = library.new()
        self.assertRegex(guide.title, r"^\d+月\d+日 の記録$")
        guide.suggest()
        self.assertFalse(guide.named)
        for app in "メモ帳", "経費ナビ", "経費ナビ", "":
            guide.add({"app": app, "text": f"{app}で「ＯＫ」をクリックする", "note": ""})
        guide.suggest()
        self.assertRegex(guide.title, r"^経費ナビの操作（\d+月\d+日）$")
        self.assertFalse(guide.named)
        guide.title = "出張の経費を申請する"
        guide.suggest()
        self.assertEqual((guide.title, guide.named), ("出張の経費を申請する", True))
        guide.goal, guide.steps[0]["note"] = "Excel も使う", "総務に聞く"
        for words, found in (("", True), ("経費　ok", True), ("excel 総務", True), ("経費 無い", False)):
            self.assertEqual(guide.holds(words), found, words)

    def test_copy(self):
        library = Library(self.folder / "guides")
        guide = sample.make(self.folder / "guides")
        guide.exported = {"folder": "x", "files": {}, "of": ""}
        guide.save()
        made = library.copy(guide)
        self.assertEqual((made.title, made.exported, made.steps), (f"{guide.title}（写し）", {}, guide.steps))
        self.assertNotEqual(made.folder, guide.folder)
        made.remove(0)
        made.clean()
        self.assertTrue(all(guide.picture(step).exists() for step in guide.steps))
        self.assertEqual(len(library.guides()), 2)


class PictureTest(FolderTest):
    def test_close_up_shows_what_was_pressed(self):
        """小さな絵の範囲は、押した所を含み、画像からはみ出さない。"""
        shape = 86 / 56
        for size in (1920, 1040), (420, 900), (300, 60):
            for box in ([0, 0, 40, 20], [size[0] - 60, size[1] - 20, 60, 20], [100, 10, 80, 25], [0, 0, *size], None):
                for crop in None, [10, 5, size[0] - 20, size[1] - 10]:
                    step = {**STEP, "size": list(size), "box": box, "crop": crop}
                    left, top, wide, tall = picture.view_of(picture.close_up(step, shape))
                    outer = picture.view_of(step)
                    self.assertAlmostEqual(wide / tall, shape)
                    self.assertTrue(left >= outer[0] - 0.01 and top >= outer[1] - 0.01 and left + wide <= outer[0] + outer[2] + 0.01
                                    and top + tall <= outer[1] + outer[3] + 0.01, (size, box, crop))
                    if box and box[2] < 100 and not crop:
                        self.assertTrue(left <= box[0] and top <= box[1] and left + wide >= box[0] + box[2]
                                        and top + tall >= box[1] + box[3], (size, box))

    def test_number_stays_inside(self):
        step = {**STEP, "size": [1000, 700]}
        for box in ([0, 0, 50, 20], [950, 680, 50, 20], [300, 300, 100, 40], [0, 0, 1000, 700]):
            for side in ("", *picture.SIDES):
                _, _, (cx, cy, radius) = picture.marks({**step, "box": box, "side": side})
                self.assertTrue(radius <= cx <= 1000 - radius and radius <= cy <= 700 - radius, (box, side))
        self.assertLess(picture.marks({**step, "box": [300, 300, 100, 40]})[2][0], 300)
        self.assertGreater(picture.marks({**step, "box": [300, 300, 100, 40], "side": "right"})[2][0], 400)
        self.assertIsNone(picture.marks({**step, "box": [300, 300, 100, 40], "crop": [0, 0, 200, 200]}))

    def test_number_avoids_what_is_drawn(self):
        """左に物があれば右、左右にあれば上か下。何も無ければ左。"""
        step = {**STEP, "size": [600, 400], "box": [200, 180, 200, 40]}
        for busy, wanted in (((), "left"), (((150, 170),), "right"), (((150, 170), (402, 170)), "above")):
            surface = Surface(600, 400)
            surface.clear("#ffffff")
            for x, y in busy:
                for line in range(0, 60, 4):
                    surface.round_rect(x, y + line, 48, 2, 0, "#000000")
            self.assertEqual(picture.quiet_side(step, surface), wanted)

    def test_dark_picture_has_no_light_edge(self):
        """倍率が半端でも、ふちの画素に、下の白が混ざらない。"""
        dark = Surface(1180, 760)
        dark.clear("#101418")
        dark.save(self.folder / "dark.png")
        image, step = Image(self.folder / "dark.png"), {**STEP, "size": [1180, 760]}
        for zoom in (0.1085, 0.4429, 0.5, 0.613, 0.9, 1, *((1.25, 1.873) if sys.platform == "win32" else ())):
            wide, tall = round(1180 * zoom), round(760 * zoom)
            surface = Surface(wide, tall)
            surface.clear("#ffffff")
            picture.paint(surface, image, step, 0, 0, 0, zoom)
            data = surface.pixels()
            rows = data[:wide * 4], data[-wide * 4:], b"".join(data[at:at + 4] for at in range(0, len(data), wide * 4)), \
                b"".join(data[at - 4:at] for at in range(wide * 4, len(data) + 1, wide * 4))
            for name, row in zip(("上", "下", "左", "右"), rows):
                self.assertLessEqual(max(row[0::4]), 0x18 + 3, (name, zoom))

    def test_mask_replaces_every_pixel(self):
        """塗った範囲は、角まで全部が同じ色になる。切り抜いても、ずれない。"""
        guide = sample.make(self.folder / "guides")
        step = {**guide.steps[0], "masks": [[100, 30, 80, 60]], "crop": [50, 20, 600, 400], "box": None}
        size = picture.export(guide.picture(step), step, 1, self.folder / "out.png")
        wide, tall, at = colors(self.folder / "out.png")
        self.assertEqual((size, (wide, tall)), ((600, 400), (600, 400)))
        for x in range(50, 130):
            for y in range(10, 70):
                self.assertEqual(at(x, y), picture.MASK)
        self.assertNotEqual(at(47, 30), picture.MASK)
        self.assertNotEqual(at(132, 30), picture.MASK)


class ExportTest(FolderTest):
    def folders(self) -> list[str]:
        return sorted(path.name for path in (self.folder / "out").iterdir())

    def test_replaces_only_what_nobody_touched(self):
        """自分で書き出したままなら入れ替え、手直しされていたら触らない。"""
        guide, out = sample.make(self.folder / "guides"), self.folder / "out"
        name = "共有フォルダーにつなぐ"
        first = export.export(guide, ["markdown", "html"], out)[0]
        (first.parent / "自分のメモ.txt").write_text("残す", encoding="utf-8")
        guide.remove(4)
        again = Library(self.folder / "guides").guides()[0]      # アプリを開き直しても、覚えている
        self.assertEqual(export.export(again, ["markdown"], out), [first])
        self.assertEqual(self.folders(), [name])
        self.assertEqual(sorted(path.name for path in first.parent.iterdir()), ["images", f"{name}.md", "自分のメモ.txt"])
        self.assertEqual(len(list((first.parent / "images").iterdir())), 4)
        self.assertNotIn("ステップ5", first.read_text(encoding="utf-8"))

        edited = first.read_text(encoding="utf-8") + "手直し"
        first.write_text(edited, encoding="utf-8")
        second = export.export(again, ["markdown"], out)[0]
        self.assertEqual(self.folders(), [name, f"{name}_2"])
        self.assertEqual(first.read_text(encoding="utf-8"), edited)
        self.assertEqual(export.export(again, ["markdown"], out), [second])      # 次からは、新しいほうを入れ替える

        again.title = "別の題"
        export.export(again, ["markdown"], out)
        self.assertEqual(self.folders(), sorted([name, f"{name}_2", "別の題"]))
        export.export(again, ["markdown"], self.folder / "elsewhere")
        self.assertTrue((self.folder / "elsewhere" / "別の題").is_dir())

    def test_other_folders_are_left_alone(self):
        """同じ名前のフォルダーが先にあれば、別の名前で作る。"""
        (self.folder / "out" / "共有フォルダーにつなぐ").mkdir(parents=True)
        export.export(sample.make(self.folder / "guides"), ["html"], self.folder / "out")
        self.assertEqual(self.folders(), ["共有フォルダーにつなぐ", "共有フォルダーにつなぐ_2"])
        self.assertEqual(list((self.folder / "out" / "共有フォルダーにつなぐ").iterdir()), [])

    def test_step_without_a_picture(self):
        """文だけの手順も、3つの形式に入る。進み具合は、終わりまで1つずつ増える。"""
        guide = sample.make(self.folder / "guides")
        guide.put(1, text="管理者に、使う許可をもらう", note="前の日までに頼む")
        seen = []
        paths = export.export(guide, ["markdown", "html", "slides"], self.folder / "out", lambda done, whole: seen.append((done, whole)))
        self.assertEqual(seen, [(number, 12) for number in range(1, 13)])
        text, page = (path.read_text(encoding="utf-8") for path in paths[:2])
        self.assertIn("## ステップ2：管理者に、使う許可をもらう\n\n前の日までに頼む\n\n## ステップ3", text)
        self.assertEqual(sorted(re.findall(r"images/(\d+)\.png", text)), ["01", "03", "04", "05", "06"])
        self.assertEqual(page.count("data:image/png"), 5)
        self.assertTrue(page.count("管理者に、<wbr>使う許可を<wbr>もらう") == 2, "見出しと、手順の一覧")
        with zipfile.ZipFile(paths[2]) as deck:
            slides = [deck.read(name).decode() for name in deck.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)]
        self.assertEqual(len(slides), 7)
        self.assertTrue(any("管理者に、使う許可をもらう" in slide and "<p:pic>" not in slide for slide in slides))

    def test_names_are_safe(self):
        for title, wanted in (('a/b:c?', "a_b_c_"), ("  ", "手順書"), ("con", "_con"), ("..", "手順書")):
            self.assertEqual(export.safe_name(title), wanted)

    def test_markdown(self):
        guide = sample.make(self.folder / "guides")
        guide.steps[0]["text"] = "「*.txt | <b>」を選ぶ"
        guide.steps[0]["note"] = "# 見出しではない\n二行目"
        path, = export.export(guide, ["markdown"], self.folder / "out")
        text = path.read_text(encoding="utf-8")
        self.assertIn(r"## ステップ1：「\*.txt \| \<b\>」を選ぶ", text)
        self.assertIn("\\# 見出しではない  \n二行目", text)
        links = re.findall(r"\]\((images/\d+\.png)\)", text)
        self.assertEqual(len(links), 5)
        self.assertTrue(all((path.parent / link).is_file() for link in links))

    def test_page(self):
        """1つのファイルで完結し、手順書の文が命令として働かない。"""
        guide = sample.make(self.folder / "guides")
        guide.title, guide.goal = "A & B <1>\x07", "一\n二"
        guide.steps[0]["text"], guide.steps[0]["note"] = '"><script>x</script>', "<img src=http://a>\n二行目"
        guide.steps[1]["image"] = ""
        path, = export.export(guide, ["html"], self.folder / "out")
        text = path.read_text(encoding="utf-8")
        self.assertEqual([one.name for one in path.parent.iterdir()], [path.name])
        self.assertEqual(len(re.findall('src="data:image/png;base64,iVBOR', text)), 4)
        self.assertNotRegex(text, r"<script|<link|http:(?!//a&gt;)|https:|url\(|@import|\x07")
        self.assertIn("&quot;&gt;&lt;script&gt;x&lt;/script&gt;", text)
        self.assertIn("<title>A &amp; B &lt;1&gt;</title>", text)
        self.assertEqual(re.findall(r'href="#(s\d+)"', text), re.findall(r'<section class="step[^"]*" id="(s\d+)"', text))

    def test_kinds_start_without_slides(self):
        """0.3 までの設定が残っていても、スライドはオフから始まり、ほかの設定は残る。"""
        path = self.folder / "config.json"
        path.write_text('{"formats": ["markdown", "slides"], "theme": "light"}', encoding="utf-8")
        config = Config(path)
        self.assertEqual((config["kinds"], config["theme"]), (["markdown", "html"], "light"))
        config.update(kinds=["slides"])
        self.assertEqual(Config(path)["kinds"], ["slides"])
        self.assertNotIn("formats", json.loads(path.read_text(encoding="utf-8")))

    def test_slides_are_well_formed(self):
        """部品どうしのつながりが切れていると、PowerPoint は「修復」を求める。"""
        guide = sample.make(self.folder / "guides")
        guide.title, guide.steps[0]["note"] = "A & B <1>\x07", "一\n二"
        path, = export.export(guide, ["slides"], self.folder / "out")
        with zipfile.ZipFile(path) as deck:
            names = set(deck.namelist())
            self.assertEqual(len(names), len(deck.namelist()))
            self.assertEqual(sum(name.startswith("ppt/slides/slide") for name in names), 6)
            types = ElementTree.fromstring(deck.read("[Content_Types].xml"))
            declared = {item.get("PartName", "").lstrip("/") for item in types} - {""}
            known = {item.get("Extension") for item in types} - {None}
            self.assertLessEqual(declared, names)
            for name in names:
                self.assertTrue(name in declared or name.rpartition(".")[2] in known, name)
                if name.endswith((".xml", ".rels")):
                    ElementTree.fromstring(deck.read(name))
                if name.endswith(".rels"):
                    folder = Path(name).parent.parent
                    for link in ElementTree.fromstring(deck.read(name)):
                        self.assertIn(self._join(folder, link.get("Target")), names, name)
            for name in names:
                if name.startswith("ppt/slides/slide"):
                    text = deck.read(name).decode()
                    ids = re.findall(r'<p:cNvPr id="(\d+)"', text)
                    self.assertEqual(len(ids), len(set(ids)))
                    links = deck.read(f"ppt/slides/_rels/{name.rpartition('/')[2]}.rels").decode()
                    for link in re.findall(r'r:(?:embed|id|link)="(\w+)"', text):
                        self.assertIn(f'Id="{link}"', links)

    @staticmethod
    def _join(folder: Path, target: str) -> str:
        if target.startswith("/"):
            return target[1:]
        parts = list(folder.parts)
        for part in target.split("/"):
            parts.pop() if part == ".." else parts.append(part)
        return "/".join(parts)


class SetupTest(FolderTest):
    def test_file_matches_source(self):
        self.assertEqual(build_setup.OUTPUT.read_bytes(), build_setup.build(),
                         "python tools/build_setup.py で作り直してください")

    def test_batch_part(self):
        batch, _, _ = build_setup.build().partition(b"PK\x03\x04")
        lines = batch.decode("utf-8").split("\r\n")
        self.assertEqual(lines[-2:], ["exit /b 1", ""])
        self.assertTrue(batch.isascii())     # 日本語があると、cmd.exe が行の途中から読むことがある
        labels = {line[1:] for line in lines if line.startswith(":")}
        self.assertTrue({line.rpartition("goto ")[2] for line in lines if "goto " in line} <= labels)

    def test_install_and_replace(self):
        target = self.folder / "app"
        (target / "runtime-1.0").mkdir(parents=True)
        (target / "tejun").mkdir()
        (target / "tejun" / "removed.py").write_text("")
        runtime = setup.install(build_setup.OUTPUT, target)
        self.assertIn(runtime.name.encode(), build_setup.build().partition(b"PK\x03\x04")[0])
        self.assertEqual(sorted(path.name for path in target.iterdir()), ["LICENSE", "app.pyw", "downloads.json", "tejun"])
        self.assertFalse((target / "tejun" / "removed.py").exists())
        self.assertEqual((target / "tejun" / "app.py").read_text(encoding="utf-8"),
                         (ROOT / "tejun" / "app.py").read_text(encoding="utf-8"))
        setup.prepare(target / "tejun")      # 最初の起動で、控えを作り直さずに済む
        for path in (target / "tejun").glob("*.py"):
            made = Path(importlib.util.cache_from_source(path)).read_bytes()
            self.assertEqual(struct.unpack("<II", made[8:16]), (int(path.stat().st_mtime), path.stat().st_size), path.name)

    def test_folder_name_is_the_same_in_both(self):
        with mock.patch.dict("os.environ", LOCALAPPDATA="X"):
            self.assertEqual(setup.home(), Path("X") / "Programs" / "tejun-maker")
        self.assertIn(rb"%LOCALAPPDATA%\Programs\tejun-maker\runtime-", build_setup.build())


@unittest.skipUnless(sys.platform == "win32", "窓の部品は Windows だけ")
class StartTest(unittest.TestCase):
    def test_reads_only_what_the_first_screen_needs(self):
        """通信や調べ物の部品まで読むと、起動が目に見えて遅くなる。"""
        read = subprocess.run([sys.executable, "-E", "-s", "-c", "import tejun.app, sys; print(*sys.modules)"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.split()
        self.assertIn("tejun.home", read)
        self.assertEqual({"hashlib", "inspect", "queue", "shutil", "socket", "ssl", "tejun.export", "tejun.recorder", "zipfile"} & {*read}, set())

    def test_tk_leaves_out_what_is_not_used(self):
        """Tk を新しくして、読ませない書き方が効かなくなったら、ここで分かる。"""
        from tejun.app import start_tk
        root = start_tk()
        root.withdraw()
        try:
            self.assertEqual(root.tk.eval("info procs ::ttk::*"), "")
            self.assertEqual(root.tk.eval("catch {package present msgcat}"), "1")
            self.assertEqual(root.tk.eval("info commands ::tk_getOpenFile"), "::tk_getOpenFile")
        finally:
            root.destroy()

    def test_small_pictures_start_from_what_is_seen(self):
        from tejun.thumbs import Thumbs

        def view(shown: bool):
            """100 から 200 までが見えている面。置いたものの番号は、上の端の位置。"""
            canvas = mock.Mock(canvasy=lambda y: 100, winfo_viewable=lambda: shown, coords=lambda item: [0, item] if item >= 0 else [])
            return mock.Mock(canvas=canvas, room=100)
        thumbs, front, behind = Thumbs(mock.Mock()), view(True), view(False)
        for name, place in {"別の画面": (behind, 120), "ずっと下": (front, 500), "すぐ上": (front, 0), "端が見える": (front, 60),
                            "真ん中": (front, 120), "もう無い": (front, -1)}.items():
            thumbs.waiting[name, "", 80, 50] = None, [place]
        self.assertEqual([key[0] for key in sorted(thumbs.waiting, key=thumbs.away)],
                         ["端が見える", "真ん中", "もう無い", "すぐ上", "ずっと下", "別の画面"])


if __name__ == "__main__":
    unittest.main()
