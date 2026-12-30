"""アプリの窓を、作り物の出来事で動かして確かめる（1分半ほど）。本物のマウスとキーボードには触らず、記録もしない。

    python tests/window_check.py <結果を置くフォルダー> [--light] [--scale 1.25] [--photos] [--half 1 か 2]

手順書と書き出しは、いつもの場所ではなく結果のフォルダーに作る。--photos を付けると、主な画面を画像に残す（Windows だけ）。
--half は、前半（ひと通りの使い方）か後半（マウスとキーボード、うまくいかないとき）だけを動かす。
終了コードは、0 が全部合格、1 が不合格あり。
"""

import ctypes
import json
import os
import shutil
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
results: list[bool] = []


def check(name: str, passed: bool, note: object = "") -> None:
    results.append(bool(passed))
    print(f"{'合格' if passed else '不合格'}  {name}  {'' if passed else note}", flush=True)


class Hand:
    """窓の部品に、押した・なぞった・打ったという出来事を渡す。"""

    def __init__(self, app):
        self.app, self.menu = app, None
        tk.Misc.winfo_pointerxy = lambda widget: (-32000, -32000)        # 本物の矢印が窓の上にあっても、結果を変えない

    def pump(self, seconds: float = 0.12) -> None:
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            self.app.root.update()
            time.sleep(0.005)

    def send(self, view, name: str, x: float, y: float) -> None:
        """x, y は、中身の中での位置。"""
        view.canvas.event_generate(name, x=round(x), y=round(y - view.canvas.canvasy(0)))

    def click(self, view, x: float, y: float) -> None:
        self.send(view, "<Button-1>", x, y)
        self.send(view, "<ButtonRelease-1>", x, y)
        self.pump()

    def drag(self, view, *points, drop: bool = True) -> None:
        self.send(view, "<Button-1>", *points[0])
        for x, y in points[1:]:
            for _ in range(2):
                self.send(view, "<B1-Motion>", x, y)
                self.pump(0.02)
        if drop:
            self.send(view, "<ButtonRelease-1>", *points[-1])
        self.pump()

    def place(self, view, label: str) -> tuple | None:
        """その文字が書いてある所の真ん中。"""
        canvas = view.canvas
        for item in reversed(canvas.find_all()):
            if canvas.type(item) == "text" and canvas.itemcget(item, "text") == label \
                    and canvas.itemcget(item, "state") != "hidden":
                left, top, right, bottom = canvas.bbox(item)
                return (left + right) / 2, (top + bottom) / 2
        return None

    def press(self, view, label: str) -> bool:
        """その文字の書いてある所を押す。"""
        at = self.place(view, label)
        if not at:
            print(f"    「{label}」が見つかりません")
            return False
        view.show(at[1] - 20, 40)
        self.click(view, *at)
        return True

    def choose(self, label: str) -> bool:
        """開いているメニューから選ぶ。"""
        for number, (item, top) in enumerate(self.menu.items):
            if item.label == label:
                self.menu.canvas.event_generate("<ButtonRelease-1>", x=60, y=round(top + self.menu.row / 2))
                self.pump()
                return True
        print(f"    メニューに「{label}」がありません", [item.label for item, _ in self.menu.items])
        return False

    def point(self, view, x: float, y: float) -> None:
        self.send(view, "<Motion>", x, y)
        self.pump(0.05)

    def tipped(self, view, tip: str) -> tuple:
        """その説明の付いたボタンの真ん中。"""
        spot = next(spot for spot in view.spots if spot.tip.startswith(tip))
        return spot.x + spot.width / 2, spot.y + spot.height / 2

    def turn(self, view, notches: int, name: str = "<MouseWheel>") -> None:
        """その上で、マウスの車輪を回す。"""
        window = self.app.main.window
        window.winfo_containing = lambda *_: view.canvas         # 本物の矢印は動かさない
        window.event_generate(name, delta=-120 * notches)
        self.pump()
        del window.winfo_containing

    def key(self, widget, name: str) -> None:
        widget.focus_force()
        widget.event_generate(name)
        self.pump()

    def write(self, widget, text: str) -> None:
        """欄の中身を消して、1文字ずつ入れる。"""
        widget.focus_force()
        self.pump(0.05)
        widget.delete(*((0, "end") if isinstance(widget, tk.Entry) else ("1.0", "end")))
        for letter in text:
            widget.insert("insert", letter)
            widget.event_generate("<KeyRelease>", keysym="a")
        self.pump()


def photo(window, path: Path) -> None:
    """ほかの窓が重なっていても、その窓だけを画像にする。"""
    from tejun.draw import Surface
    from tejun.win import BITMAPINFOHEADER, gdi32
    handle = int(window.wm_frame(), 16)
    rect = (ctypes.c_long * 4)()
    ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(handle), rect)
    width, height = rect[2] - rect[0], rect[3] - rect[1]
    header, bits = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32), ctypes.c_void_p()
    dc = gdi32.CreateCompatibleDC(None)
    bitmap = gdi32.CreateDIBSection(dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    old = gdi32.SelectObject(dc, bitmap)
    ctypes.windll.user32.PrintWindow(ctypes.c_void_p(handle), ctypes.c_void_p(dc), 2)
    data = ctypes.string_at(bits.value, width * height * 4)
    surface = Surface(width, height)
    opaque = bytearray(data)
    opaque[3::4] = b"\xff" * (width * height)
    ctypes.memmove(surface.address, bytes(opaque), len(opaque))
    surface.save(path)
    gdi32.SelectObject(dc, old)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(dc)


class FakeRecorder:
    trouble = ""                             # 入れておくと、始めるときと撮るときに失敗する
    taken = 0
    """記録の代役。何も撮らない。"""

    def __init__(self, *arguments):
        self.paused = False

    def start(self) -> None:
        if self.trouble:
            raise OSError(self.trouble)

    def stop(self) -> None: ...

    def take(self) -> None:
        self.start()
        FakeRecorder.taken += 1


class Check:
    def __init__(self, output: Path):
        import sample
        import tejun.app
        import tejun.recorder
        from tejun import desk, home, kit
        self.output, self.photos = output, "--photos" in sys.argv and os.name == "nt"
        self.app = tejun.app.App()
        self.app.root.report_callback_exception = self.failed
        self.hand = hand = Hand(self.app)
        self.errors: list = []
        self.cut, self.messy = set(), []     # 終わりが「…」になった決まり文句と、重なったりはみ出したりした文字
        self.watch_fit(kit.Kit)
        tejun.recorder.Recorder = FakeRecorder
        if "--light" in sys.argv:
            self.app.change(theme="light")

        class Watched(kit.Menu):
            def __init__(self, *arguments, **more):
                super().__init__(*arguments, **more)
                hand.menu = self
        desk.Menu = home.Menu = Watched
        self.guide = sample.make(self.app.library.folder)
        self.app.main.show("home")
        self.app.main.window.focus_force()
        hand.pump(0.5)
        # Wine では、小さな窓の大きさを変えると、前にある窓がデスクトップに替わる。ほかのアプリの後に動かしたときは、前に出られないことがある
        if os.name == "nt" and (hasattr(ctypes.windll.ntdll, "wine_get_version") or not kit.in_front()):
            print("飛ばし  ほかのアプリへ移ったときに、小さな窓が閉じるか", flush=True)
            kit.in_front = lambda: True

    def failed(self, *error) -> None:
        import traceback
        self.errors.append(error)
        traceback.print_exception(*error)

    def watch_fit(self, kind) -> None:
        """アプリの決まり文句が、入りきらずに省かれたら覚えておく。題や場所のように、長さの決まっていない物は除く。"""
        source = "".join(path.read_text(encoding="utf-8") for path in (ROOT / "tejun").glob("*.py"))
        usual = kind.fit

        def fit(kit, text: str, *arguments) -> str:
            found = usual(kit, text, *arguments)
            if found != text and text in source:
                self.cut.add(text)
            return found
        kind.fit = fit

    def look_over(self, name: str, *views) -> None:
        """文字どうしの重なりと、窓の外へのはみ出しを探す。"""
        for view in views:
            canvas = view.canvas
            texts = [(canvas.itemcget(item, "text"), canvas.bbox(item)) for item in canvas.find_all()
                     if canvas.type(item) == "text" and canvas.itemcget(item, "state") != "hidden"
                     and canvas.itemcget(item, "text").strip() and "float" not in canvas.gettags(item)]
            for number, (text, (left, top, right, bottom)) in enumerate(texts):
                if left < 0 or right > canvas.winfo_width():
                    self.messy.append((name, "はみ出し", text))
                for other, (x0, y0, x1, y1) in texts[:number]:
                    if min(right, x1) - max(left, x0) > 1 and min(bottom, y1) - max(top, y0) > (bottom - top) * 0.45:
                        self.messy.append((name, other, text))

    def shot(self, name: str, tidy: bool = True) -> None:
        self.hand.pump(0.6 if self.photos else 0.1)
        now = self.app.main._now()
        if tidy:
            self.look_over(name, now.top, *now.views)
        if self.photos:
            photo(self.app.main.window, self.output / f"{name}.png")

    def saved(self) -> dict:
        return json.loads((self.guide.folder / "guide.json").read_text(encoding="utf-8"))

    def fresh(self, at: int | None = None) -> None:
        """見本を作り直す。at があれば、その手順を直す画面で開く。"""
        import sample
        main = self.app.main
        if main.page == "edit":
            main.leave()
        for guide in self.app.library.guides():
            self.app.library.remove(guide)
        self.guide = sample.make(self.app.library.folder)
        main.show("home")
        if at is not None:
            main.edit(self.guide, at)
        self.hand.pump(0.4)

    def run(self) -> None:
        ahead = self.home, self.text, self.steps, self.picture, self.bringing, self.adding, self.export, self.settings, \
            self.recording, self.window      # 前の続きから始める
        second = self.first, self.mouse, self.keys, self.bar, self.trouble, self.closing
        half = sys.argv[sys.argv.index("--half") + 1] if "--half" in sys.argv else ""
        for part in {"1": ahead, "2": second}.get(half, ahead + second):
            print(f"■ {part.__name__}", flush=True)
            part()
        check("どの画面でも、文字が重ならず、はみ出さない", not self.messy, self.messy)
        check("決まり文句が、途中で切れない", not self.cut, self.cut)
        check("途中で、処理の失敗が起きない", not self.errors, len(self.errors))

    # --- 最初の画面 ---

    def home(self) -> None:
        hand, home, library = self.hand, self.app.main.home, self.app.library
        self.shot("最初の画面")
        hand.write(home.words, "接続 パスワード")
        check("手順の言葉でさがせる", hand.place(home.board, self.guide.title))
        hand.write(home.words, "無い言葉")
        check("無いときは、無いと出る", hand.place(home.board, "見つかりませんでした") and not hand.place(home.board, self.guide.title))
        hand.key(self.app.main.window, "<Escape>")
        check("Esc で、さがすのをやめる", not home.words.get() and hand.place(home.board, self.guide.title))
        home._guide_menu(home.guides[0], 200, 200)
        hand.choose("写しを作る")
        titles = [guide.title for guide in library.guides()]
        check("写しを作れる", titles == [f"{self.guide.title}（写し）", self.guide.title], titles)
        home._guide_menu(home.guides[0], 200, 200)
        hand.choose("消す")
        check("消せる", len(library.guides()) == 1)
        spot = home.board.told_spot
        hand.click(home.board, spot.x + 5, spot.y + 5)
        check("消したものを、元に戻せる", len(library.guides()) == 2)
        library.throw(library.guides()[0])
        self.app.main.show("home")
        hand.press(home.board, self.guide.title)
        self.guide = self.app.main.guide
        check("押すと、直す画面が開く", self.app.main.page == "edit" and self.guide.steps and self.app.main.desk.at == 0)

    # --- 文 ---

    def text(self) -> None:
        hand, desk, guide = self.hand, self.app.main.desk, self.guide
        self.shot("編集")
        before = guide.steps[0]["text"]
        hand.write(desk.words, "新しい文")
        check("打つと、手順の文が変わる", guide.steps[0]["text"] == "新しい文")
        hand.pump(1.5)
        check("打ち終わって少しすると、保存される", self.saved()["steps"][0]["text"] == "新しい文")
        check("左の並びも変わる", hand.place(desk.list, "新しい文"))
        desk.stage.canvas.focus_force()
        hand.key(desk.stage.canvas, "<Control-z>")
        check("1度の Ctrl+Z で、打つ前に戻る", guide.steps[0]["text"] == before and desk.words.get("1.0", "end-1c") == before,
              guide.steps[0]["text"])
        hand.key(desk.stage.canvas, "<Control-y>")
        check("やり直せる", guide.steps[0]["text"] == "新しい文")
        desk.undo(None, "undo")
        hand.press(desk.stage, "補足を足す")
        check("補足の欄が開いて、すぐ書ける", desk.noting and desk.note.focus_get() is desk.note)
        self.shot("補足")
        desk.stage.canvas.focus_force()
        hand.pump(0.3)
        check("書かずに離れると、補足の欄は消える", hand.place(desk.stage, "補足を足す"))
        hand.press(desk.stage, "補足を足す")
        hand.write(desk.note, "一行目\n二行目")
        desk.stage.canvas.focus_force()
        hand.pump(0.3)
        check("書いた補足は残る", guide.steps[0]["note"] == "一行目\n二行目" and not hand.place(desk.stage, "補足を足す"),
              (guide.steps[0]["note"], desk.noting))
        hand.key(desk.stage.canvas, "<F2>")
        check("F2 で、題を直せる", desk.title.focus_get() is desk.title)
        hand.write(desk.title, "共有フォルダーの開き方")
        check("題が変わる", guide.title == "共有フォルダーの開き方")
        desk.select(-1)
        hand.write(desk.goal, "開けるようになる。")
        hand.write(desk.system, "Windows 11")
        check("はじめにを直せる", (guide.goal, guide.system) == ("開けるようになる。", "Windows 11"))
        self.shot("はじめに")
        hand.press(desk.stage, "「接続」をクリックする")
        check("手順の一覧から、その手順へ行ける", desk.at == 4, desk.at)

    # --- 並べ替え・消す ---

    def steps(self) -> None:
        hand, desk, guide = self.hand, self.app.main.desk, self.guide
        names = lambda: [step["image"][:2] for step in guide.steps]
        desk.select(0)
        hand.key(desk.list.canvas, "<Down>")
        check("↓ で、次の手順", desk.at == 1)
        hand.key(desk.stage.canvas, "<Alt-Down>")
        check("Alt+↓ で、入れ替わる", names() == ["s1", "s3", "s2", "s4", "s5"] and desk.at == 2, names())
        hand.key(desk.stage.canvas, "<Alt-Up>")
        row = lambda number: (150, desk.rows[number] + 30)
        desk.list.scroll_to(0)
        hand.drag(desk.list, row(0), (150, row(0)[1] + 40), (150, row(2)[1] + 10))
        check("つかんで、下へ動かせる", names() == ["s2", "s3", "s1", "s4", "s5"] and desk.at == 2, (names(), desk.at))
        hand.drag(desk.list, row(2), (150, row(1)[1]), (150, row(0)[1] - 12))
        check("つかんで、上へ動かせる", names() == ["s1", "s2", "s3", "s4", "s5"] and desk.at == 0, (names(), desk.at))
        hand.drag(desk.list, row(1), (150, row(2)[1]), (150, row(3)[1]), drop=False)
        self.shot("つかんでいるところ", tidy=False)
        high, canvas = desk.rows[1] - desk.rows[0], desk.list.canvas
        moved = [round(canvas.coords(f"row{number}")[1] - desk.rows[number]) for number in (0, 2, 3, 4)]
        check("つかんでいる間、ほかの手順がよけて、置く所が空く", moved == [0, -high, -high, 0], (moved, high))
        self.app.main.window.event_generate("<Escape>")
        hand.send(desk.list, "<ButtonRelease-1>", *row(3))
        hand.pump()
        check("つかんでいる間の Esc で、やめられる", names() == ["s1", "s2", "s3", "s4", "s5"] and desk.at == 0, (names(), desk.at))
        desk.select(1)
        hand.key(desk.stage.canvas, "<Delete>")
        check("Delete で消える", names() == ["s1", "s3", "s4", "s5"] and desk.at == 1, names())
        spot = desk.stage.told_spot
        hand.click(desk.stage, spot.x + 5, spot.y + 5)
        check("お知らせの「元に戻す」で戻る", names() == ["s1", "s2", "s3", "s4", "s5"])
        desk._step_menu(1, 300, 300)
        hand.choose("写しを作る")
        check("手順の写しを作れる", names() == ["s1", "s2", "s2", "s3", "s4", "s5"] and desk.at == 2, names())
        desk.undo(None, "undo")
        hand.key(desk.words, "<Down>")
        check("欄の中の矢印では、手順を移らない", desk.at == 2, desk.at)

    # --- 画像 ---

    def picture(self) -> None:
        hand, desk, guide = self.hand, self.app.main.desk, self.guide
        desk.select(0)
        shown = lambda name: guide.steps[0][name]        # 元に戻すと、手順の入れ物が替わる

        def spot(x: float, y: float) -> tuple:
            """画像の中の位置が、画面のどこか。"""
            left, top, _, _ = desk._place((x, y, 0, 0))
            return left, top

        def near(area, wanted) -> bool:
            return area and max(abs(a - b) for a, b in zip(area, wanted)) <= 3
        hand.press(desk.stage, "塗りつぶす")
        hand.drag(desk.stage, spot(100, 200), spot(200, 260), spot(400, 300))
        check("なぞった所が塗られる", len(shown("masks")) == 1 and near(shown("masks")[0], [100, 200, 300, 100]), shown("masks"))
        self.shot("塗りつぶす")
        told = desk.stage.told_spot
        check("同じ大きさの画面を、まとめて塗るか聞く", told and "ほかに 4 枚" in desk.stage.told[0], desk.stage.told)
        hand.click(desk.stage, told.x + 5, told.y + 5)
        check("まとめて塗れる", [len(one["masks"]) for one in guide.steps] == [1] * 5)
        desk.undo(None, "undo")
        check("まとめて戻せる", [len(one["masks"]) for one in guide.steps] == [1, 0, 0, 0, 0])
        desk._cover([10, 600, 50, 50])
        rows = desk.list.canvas
        check("塗った直後も、並びの小さな絵が消えない",
              all(rows.itemcget(item, "image") for item in rows.find_withtag("row0") if rows.type(item) == "image"))
        desk.undo(None, "undo")
        check("塗ったのを戻すと、「同じ所を塗る」も消える", not desk.stage.told and not desk.stage.told_spot, desk.stage.told)
        desk._cover([10, 600, 50, 50])
        desk.select(1)
        check("ほかの手順へ移ると、「同じ所を塗る」も消える", not desk.stage.told, desk.stage.told)
        desk.select(0)
        desk.undo(None, "undo")
        hand.drag(desk.stage, spot(600, 500), spot(700, 560))
        hand.click(desk.stage, *spot(250, 250))
        check("塗った所を押すと、そこだけ消える", len(shown("masks")) == 1 and near(shown("masks")[0], [600, 500, 100, 60]), shown("masks"))
        hand.press(desk.stage, "全部消す")
        check("塗りを全部消せる", shown("masks") == [])
        hand.press(desk.stage, "枠を引き直す")
        hand.drag(desk.stage, spot(840, 630), spot(900, 660), spot(1000, 700))
        check("枠を引き直せる", near(shown("box"), [840, 630, 160, 70]) and shown("side"), (shown("box"), shown("side")))
        check("枠を引いたら、道具を置く", desk.tool == "")
        hand.press(desk.stage, "切り抜く")
        hand.drag(desk.stage, spot(500, 300), spot(900, 600), spot(1170, 755))
        check("切り抜ける", near(shown("crop"), [500, 300, 670, 455]), shown("crop"))
        hand.press(desk.stage, "切り抜く")
        hand.press(desk.stage, "全体に戻す")
        check("切り抜く前に戻せる", shown("crop") is None)
        if desk.tool != "crop":
            hand.press(desk.stage, "切り抜く")
        hand.press(desk.stage, "枠のまわりだけ")
        left, top, wide, tall = shown("crop") or (0, 0, 0, 0)
        check("枠のまわりだけにできる", 0 < wide < 1180 and left <= 840 and left + wide >= 1000 and top <= 630 and top + tall >= 700,
              shown("crop"))
        desk.undo(None, "undo")
        self.widen()
        hand.press(desk.stage, "等倍で見る")
        before, at = desk.pan, ((desk.port[0] + desk.port[2]) / 2, (desk.port[1] + desk.port[3]) / 2)
        hand.drag(desk.stage, at, (at[0] + 60, at[1] + 40))
        check("等倍で、つかんで動かせる", desk.zoom == 1 and desk.pan == (before[0] - 60, before[1] - 40), (desk.zoom, before, desk.pan))
        self.shot("等倍")
        hand.press(desk.stage, "全体を見る")
        check("全体に戻る", desk.zoom < 1 and desk.pan == (0, 0))
        desk.undo(None, "undo")
        desk.select(3)
        guide.steps[3]["unsure"], guide.steps[4]["read"] = True, guide.steps[4]["text"]
        desk.refresh()
        self.shot("確かめる")
        check("確かめる所の数が出る", hand.place(desk.list, "確かめる所 2"))
        hand.press(desk.stage, "写っていない")
        check("確かめると、次の所へ進む", desk.at == 4 and not guide.steps[3]["unsure"])
        hand.press(desk.stage, "これでよい")
        check("全部確かめると、印が消える", not hand.place(desk.list, "確かめる所 1") and not guide.steps[4]["read"])

    def widen(self) -> None:
        """どの拡大率でも等倍では入りきらない、大きな画面の手順を、終わりに足して選ぶ。"""
        from tejun.draw import Font, Surface
        from tejun.style import FAMILIES
        surface, font = Surface(2600, 1700), Font(FAMILIES, 40)
        surface.clear("#e9edf3")
        for number in range(36):
            x, y = 50 + 420 * (number % 6), 50 + 275 * (number // 6)
            surface.round_rect(x, y, 380, 235, 12, "#ffffff", "#c3cbd6", 2)
            surface.text(x + 190, y + 117, f"{number // 6 + 1} の {number % 6 + 1}", font, "#475063", "c")
        surface.save(self.guide.folder / "wide.png")
        self.guide.put(len(self.guide.steps), image="wide.png", text="大きな画面を見る", size=[2600, 1700], box=[1310, 875, 380, 235])
        self.app.main.desk.refresh()
        self.app.main.desk.select(len(self.guide.steps) - 1)

    # --- 自分の画像を入れる ---

    def bringing(self) -> None:
        """画像ファイルを選ぶ窓と、コピーした画像の代わりに、見本のファイルを渡す。本物のコピーした中身には触らない。"""
        from tejun import desk as module, win
        hand, desk, guide, folder = self.hand, self.app.main.desk, self.guide, self.output / "data"
        surface = module.Surface(300, 200)
        surface.clear("#336699")
        surface.save(folder / "自分の画像.png")
        (folder / "画像ではない.png").write_text("文字", encoding="utf-8")
        desk.select(1)
        before = dict(guide.steps[1])
        filedialog.askopenfilename = lambda **more: str(folder / "自分の画像.png")
        desk._step_menu(1, 300, 300)
        hand.choose("画像ファイルを入れる")
        now = guide.steps[1]
        check("画像ファイルを入れられる", now["image"] != before["image"] and now["size"] == [300, 200] and now["box"] is None
              and (guide.folder / now["image"]).exists() and now["text"] == before["text"], now)
        spot = desk.stage.told_spot
        hand.click(desk.stage, spot.x + 5, spot.y + 5)
        check("入れる前の画面に戻せる", guide.steps[1] == before, guide.steps[1])
        usual, win.copied_picture = win.copied_picture, lambda into: folder / "自分の画像.png"
        hand.key(desk.stage.canvas, "<Control-v>")
        check("コピーした画像を、Ctrl+V で貼れる", guide.steps[1]["size"] == [300, 200], guide.steps[1])
        desk.undo(None, "undo")
        for found, told in ((folder / "画像ではない.png", "この画像は開けません"), (None, "コピーした画像がありません")):
            win.copied_picture = lambda into, found=found: found
            hand.key(desk.stage.canvas, "<Control-v>")
            check(f"貼れないときは、「{told}」と出る", desk.stage.told and told in desk.stage.told[0] and guide.steps[1] == before,
                  desk.stage.told)
        win.copied_picture = usual

    # --- 手順を足す ---

    def adding(self) -> None:
        hand, desk, guide = self.hand, self.app.main.desk, self.guide
        desk.select(1)
        hand.press(desk.foot, "手順を足す")
        hand.choose("文だけの手順を足す")
        check("文だけの手順が、いまの手順の後に入る", desk.at == 2 and guide.steps[2]["image"] == "" and len(guide.steps) == 6)
        check("すぐ書ける", desk.words.focus_lastfor() is desk.words)
        hand.write(desk.words, "管理者に、使う許可をもらう")
        self.shot("文だけの手順")
        check("文だけの手順に書ける", guide.steps[2]["text"] == "管理者に、使う許可をもらう")

    # --- 書き出し ---

    def export(self) -> None:
        hand, desk, guide, home = self.hand, self.app.main.desk, self.guide, self.app.output
        guide.title = "12月30日 の記録"
        desk._fill()
        hand.key(desk.stage.canvas, "<Control-e>")
        sheet = desk.sheet
        check("題を付けていないと、知らせる", hand.place(sheet.view, "題を付ける"))
        self.shot_of(sheet, "書き出す")
        hand.press(sheet.view, "題を付ける")
        check("題の欄へ行ける", not sheet.alive and desk.title.focus_lastfor() is desk.title)
        hand.write(desk.title, "共有フォルダーの開き方")
        for turn, wanted in enumerate((["共有フォルダーの開き方"], ["共有フォルダーの開き方"],
                                       ["共有フォルダーの開き方", "共有フォルダーの開き方_2"])):
            if turn == 2:                    # 書き出したものを手直しした
                path = home / wanted[0] / f"{wanted[0]}.md"
                path.write_text(path.read_text(encoding="utf-8") + "\n手直し\n", encoding="utf-8")
            hand.press(desk.top, "書き出す")
            sheet = desk.sheet
            if turn == 0:
                hand.press(sheet.view, "PowerPoint")
                check("形式を足せる", self.app.config["kinds"] == ["markdown", "html", "slides"])
            hand.press(sheet.view, "書き出す")
            hand.pump(0.3)
            if not check_sheet(sheet, hand):
                return
            if turn == 0:
                self.shot_of(sheet, "書き出した後")
            folders = sorted(path.name for path in home.iterdir())
            check(("書き出せる", "もう1度書き出すと、前のものを入れ替える", "手直ししたものには触らず、新しく作る")[turn], folders == wanted, folders)
            sheet.close()
            hand.pump()
        names = sorted(path.name for path in (home / "共有フォルダーの開き方").iterdir())
        check("3つの形式がそろう", names == ["images"] + [f"共有フォルダーの開き方{end}" for end in (".html", ".md", ".pptx")], names)
        check("書き出し済みと出る", hand.place(desk.top, f"6 手順　・　{self.day()} に記録　・　書き出し済み"))
        self.app.config.update(kinds=["markdown", "html"])

    def day(self) -> str:
        from tejun.home import day_name
        return day_name(self.guide.made, True)

    def shot_of(self, sheet, name: str) -> None:
        self.look_over(name, sheet.view)
        if self.photos:
            self.hand.pump(0.4)
            photo(sheet.window, self.output / f"{name}.png")

    # --- 設定 ---

    def settings(self) -> None:
        hand, main = self.hand, self.app.main
        hand.click(main.desk.top, main.kit.px(30), main.kit.px(32))
        check("戻る矢印で、一覧へ戻る", main.page == "home")
        main.show("settings")
        self.shot("設定")
        hand.press(main.home.board, "書かない")
        hand.press(main.home.board, "画面全体")
        check("設定が変わる", (self.app.config["typed"], self.app.config["range"]) == ("hide", "screen"))
        old = main.kit.skin.dark
        hand.press(main.home.board, "ライト" if old else "ダーク")
        check("色が、その場で変わる", main.kit.skin.dark != old)
        self.shot("設定（色を変えた後）")
        hand.press(main.home.board, "ダーク" if old else "ライト")
        self.app.change(typed="write", range="window")
        hand.key(main.window, "<Escape>")
        check("Esc で、一覧へ戻る", main.page == "home")

    # --- 記録（撮る仕組みは代役） ---

    def step(self, number: int, **more) -> None:
        image = f"r{number}.png"
        shutil.copyfile(self.guide.folder / "s1.png", self.app.guide.folder / image)
        self.app.events.append(("step", {
            "image": image, "kind": "click", "text": f"「{number}」をクリックする", "app": "メモ帳", "field": None, "sent": False,
            "choice": "", "when": 0, "at": number, "read": "", "double": "", "size": [1180, 760], "scale": 1.0,
            "box": [90, 124, 900, 50], "side": "", "hidden": 0, "unsure": False, **more}))
        self.hand.pump(0.2)

    def recording(self) -> None:
        hand, app, main = self.hand, self.app, self.app.main
        before = len(app.library.guides())
        hand.press(main.home.board, "記録を始める")
        check("記録を始めると、窓が隠れてバーが出る", app.overlay and main.window.state() == "withdrawn")
        app._pressed("done")
        hand.pump(0.3)
        check("何も撮らずに終えると、一覧に戻り、空の手順書は残らない",
              main.page == "home" and main.window.state() != "withdrawn" and len(app.library.guides()) == before, main.page)
        hand.press(main.home.board, "記録を始める")
        for number in 1, 2, 3:
            self.step(number)
        bar = app.overlay.bar
        check("バーに、手順の数と文が出る", (bar.count, bar.text, bar.back) == (3, "「3」をクリックする", True), (bar.count, bar.text))
        app._pressed("undo")
        check("直前の手順を取り消せる", (bar.count, len(app.guide.steps)) == (2, 2) and not (app.guide.folder / "r3.png").exists())
        app._pressed("undo"), app._pressed("undo"), app._pressed("undo")
        check("取り消せるのは、今回の分だけ", (bar.count, bar.back, len(app.guide.steps)) == (0, False, 0))
        self.step(4)
        app._pressed("pause")
        check("止めると、バーに出る", bar.paused and app.recorder.paused)
        app._pressed("pause")
        overlay = app.overlay
        overlay.held = 40, 20
        overlay.at, overlay.held = (overlay.area[0] + 100, overlay.area[1] + 60), None
        overlay.dropped = True
        hand.pump(0.3)
        share = app.config["bar"]
        app._pressed("done")
        hand.pump(0.3)
        check("終えると、直す画面が開く", main.page == "edit" and main.desk.at == 0)
        check("題に、アプリの名前が入る", main.guide.title.startswith("メモ帳の操作"), main.guide.title)
        main.desk.more()
        check("バーの場所を覚えている", len(share) == 2 and max(abs(a - b) for a, b in zip(
            app.overlay.at, (overlay.area[0] + 100, overlay.area[1] + 60))) <= 2, (share, app.overlay.at))
        app._pressed("done")
        app.config.update(bar=[])
        main.desk.write()
        main.desk.retake()
        check("撮り直しのバーになる", app.overlay.bar.retake)
        self.step(9, text="「9」をクリックする")
        hand.pump(0.3)
        steps = main.guide.steps
        check("文だけの手順に、画面と文が入る", len(steps) == 2 and steps[1]["image"] == "r9.png" and steps[1]["text"] == "「9」をクリックする"
              and not app.recorder and main.page == "edit", steps[1])

    # --- 窓 ---

    def window(self) -> None:
        hand, main = self.hand, self.app.main
        main.window.state("normal")
        main.window.geometry("1100x640+60+40")
        hand.pump(0.4)
        main.show("home")
        self.shot("小さな窓")
        from tejun.window import LEAST
        main.window.geometry("{}x{}".format(*map(main.kit.px, LEAST)))
        for page in "home", "settings", "edit":
            if page == "edit":
                main.edit(self.guide, next(at for at, step in enumerate(self.guide.steps) if step["image"]))
                self.guide.change(main.desk.step, masks=[[30, 160, 150, 60]])
                main.desk._use("mask")           # 道具の段に、いちばん多く並ぶ
            main.show(page)
            hand.pump(0.3)
            self.shot(f"いちばん小さい窓（{page}）")
        main.leave()
        main.window.geometry("1100x640+60+40")
        hand.pump(0.3)
        main.keep_place()
        kept = self.app.config["window"]
        main.window.geometry("1000x560+200+100")
        hand.pump(0.2)
        main._place()
        hand.pump(0.3)
        check("窓の大きさと場所を覚えている", main.window.geometry() == kept or main.filled, (kept, main.window.geometry()))
        self.app.config.update(window="zoomed")
        main._place()
        hand.pump(0.3)
        check("いっぱいに開いていたら、次もそうする", main.window.state() == "zoomed")
        main.window.state("normal")
        self.app.config.update(window="1100x640+90000+90000")
        main._place()
        hand.pump(0.3)
        left, top, right, bottom = self.app.work_area()
        inside = left <= main.window.winfo_x() < right and top <= main.window.winfo_y() < bottom
        check("もう無い画面の場所を覚えていたら、見える所に開く", inside, main.window.geometry())
        self.app.config.update(window="")

    # --- 初めて開いたとき ---

    def first(self) -> None:
        hand, app, main = self.hand, self.app, self.app.main
        self.fresh()
        app.library.remove(self.guide)
        main.show("home")
        hand.pump()
        board = main.home.board
        self.shot("初めて開いたとき")
        check("手順書が1つも無いときは、使い方が出る", all(hand.place(board, text) for text in (
            "いつもどおり操作するだけで、手順書の下書きができます", "記録を始めて、操作する", "文と赤い枠が付く", "直して、書き出す")))
        hand.press(board, "画面全体")
        check("始める前に、撮る範囲を選べる", app.config["range"] == "screen")
        app.change(range="window")
        FakeRecorder.trouble = "試しの失敗"
        hand.press(board, "記録を始める")
        hand.pump(0.3)
        check("記録を始められなかったら、窓を戻して知らせる", main.window.state() != "withdrawn" and not app.overlay and not app.recorder
              and main.home.board.told and "試しの失敗" in main.home.board.told[0] and not app.library.guides(), main.home.board.told)
        FakeRecorder.trouble = ""
        main.edit(app.library.new())
        main.leave()
        check("何も入れずに戻ると、空の手順書は残らない", main.page == "home" and not app.library.guides(), len(app.library.guides()))

    # --- 記録中のバー。窓に、マウスの知らせを送って動かす ---

    def bar(self) -> None:
        from tejun.win import user32
        hand, app, main = self.hand, self.app, self.app.main
        self.fresh()
        hand.press(main.home.board, "記録を始める")
        overlay, bar, pointer = app.overlay, app.overlay.bar, [0, 0]
        usual, user32.GetCursorPos = user32.GetCursorPos, lambda at: (
            setattr(at._obj, "x", pointer[0]), setattr(at._obj, "y", pointer[1]))

        def middle(name: str) -> tuple:
            x, y, wide, tall = bar.spots[name]
            return round(x + wide / 2), round(y + tall / 2)

        def send(message: int, x: int, y: int) -> None:
            ctypes.windll.user32.SendMessageW(ctypes.c_void_p(overlay.window), message, 0, y << 16 | x)

        def push(name: str, away: str = "") -> None:
            send(0x0201, *middle(name))
            send(0x0202, *middle(away or name))
            hand.pump(0.2)
        try:
            pointer[:] = overlay.at[0] + middle("pause")[0], overlay.at[1] + middle("pause")[1]
            hand.pump(0.2)
            check("ボタンを指すと、バーが受け取る形になる", bar.hover == "pause" and not overlay.through, (bar.hover, overlay.through))
            pointer[:] = overlay.at[0] + 2, overlay.at[1] + 2
            hand.pump(0.2)
            check("影の所では、下のアプリを押せる", bar.hover == "" and overlay.through, (bar.hover, overlay.through))
            push("pause", "camera")
            check("離れた所で放すと、押したことにならない", not app.recorder.paused and not FakeRecorder.taken)
            push("pause")
            check("一時停止を押せる", app.recorder.paused and bar.paused)
            push("pause")
            check("もう1度押すと、再開する", not app.recorder.paused and not bar.paused)
            push("camera")
            check("カメラを押すと、画面を撮る", FakeRecorder.taken == 1 and not bar.warn, FakeRecorder.taken)
            FakeRecorder.trouble = "試しの失敗"
            push("camera")
            check("撮れなかったら、バーに出る", bar.warn and "試しの失敗" in bar.text, bar.text)
            FakeRecorder.trouble = ""
            app.events.append(("problem", "画面を保存できませんでした"))
            hand.pump(0.2)
            check("記録の途中の失敗も、バーに出る", bar.warn and bar.text == "画面を保存できませんでした", bar.text)
            self.step(1, text="とても長い名前の付いた、画面の端まで続くボタンを押して、次の画面へ進む所までを、1つの文で書いた手順")
            check("長い文は、終わりを省く", not bar.warn and bar._fit(bar.text, 200).endswith("…") and bar.small.measure(bar._fit(bar.text, 200)) <= 200)
            push("undo")
            check("取り消しを押せる", bar.count == 0 and not bar.back, bar.count)
            grip, start = (30, bar.height // 2), overlay.at
            pointer[:] = start[0] + grip[0], start[1] + grip[1]
            send(0x0201, *grip)
            pointer[0], pointer[1] = pointer[0] - 150, pointer[1] - 90
            send(0x0200, *grip)
            check("つまんで動かせる", overlay.at == (start[0] - 150, start[1] - 90), (start, overlay.at))
            pointer[:] = -5000, -5000
            send(0x0200, *grip)
            send(0x0202, *grip)
            hand.pump(0.2)
            left, top, _, _ = overlay.area
            edge = round(14 * bar.scale)
            check("画面の外へは出ない。場所も覚える", overlay.at == (left - edge, top - edge) and app.config["bar"] == [0, 0],
                  (overlay.at, app.config["bar"]))
            self.step(2)
            push("done")
            hand.pump(0.3)
            check("完了を押すと、直す画面が開く", not app.recorder and not app.overlay and main.page == "edit" and len(main.guide.steps) == 1)
        finally:
            user32.GetCursorPos = usual
            app.config.update(bar=[])

    # --- マウス ---

    def mouse(self) -> None:
        hand, main, desk, tip = self.hand, self.app.main, self.app.main.desk, self.app.main.kit.tip
        self.fresh()
        board, top = main.home.board, main.home.top
        at = hand.place(board, self.guide.title)
        hand.point(board, *at)
        check("手順書を指すと、手の形になる", board.canvas.cget("cursor") == "hand2")
        hand.send(board, "<Button-3>", *at)
        hand.pump()
        menu = hand.menu
        check("右クリックで、できることが出る", menu and [item.label for item, _ in menu.items] == ["開く", "写しを作る", "消す"])
        hand.key(menu.canvas, "<Escape>")
        check("Esc で、メニューが閉じる", not menu.window.winfo_exists())
        menu = main.home._guide_menu(main.home.guides[0], 300, 300) or hand.menu
        menu.canvas.event_generate("<Button-1>", x=menu.width + 40, y=5)
        hand.pump()
        check("外を押すと、メニューが閉じる", not menu.window.winfo_exists())
        field, look = main.home.words, lambda: top.canvas.itemcget(top.frames[main.home.words][0], "image")
        field.event_generate("<Enter>")
        lit = look()
        field.event_generate("<Leave>")
        check("欄を指すと、枠が明るくなる", lit != look(), lit)
        hand.point(top, *hand.tipped(top, "設定"))
        hand.pump(0.8)
        said = [tip.window.winfo_children()[0].itemcget(item, "text") for item in tip.window.winfo_children()[0].find_all()] \
            if tip.window else []
        check("絵だけのボタンを指していると、説明が出る", said == ["設定", ""], said)
        top.canvas.event_generate("<Leave>")
        hand.pump()
        check("離れると、説明が消える", not tip.window)

        self.fresh(0)
        for step in list(self.guide.steps):
            self.guide.put(len(self.guide.steps), **json.loads(json.dumps(step)))
        desk.refresh()
        hand.turn(desk.list, 2)
        moved = desk.list.canvas.canvasy(0)
        check("車輪で、並びを送れる", moved > 0, moved)
        x, y, _ = desk.list.thumb
        for name, down in (("<Button-1>", 5), ("<B1-Motion>", 60), ("<B1-Motion>", 900), ("<ButtonRelease-1>", 900)):
            desk.list.canvas.event_generate(name, x=round(x + 8), y=round(y - moved + down))
            hand.pump(0.03)
        check("送りつまみで、下の端まで送れる", abs(desk.list.canvas.canvasy(0) + desk.list.room - desk.list.height) <= 1,
              (desk.list.canvas.canvasy(0), desk.list.room, desk.list.height))
        row = lambda number: (150, desk.rows[number] + 30)
        desk.list.scroll_to(0)
        hand.drag(desk.list, row(0), (150, row(0)[1] + 40), (150, desk.list.room - 4), drop=False)
        hand.pump(0.6)
        check("つかんだまま端へ寄せると、並びが送られる", desk.list.canvas.canvasy(0) > 20, desk.list.canvas.canvasy(0))
        hand.drag(desk.list, (150, desk.list.canvas.canvasy(0) + 60), (150, 9000), drop=False)
        hand.pump(0.3)
        _, top, _ = desk.lifted
        check("外まで引っぱっても、つかんだ手順は見えている", 0 < top - desk.list.canvas.canvasy(0) < desk.list.room - 60,
              (top, desk.list.canvas.canvasy(0), desk.list.room))
        hand.key(main.window, "<Escape>")
        desk.list.canvas.event_generate("<ButtonRelease-1>", x=150, y=100)
        hand.pump()
        steps = len(self.guide.steps)
        desk.list.scroll_to(0)
        hand.point(desk.list, 60, desk.rows[0] + 30)
        canvas = desk.list.canvas            # 前に指した行の分は、隠して取ってある
        shown = [number for number in range(steps) if canvas.find_withtag(f"tools{number}")
                 and canvas.itemcget(f"tools{number}", "state") != "hidden"]
        spots = [spot for spot in desk.list.spots if spot.parent and spot.y < desk.rows[1]]
        check("指した行にだけ、ごみ箱と「…」が出る", shown == [0] and len(spots) == 2, (shown, len(spots)))
        hand.point(desk.list, spots[1].x + 14, spots[1].y + 14)
        hand.click(desk.list, spots[1].x + 14, spots[1].y + 14)
        hand.choose("写しを作る")
        check("行の「…」から、写しを作れる", len(self.guide.steps) == steps + 1, len(self.guide.steps))
        hand.point(desk.list, 60, desk.rows[0] + 30)
        self.shot("並びを指したところ")
        spots = [spot for spot in desk.list.spots if spot.parent]
        hand.click(desk.list, spots[0].x + 14, spots[0].y + 14)
        check("行のごみ箱で、消せる", len(self.guide.steps) == steps, len(self.guide.steps))
        self.widen()
        middle = lambda: ((desk.port[0] + desk.port[2]) / 2, (desk.port[1] + desk.port[3]) / 2)

        def twice() -> None:
            for name in ("<Button-1>", "<ButtonRelease-1>") * 2:
                hand.send(desk.stage, name, *middle())
            hand.pump(0.3)
        fit = desk.zoom
        twice()
        check("画像を2回続けて押すと、等倍になる", desk.near and desk.zoom == 1 > fit, (desk.near, desk.zoom, fit))
        desk._pan_to(0, 0)
        hand.turn(desk.stage, 1)
        hand.turn(desk.stage, 1, "<Shift-MouseWheel>")
        check("等倍では、車輪で上下と左右に動く", min(desk.pan) > 0, desk.pan)
        hand.point(desk.stage, *middle())
        check("等倍では、つかむ形になる", desk.stage.canvas.cget("cursor") == "fleur", desk.stage.canvas.cget("cursor"))
        before = desk.pan
        hand.drag(desk.stage, middle(), (middle()[0] - 40, middle()[1] - 30))
        check("等倍にして、すぐつかんでも動かせる", desk.near and desk.pan != before, (desk.near, before, desk.pan))
        hand.click(desk.stage, desk.port[0] + 10, desk.port[1] + 10)       # 続けて押した数を、数え直させる
        twice()
        check("もう1度2回押すと、全体に戻る", not desk.near and desk.zoom == fit, (desk.near, desk.zoom))
        hand.press(desk.stage, "塗りつぶす")
        hand.point(desk.stage, *middle())
        check("塗る道具では、十字の形になる", desk.stage.canvas.cget("cursor") == "crosshair", desk.stage.canvas.cget("cursor"))
        left, up, _, _ = desk._place([90, 364, 0, 0])
        desk._cover([80, 350, 300, 100])
        hand.point(desk.stage, left + 20, up + 20)
        check("塗った所では、手の形になる", desk.stage.canvas.cget("cursor") == "hand2", desk.stage.canvas.cget("cursor"))

    # --- キーボード ---

    def keys(self) -> None:
        hand, app, main, desk = self.hand, self.app, self.app.main, self.app.main.desk
        self.fresh()
        main.show("settings")
        board = main.home.board
        hand.key(board.canvas, "<Tab>")
        check("Tab で選んだ所に、枠が出る", board.focus == 0 and board.canvas.find_withtag("ring"), board.focus)
        self.shot("Tab で選んだところ")
        hand.key(board.canvas, "<Right>")
        check("→ で、となりを選べる", app.config["range"] == "screen" and board.focus == 1, (app.config["range"], board.focus))
        hand.key(board.canvas, "<Left>")
        check("← で、戻せる", app.config["range"] == "window" and board.focus == 0, (app.config["range"], board.focus))
        hand.key(board.canvas, "<Tab>")
        hand.key(board.canvas, "<Return>")
        check("Enter で、選んだ所を押せる", app.config["range"] == "screen", app.config["range"])
        app.change(range="window")
        for _ in range(12):
            hand.key(board.canvas, "<Tab>")
        check("下のほうを選ぶと、見える所まで送る", board.height <= board.room or board.canvas.canvasy(0) > 0, board.canvas.canvasy(0))
        hand.key(main.window, "<Escape>")
        hand.key(main.window, "<Control-f>")
        check("Ctrl+F で、さがす欄へ行ける", main.home.words.focus_get() is main.home.words)
        hand.key(main.home.words, "<Tab>")
        board.canvas.focus_force()
        board.focus = next(number for number, spot in enumerate(board.spots) if spot.menu)
        hand.key(board.canvas, "<space>")
        check("スペースで、手順書を開ける", main.page == "edit" and desk.guide.title == self.guide.title, main.page)
        self.guide = desk.guide
        hand.press(desk.stage, "塗りつぶす")
        hand.key(main.window, "<Escape>")
        check("Esc で、道具を置く", desk.tool == "")
        desk.words.focus_force()
        hand.key(desk.words, "<Escape>")
        check("Esc で、欄から出る", desk.words.focus_get() is desk.stage.canvas, desk.words.focus_get())
        self.widen()
        desk._look_near(True)
        near = desk.near
        hand.key(main.window, "<Escape>")
        check("Esc で、全体に戻る", near and not desk.near, (near, desk.near))
        desk.undo(None, "undo")
        hand.key(desk.stage.canvas, "<Control-s>")
        check("Ctrl+S を押すと、自動で保存していると知らせる", desk.stage.told and "自動で保存" in desk.stage.told[0], desk.stage.told)
        desk.select(-1)
        desk.insert()
        self.step(1)
        app._pressed("done")
        hand.pump(0.3)
        check("「はじめに」から足すと、最初に入る", len(self.guide.steps) == 6 and self.guide.steps[0]["image"] == "r1.png" and desk.at == 0,
              ([one["image"] for one in self.guide.steps], desk.at))

    # --- うまくいかないとき ---

    def trouble(self) -> None:
        hand, app, main, desk = self.hand, self.app, self.app.main, self.app.main.desk
        self.fresh(0)
        guide = self.guide
        for number in range(5):
            desk.remove(0)
        check("手順を全部消しても、崩れない", desk.at == -1 and hand.place(desk.stage, "まだ手順がありません。"))
        desk.export()
        check("手順が無いと、書き出せないと知らせる", desk.stage.told and "手順がまだありません" in desk.stage.told[0] and not (desk.sheet and desk.sheet.alive))
        for number in range(5):
            desk.undo(None, "undo")
        check("5回戻すと、元どおり", [step["image"] for step in guide.steps] == [f"s{number}.png" for number in range(1, 6)])
        guide.steps[2]["unsure"] = True
        desk.export()
        sheet = desk.sheet
        check("確かめていない手順があると、先に確かめてもらう", not hand.place(sheet.view, "書き出す") or not hand.place(sheet.view, "Markdown"))
        hand.press(sheet.view, "確かめる")
        check("その手順へ行ける", desk.at == 2 and not sheet.alive, desk.at)
        guide.steps[2]["unsure"] = False
        aside = guide.folder / "よけておく.bak"
        (guide.folder / "s2.png").rename(aside)
        desk.select(0)
        self.app.main.thumbs.made.clear()
        desk.select(1)
        hand.pump(0.3)
        check("画像のファイルが無くても、直す画面は開く", hand.place(desk.stage, "画像を開けません"))
        desk.export()
        sheet = desk.sheet
        hand.key(sheet.view.canvas, "<Return>")
        hand.pump(0.3)
        check("書き出しに失敗したら、どの手順かを知らせる", sheet.state == "failed" and "手順 2 " in sheet.error, (sheet.state, sheet.error))
        aside.rename(guide.folder / "s2.png")
        hand.press(sheet.view, "もう一度")
        usual, filedialog.askdirectory = filedialog.askdirectory, lambda **more: str(self.output / "書き出し" / "別の場所")
        hand.press(sheet.view, "変える")
        filedialog.askdirectory = usual
        check("書き出す場所を変えられる", app.output == self.output / "書き出し" / "別の場所" and sheet.alive, app.output)
        opened, app.open_folder = [], lambda path: opened.append(path)
        hand.key(sheet.view.canvas, "<Return>")
        hand.pump(0.3)
        check("Enter で、書き出せる", sheet.state == "done", (sheet.state, sheet.error))
        sheet.busy = True
        main.close()
        check("書き出している間は、窓を閉じない", main.window.winfo_exists() and sheet.alive)
        sheet.busy = False
        hand.key(sheet.view.canvas, "<Return>")
        check("もう1度 Enter で、できたものを開く", [path.suffix for path in opened] == [".html"] and not sheet.alive, opened)
        desk.export()
        sheet = desk.sheet
        sheet.view.canvas.event_generate("<Button-1>", x=-200, y=300)
        hand.pump()
        check("外を押すと、書き出しの窓が閉じる", not sheet.alive)
        import tejun.sheet
        usual, tejun.sheet.screen_around = tejun.sheet.screen_around, lambda widget: (0, 40, 1200, 40 + round(330 * main.kit.scale))
        desk.export()
        sheet = desk.sheet
        hand.pump(0.2)
        fits = 40 <= sheet.window.winfo_y() and sheet.window.winfo_y() + sheet.window.winfo_height() <= 40 + 330 * main.kit.scale
        for _ in range(8):
            sheet.view.canvas.event_generate("<MouseWheel>", delta=-120)
        hand.pump(0.2)
        seen = hand.place(sheet.view, "場所")[1] - sheet.view.canvas.canvasy(0)
        check("低い画面でも、書き出しの窓が収まり、車輪で下まで見られる", fits and 0 < seen < sheet.view.room, (fits, seen, sheet.view.room))
        tejun.sheet.screen_around = usual
        sheet.close()
        main.leave()
        main.home._guide_menu(main.home.guides[0], 300, 300)
        hand.choose("書き出した場所を開く")
        check("一覧から、書き出した場所を開ける", opened[-1].parent == app.output, opened)
        del app.open_folder
        app.config.update(output="")

        def refuse(path) -> None:
            raise OSError("試しの失敗")
        usual, os.startfile = os.startfile, refuse
        app.open_output()
        os.startfile = usual
        check("開けなかったら、知らせる", main.home.board.told and main.home.board.told[0] == "開けませんでした", main.home.board.told)

    # --- 閉じる ---

    def closing(self) -> None:
        main = self.app.main
        self.fresh(0)
        main.desk.words.focus_force()
        main.desk.words.insert("end", "。すぐ閉じる")
        main.desk._typed(main.desk.words)
        main.close()
        kept = json.loads((self.output / "data" / "config.json").read_text(encoding="utf-8"))
        check("打ってすぐ窓を閉じても、残る", self.saved()["steps"][0]["text"].endswith("。すぐ閉じる"), self.saved()["steps"][0]["text"])
        check("窓の場所を覚えてから、終わる", kept["window"] and self.gone(), kept["window"])

    def gone(self) -> bool:
        try:
            return not self.app.root.winfo_exists()
        except tk.TclError:
            return True


def check_sheet(sheet, hand) -> bool:
    done = sheet.alive and sheet.state == "done"
    if not done:
        check("書き出し終わる", False, (sheet.alive, sheet.state, sheet.error))
    return done


def main() -> int:
    output = Path(sys.argv[1]).resolve()
    shutil.rmtree(output / "data", ignore_errors=True)
    shutil.rmtree(output / "書き出し", ignore_errors=True)
    output.mkdir(parents=True, exist_ok=True)
    os.environ["TEJUN_DATA"], os.environ["TEJUN_OUTPUT"] = str(output / "data"), str(output / "書き出し")
    if "--scale" in sys.argv:
        scale = float(sys.argv[sys.argv.index("--scale") + 1])
        tk.Misc.winfo_fpixels = lambda self, number: 96 * scale
    if os.name == "nt":
        from tejun.win import user32
        user32.SetProcessDPIAware()
    checking = Check(output)
    try:
        checking.run()
    finally:
        if not checking.gone():
            checking.app.root.destroy()
    print(f"{sum(results)} / {len(results)} 合格")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
