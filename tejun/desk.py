"""1件を直す画面。左に手順の並び、右に選んだ手順を、書き出したときと同じ順（文・補足・画面）で見せる。

変えた内容は、その場で保存する。
"""

import copy
import tkinter as tk
from pathlib import Path

from . import picture
from .draw import Font, Image, Surface, icon, mix
from .guide import new_name
from .home import day_name
from .kit import Hint, Item, Menu, View
from .sheet import ExportSheet
from .style import FAMILIES

TOP, RAIL, FOOT = 64, 316, 64    # 上の段の高さ、左の並びの幅、その下の段の高さ
ROW, SHOT = 70, (86, 56)         # 1手順の高さと、小さな絵の大きさ
# 道具。後ろは使い方で、場所が足りなければ、短いほうにする
TOOLS = (("mask", "塗りつぶす", ("見せたくない所をなぞって囲む。塗った所は押すと消える", "見せたくない所をなぞって囲む", "なぞって囲む")),
         ("frame", "枠を引き直す", ("押す所をなぞって囲む", "なぞって囲む")),
         ("crop", "切り抜く", ("残す所をなぞって囲む", "なぞって囲む")))


def problem_of(step: dict) -> str:
    """確かめてほしいこと。secret は、パスワードが写っているかもしれない。name は、押した物の名前を読み切れなかった。"""
    return "secret" if step["unsure"] else "name" if step["read"] and step["read"] == step["text"] else ""


class Desk:
    """at は選んでいる手順。-1 なら「はじめに」。"""

    def __init__(self, main):
        self.main, self.app, self.kit = main, main.app, main.kit
        kit, px = self.kit, self.kit.px
        self.frame = tk.Frame(main.window, bd=0)
        self.top = View(kit, self.frame, "side", self._build_top)
        self.top.canvas.configure(height=px(TOP))
        self.top.canvas.pack(side="top", fill="x")
        self.rail = tk.Frame(self.frame, bd=0, width=px(RAIL))
        self.rail.pack(side="left", fill="y")
        self.rail.pack_propagate(False)
        self.foot = View(kit, self.rail, "side", self._build_foot)
        self.foot.canvas.configure(height=px(FOOT))
        self.foot.canvas.pack(side="bottom", fill="x")
        self.list = View(kit, self.rail, "side", self._build_list)
        self.list.canvas.pack(side="top", fill="both", expand=True)
        self.stage = self.board = View(kit, self.frame, "back", self._build_stage)
        self.stage.canvas.pack(side="left", fill="both", expand=True)
        self.views = self.list, self.stage

        self.guide, self.at, self.sheet = None, 0, None
        self.title = tk.Entry(self.top.canvas, bd=0, highlightthickness=0, font=kit.fonts["name"])
        self.system = tk.Entry(self.stage.canvas, bd=0, highlightthickness=0, font=kit.fonts["body"])
        self.words, self.note, self.goal = (
            tk.Text(self.stage.canvas, wrap="char", bd=0, highlightthickness=0, font=kit.fonts[font], spacing2=px(3),
                    spacing3=px(3), undo=True, padx=0, pady=0, height=1) for font in ("head", "body", "body"))
        for widget, text, font in ((self.title, "題を書く", "name"), (self.words, "手順の文を書く", "head"),
                                   (self.goal, "例：出張から戻ったら、その日のうちに申請できるようになる", "body"),
                                   (self.note, "注意することや、うまくいかないときのこと", "body"),
                                   (self.system, "例：Windows 11、経費ナビ 3.2", "body")):
            Hint(kit, widget, text, font)
        self.fields = {self.title: ("title", False), self.goal: ("goal", False), self.system: ("system", False),
                       self.words: ("text", True), self.note: ("note", True)}
        self.filling, self.typing, self.saving = False, None, None    # 書き換え中の欄（控えを1度だけ取るため）
        self.noting = False                  # 補足を書き始めた
        for widget in self.fields:
            widget.bind("<KeyRelease>", lambda event, widget=widget: self._typed(widget), "+")
            widget.bind("<<Paste>>", lambda event, widget=widget: widget.after(1, self._typed, widget), "+")
            widget.bind("<FocusOut>", lambda event, widget=widget: self._left(widget), "+")
        for widget in (self.title, self.system):
            widget.bind("<Return>", lambda event: self.stage.canvas.focus_set())

        self.tool, self.from_, self.rubber = "", None, None
        self.zoom, self.origin, self.port = 1.0, (0, 0), (0, 0, 0, 0)      # port は、画像を見せる所 (左, 上, 右, 下)
        self.near, self.pan, self.pulled = False, (0, 0), None             # 等倍で見ているか、その左上、つかんだ所
        self.image: tuple | None = None      # (ファイル, 開いた画像)
        self.drawn: tuple | None = None      # (何をどう描いたか, 描いた画面の絵)。文を打つたびに描き直さないため
        self.rows: list = []                 # 並びの、手順ごとの上端
        self.dress_row: list = []            # 並びの、行の地の色が変わったときに呼ぶもの
        self.lifted: tuple | None = None     # つかんでいる手順の、(上端からつかんだ所まで, 上端, 入れる所)
        stage = self.stage.canvas
        stage.bind("<Button-1>", self._begin_drag, "+")
        stage.bind("<B1-Motion>", self._drag, "+")
        stage.bind("<ButtonRelease-1>", self._end_drag, "+")
        stage.bind("<Motion>", self._cursor, "+")
        stage.bind("<Double-Button-1>", self._double, "+")
        stage.bind("<Triple-Button-1>", self._press_again, "+")     # 等倍にして、すぐつかんだとき。2度押しとは数えない
        for view in self.views:
            for name, by in (("Up", -1), ("Down", 1)):
                view.canvas.bind(f"<{name}>", lambda event, by=by: self.select(self.at + by))
                view.canvas.bind(f"<Alt-{name}>", lambda event, by=by: self.move(self.at, by))
            view.canvas.bind("<Delete>", lambda event: self.remove(self.at))
            view.canvas.bind("<Control-v>", lambda event: self._paste())

    def shortcuts(self) -> dict:
        return {"<Control-z>": lambda event: self.undo(event, "undo"), "<Control-y>": lambda event: self.undo(event, "redo"),
                "<Control-e>": lambda event: self.export(), "<F2>": lambda event: self._rename(),
                "<Control-s>": lambda event: self.stage.notice("直したところは、いつも自動で保存しています")}

    # --- 開く・閉じる ---

    def open(self, guide, at: int = 0) -> None:
        self.guide, self.at, self.tool, self.image = guide, max(-1, min(at, len(guide.steps) - 1)), "", None
        self.near = self.noting = False
        self.list.canvas.yview_moveto(0)
        self._fill()

    def close(self) -> None:
        self.stop_typing()
        guide, self.guide, self.image, self.drawn = self.guide, None, None, None
        if guide and not guide.steps and not guide.goal:
            self.app.library.remove(guide)       # 何も撮らずに終えた記録は残さない
        elif guide:
            guide.clean()

    def dress(self) -> None:
        skin = self.kit.skin
        for frame in (self.frame, self.rail):
            frame.configure(bg=skin.side)
        for widget in self.fields:
            widget.configure(fg=skin.text, insertbackground=skin.text, insertwidth=max(1, self.kit.px(1.5)),
                             selectbackground=skin.accent, selectforeground=skin.on_accent)

    def refresh(self) -> None:
        """中身を変えたときは、必ずここを通る。前の変更についてのお知らせ（元に戻す、など）は、もう合わないので消す。"""
        self.stage.end_notice()
        for view in (self.top, self.list, self.foot, self.stage):
            view.redraw()
        if self.guide and self.at >= 0:
            self._show_row()

    def wheel(self, view: View, turns: float, across: bool) -> None:
        if view is self.stage and self.near:
            step = turns * self.kit.px(80)
            self._pan_to(self.pan[0] + step * across, self.pan[1] + step * (not across))
        else:
            view.scroll(turns * 74)

    def escape(self) -> None:
        if self.list.cancel():
            return
        if self.tool:
            self.tool, self.from_ = "", None
            self.stage.redraw()
        elif self.stage.canvas.focus_get() in self.fields:
            self.stage.canvas.focus_set()
        elif self.near:
            self._look_near(False)

    # --- 上の段 ---

    def _build_top(self, view: View, width: int) -> int:
        skin, px, middle, guide = self.kit.skin, self.kit.px, self.kit.px(TOP) // 2, self.guide
        if not guide:
            return px(TOP)
        view.sign_button(px(14), middle, "back", self.main.leave, "手順書の一覧へ戻る", size=36)
        x = width - px(20)
        x -= view.button(x, middle, "書き出す", self.export, "export", "primary", right=True, tip="書き出す\tCtrl+E") + px(12)
        for sign, past, tip in (("redo", guide.future, "やり直す\tCtrl+Y"), ("undo", guide.past, "元に戻す\tCtrl+Z")):
            x -= px(36)
            view.sign_button(x, middle, sign, lambda sign=sign: self.undo(None, sign), tip, size=34, on=bool(past))
        state = "書き出し済み" if guide.exported and guide.exported.get("of") == guide.stamp() else "自動で保存しています"
        view.entry(px(52), px(24), min(px(560), x - px(70)), self.title, "name", quiet=True)
        view.text(px(64), px(50), f"{len(guide.steps)} 手順　・　{day_name(guide.made, True)} に記録　・　{state}", "tiny", skin.dim)
        view.canvas.create_line(0, px(TOP) - 1, width, px(TOP) - 1, fill=mix(skin.side, skin.line, 0.6))
        return px(TOP)

    def _rename(self) -> None:
        self.title.focus_set()
        self.title.selection_range(0, "end")

    # --- 左の並び ---

    def _build_list(self, view: View, width: int) -> int:
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        if not self.guide:
            return 0
        room, y = width - px(20), px(10)
        self._cover_row(view, y, room)
        y += px(ROW) + px(12)
        waiting = [number for number, step in enumerate(self.guide.steps) if problem_of(step)]
        view.text(px(20), y + px(10), f"手順 {len(self.guide.steps)}", "label", skin.dim)
        if waiting:
            label = f"確かめる所 {len(waiting)}"
            wide = kit.measure("tiny")(label) + px(20)
            after = next((number for number in waiting if number > self.at), waiting[0])
            view.pressable(px(10) + room - wide, y - px(2), wide, px(24), lambda level: kit.card(
                wide, px(24), 12, mix(skin.side, skin.amber, 0.32 if level else 0.2), skin.side),
                lambda: self.select(after), tip="次の、確かめる手順へ")
            view.text(px(10) + room - wide // 2, y + px(10), label, "tiny", skin.warn, "center")
        y += px(28)
        self.rows, self.dress_row = [], []
        for number, step in enumerate(self.guide.steps):
            self.rows.append(y)
            self._step_row(view, number, step, y, room)
            y += px(ROW) + px(4)
        if not self.guide.steps:
            y = view.paragraph(px(20), y + px(6), "まだ手順がありません。下の「手順を足す」から、記録を続けられます。",
                               width - px(40), "small", skin.dim)
        return y + px(8)

    def _row_look(self, room: int, chosen: bool):
        kit, skin = self.kit, self.kit.skin

        def look(level: int):
            if chosen:
                return kit.card(room, kit.px(ROW), 11, mix(skin.side, skin.accent, 0.17), skin.side, mix(skin.side, skin.accent, 0.6))
            return kit.card(room, kit.px(ROW), 11, mix(skin.side, skin.text, 0.06), skin.side) if level else None
        return look

    def _cover_row(self, view: View, y: int, room: int) -> None:
        kit, skin, px, chosen = self.kit, self.kit.skin, self.kit.px, self.at < 0
        view.pressable(px(10), y, room, px(ROW), self._row_look(room, chosen), lambda: self.select(-1), radius=11)
        wide, tall = map(px, SHOT)
        x, middle = px(18), y + px(ROW) // 2
        view.picture(x, middle - tall // 2, kit.card(wide, tall, 6, mix(skin.side, skin.text, 0.08), ""))
        view.picture(x + wide // 2, middle, kit.sign("flag", 24, skin.accent if chosen else skin.dim, ""), "center")
        left = x + wide + px(12)
        view.text(left, middle - px(11), "はじめに", "label")
        goal = " ".join(self.guide.goal.split())
        view.text(left, middle + px(11), kit.fit(goal or "できるようになることを書く", "small", room - left), "small",
                  skin.dim if goal else skin.faint)

    def _step_row(self, view: View, number: int, step: dict, y: int, room: int) -> None:
        kit, skin, px, tag, chosen = self.kit, self.kit.skin, self.kit.px, f"row{number}", number == self.at
        look = self._row_look(room, chosen)
        row = view.pressable(px(10), y, room, px(ROW), look, lambda: self.select(number), (tag,), radius=11,
                             menu=lambda x, top: self._step_menu(number, x, top),
                             drag=lambda how, x, top: self._carry(number, how, top))
        back = mix(skin.side, skin.accent, 0.17) if chosen else skin.side
        wide, tall = map(px, SHOT)
        x, middle, fitted = px(18), y + px(ROW) // 2, []      # fitted は、行の地の色に合わせて描き直す絵

        def fit(left: int, top: int, draw) -> None:
            """draw(地の色) は絵を返す。"""
            fitted.append((view.picture(left, top, draw(back), tags=(tag,)), draw))

        def dress(color: str) -> None:
            for item, draw in fitted:
                view.kept.add(image := draw(color))
                view.canvas.itemconfigure(item, image=image)
        self.dress_row.append(dress)
        if step["image"]:
            view.picture(x, middle - tall // 2, kit.card(wide, tall, 0, mix(skin.side, skin.text, 0.08), ""), tags=(tag,))
            self.main.thumbs.put(view, x, middle - tall // 2, wide, tall, self.guide, step, True, (tag,))
            fit(x, middle - tall // 2, lambda color: self._rim(wide, tall, color))
        else:
            view.picture(x, middle - tall // 2, kit.card(wide, tall, 6, mix(skin.side, skin.text, 0.08), ""), tags=(tag,))
            view.picture(x + wide // 2, middle, kit.sign("words", 24, skin.dim, ""), "center", (tag,))
        fit(x - px(5), middle - tall // 2 - px(5), lambda color: self._number(number + 1, chosen, color))
        left, problem = x + wide + px(12), problem_of(step)
        lines = kit.lines(" ".join(step["text"].split()) or "（文がありません）", "small", room - left + px(2))
        most = 2 if problem else 3
        if len(lines) > most:
            lines = (*lines[:most - 1], kit.fit(lines[most - 1] + "……", "small", room - left))
        high, warn = px(20), px(18) if problem else 0
        top = middle - (high * len(lines) + warn) // 2
        for at, line in enumerate(lines):
            view.text(left, top + high * at + high // 2, line, "small", skin.text if step["text"] else skin.faint, tags=(tag,))
        if problem:
            view.text(left, top + high * len(lines) + warn // 2 + px(1), {
                "secret": "塗り残しがないか確かめる", "name": "文を確かめる"}[problem], "tiny", skin.warn, tags=(tag,))
        if step["hidden"] or step["masks"]:
            side = px(20)
            fit(x + wide - side + px(4), middle + tall // 2 - side + px(4), self._lock)
        show, own = row.paint, f"tools{number}"

        def paint(level: int) -> None:
            show(level)
            dress(mix(skin.side, skin.text, 0.06) if level and not chosen else back)
            if level and not view.canvas.find_withtag(own):      # 指されるまで作らない。長い手順書で、待たせないため
                self._row_tools(view, row, number, y, room, (own, tag), chosen)
            view.canvas.itemconfigure(own, state="normal" if level else "hidden")
        row.paint = paint

    def _rim(self, wide: int, tall: int, back: str):
        """小さな絵の角を、行の地の色で丸く隠す。"""
        kit, skin = self.kit, self.kit.skin
        return kit.image(("rim", back), wide, tall, "", lambda s: (
            s.corners(0, 0, wide, tall, kit.px(6), back),
            s.round_rect(0, 0, wide, tall, kit.px(6), None, mix(skin.side, skin.text, 0.3), max(1, kit.scale))))

    def _lock(self, back: str):
        """塗った所がある、の印。"""
        kit, side = self.kit, self.kit.px(20)
        return kit.image(("lock", back), side, side, "", lambda s: (
            s.circle(side / 2, side / 2, side / 2, back), s.circle(side / 2, side / 2, side / 2 - kit.px(1.5), kit.skin.ok),
            icon(s, "lock", side * 0.2, side * 0.18, side * 0.6, back, 2.6)))

    def _number(self, number: int, chosen: bool, back: str):
        """小さな絵の角に付ける番号。選んでいる手順だけ、画面の番号と同じ赤にする。"""
        kit, skin, side = self.kit, self.kit.skin, self.kit.px(24)
        fill, ink = (picture.RED, "#ffffff") if chosen else (mix(skin.side, skin.text, 0.28), skin.text)

        def paint(s):
            s.circle(side / 2, side / 2, side / 2, back)
            s.circle(side / 2, side / 2, side / 2 - kit.px(2), fill)
            s.text(side / 2, side / 2, str(number), Font(FAMILIES, side * (0.46 if number < 100 else 0.36), True), ink, "c")
        return kit.image(("number", number, fill, back), side, side, "", paint)

    def _row_tools(self, view: View, row, number: int, y: int, room: int, tags: tuple, chosen: bool) -> None:
        """指したときだけ右の端に出す、ごみ箱と「…」。下の文は、だんだん薄くして隠す。"""
        px, skin = self.kit.px, self.kit.skin
        back = mix(skin.side, skin.accent, 0.17) if chosen else mix(skin.side, skin.text, 0.06)
        fade, width, height, x, middle = px(28), px(66), px(ROW) - 2 * px(2), px(10) + room - px(6), y + px(ROW) // 2
        view.picture(x - width - fade, y + px(2), self.kit.veil(fade + width, height, fade, back), tags=tags)
        view.sign_button(x - px(64), middle, "trash", lambda: self.remove(number), "消す\tDelete", back, 32, tags, parent=row)
        view.sign_button(x - px(32), middle, "more", lambda: self._step_menu(
            number, view.canvas.winfo_rootx() + x - px(32),
            view.canvas.winfo_rooty() + middle + px(20) - view.canvas.canvasy(0)), "", back, 32, tags, parent=row)

    def _carry(self, number: int, how: str, y: float) -> None:
        """並びの手順をつかんで、動かす。見えている所からは出さない。ほかの手順は、置く所を空けるようにずれる。"""
        canvas, px, skin = self.list.canvas, self.kit.px, self.kit.skin
        tag, high, wide, tall, blur = f"row{number}", px(ROW) + px(4), canvas.winfo_width() - px(20), px(ROW), px(12)
        if how == "begin":
            self.lifted = y - self.rows[number], self.rows[number], number
            fill, base = mix(skin.side, skin.text, 0.14) if skin.dark else skin.card, canvas.find_withtag(tag)[0]
            held = self.kit.image(("held", fill), wide + 2 * blur, tall + 2 * blur, "", lambda s: (
                s.shadow(blur, blur + px(3), wide, tall, px(11), blur, "#000000", 0.6 if skin.dark else 0.25),
                s.round_rect(blur, blur, wide, tall, px(11), fill, skin.accent, max(1, self.kit.scale))))
            self.list.kept.add(held)
            canvas.itemconfigure(base, image=held)
            canvas.move(base, -blur, -blur)
            self.dress_row[number](fill)
            canvas.tag_raise(tag)
            canvas.configure(cursor="fleur")
        elif how == "move":
            (grab, before, old), first = self.lifted, canvas.canvasy(0) + px(4)
            top = max(first, min(y - grab, first + self.list.room - tall - px(8)))
            canvas.move(tag, 0, top - before)
            to = max(0, min(len(self.rows) - 1, round((top - self.rows[0]) / high)))
            self.lifted = grab, top, to
            shift = lambda row, to: (to <= row < number) - (number < row <= to)
            for row in range(len(self.rows)):
                if row != number:
                    canvas.move(f"row{row}", 0, (shift(row, to) - shift(row, old)) * high)
        else:
            _, _, to = self.lifted
            self.lifted = None
            if how == "end" and to != number:
                self.stop_typing()
                self.at = self.guide.move(number, to)
                self._fill()
            self.refresh()

    def _build_foot(self, view: View, width: int) -> int:
        px, skin = self.kit.px, self.kit.skin
        view.canvas.create_line(0, 0, width, 0, fill=mix(skin.side, skin.line, 0.6))
        view.button(px(10), px(FOOT) // 2, "手順を足す", self._adding, "plus", width=width - px(20))
        return px(FOOT)

    def _adding(self) -> None:
        canvas, px, last = self.foot.canvas, self.kit.px, self.at == len(self.guide.steps) - 1
        items = [Item("続きを記録する" if last else "最後に、続きを記録する", self.more, "camera")]
        if not last:
            items.append(Item("いまの手順の後に、記録を足す" if self.at >= 0 else "最初に、記録を足す", self.insert, "camera"))
        items.append(Item("文だけの手順を足す", self.write, "words"))
        Menu(self.kit, canvas, canvas.winfo_rootx() + px(10), canvas.winfo_rooty() + px(6), items, up=True,
             width=canvas.winfo_width() - px(20))

    def _step_menu(self, number: int, x: int, y: int) -> None:
        self.select(number)
        step, last = self.guide.steps[number], number == len(self.guide.steps) - 1
        items = [Item("この後に、記録を足す", self.insert, "camera"), Item("この後に、文だけの手順を足す", self.write, "words"),
                 Item("写しを作る", self._twin, "copy"), None,
                 Item("画面を撮り直す" if step["image"] else "画面を撮る", self.retake, "camera"),
                 Item("画像ファイルを入れる", self._choose_picture, "folder"),
                 Item("コピーした画像を貼る", self._paste, "paste", "Ctrl+V"), None]
        items += [Item("上へ", lambda: self.move(number, -1), "up", "Alt+↑")] * (number > 0)
        items += [Item("下へ", lambda: self.move(number, 1), "down", "Alt+↓")] * (not last)
        items += [None] * (items[-1] is not None)
        Menu(self.kit, self.list.canvas, x, y, [*items, Item("消す", lambda: self.remove(number), "trash", "Delete", True)])

    # --- 手順を選ぶ・動かす・消す ---

    @property
    def step(self) -> dict | None:
        steps = self.guide.steps if self.guide else []
        return steps[self.at] if 0 <= self.at < len(steps) else None

    def select(self, at: int) -> str:
        if self.guide:
            self.stop_typing()
            at = max(-1, min(at, len(self.guide.steps) - 1))
            if at != self.at:
                self.at, self.noting, self.pan = at, False, (0, 0)
            if self.tool != "mask":
                self.tool = ""
            self._fill()
            self.refresh()
            self.stage.canvas.focus_set()
        return "break"

    def _show_row(self) -> None:
        if self.at < 0:
            self.list.scroll_to(0)
        elif self.at < len(self.rows):
            self.list.show(self.rows[self.at], self.kit.px(ROW))

    def move(self, at: int, by: int) -> str:
        if self.step and 0 <= at + by < len(self.guide.steps):
            self.stop_typing()
            self.at = self.guide.move(at, at + by)
            self._fill()
            self.refresh()
        return "break"

    def remove(self, at: int) -> str:
        if self.guide and 0 <= at < len(self.guide.steps):
            self.stop_typing()
            self.guide.remove(at)
            self.at = max(0, min(self.at - (at < self.at), len(self.guide.steps) - 1)) if self.guide.steps else -1
            self._fill()
            self.refresh()
            self.stage.notice("手順を1つ消しました", "trash", "元に戻す", lambda: self.undo(None, "undo"))
        return "break"

    def _twin(self) -> None:
        self.guide.put(self.at + 1, **copy.deepcopy(self.step))
        self.select(self.at + 1)

    def write(self) -> None:
        """文だけの手順を足して、すぐ書けるようにする。"""
        self.stop_typing()
        self.guide.put(self.at + 1, kind="words")
        self.select(self.at + 1)
        self.words.focus_set()

    # --- 記録 ---

    def more(self) -> None:
        self.stop_typing()
        self.app.record(self.guide)

    def insert(self) -> None:
        """選んでいる手順のすぐ後に、記録を足す。"""
        self.stop_typing()
        self.app.record(self.guide, after=self.at)

    def retake(self) -> None:
        """選んでいる手順の画面だけを撮り直す。"""
        self.stop_typing()
        self.app.record(self.guide, redo=self.at)

    # --- 画像を入れる ---

    def _choose_picture(self) -> None:
        from tkinter import filedialog
        name = filedialog.askopenfilename(parent=self.main.window, title="入れる画像", filetypes=[
            ("画像", "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff"), ("すべて", "*.*")])
        if name:
            self._take_in(Path(name))

    def _paste(self) -> str:
        """コピーした画像を、選んでいる手順の画像にする。"""
        if self.step:
            import tempfile
            from .win import copied_picture
            with tempfile.TemporaryDirectory(prefix="tejun-") as folder:
                path = copied_picture(Path(folder))
                if path:
                    self._take_in(path)
                else:
                    self.stage.notice("コピーした画像がありません", "alert")
        return "break"

    def _take_in(self, path: Path) -> None:
        name = f"{new_name()}.png"
        try:
            size = picture.bring(path, self.guide.folder / name)
        except OSError:
            self.stage.notice("この画像は開けません（PNG・JPEG・BMP などが使えます）", "alert")
            return
        self._change(image=name, size=size, scale=1.0, box=None, side="", crop=None, masks=[], hidden=0, unsure=False)
        self.stage.notice("画像を入れました", action="元に戻す", click=lambda: self.undo(None, "undo"))

    # --- 文 ---

    def _fill(self) -> None:
        """いま選んでいる手順の文を、欄に入れる。"""
        self.filling, step = True, self.step or {"text": "", "note": ""}
        for widget, text in ((self.title, self.guide.title), (self.system, self.guide.system)):
            widget.delete(0, "end")
            widget.insert(0, text)
        for widget, text in ((self.words, step["text"]), (self.note, step["note"]), (self.goal, self.guide.goal)):
            widget.delete("1.0", "end")
            widget.insert("1.0", text)
            widget.edit_reset()
        self.filling = False

    def _typed(self, widget) -> None:
        """打つたびに反映する。元に戻す控えは、その欄に入って最初に変えたときの1度だけ。"""
        name, of_step = self.fields[widget]
        value = widget.get() if isinstance(widget, tk.Entry) else widget.get("1.0", "end-1c")
        target = self.step if of_step else self.guide
        if self.filling or target is None:
            return
        old = target[name] if of_step else getattr(target, name)
        if value == old:
            return
        if self.typing is not widget:
            self.stop_typing()
            self.stage.end_notice()
            self.guide.mark()
            self.typing = widget
        if of_step:
            target[name] = value
        else:
            setattr(target, name, value)
        if self.saving:
            self.frame.after_cancel(self.saving)
        self.saving = self.frame.after(1200, self._save)
        if name in ("text", "goal"):
            self.list.soon(250)
        if isinstance(widget, tk.Text) or name == "title" and self.at < 0:
            self.stage.soon()
        self.top.soon(250)

    def _save(self) -> None:
        self.saving = None
        if self.guide:
            self.guide.save()

    def stop_typing(self) -> None:
        if self.saving:
            self.frame.after_cancel(self.saving)
            self.saving = None
        if self.typing:
            self.typing = None
            self._save()

    def _left(self, widget) -> None:
        self.stop_typing()
        if widget is self.note and self.noting:
            self.noting = False
            self.stage.soon()

    def undo(self, event, name: str) -> str | None:
        """文や補足を書いている間の Ctrl+Z は、その欄の中だけに効く。1行の欄には、その仕組みが無い。"""
        if not self.guide or event and event.widget in self.fields and isinstance(event.widget, tk.Text):
            return None
        self.stop_typing()
        if getattr(self.guide, name)():
            self.at = max(-1, min(self.at, len(self.guide.steps) - 1))
            self._fill()
            self.refresh()
        return "break"

    # --- 「はじめに」 ---

    def _build_cover(self, view: View, width: int) -> int:
        kit, skin, px, guide = self.kit, self.kit.skin, self.kit.px, self.guide
        left, y = px(44), px(34)
        room = min(width - 2 * left, px(820))
        top = y
        y = view.paragraph(left, y, guide.title or "（題がありません）", room, "title", None if guide.title else skin.faint, 1.5)
        view.spot(left, top, room, y - top, self._rename, tip="題を直す\tF2")
        y += px(18)
        view.text(left, y + px(10), "この手順書で、できるようになること", "label", skin.dim)
        y += px(28)
        y += view.area(left, y, room, self.goal, rows=2) + px(20)
        half = (room - px(20)) // 2
        view.text(left, y + px(10), "確かめた環境", "label", skin.dim)
        view.text(left + half + px(20), y + px(10), "記録した日", "label", skin.dim)
        y += px(28) + px(18)
        view.entry(left, y, half, self.system)
        view.text(left + half + px(20), y, day_name(guide.made, True))
        y += px(18) + px(30)
        view.text(left, y + px(10), "手順の一覧", "label", skin.dim)
        y += px(30)
        if not guide.steps:
            return view.paragraph(left, y, "まだ手順がありません。", room, "small", skin.dim) + px(30)
        high = px(34)
        view.picture(left, y, kit.card(room, high * len(guide.steps) + px(16), 12, mix(skin.back, skin.text, 0.035), skin.back,
                                       skin.line))
        for number, step in enumerate(guide.steps):
            row = y + px(8) + high * number
            view.pressable(left + px(6), row, room - px(12), high, lambda level: kit.card(
                room - px(12), high, 8, mix(skin.back, skin.text, 0.1), "") if level else None,
                lambda number=number: self.select(number), radius=8)
            view.text(left + px(38), row + high // 2, str(number + 1), "label", skin.dim, "e")
            view.text(left + px(52), row + high // 2, kit.fit(
                " ".join(step["text"].split()) or "（文がありません）", "small", room - px(80)), "small")
        return y + high * len(guide.steps) + px(16) + px(36)

    # --- 選んだ手順 ---

    def _build_stage(self, view: View, width: int) -> int:
        kit, skin, px, step = self.kit, self.kit.skin, self.kit.px, self.step
        self.rubber, self.port = None, (0, 0, 0, 0)
        if not self.guide:
            return 1
        if not step:
            return self._build_cover(view, width)
        room, tight = view.room, view.room < px(600)
        left, y = px(28), px(12 if tight else 22)
        inner, side = width - 2 * left, px(36)
        field = left + side + px(4)
        wide = inner - (field - left) - px(40)
        # 文
        high = view.area(field, y, wide, self.words, "head", quiet=True, most=4)
        line = kit.fonts["head"].metrics("linespace") + px(3)
        view.picture(left, y + px(8) + (line - side) // 2, kit.badge(self.at + 1, 36, picture.RED, "#ffffff", skin.back))
        view.sign_button(width - left - px(34), y + px(8) + line // 2, "more", lambda: self._step_menu(
            self.at, view.canvas.winfo_rootx() + width - left - px(34), view.canvas.winfo_rooty() + y + px(46)),
            "この手順にできること", size=34)
        y += high + px(2)
        # 補足
        if step["note"] or self.noting:
            high = view.area(field, y, wide, self.note, fill=mix(skin.back, skin.amber, 0.13), most=5)
            view.picture(field + px(4), y + px(9), kit.card(px(3), high - px(18), 1.5, skin.amber, ""))
            y += high + px(6)
        else:
            view.button(field, y + px(14), "補足を足す", self._begin_note, "plus", "ghost", size="small")
            y += px(32)
        if problem := problem_of(step):
            y = self._ask(view, left, y + px(6), inner, problem) + px(4 if tight else 0)
        y += px(4 if tight else 12)
        if not step["image"]:
            return self._build_bare(view, left, y, inner, room)
        y = self._build_tools(view, left, y, inner, step) + px(12)
        try:
            image = self._open_image(step)
        except OSError:
            view.text(width // 2, y + px(60), "画像を開けません", "body", skin.warn, "center")
            return y + px(120)
        return self._build_picture(view, left, y, inner, max(px(220), room - y - px(16 if tight else 26)), image, step)

    def _begin_note(self) -> None:
        self.noting = True
        self.stage.redraw()
        self.note.focus_set()

    def _ask(self, view: View, left: int, y: int, inner: int, problem: str) -> int:
        """確かめてほしいことを、その場で済ませられる帯。"""
        kit, skin, px, high = self.kit, self.kit.skin, self.kit.px, self.kit.px(48)
        fill = mix(skin.back, skin.amber, 0.16)
        view.picture(left, y, kit.card(inner, high, 11, fill, skin.back, mix(skin.back, skin.amber, 0.5)))
        middle, x = y + high // 2, left + inner - px(8)
        view.picture(left + px(14), middle, kit.sign("alert", 20, skin.warn, "", 1.9), "w")
        if problem == "secret":
            text = "パスワードなどが写っていないか、確かめてください"
            x -= view.button(x, middle, "写っていない", lambda: self._sure(unsure=False), back=fill, right=True, size="small") + px(6)
            x -= view.button(x, middle, "塗りつぶす", lambda: self._use("mask"), "mask", back=fill, right=True, size="small")
        else:
            text = "押した物の名前を、読み切れませんでした。文を確かめてください"
            x -= view.button(x, middle, "これでよい", lambda: self._sure(read=""), "check", back=fill, right=True, size="small")
        view.text(left + px(44), middle, kit.fit(text, "small", x - left - px(56)), "small")
        return y + high

    def _sure(self, **values) -> None:
        """確かめたので、注意を消す。残りがあれば、次へ進む。"""
        self._change(**values)
        steps = self.guide.steps
        rest = [number for number, step in enumerate(steps) if problem_of(step)]
        if rest:
            self.select(next((number for number in rest if number > self.at), rest[0]))
        else:
            self.refresh()
            self.stage.notice("確かめる所は、もうありません")

    def _build_bare(self, view: View, left: int, y: int, inner: int, room: int) -> int:
        """画像の無い手順。"""
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        high = min(max(px(200), room - y - px(26)), px(300))
        fill = mix(skin.back, skin.text, 0.03)
        view.picture(left, y, kit.card(inner, high, 14, fill, skin.back, skin.line))
        middle, x = y + high // 2, left + inner // 2
        view.picture(x, middle - px(52), kit.sign("words", 36, skin.faint, ""), "center")
        view.text(x, middle - px(14), "文だけの手順です。画像が要るときは、ここから足せます", "small", skin.dim, "center")
        labels = (("画面を撮る", self.retake, "camera"), ("画像ファイルを入れる", self._choose_picture, "folder"))
        widths = [kit.measure("label")(label) + px(58) for label, _, _ in labels]
        x -= (sum(widths) + px(10)) // 2
        for (label, click, sign), wide in zip(labels, widths):
            x += view.button(x, middle + px(30), label, click, sign, back=fill, width=wide) + px(10)
        return y + high + px(20)

    def _build_tools(self, view: View, left: int, y: int, inner: int, step: dict) -> int:
        """画像の道具。使っている間は、右側をその道具の説明と、できることに替える。"""
        kit, skin, px, high = self.kit, self.kit.skin, self.kit.px, self.kit.px(36)
        middle, x, gap = y + high // 2, left, px(3)
        widths = [kit.measure("label")(label) + px(48) for _, label, _ in TOOLS]
        view.picture(left, y, kit.card(sum(widths) + 2 * gap, high, 10, mix(skin.back, skin.text, 0.07), skin.back))
        x += gap
        for (name, label, _), wide in zip(TOOLS, widths):
            self._tool(view, x, middle, wide, high - 2 * gap, name, label)
            x += wide
        end, x = left + inner, x + px(16)
        if self.tool:
            for label, click, sign in self._options(step):
                end -= view.button(end, middle, label, click, sign, right=True, size="small") + px(8)
            notes = next(notes for name, _, notes in TOOLS if name == self.tool)
            note = next((note for note in notes if kit.measure("small")(note) <= end - x - px(4)), "")
            view.text(x, middle, note, "small", skin.accent)
            return y + high
        end -= view.button(end, middle, "撮り直す", self.retake, "camera", "ghost", right=True, size="small",
                           tip="この手順の画面だけを、撮り直す") + px(4)
        if self.near or self._whole_zoom(inner, step) < 0.95:
            view.button(end, middle, "全体を見る" if self.near else "等倍で見る", lambda: self._look_near(not self.near),
                        "whole" if self.near else "zoom", "ghost", right=True, size="small")
        return y + high

    def _tool(self, view: View, x: int, middle: int, wide: int, high: int, name: str, label: str) -> None:
        """押すと使える状態になり、もう1度押すとやめる。"""
        kit, skin, px, on = self.kit, self.kit.skin, self.kit.px, self.tool == name
        around = mix(skin.back, skin.text, 0.07)
        ink = skin.on_accent if on else skin.text

        def look(level: int):
            fill = skin.accent if on else mix(around, skin.text, (0, 0.1, 0.06)[level])

            def paint(s):
                s.round_rect(0, 0, wide, high, px(8), fill)
                icon(s, name, px(12), (high - px(18)) / 2, px(18), ink, 1.9)
            return kit.image(("tool", name, fill, ink), wide, high, around, paint)
        view.pressable(x, middle - high // 2, wide, high, look, lambda: self._use("" if on else name), radius=8)
        view.text(x + px(36), middle, label, "label", ink)

    def _use(self, name: str) -> None:
        self.tool = name
        self.stage.redraw()

    def _options(self, step: dict) -> list:
        """使っている道具で、押すだけでできること。"""
        if self.tool == "mask" and step["masks"]:
            return [("全部消す", lambda: self._change(masks=[]), "undo")]
        if self.tool == "frame" and step["box"]:
            return [("枠を無くす", lambda: self._change(box=None), "close")]
        if self.tool == "crop":
            found = [("全体に戻す", lambda: self._change(crop=None), "undo")] if step["crop"] else []
            return found + ([("枠のまわりだけ", self._crop_near, "near")] if step["box"] else [])
        return []

    def _crop_near(self) -> None:
        shown = picture.close_up({**self.step, "crop": None}, 1.6)["crop"]
        self.tool = ""
        self._reframe(crop=[round(value) for value in shown])

    # --- 画面の絵 ---

    def _open_image(self, step: dict) -> Image:
        """開いたままの画像は1つだけ。"""
        if not self.image or self.image[0] != step["image"]:
            self.image = None
            self.image = step["image"], Image(self.guide.picture(step))
        return self.image[1]

    def _whole_zoom(self, inner: int, step: dict, high: int = 0) -> float:
        """全体が入る倍率。小さな窓は、実物より少し大きいところまでにする。"""
        _, _, wide, tall = picture.view_of(step)
        return min(inner / wide, (high or self.kit.px(560)) / tall, 1.5 * self.kit.scale / step["scale"])

    def _build_picture(self, view: View, left: int, top: int, inner: int, high: int, image: Image, step: dict) -> int:
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        _, _, wide, tall = picture.view_of(step)
        fit = self._whole_zoom(inner, step, high)
        self.near = self.near and fit < 1
        self.zoom = 1.0 if self.near else fit
        whole = max(1, round(wide * self.zoom)), max(1, round(tall * self.zoom))
        shown = min(inner, whole[0]), min(high, whole[1])
        x, y = left + (inner - shown[0]) // 2, top + (high - shown[1]) // 2 if self.near or shown[1] > high * 0.8 else top
        self.pan = tuple(max(0, min(round(at), all_ - part)) for at, all_, part in zip(self.pan, whole, shown))
        self.origin, self.port = (x - self.pan[0], y - self.pan[1]), (x, y, x + shown[0], y + shown[1])
        blur = px(16)
        view.canvas.tag_lower(view.picture(x - blur, y - blur, kit.image(
            ("shadow",), shown[0] + 2 * blur, shown[1] + 2 * blur, skin.back, lambda s: s.shadow(
                blur, blur + px(5), *shown, px(5), blur, "#000000", 0.5 if skin.dark else 0.2, (blur, blur, *shown)))))
        key = (str(self.guide.folder), self.at, shown, self.pan, self.zoom, self.tool == "mask" and skin.accent,
               *(str(step[name]) for name in ("image", "box", "side", "crop", "masks")))
        if not self.drawn or self.drawn[0] != key:
            self.drawn = key, kit.draw(*shown, "#ffffff", lambda s: (
                picture.paint(s, image, step, self.at + 1, -self.pan[0], -self.pan[1], self.zoom), self._outline(s, step)))
        view.picture(x, y, self.drawn[1])
        view.canvas.create_rectangle(x - 1, y - 1, x + shown[0], y + shown[1], outline=mix(skin.back, skin.text, 0.2))
        return top + high + px(10)

    def _outline(self, s: Surface, step: dict) -> None:
        """塗る道具を使っている間は、塗った所に印を付け、押すと消せることを示す。"""
        if self.tool != "mask":
            return
        side, size = self.kit.px(9), self.kit.px(12)
        for area in step["masks"]:
            x, y, wide, tall = self._place(area, inside=True)
            s.round_rect(x, y, wide, tall, 0, None, self.kit.skin.accent, self.kit.px(2))
            if wide > 3 * side and tall > 2 * side:
                s.circle(x + wide / 2, y + tall / 2, side, self.kit.skin.accent)
                icon(s, "close", x + wide / 2 - size / 2, y + tall / 2 - size / 2, size, self.kit.skin.on_accent, 2.6)

    def _place(self, area, inside: bool = False) -> tuple:
        """画像の中の範囲が、画面のどこに見えているか (左, 上, 幅, 高さ)。inside なら、見せている所の左上から。"""
        left, top, _, _ = picture.view_of(self.step)
        x, y, wide, tall = area
        ox, oy = (-self.pan[0], -self.pan[1]) if inside else self.origin
        return ox + (x - left) * self.zoom, oy + (y - top) * self.zoom, wide * self.zoom, tall * self.zoom

    def _look_near(self, near: bool) -> None:
        """等倍にする。赤い枠が、真ん中に来るようにする。"""
        self.near = near
        if near and (found := picture.marks(self.step)):
            (x, y, wide, tall), _, _ = found
            left, top, right, bottom = self.port
            self.pan = x + wide / 2 - (right - left) / 2, y + tall / 2 - (bottom - top) / 2
        else:
            self.pan = 0, 0
        self.stage.redraw()

    def _pan_to(self, x: float, y: float) -> None:
        before, self.pan = self.pan, (x, y)
        _, _, wide, tall = picture.view_of(self.step)
        left, top, right, bottom = self.port
        self.pan = (max(0, min(round(x), round(wide * self.zoom) - right + left)),
                    max(0, min(round(y), round(tall * self.zoom) - bottom + top)))
        if self.pan != before:
            self.stage.redraw()

    # --- 画像の上でのマウス ---

    def _spot_on_image(self, event, outside: bool = False) -> tuple | None:
        """押した所の、画像の中での位置。outside なら、外へ出ても、いちばん近い端とする。"""
        if not (self.step and self.step["image"] and self.port[2]):
            return None
        left, top, wide, tall = picture.view_of(self.step)
        x0, y0, x1, y1 = self.port
        at_x, at_y = event.x, self.stage.canvas.canvasy(event.y)
        slack = self.kit.px(14)
        if not outside and not (x0 - slack <= at_x < x1 + slack and y0 - slack <= at_y < y1 + slack):
            return None
        x, y = (min(max(at_x, x0), x1) - self.origin[0]) / self.zoom, (min(max(at_y, y0), y1) - self.origin[1]) / self.zoom
        return left + min(max(x, 0), wide), top + min(max(y, 0), tall)

    def _mask_at(self, at: tuple | None) -> int:
        """押した所の、塗りの番号。無ければ -1。"""
        found = [number for number, (x, y, wide, tall) in enumerate(self.step["masks"])
                 if at and x <= at[0] <= x + wide and y <= at[1] <= y + tall]
        return found[-1] if found else -1

    def _cursor(self, event) -> None:
        if self.stage.hot or not self.step:
            return
        at = self._spot_on_image(event)
        name = "" if not at else "fleur" if not self.tool and self.near else "" if not self.tool else \
            "hand2" if self.tool == "mask" and self._mask_at(at) >= 0 else "crosshair"
        self.stage.canvas.configure(cursor=name)

    def _begin_drag(self, event) -> None:
        self.from_ = self.pulled = None
        if self.stage.held or self.stage.grabbed or not self.step:
            return
        if self.tool:
            self.from_ = self._spot_on_image(event)
        elif self.near and self._spot_on_image(event):
            self.pulled = event.x, event.y, *self.pan

    def _drag(self, event) -> None:
        if self.pulled:
            x, y, across, down = self.pulled
            self._pan_to(across + x - event.x, down + y - event.y)
        if not self.from_:
            return
        canvas = self.stage.canvas
        left, top, _, _ = picture.view_of(self.step)
        ends = []
        for x, y in (self.from_, self._spot_on_image(event, True)):
            ends += [self.origin[0] + (x - left) * self.zoom, self.origin[1] + (y - top) * self.zoom]
        if self.rubber:
            canvas.coords(self.rubber, *ends)
        else:
            self.rubber = canvas.create_rectangle(*ends, outline=self.kit.skin.accent, width=self.kit.px(2), dash=(5, 3))

    def _end_drag(self, event) -> None:
        begun, self.from_, self.pulled = self.from_, None, None
        if self.rubber:
            self.stage.canvas.delete(self.rubber)
            self.rubber = None
        if not begun or not self.step:
            return
        x, y = self._spot_on_image(event, True)
        left, right = sorted((round(begun[0]), round(x)))
        top, bottom = sorted((round(begun[1]), round(y)))
        if (right - left) * self.zoom < 6 or (bottom - top) * self.zoom < 6:       # なぞらずに押しただけ
            if self.tool == "mask" and (at := self._mask_at(begun)) >= 0:
                self._change(masks=[mask for number, mask in enumerate(self.step["masks"]) if number != at])
            return
        area, tool = [left, top, right - left, bottom - top], self.tool
        if tool == "mask":
            self._cover(area)
        else:
            self.tool = ""
            self._reframe(**{"box" if tool == "frame" else "crop": area})

    def _press_again(self, event) -> None:
        """続けて押した分。tkinter は、1回目と同じには扱わない。"""
        self.stage._pressed(event)
        self._begin_drag(event)

    def _double(self, event) -> None:
        """画像を2度押すと、等倍と全体を切り替える。ボタンや道具では、続けて2回押したことにする。"""
        self._press_again(event)
        if not self.tool and not self.stage.held and self.step and self._spot_on_image(event):
            self.pulled = None
            self._look_near(not self.near)

    def _cover(self, area: list) -> None:
        """塗る。ほかの手順の同じ所にも写っていそうなら、まとめて塗れるようにする。"""
        self._change(masks=[*self.step["masks"], area])
        others = self.guide.alike(self.step, area)
        if others:
            self.stage.notice(f"同じ大きさの画面が、ほかに {len(others)} 枚あります", "mask", "同じ所を塗る",
                              lambda: self._cover_all(area))

    def _cover_all(self, area: list) -> None:
        others = self.guide.alike(self.step, area)
        self.guide.hide_in(others, area)
        self.refresh()
        self.stage.notice(f"{len(others)} 枚を塗りました", action="元に戻す", click=lambda: self.undo(None, "undo"))

    def _reframe(self, **values) -> None:
        """枠か、見せる範囲を変えて、番号を置く側を決め直す。"""
        changed = {**self.step, **values}
        self.pan = 0, 0
        self._change(**values, side=picture.side_in(changed, self.guide.picture(self.step)) if changed["box"] else "")

    def _change(self, **values) -> None:
        self.stop_typing()
        self.guide.change(self.step, **values)
        self.refresh()

    # --- 書き出し ---

    def export(self) -> None:
        self.stop_typing()
        if not self.guide.steps:
            self.stage.notice("手順がまだありません", "alert")
            return
        if self.sheet and self.sheet.alive:
            return
        canvas, px = self.top.canvas, self.kit.px
        self.sheet = ExportSheet(self, canvas.winfo_rootx() + canvas.winfo_width() - px(20), canvas.winfo_rooty() + px(TOP) - px(6))
