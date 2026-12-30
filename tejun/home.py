"""最初の画面（手順書の一覧）と、設定。"""

import time
import tkinter as tk
from pathlib import Path

from . import APP_NAME, VERSION, logo, picture
from .draw import Font, Path as Shape, icon, mix
from .guide import Guide, data_dir
from .kit import Hint, Item, Menu, View
from .style import DAY, FAMILIES, NIGHT

TOP, CARD, WIDEST = 64, 252, 1320            # 上の段の高さ、カードの幅の目安、中身の幅の上限
RANGES = {"使っている窓だけ": "window", "画面全体": "screen"}
TYPED = {"文に書く": "write", "書かない": "hide"}
THEMES = (("dark", "ダーク"), ("light", "ライト"), ("auto", "Windows に合わせる"))
KEYS = (("記録中に、画面だけを撮る", "Ctrl+Shift+F9"), ("前・次の手順", "↑ ↓"), ("手順を入れ替える", "Alt+↑ ↓"),
        ("手順を消す", "Delete"), ("元に戻す・やり直す", "Ctrl+Z ・ Ctrl+Y"), ("書き出す", "Ctrl+E"))
ARROWS = {"↑": "arrow_up", "↓": "arrow_down"}


def day_name(made: str, clock: bool = False) -> str:
    """「2026-12-29 20:15」を「12月29日」にする。"""
    day, _, at = made.partition(" ")
    try:
        year, month, date = map(int, day.split("-"))
    except ValueError:
        return made
    lead = "" if year == time.localtime().tm_year else f"{year}年"
    return f"{lead}{month}月{date}日" + (f" {at}" if clock and at else "")


class Home:
    def __init__(self, main):
        self.main, self.app, self.kit = main, main.app, main.kit
        kit = self.kit
        self.frame = tk.Frame(main.window, bd=0)
        self.top = View(kit, self.frame, "side", self._build_top)
        self.top.canvas.configure(height=kit.px(TOP))
        self.top.canvas.pack(side="top", fill="x")
        self.board = View(kit, self.frame, "back", self._build_board)
        self.board.canvas.pack(side="top", fill="both", expand=True)
        self.views = (self.board,)
        self.guides: list[Guide] = []
        self.words = tk.Entry(self.top.canvas, bd=0, highlightthickness=0, font=kit.fonts["small"])
        Hint(kit, self.words, "題や手順の言葉でさがす", "small")
        self.words.bind("<KeyRelease>", lambda event: self._search())

    def dress(self) -> None:
        skin = self.kit.skin
        self.frame.configure(bg=skin.side)
        self.words.configure(bg=skin.field, fg=skin.text, insertbackground=skin.text,
                             selectbackground=skin.accent, selectforeground=skin.on_accent)

    def load(self) -> None:
        self.guides = self.app.library.guides()

    def refresh(self) -> None:
        self.top.redraw()
        self.board.redraw()

    def wheel(self, view: View, turns: float, across: bool) -> None:
        view.scroll(turns * 80)

    def escape(self) -> None:
        if self.main.page == "settings":
            self.main.show("home")
        elif self.words.get():
            self._forget()

    def find(self) -> None:
        self.words.focus_set()

    def _forget(self) -> None:
        """さがすのをやめて、全部を見せる。"""
        self.words.delete(0, "end")
        self.board.canvas.focus_set()
        self._search()

    def _search(self) -> None:
        self.board.scroll_to(0)
        self.board.soon()
        self.top.soon()

    # --- 上の段 ---

    def _build_top(self, view: View, width: int) -> int:
        kit, skin, px, middle = self.kit, self.kit.skin, self.kit.px, self.kit.px(TOP) // 2
        if self.main.page == "settings":
            view.sign_button(px(14), middle, "back", lambda: self.main.show("home"), "手順書の一覧へ戻る\tEsc", size=36)
            view.text(px(62), middle, "設定", "name")
            return px(TOP)
        side = px(30)
        view.picture(px(22), middle - side // 2, kit.image("logo", side, side, view.back, lambda s: logo.paint(s, side)))
        view.text(px(64), middle, APP_NAME, "name")
        view.sign_button(width - px(54), middle, "gear", lambda: self.main.show("settings"), "設定", size=36)
        if self.guides:
            room = min(px(300), width - px(360))
            left, typed = width - px(70) - room, bool(self.words.get())
            view.entry(left, middle, room, self.words, "small", sign="search", tail=px(26) if typed else 0)
            if typed:
                view.sign_button(left + room - px(33), middle, "close", self._forget, "さがすのをやめる\tEsc", skin.field, 28)
        return px(TOP)

    # --- 一覧 ---

    def _build_board(self, view: View, width: int) -> int:
        if self.main.page == "settings":
            room = min(width - self.kit.px(64), self.kit.px(800))
            return self._build_settings(view, (width - room) // 2, room)
        room = min(width - 2 * self.kit.px(36), self.kit.px(WIDEST))
        left, px = (width - room) // 2, self.kit.px
        if not self.guides:
            return self._build_first(view, left, room)
        y = self._start_panel(view, left, px(28), room) + px(30)
        found = [guide for guide in self.guides if guide.holds(self.words.get())]
        count = view.canvas.bbox(view.text(left, y, "手順書", "name"))[2] + px(12)
        view.text(count, y + px(1), f"{len(found)} 件" if len(found) == len(self.guides)
                  else f"{len(self.guides)} 件のうち {len(found)} 件", "small", self.kit.skin.dim)
        y += px(28)
        if not found:
            view.text(left + room // 2, y + px(56), "見つかりませんでした", "strong", anchor="center")
            view.text(left + room // 2, y + px(84), "題・目的・手順の文・補足の中を、全部の言葉でさがしています", "small",
                      self.kit.skin.dim, "center")
            return y + px(130)
        gap = px(20)
        across = max(2, (room + gap) // (px(CARD) + gap))
        wide = (room - gap * (across - 1)) // across
        for number, guide in enumerate(found):
            row, column = divmod(number, across)
            tall = self._guide_card(view, left + column * (wide + gap), y + row * (wide * 10 // 16 + px(74) + gap), wide,
                                    guide)
        return y + (row + 1) * (tall + gap) + px(24)

    def _start_panel(self, view: View, left: int, y: int, room: int) -> int:
        """記録を始める所。"""
        skin, px = self.kit.skin, self.kit.px
        height = px(140)
        view.picture(left, y, self._glow(room, height))
        view.text(left + px(28), y + px(38), "新しい手順書を作る", "head")
        view.text(left + px(28), y + px(66), "いつもどおり操作すると、クリックや入力のたびに、画面と文が1手順ずつ並びます",
                  "small", skin.dim)
        view.text(left + px(28), y + px(102), "撮る範囲", "small", skin.dim)
        view.choices(left + px(96), y + px(102), RANGES, self.app.config["range"],
                     lambda value: self.app.change(range=value), "", left=True)
        view.button(left + room - px(28), y + height // 2, "記録を始める", lambda: self.app.record(None), "camera",
                    "primary", right=True, size="big", over=True)
        return y + height

    def _glow(self, width: int, height: int):
        """右へ行くほど、うっすら色の付くカード。"""
        kit, skin, line = self.kit, self.kit.skin, max(1, self.kit.scale)
        ends = mix(skin.card, skin.accent, 0.03), mix(skin.card, skin.accent_end, 0.17)
        return kit.image(("glow", ends), width, height, skin.back, lambda s: (
            s.shade(*ends), s.corners(0, 0, width, height, kit.px(16), skin.back),
            s.round_rect(0, 0, width, height, kit.px(16), None, mix(skin.line, skin.accent, 0.25), line)))

    def _guide_card(self, view: View, x: int, y: int, wide: int, guide: Guide) -> int:
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        shot, tall = wide * 10 // 16, wide * 10 // 16 + px(74)
        first = next((step for step in guide.steps if step["image"]), None)
        line = max(1, round(kit.scale))

        def look(level: int):
            fill = mix(skin.card, skin.text, 0.07 if level else 0)
            return kit.card(wide, tall, 14, fill, skin.back, mix(skin.line, skin.accent, 0.7) if level else skin.line)
        card = view.pressable(x, y, wide, tall, look, lambda: self.main.edit(guide), radius=14,
                              menu=lambda left, top: self._guide_menu(guide, left, top))
        if first:
            self.main.thumbs.put(view, x + line, y + line, wide - 2 * line, shot, guide, first, False)
        else:
            view.picture(x + wide // 2, y + shot // 2, kit.sign("words", 40, skin.faint, ""), "center")
        view.canvas.create_line(x + line, y + shot + line, x + wide - line, y + shot + line, fill=skin.line)
        # 画像の角を、カードの丸い角に合わせて隠す
        view.picture(x, y, kit.image(("corners", skin.line), wide, shot, "", lambda s: self._corners(s, wide, tall)))
        view.text(x + px(16), y + shot + px(26), kit.fit(guide.title or "（題がありません）", "strong", wide - px(60)), "strong")
        view.text(x + px(16), y + shot + px(51), f"{len(guide.steps)} 手順　{day_name(guide.made)}", "small", skin.dim)
        if guide.exported and guide.exported.get("of") == guide.stamp():
            view.text(x + wide - px(16), y + shot + px(51), "書き出し済み", "tiny", skin.ok, "e")
        view.sign_button(x + wide - px(38), y + shot + px(26), "more", lambda: self._guide_menu(
            guide, view.canvas.winfo_rootx() + x + wide - px(38),
            view.canvas.winfo_rooty() + y + shot + px(44) - view.canvas.canvasy(0)), "", skin.card, 30, parent=card)
        return tall

    def _corners(self, s, wide: int, tall: int) -> None:
        kit, skin, line = self.kit, self.kit.skin, max(1, self.kit.scale)
        s.corners(0, 0, wide, tall, kit.px(14), skin.back)
        s.stroke(Shape().round_rect(line / 2, line / 2, wide - line, tall - line, kit.px(14) - line / 2), skin.line, line)

    def _guide_menu(self, guide: Guide, x: int, y: int) -> None:
        folder = Path(guide.exported.get("folder") or "-")
        items = [Item("開く", lambda: self.main.edit(guide), "words"), Item("写しを作る", lambda: self._copy(guide), "copy")]
        if folder.is_dir():
            items.append(Item("書き出した場所を開く", lambda: self.app.open_folder(folder), "folder"))
        Menu(self.kit, self.board.canvas, x, y, [*items, None, Item("消す", lambda: self._throw(guide), "trash", danger=True)])

    def _copy(self, guide: Guide) -> None:
        self.app.library.copy(guide)
        self.main.show("home")
        self.board.notice("写しを作りました")

    def _throw(self, guide: Guide) -> None:
        back = self.app.library.throw(guide)
        self.main.show("home")
        self.board.notice(f"「{self.kit.fit(guide.title, 'label', self.kit.px(260))}」を消しました", "trash", "元に戻す",
                          lambda: (back(), self.main.show("home")))

    def _build_first(self, view: View, left: int, room: int) -> int:
        """手順書がまだ無いとき。使い方を、絵で見せる。"""
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        middle, y = left + room // 2, max(px(36), (view.room - px(470)) // 2)
        view.text(middle, y + px(16), "いつもどおり操作するだけで、手順書の下書きができます", "title", anchor="center")
        view.text(middle, y + px(52), "画面も打った文字も、この PC の外には送りません", "small", skin.dim, "center")
        gap, y = px(20), y + px(88)
        wide, tall = (min(room, px(1000)) - 2 * gap) // 3, px(236)
        x = middle - (3 * wide + 2 * gap) // 2
        steps = (("記録を始めて、操作する", "クリックや入力のたびに、画面を撮ります", _draw_click),
                 ("文と赤い枠が付く", "パスワード欄は、自動で塗りつぶします", _draw_steps),
                 ("直して、書き出す", "Markdown・HTML・PowerPoint にできます", _draw_file))
        for number, (title, note, draw) in enumerate(steps, 1):
            view.picture(x, y, kit.card(wide, tall, 16, skin.card, skin.back, skin.line))
            view.picture(x + wide // 2, y + px(78), kit.image(("first", number), px(220), px(116), skin.card, lambda s, draw=draw: (
                draw(s, kit.scale, skin))), "center")
            view.text(x + wide // 2, y + px(168), title, "strong", anchor="center")
            view.text(x + wide // 2, y + px(198), kit.fit(note, "small", wide - px(20)), "small", skin.dim, "center")
            x += wide + gap
        y += tall + px(52)
        label = kit.measure("strong")("記録を始める") + px(72)
        view.button(middle - label // 2, y, "記録を始める", lambda: self.app.record(None), "camera", "primary", size="big")
        view.choices(middle + (kit.measure("label")("使っている窓だけ画面全体") + px(62)) // 2, y + px(56), RANGES,
                     self.app.config["range"], lambda value: self.app.change(range=value), skin.back)
        return y + px(90)

    # --- 設定 ---

    def _build_settings(self, view: View, left: int, room: int) -> int:
        kit, skin, px, config = self.kit, self.kit.skin, self.kit.px, self.app.config
        right, back = left + room - px(20), skin.card

        def choose(options, key):
            return lambda middle: view.choices(right, middle, options, config[key],
                                               lambda value: self.app.change(**{key: value}), back)

        def output(middle):
            end = right - view.button(right, middle, "開く", self.app.open_output, "folder", back=back, right=True) - px(8)
            view.button(end, middle, "変える", self._choose_output, back=back, right=True)
        y = self._section(view, left, px(28), room, "記録", (
            ("撮る範囲", "「使っている窓だけ」なら、ほかの窓や通知が写りにくくなります", choose(RANGES, "range")),
            ("打った文字", "「書かない」なら「入力する」とだけ書きます。画面には写ります", choose(TYPED, "typed"))))
        y = self._section(view, left, y, room, "書き出し", (
            ("場所", kit.fit(str(self.app.output), "small", room - px(260), 3), output),))
        y = self._themes(view, left, y, room)
        half = (len(KEYS) + 1) // 2
        view.text(left, y + px(12), "キーボードの操作", "label", skin.dim)
        y += px(32)
        tall = half * px(38) + px(16)
        view.picture(left, y, kit.card(room, tall, 14, back, skin.back, skin.line))
        for number, (what, keys) in enumerate(KEYS):
            column, row = divmod(number, half)
            x, wide = left + px(20) + column * (room // 2), room // 2 - px(40)
            middle = y + px(8) + row * px(38) + px(19)
            view.text(x, middle, what, "small")
            self._keys(view, x + wide, middle, keys)
        y += tall + px(26)
        view.text(left, y + px(12), "写ってはいけないもの", "label", skin.dim)
        y = view.paragraph(left, y + px(28), (
            "パスワード欄は、撮ったときに自動で塗りつぶします。塗る前の絵は、この PC にも残しません。"
            "Windows がパスワード欄と見分けられないものもあるので、書き出す前に画面を見てください。"),
            room, "small", skin.dim, 1.7)
        y += px(22)
        view.text(left, y + px(16), f"{APP_NAME} {VERSION}", "small", skin.faint)
        view.button(left + room, y + px(16), "記録の保存場所を開く", lambda: self.app.open_folder(data_dir()), "folder", "ghost",
                    right=True, size="small")
        return y + px(56)

    def _keys(self, view: View, right: int, middle: int, keys: str) -> None:
        """押すキーを、キーの形で右の端にそろえて並べる。「+」と「・」は、間の文字として置く。"""
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        for part in reversed(keys.replace("+", " + ").split()):
            if part in "+・":
                view.text(right - px(6), middle, part, "small", skin.dim, "center")
                right -= px(12) + px(4)
                continue
            wide = max(px(26), kit.measure("tiny")(part) + px(16))
            view.picture(right - wide, middle - px(12), kit.card(
                wide, px(24), 6, mix(skin.card, skin.text, 0.07), skin.card, mix(skin.card, skin.text, 0.2)))
            if part in ARROWS:
                view.picture(right - wide // 2, middle, kit.sign(ARROWS[part], 15, skin.text, ""), "center")
            else:
                view.text(right - wide // 2, middle, part, "tiny", anchor="center")
            right -= wide + px(4)

    def _section(self, view: View, left: int, y: int, room: int, title: str, rows: tuple) -> int:
        kit, skin, px, tall = self.kit, self.kit.skin, self.kit.px, self.kit.px(70)
        view.text(left, y + px(12), title, "label", skin.dim)
        y += px(32)
        view.picture(left, y, kit.card(room, tall * len(rows), 14, skin.card, skin.back, skin.line))
        for number, (label, note, control) in enumerate(rows):
            middle = y + tall // 2
            if number:
                view.canvas.create_line(left + px(20), y, left + room - px(20), y, fill=skin.line)
            view.text(left + px(20), middle - px(12), label)
            view.text(left + px(20), middle + px(13), note, "small", skin.dim)
            control(middle)
            y += tall
        return y + px(26)

    def _themes(self, view: View, left: int, y: int, room: int) -> int:
        """色は、できあがりの見本から選ぶ。"""
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        view.text(left, y + px(12), "見た目", "label", skin.dim)
        y += px(32)
        gap = px(16)
        wide, tall = (room - 2 * gap) // 3, px(132)
        for number, (value, label) in enumerate(THEMES):
            x, chosen = left + number * (wide + gap), self.app.config["theme"] == value

            def look(level: int, value=value, chosen=chosen):
                line = skin.accent if chosen else mix(skin.line, skin.text, 0.25 if level else 0)

                def paint(s):
                    s.round_rect(0, 0, wide, tall, px(14), skin.card, line, px(2) if chosen else max(1, kit.scale))
                    _draw_theme(s, kit.scale, px(10), px(10), wide - px(20), tall - px(52), value, skin.card)
                return kit.image(("theme", value, line), wide, tall, skin.back, paint)
            view.pressable(x, y, wide, tall, look, lambda value=value: self.app.change(theme=value), radius=14)
            middle = y + tall - px(22)
            view.text(x + px(16), middle, label, "label" if chosen else "small", skin.text if chosen else skin.dim)
            if chosen:
                view.picture(x + wide - px(14), middle, kit.sign("check", 18, skin.accent, "", 2.4), "e")
        return y + tall + px(26)

    def _choose_output(self) -> None:
        self.app.choose_output(self.main.window)


# --- 絵 ---

def _window(s, k: float, x, y, width, height, skin) -> None:
    """小さな窓の絵。"""
    paper, line = mix(skin.card, skin.text, 0.1), mix(skin.card, skin.text, 0.26)
    s.round_rect(x, y, width, height, 7 * k, paper, line, 1.2 * k)
    for number in range(3):
        s.circle(x + (11 + 8 * number) * k, y + 10 * k, 2.1 * k, line)


def _bar(s, k: float, x, y, width, color, height=6) -> None:
    s.round_rect(x, y, width, height * k, height / 2 * k, color)


def _draw_click(s, k: float, skin) -> None:
    soft = mix(skin.card, skin.text, 0.26)
    _window(s, k, 34 * k, 6 * k, 152 * k, 104 * k, skin)
    _bar(s, k, 50 * k, 32 * k, 74 * k, soft)
    _bar(s, k, 50 * k, 46 * k, 112 * k, soft)
    s.round_rect(50 * k, 66 * k, 62 * k, 26 * k, 6 * k, (skin.accent, skin.accent_end))
    pointer = Shape().svg("M0 0 L0 20 L5 15.6 L8.4 23 L12 21.4 L8.6 14.2 L15 13.6 Z", 98 * k, 78 * k, k * 1.15)
    s.stroke(pointer, skin.card, 4 * k)
    s.fill(pointer, skin.text)


def _draw_steps(s, k: float, skin) -> None:
    soft = mix(skin.card, skin.text, 0.26)
    for number in range(3):
        y = (8 + 36 * number) * k
        s.round_rect(24 * k, y, 172 * k, 30 * k, 7 * k, mix(skin.card, skin.text, 0.1))
        s.round_rect(30 * k, y + 5 * k, 34 * k, 20 * k, 3 * k, mix(skin.card, skin.text, 0.22))
        s.round_rect((38 + 4 * number) * k, y + 9 * k, 16 * k, 10 * k, 2.5 * k, None, picture.RED, 2 * k)
        s.circle(82 * k, y + 15 * k, 8 * k, picture.RED)
        s.text(82 * k, y + 15 * k, str(number + 1), Font(FAMILIES, 10 * k, True), "#ffffff", "c")
        _bar(s, k, 98 * k, y + 12 * k, (82 - 14 * number) * k, soft)


def _draw_file(s, k: float, skin) -> None:
    soft = mix(skin.card, skin.text, 0.26)
    for x, y, name in ((44, 20, "globe"), (112, 8, "document")):
        s.round_rect(x * k, y * k, 72 * k, 92 * k, 8 * k, mix(skin.card, skin.text, 0.1 if x > 50 else 0.05), soft, 1.2 * k)
        if x > 50:
            for number, wide in enumerate((44, 52, 34)):
                _bar(s, k, (x + 10) * k, (y + 42 + 14 * number) * k, wide * k, soft)
        icon(s, name, (x + 9) * k, (y + 9) * k, 24 * k, skin.accent if x > 50 else skin.dim, 1.8)
    s.circle(176 * k, 88 * k, 14 * k, skin.card)
    s.circle(176 * k, 88 * k, 12 * k, skin.ok)
    icon(s, "check", 167 * k, 79 * k, 18 * k, skin.card, 3)


def _draw_theme(s, k: float, x, y, width, height, theme: str, around: str) -> None:
    """その色で開いた窓の見本。Windows に合わせるときは、半分ずつ。"""
    halves = {"dark": ((NIGHT, 0, 1),), "light": ((DAY, 0, 1),), "auto": ((NIGHT, 0, 0.5), (DAY, 0.5, 0.5))}[theme]
    for skin, begin, part in halves:
        s.clip(Shape().round_rect(x + width * begin, y, width * part, height, 0))
        s.round_rect(x, y, width, height, 0, skin.back)
        s.round_rect(x, y, width * 0.28, height, 0, skin.side)
        for number in range(3):
            s.round_rect(x + 8 * k, y + (10 + 17 * number) * k, width * 0.28 - 16 * k, 11 * k, 3 * k,
                         mix(skin.side, skin.accent if number == 0 else skin.text, 0.35 if number == 0 else 0.12))
        s.round_rect(x + width * 0.28 + 12 * k, y + 12 * k, width * 0.72 - 24 * k, height - 24 * k, 4 * k, skin.card, skin.line, k)
        s.round_rect(x + width * 0.42, y + height * 0.42, width * 0.3, 14 * k, 3 * k, None, picture.RED, 1.8 * k)
    s.clip(None)
    s.corners(x, y, width, height, 7 * k, around)
    s.round_rect(x, y, width, height, 7 * k, None, mix(around, "#808893", 0.35), k)       # 地の色と近くても、端が分かるように
