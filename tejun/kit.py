"""窓の部品。tkinter の Canvas に、カード・ボタン・入力欄・メニューなどを描く。"""

import functools
import os
import tkinter as tk
import tkinter.font as tkfont
from collections import OrderedDict

from .draw import CENTER, Font, Path, Surface, icon, mix, png
from .style import FAMILIES, OPENERS, Skin, wrap

WINDOWS = os.name == "nt"
CACHE_PIXELS = 16_000_000        # とっておく絵の合計。1画素は4バイト
REST, POINTED, PRESSED = range(3)
TIP_MS, DRAG = 500, 6            # 説明を出すまでの長さと、つかんだとみなす動き
FONTS = (("title", 22, "bold"), ("head", 19, "bold"), ("name", 17, "bold"), ("strong", 15, "bold"),
         ("body", 15, "normal"), ("label", 13, "bold"), ("small", 13, "normal"), ("tiny", 12, "normal"))
# ボタンの大きさ。(高さ, 左右の余白, 文字, 絵の大きさ)
SIZES = {"big": (46, 22, "strong", 20), "normal": (36, 16, "label", 18), "small": (32, 12, "small", 17)}


class Kit:
    """拡大率・色・文字と、描いた絵の置き場。"""

    def __init__(self, root: tk.Misc, scale: float, skin: Skin):
        self.root, self.scale, self.skin = root, scale, skin
        # tkfont.families() には、日本語の Windows だと日本語名だけが載る。録音バーが見つけたものにそろえる
        family = Font(FAMILIES, 16).name
        self.fonts = {name: tkfont.Font(root, family=family, size=-self.px(size), weight=weight)
                      for name, size, weight in FONTS}
        # 文字の上下の余白はフォントで違うので、漢字の真ん中が狙った高さに来るよう、置く場所をずらす
        self.lifts = {name: round((font.metrics("ascent") - font.metrics("descent")) / 2
                                  + CENTER * font.cget("size")) for name, font in self.fonts.items()}
        self.widths: dict[str, dict] = {}
        self.images: OrderedDict = OrderedDict()
        self.pixels = 0
        self.tip = Tip(self)

    def dress(self, skin: Skin) -> None:
        self.skin = skin
        self.images.clear()
        self.pixels = 0

    def px(self, value: float) -> int:
        return round(value * self.scale)

    def measure(self, font: str):
        cache, tk_font = self.widths.setdefault(font, {}), self.fonts[font]

        def of(text: str) -> int:
            if text not in cache:
                cache[text] = tk_font.measure(text)
            return cache[text]
        return of

    def fit(self, text: str, font: str, width: float, head: int | None = None) -> str:
        """width に入らなければ、後ろを「…」にする。head があれば、はじめの head 文字と終わりを残し、間を「…」にする。"""
        measure = self.fonts[font].measure
        if measure(text) <= width:
            return text
        start = text if head is None else text[:head]
        rest = "" if head is None else text[head:]
        while (start or rest) and measure(f"{start}…{rest}") > width:
            start, rest = (start, rest[1:]) if rest else (start[:-1], "")
        return f"{start}…{rest}"

    @functools.lru_cache(4096)
    def lines(self, text: str, font: str, width: float) -> tuple:
        """折り返した行。同じ文は、描き直すたびに数え直さない。"""
        return tuple(wrap(text, self.measure(font), width))

    def rows(self, text: str, font: str, width: float) -> int:
        """入力欄の中で何行になるか。欄の中では、1文字ずつ折り返す。"""
        measure, count = self.measure(font), 0
        for line in text.split("\n"):
            count, used = count + 1, 0
            for char in line:
                size = measure(char)
                if used + size > width:
                    count, used = count + 1, 0
                used += size
        return count

    def draw(self, width: int, height: int, back: str, paint) -> tk.PhotoImage:
        """back は角の外の色。空なら透ける。"""
        surface = Surface(max(1, width), max(1, height))
        if back:
            surface.clear(back)
        paint(surface)
        return tk.PhotoImage(master=self.root, data=surface.ppm() if back else surface.png(),
                             format="ppm" if back else "png")

    def image(self, key, width: int, height: int, back: str, paint) -> tk.PhotoImage:
        return self._once((key, width, height, back), lambda: self.draw(width, height, back, paint))

    def _once(self, key: tuple, make) -> tk.PhotoImage:
        """同じ絵は1度だけ描く。key は (何の絵か, 幅, 高さ, 角の外の色)。"""
        if key in self.images:
            self.images.move_to_end(key)
            return self.images[key]
        image = self.images[key] = make()
        self.pixels += key[1] * key[2]
        while self.pixels > CACHE_PIXELS and len(self.images) > 1:
            (_, w, h, _), _ = self.images.popitem(last=False)
            self.pixels -= w * h
        return image

    def veil(self, width: int, height: int, clear: int, color: str) -> tk.PhotoImage:
        """下のものを隠す板。左の端の clear だけ、だんだん透ける。"""
        def make():
            ink = bytes(int(color[at:at + 2], 16) for at in (1, 3, 5))
            row = b"".join(ink + bytes((min(255, 255 * (x + 1) // (clear + 1)),)) for x in range(width))
            return tk.PhotoImage(master=self.root, data=png(width, height, row * height), format="png")
        return self._once((("veil", clear, color), width, height, ""), make)

    def card(self, width: int, height: int, radius: float, fill, back: str, line=None):
        return self.image(("card", radius, fill, line), width, height, back, lambda s: s.round_rect(
            0, 0, width, height, self.px(radius), fill, line, max(1, self.scale)))

    def sign(self, name: str, size: float, color: str, back: str, stroke: float = 1.75):
        side = self.px(size)
        return self.image(("sign", name, color, stroke), side, side, back,
                          lambda s: icon(s, name, 0, 0, side, color, stroke))

    def badge(self, number: int, size: float, fill: str, ink: str, back: str):
        """番号の丸。"""
        side = self.px(size)
        font = Font(FAMILIES, side * (0.54 if number < 100 else 0.42), True)

        def paint(s):
            s.circle(side / 2, side / 2, side / 2 - 0.5, fill)
            s.text(side / 2, side / 2, str(number), font, ink, "c")
        return self.image(("badge", number, fill, ink), side, side, back, paint)

    def ring(self, width: int, height: int, radius: float) -> tk.PhotoImage:
        """キーボードで選んでいる場所の枠。"""
        line = max(1.5, 2 * self.scale)
        return self.draw(width, height, "", lambda s: s.stroke(Path().round_rect(
            line / 2, line / 2, width - line, height - line, self.px(radius)), self.skin.accent, line))


class Spot:
    """押せる場所。paint(段階) は、段階が REST・POINTED・PRESSED に変わったときに呼ばれる。"""

    def __init__(self, x: float, y: float, width: float, height: float, click, paint=None, radius: float = 9,
                 keys: dict | None = None, widget=None, parent=None, tip: str = "", menu=None, drag=None):
        self.x, self.y, self.width, self.height, self.radius = x, y, width, height, radius
        self.click, self.paint = click, paint
        self.keys = keys or {}       # 矢印キー: すること（選んだ所が、いくつ隣へ移ったかを返す）
        self.widget = widget         # 入力欄なら、その部品
        self.parent = parent         # この上を指している間は、親も指しているとみなす
        self.tip = tip               # しばらく指すと出る説明
        self.menu = menu             # 右クリックで呼ぶ。menu(画面での x, y)
        self.drag = drag             # つかんで動かす。drag(begin / move / end / cancel, x, y)

    def covers(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height

    def same(self, other) -> bool:
        return bool(other) and (self.x, self.y, self.width, self.height) == (
            other.x, other.y, other.width, other.height)


class View:
    """縦に送れる面。tone は地の色の名前。build(view, 幅) が中身を置き、下端の y を返す。"""

    def __init__(self, kit: Kit, parent, tone: str, build):
        self.kit, self.tone, self.build = kit, tone, build
        self.canvas = tk.Canvas(parent, bg=self.back, highlightthickness=0, bd=0, takefocus=True)
        self.spots: list[Spot] = []
        self.kept: set = set()                # 出している絵。手放すと画面からも消える
        self.hosted: dict = {}                # 入力欄: Canvas の番号
        self.frames: dict = {}                # 入力欄: (枠の番号, ふだん・指したとき・選んだときの絵)
        self.under = None                     # 指している入力欄
        self.hot: Spot | None = None
        self.held: Spot | None = None
        self.focus: int | None = None
        self.height = 1
        self.thumb = self.grabbed = self.job = None
        self.begun, self.carried, self.pointer, self.pulling = (0, 0), None, (0, 0), None
        self.told = self.told_job = self.told_spot = None
        bind = self.canvas.bind
        # 大きさが変わらないまま開き直したときは、Configure が来ない
        for name in ("<Configure>", "<Visibility>"):
            bind(name, lambda event: self.soon())
        bind("<Motion>", lambda event: self._point(self._at(event.x, event.y)))
        bind("<Leave>", lambda event: self._point(None))
        bind("<Button-1>", self._pressed)
        bind("<B1-Motion>", self._dragged)
        bind("<ButtonRelease-1>", self._released)
        bind("<Button-3>", self._menu)
        for name in ("<space>", "<Return>"):
            bind(name, lambda event: self._activate())
        for name in ("Left", "Right"):
            bind(f"<{name}>", lambda event, name=name: self._arrow(name))
        for name, distance in (("Up", -48), ("Down", 48), ("Prior", -360), ("Next", 360),
                               ("Home", -1e6), ("End", 1e6)):
            bind(f"<{name}>", lambda event, distance=distance: self.scroll(distance))
        self._tab_from(self.canvas)

    @property
    def back(self) -> str:
        return getattr(self.kit.skin, self.tone)

    @property
    def room(self) -> int:
        """見えている高さ。"""
        return self.canvas.winfo_height()

    # --- 組み立て ---

    def soon(self, wait: int = 10) -> None:
        """大きさが続けて変わる間も、描き直しは少しおきにする。wait を長くすると、変わり終わるのを待つ。"""
        if self.job and wait > 10:
            self.canvas.after_cancel(self.job)
            self.job = None
        if not self.job:
            self.job = self.canvas.after(wait, self.redraw)

    def redraw(self) -> None:
        if self.job:
            self.canvas.after_cancel(self.job)
            self.job = None
        width, room = self.canvas.winfo_width(), self.room
        if not self.canvas.winfo_viewable() or width < 10:
            return
        top = self.canvas.canvasy(0)
        self.lay(width)
        self.canvas.configure(bg=self.back, scrollregion=(0, 0, width, max(self.height, room)))
        self.canvas.yview_moveto(min(top, max(0, self.height - room)) / max(self.height, room))
        self._float()
        self._ring()
        self._point_again()

    def lay(self, width: int) -> int:
        """中身を置き直し、高さを返す。"""
        self.clear()
        used, self.placed = dict(self.hosted), set()
        self.height = max(self.build(self, width), 1)
        for widget, item in used.items():
            if widget not in self.placed:
                self.canvas.itemconfigure(item, state="hidden")
        return self.height

    def clear(self) -> None:
        """入力欄だけを残して消す。入力欄まで置き直すと、日本語の変換が途切れる。"""
        keep = set(self.hosted.values())
        self.canvas.delete(*(item for item in self.canvas.find_all() if item not in keep))
        self.spots, self.kept, self.hot, self.carried = [], set(), None, None

    def scroll(self, distance: float) -> None:
        """distance は拡大率 1 のときの画素。"""
        self.scroll_to(self.canvas.canvasy(0) + distance * self.kit.scale)

    def scroll_to(self, top: float) -> None:
        room = self.room
        if self.height > room:
            self.canvas.yview_moveto(max(0.0, min(top, self.height - room)) / self.height)
            self._float()
            self._point_again()

    def show(self, y: float, height: float, margin: float = 8) -> None:
        """その高さが、見える所に入るように送る。"""
        top, margin = self.canvas.canvasy(0), self.kit.px(margin)
        if y < top + margin:
            self.scroll_to(y - margin)
        elif y + height > top + self.room - margin:
            self.scroll_to(y + height + margin - self.room)

    def _float(self) -> None:
        """送っても動かないもの（細い送りつまみと、お知らせ）を、見えている範囲に置き直す。"""
        canvas, px, skin = self.canvas, self.kit.px, self.kit.skin
        canvas.delete("float")
        self.thumb = self.told_spot = None
        room, top, width = self.room, canvas.canvasy(0), canvas.winfo_width()
        if self.height > room:
            track = room - px(8)
            length = max(px(36), round(track * room / self.height))
            y = top + px(4) + (track - length) * top / (self.height - room)
            self.picture(width - px(8), y, self.kit.card(
                px(5), length, 2.5, mix(self.back, skin.text, 0.18), self.back), tags="float")
            self.thumb = (width - px(16), y, length)
        if self.told:
            self._draw_told(width // 2, top + room - px(44))

    # --- 絵と文字 ---

    def picture(self, x, y, image, anchor="nw", tags=()):
        self.kept.add(image)
        return self.canvas.create_image(x, y, image=image, anchor=anchor, tags=tags)

    def text(self, x, y, text, font="body", color=None, anchor="w", tags=()):
        """y は漢字の上下の真ん中。「 で始まる文は、かっこの左の余白の分だけ寄せて、ほかの行と頭をそろえる。"""
        if anchor == "w" and text[:1] in OPENERS and text:
            x -= max(0, round(self.kit.measure(font)(text[0]) + self.kit.fonts[font].cget("size") * 0.55))
        return self.canvas.create_text(x, y - self.kit.lifts[font], text=text, anchor=anchor, tags=tags,
                                       font=self.kit.fonts[font], fill=color or self.kit.skin.text)

    def paragraph(self, x, y, text, width, font="body", color=None, spacing=1.6) -> int:
        """折り返して置き、下端の y を返す。"""
        step = round(-self.kit.fonts[font].cget("size") * spacing)
        for line in self.kit.lines(text, font, width):
            self.text(x, y + step // 2, line, font, color)
            y += step
        return y

    # --- 押せる部品。x は左端、right は右端、middle は上下の中心 ---

    def spot(self, x, y, width, height, click, paint=None, **more) -> Spot:
        made = Spot(x, y, width, height, click, paint, **more)
        self.spots.append(made)
        return made

    def pressable(self, x, y, width, height, look, click, tags=(), **more) -> Spot:
        """指すと絵が変わる場所。look(段階) は絵を返す。何も出さないなら None。"""
        item = self.canvas.create_image(x, y, anchor="nw", tags=tags)

        def paint(level: int) -> None:
            image = look(level)
            if image:
                self.kept.add(image)
            self.canvas.itemconfigure(item, image=image or "")
        paint(REST)
        return self.spot(x, y, width, height, click, paint, **more)

    def button(self, x, middle, label, click, sign="", kind="plain", back="", right=False, size="normal",
               width=0, tags=(), over=False, **more) -> int:
        """幅を返す。kind は primary / plain / ghost（指すまで地が無い） / danger。right なら x を右端とみなす。

        back は下の色。色の変わる所に置くときは over を付けると、角の外が透ける。
        """
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        back = back or self.back
        height, pad, font, side = SIZES[size]
        height, pad, side = px(height), px(pad), px(side)
        lead = (side + px(8) if label else side) if sign else 0
        own = 2 * pad + kit.measure(font)(label) + lead
        width = width or own
        x -= width if right else 0
        ink = {"primary": skin.on_accent, "danger": skin.danger, "ghost": skin.dim}.get(kind, skin.text)
        amounts = (0, 0.1, 0.06) if kind == "ghost" else (0.09, 0.16, 0.12)

        def look(level: int):
            if kind == "primary":
                glow = (0, 0.18, 0.06)[level]
                fill = mix(skin.accent, "#ffffff", glow), mix(skin.accent_end, "#ffffff", glow)
            else:
                fill = mix(back, skin.danger if kind == "danger" else skin.text, amounts[level])

            def paint(s):
                s.round_rect(0, 0, width, height, px(9 if size != "big" else 12), fill)
                if sign:
                    icon(s, sign, (width - own) / 2 + pad - px(1), (height - side) / 2, side, ink, 1.9)
            return kit.image(("button", fill, sign, ink, label), width, height, "" if over else back, paint)
        self.pressable(x, middle - height // 2, width, height, look, click, tags,
                       radius=9 if size != "big" else 12, **more)
        self.text(x + (width - own) // 2 + pad + lead, middle, label, font, ink, tags=tags)
        return width

    def sign_button(self, x, middle, sign, click, tip="", back="", size=32, tags=(), on=True, ink="", **more) -> Spot:
        """絵だけのボタン。on でなければ、薄く描いて押せなくする。"""
        kit, skin, side = self.kit, self.kit.skin, self.kit.px(size)
        back, inner = back or self.back, kit.px(size * 0.58)

        def look(level: int):
            fill = mix(back, skin.text, (0, 0.13, 0.08)[level])
            color = mix(back, skin.text, 0.22) if not on else skin.text if level else ink or skin.dim

            def paint(s):
                if level:
                    s.round_rect(0, 0, side, side, kit.px(8), fill)
                icon(s, sign, (side - inner) / 2, (side - inner) / 2, inner, color, 1.8)
            return kit.image(("sign_button", sign, fill, color), side, side, "", paint)
        if not on:
            self.picture(x, middle - side // 2, look(REST), tags=tags)
            return None
        return self.pressable(x, middle - side // 2, side, side, look, click, tags, radius=8, tip=tip, **more)

    def choices(self, right, middle, options: dict, value, changed, back, left=False) -> int:
        """横に並べて1つ選ぶ。options は {呼び名: 値}。left なら right を左端とみなす。幅を返す。back が空なら、角の外が透ける。"""
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        widths = [kit.measure("label")(label) + px(28) for label in options]
        height, gap = px(34), px(3)
        x, inner, values = right - (0 if left else sum(widths) + 2 * gap), height - 2 * gap, list(options.values())
        self.picture(x, middle - height // 2, kit.card(
            sum(widths) + 2 * gap, height, 9, skin.field, back, skin.line))
        x += gap
        here = values.index(value) if value in values else 0
        for at, ((label, own), width) in enumerate(zip(options.items(), widths)):
            chosen = own == value

            def step(by: int, at=at) -> int:
                to = (here + by) % len(values)
                changed(values[to])
                return to - at

            def look(level: int, chosen=chosen, width=width):
                amount = 0.16 if chosen else (0, 0.07, 0.04)[level]
                return kit.card(width, inner, 7, mix(skin.field, skin.text, amount), skin.field)
            self.pressable(x, middle - inner // 2, width, inner, look, lambda own=own: changed(own), radius=7,
                           keys={"Left": lambda step=step: step(-1), "Right": lambda step=step: step(1)})
            self.text(x + width // 2, middle, label, "label" if chosen else "small",
                      skin.text if chosen else skin.dim, "center")
            x += width
        return sum(widths) + 2 * gap

    # --- 入力欄。部品は呼び出し側が持ち続ける ---

    def entry(self, x, middle, width, widget: tk.Entry, font="body", back="", sign="", quiet=False, tail=0) -> None:
        """1行の欄。quiet なら、指すか選ぶまで枠を出さない。tail は右端に空けておく幅。"""
        kit, px, height = self.kit, self.kit.px, self.kit.px(36)
        left = px(36) if sign else px(12)
        self._frame(widget, x, middle - height // 2, width, height, back or self.back, quiet)
        if sign:
            self.picture(x + px(11), middle, kit.sign(sign, 17, kit.skin.dim, ""), "w")
        self.host(widget, x + left, middle - kit.lifts[font], width - left - px(11) - tail)

    def area(self, x, y, width, widget: tk.Text, font="body", back="", rows=1, most=6, quiet=False, fill="",
             room=0) -> int:
        """何行でも書ける欄。中身に合わせて高さが変わる。rows は最少、most は最多の行数。高さを返す。"""
        px = self.kit.px
        pad = px(12), px(8)
        step = self.kit.fonts[font].metrics("linespace") + px(3)
        inner = width - 2 * pad[0]
        count = max(rows, min(most, self.kit.rows(widget.get("1.0", "end-1c"), font, inner - px(2))))
        height = max(count * step + 2 * pad[1], room)
        self._frame(widget, x, y, width, height, back or self.back, quiet, fill)
        self.host(widget, x + pad[0], y + pad[1], inner, height - 2 * pad[1], "nw")
        return height

    def _frame(self, widget, x, y, width, height, back, quiet, fill="") -> None:
        kit, skin = self.kit, self.kit.skin
        plain, field = fill or (back if quiet else skin.field), fill or skin.field
        looks = (kit.card(width, height, 9, plain, back, None if quiet else skin.line),
                 kit.card(width, height, 9, field if fill else mix(back, skin.field, 0.5) if quiet else field, back,
                          mix(skin.line, skin.text, 0.12)),
                 kit.card(width, height, 9, field, back, skin.accent))
        self.kept.update(looks)
        colors = plain, field if fill or not quiet else mix(back, skin.field, 0.5), field
        self.frames[widget] = self.picture(x, y, looks[0]), looks, colors
        self.spot(x, y, width, height, widget.focus_set, widget=widget)
        self._light(widget)

    def host(self, widget, x, y, width, height=0, anchor="w") -> None:
        """部品を置く。2度目からは、動かすだけで置き直さない。"""
        if widget in self.hosted:
            self.canvas.coords(self.hosted[widget], x, y)
        else:
            self.hosted[widget] = self.canvas.create_window(x, y, window=widget, anchor=anchor)
            for name in ("<FocusIn>", "<FocusOut>"):
                widget.bind(name, lambda event: self._light(widget), "+")
            widget.bind("<Enter>", lambda event: self._hover(widget), "+")
            widget.bind("<Leave>", lambda event: self._hover(None), "+")
            self._tab_from(widget)
        self.canvas.itemconfigure(self.hosted[widget], width=width, height=height, state="normal")
        self.placed.add(widget)

    def _hover(self, widget) -> None:
        before, self.under = self.under, widget
        for one in (before, widget):
            if one:
                self._light(one)

    def _light(self, widget) -> None:
        """入力欄の枠と地を、指しているか・選んでいるかに合わせる。"""
        if widget in self.frames:
            frame, looks, colors = self.frames[widget]
            level = 2 if self.canvas.focus_get() is widget else 1 if self.under is widget else 0
            if self.canvas.type(frame):
                self.canvas.itemconfigure(frame, image=looks[level])
            if widget.cget("bg") != colors[level]:
                widget.configure(bg=colors[level])
        if hint := getattr(widget, "hint", None):
            hint.refresh()

    # --- お知らせ ---

    def notice(self, text: str, sign="check", action="", click=None) -> None:
        """下の端に短く出す。action は「元に戻す」などのボタン。"""
        if self.told_job:
            self.canvas.after_cancel(self.told_job)
        self.told = text, sign, action, click
        self.told_job = self.canvas.after(7000 if action else 2600, self.end_notice)
        self._float()

    def end_notice(self) -> None:
        if self.told_job:
            self.canvas.after_cancel(self.told_job)
        self.told = self.told_job = None
        self._float()

    def _draw_told(self, x, middle) -> None:
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        text, sign, action, click = self.told
        measure, height = kit.measure("label"), px(44)
        lead, more = px(46), measure(action) + px(40) if action else px(6)
        text = kit.fit(text, "label", self.canvas.winfo_width() - px(60) - lead - more)
        width = lead + measure(text) + px(14) + more
        fill, left, blur = mix(skin.card, skin.text, 0.12), x - width // 2, px(14)

        def paint(s):
            s.shadow(blur, blur + px(4), width, height, height / 2, blur, "#000000", 0.5 if skin.dark else 0.22)
            s.round_rect(blur, blur, width, height, height / 2, fill, mix(fill, skin.text, 0.14), max(1, kit.scale))
        self.picture(left - blur, middle - height // 2 - blur, kit.image(
            ("told", fill), width + 2 * blur, height + 2 * blur + px(4), "", paint), tags="float")
        self.picture(left + px(17), middle, kit.sign(
            sign, 19, skin.ok if sign == "check" else skin.warn if sign == "alert" else skin.dim, "", 2.1), "w", "float")
        self.text(left + lead, middle, text, "label", tags="float")
        if action:
            self.canvas.create_line(left + width - more, middle - px(9), left + width - more, middle + px(9),
                                    fill=mix(fill, skin.text, 0.2), tags="float")
            self.text(left + width - px(20), middle, action, "label", skin.accent, "e", "float")

            def pressed():
                self.end_notice()
                click()
            self.told_spot = Spot(left + width - more, middle - height // 2, more, height, pressed)

    # --- マウス ---

    def _at(self, x: float, y: float) -> Spot | None:
        x, y = self.canvas.canvasx(x), self.canvas.canvasy(y)
        if self.told_spot and self.told_spot.covers(x, y):
            return self.told_spot
        return next((spot for spot in reversed(self.spots) if spot.covers(x, y)), None)

    def _point(self, spot: Spot | None) -> None:
        if spot is self.hot or self.carried:
            return
        before = [one for one in (self.hot, self.hot and self.hot.parent) if one]
        after = [one for one in (spot, spot and spot.parent) if one]
        for one in before:
            if one.paint and one not in after:
                one.paint(REST)
        for one in after:
            if one.paint and one not in before:
                one.paint(POINTED)
        for one in (self.hot, spot):
            if one and one.widget:
                self._hover(one.widget if one is spot else None)
        self.hot = spot
        self.canvas.configure(cursor="xterm" if spot and spot.widget else "hand2" if spot else "")
        if spot and spot.tip:
            left, top = self.canvas.winfo_rootx(), self.canvas.winfo_rooty() - self.canvas.canvasy(0)
            self.kit.tip.soon(spot.tip, left + spot.x + spot.width / 2, top + spot.y, top + spot.y + spot.height)
        else:
            self.kit.tip.hide()

    def _point_again(self) -> None:
        """描き直しや送りで、マウスの下にあるものが変わったとき。"""
        x, y = self.canvas.winfo_pointerxy()
        inside = self.canvas.winfo_containing(x, y) is self.canvas
        self._point(self._at(x - self.canvas.winfo_rootx(), y - self.canvas.winfo_rooty())
                    if inside else None)

    def _pressed(self, event) -> None:
        self.kit.tip.hide()
        self.canvas.focus_set()
        self.focus = None
        self._ring()
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        self.held, self.begun = self._at(event.x, event.y), (event.x, event.y)
        if self.thumb and self.thumb[0] <= x and self.thumb[1] <= y < self.thumb[1] + self.thumb[2]:
            self.grabbed, self.held = (event.y, self.canvas.canvasy(0)), None
        elif self.held and self.held.paint:
            self.held.paint(PRESSED)

    def _dragged(self, event) -> None:
        self.pointer = event.x, event.y
        if self.grabbed and self.thumb:
            room, (start, top) = self.room, self.grabbed
            travel = max(1, room - self.thumb[2])
            self.scroll_to(top + (event.y - start) * (self.height - room) / travel)
        elif self.carried:
            self._carry()
        elif self.held and self.held.drag and max(
                abs(event.x - self.begun[0]), abs(event.y - self.begun[1])) > self.kit.px(DRAG):
            self.held.paint(REST)
            self.carried, self.hot = self.held, None
            self.carried.drag("begin", self.canvas.canvasx(self.begun[0]), self.canvas.canvasy(self.begun[1]))
            self._carry()

    def _carry(self) -> None:
        """つかんだ物を動かす。上下の端では、並びを送る。"""
        if self.pulling:
            self.canvas.after_cancel(self.pulling)
            self.pulling = None
        if not self.carried:
            return
        (x, y), edge = self.pointer, self.kit.px(36)
        past = min(0, y - edge) + max(0, y - self.room + edge)
        if past and self.height > self.room:
            before = self.canvas.canvasy(0)
            self.scroll_to(before + max(-edge, min(edge, past)) * 0.35)
            if self.canvas.canvasy(0) != before:        # 端まで来たら、もう送らない
                self.pulling = self.canvas.after(16, self._carry)
        self.carried.drag("move", self.canvas.canvasx(x), self.canvas.canvasy(y))

    def _drop(self, how: str) -> None:
        carried, self.carried = self.carried, None
        if self.pulling:
            self.canvas.after_cancel(self.pulling)
            self.pulling = None
        carried.drag(how, self.canvas.canvasx(self.pointer[0]), self.canvas.canvasy(self.pointer[1]))

    def _released(self, event) -> None:
        held, self.held, grabbed, self.grabbed = self.held, None, self.grabbed, None
        if self.carried:
            self._drop("end")
        elif held and not grabbed:
            spot = self._at(event.x, event.y)
            if spot and spot.paint:
                spot.paint(POINTED)
            if held.same(spot):      # 押している間に描き直されても、同じ場所なら押したことにする
                spot.click()

    def cancel(self) -> bool:
        """つかんでいる物を、元の所へ戻す。"""
        if not self.carried:
            return False
        self.held = None
        self._drop("cancel")
        return True

    def _menu(self, event) -> None:
        spot = self._at(event.x, event.y)
        while spot and not spot.menu:
            spot = spot.parent
        if spot:
            self.kit.tip.hide()
            spot.menu(event.x_root, event.y_root)

    # --- キーボード ---

    def _tab_from(self, widget) -> None:
        widget.bind("<Tab>", lambda event: self._step(1))
        widget.bind("<Shift-Tab>", lambda event: self._step(-1))

    def _step(self, by: int) -> str:
        stops = [n for n, spot in enumerate(self.spots) if not spot.parent]
        if not stops:
            return "break"
        now = self.canvas.focus_get()
        at = next((n for n, spot in enumerate(self.spots) if spot.widget and spot.widget is now),
                  self.focus)
        at = stops.index(at) if at in stops else (-1 if by > 0 else 0)
        self.focus = stops[(at + by) % len(stops)]
        spot = self.spots[self.focus]
        self.show(spot.y, spot.height, 24)
        (spot.widget or self.canvas).focus_set()
        self._ring()
        return "break"

    def _ring(self) -> None:
        self.canvas.delete("ring")
        spot = self._focused()
        if spot and not spot.widget:
            out = self.kit.px(3)
            self.picture(spot.x - out, spot.y - out, self.kit.ring(
                round(spot.width) + 2 * out, round(spot.height) + 2 * out, spot.radius + 3), tags="ring")

    def _focused(self) -> Spot | None:
        return self.spots[self.focus] if self.focus is not None and self.focus < len(self.spots) else None

    def _activate(self) -> str | None:
        """選んでいる物が無ければ、窓のほうの Enter に任せる。"""
        if not (spot := self._focused()):
            return None
        spot.click()
        return "break"

    def _arrow(self, name: str) -> str:
        spot = self._focused()
        if spot and name in spot.keys:
            before = self.focus
            self.focus = before + spot.keys[name]()          # 選び直した所へ、枠も動かす
            self._ring()
        return "break"


class Hint:
    """空の入力欄に、薄く書いておく案内。欄に入ると消える（日本語の変換中の文字と重ならないように）。"""

    def __init__(self, kit: Kit, widget, text: str, font: str):
        self.kit, self.widget = kit, widget
        self.label = tk.Label(widget, text=text, font=kit.fonts[font], bd=0, padx=0, pady=0, anchor="w", cursor="xterm")
        self.label.bind("<Button-1>", lambda event: widget.focus_set())
        widget.hint = self

    def refresh(self) -> None:
        widget = self.widget
        text = widget.get() if isinstance(widget, tk.Entry) else widget.get("1.0", "end-1c")
        if text or widget.focus_get() is widget:
            self.label.place_forget()
        else:
            self.label.configure(bg=widget.cget("bg"), fg=self.kit.skin.faint)
            self.label.place(x=0, y=0)


def bare_window(owner, line: str) -> tk.Toplevel:
    """枠の無い小さな窓。中身を置いてから、open_at で出す。"""
    window = tk.Toplevel(owner, bg=line)
    window.withdraw()
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    return window


def close_when_left(window: tk.Toplevel, close) -> None:
    """ほかの窓やアプリへ移ったら閉じる。大きさを変えたときなどに、一瞬だけ離れるのは見逃す。"""
    def look():
        if window.winfo_exists():
            now = window.focus_get()
            if not str(now).startswith(str(window)) if now else not in_front():
                close()
    window.bind("<FocusOut>", lambda event: window.after(80, look))


def in_front() -> bool:
    """このアプリの窓が、いちばん前にあるか。"""
    if WINDOWS:
        from .win import process_of, user32
        window = user32.GetForegroundWindow()
        return not window or process_of(window) == os.getpid()
    return True


def open_at(window: tk.Toplevel, x: float, y: float, width: int, height: int, line: str) -> None:
    window.geometry(f"{round(width)}x{round(height)}+{round(x)}+{round(y)}")
    window.update_idletasks()
    if window.winfo_viewable():
        return
    if WINDOWS:
        from .win import round_corners
        round_corners(int(window.wm_frame(), 16), line)
    window.deiconify()
    window.lift()


def screen_around(widget) -> tuple:
    """widget があるモニターの、タスクバーを除いた範囲。"""
    if WINDOWS:
        from .win import work_area
        return work_area(int(widget.winfo_toplevel().wm_frame(), 16))
    return 0, 0, widget.winfo_screenwidth(), widget.winfo_screenheight()


class Tip:
    """絵だけのボタンを指していると出る説明。「元に戻す\\tCtrl+Z」のように書くと、後ろは薄く出す。"""

    def __init__(self, kit: Kit):
        self.kit, self.job, self.window = kit, None, None

    def soon(self, text: str, x: float, top: float, bottom: float) -> None:
        self.hide()
        self.job = self.kit.root.after(TIP_MS, self._show, text, x, top, bottom)

    def hide(self) -> None:
        if self.job:
            self.kit.root.after_cancel(self.job)
            self.job = None
        if self.window:
            self.window.destroy()
            self.window = None

    def _show(self, text: str, x: float, top: float, bottom: float) -> None:
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        self.job = None
        text, _, keys = text.partition("\t")
        fill, line = mix(skin.card, skin.text, 0.1), mix(skin.card, skin.text, 0.24)
        measure = kit.measure("small")
        width = px(20) + measure(text) + (px(12) + measure(keys) if keys else 0)
        height = px(30)
        window = self.window = bare_window(kit.root, line)
        canvas = tk.Canvas(window, bg=fill, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True, padx=1, pady=1)
        middle = height // 2 - 1 - kit.lifts["small"]
        canvas.create_text(px(10) - 1, middle, text=text, anchor="w", font=kit.fonts["small"], fill=skin.text)
        canvas.create_text(width - px(10) - 1, middle, text=keys, anchor="e", font=kit.fonts["small"], fill=skin.dim)
        left, _, right, low = screen_around(kit.root.focus_get() or kit.root)
        x = max(left + px(4), min(x - width / 2, right - width - px(4)))
        y = bottom + px(6) if bottom + px(6) + height < low else top - px(6) - height
        open_at(window, x, y, width, height, line)


class Item:
    """メニューの1行。"""

    def __init__(self, label: str, click, sign: str = "", keys: str = "", danger: bool = False):
        self.label, self.click, self.sign, self.keys, self.danger = label, click, sign, keys, danger


class Menu:
    """押す物の一覧。外を押すか Esc で閉じる。items の None は、区切りの線。up なら、y を下の端とみなす。"""

    def __init__(self, kit: Kit, owner: tk.Misc, x: float, y: float, items: list, up: bool = False, width: int = 0):
        self.kit, self.owner = kit, owner
        skin, px = kit.skin, kit.px
        kit.tip.hide()
        self.back, line = mix(skin.card, skin.text, 0.05), mix(skin.card, skin.text, 0.2)
        measure = kit.measure("small")
        self.row, self.pad = px(36), px(5)
        self.width = width or max(measure(item.label) + (px(28) + measure(item.keys) if item.keys else 0)
                                  for item in items if item) + px(64)
        self.items, top = [], self.pad       # (Item, 上端)
        gaps = []
        for item in items:
            if item:
                self.items.append((item, top))
                top += self.row
            else:
                gaps.append(top + px(5))
                top += px(11)
        height = top + self.pad
        window = self.window = bare_window(owner, line)
        canvas = self.canvas = tk.Canvas(window, bg=self.back, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True, padx=1, pady=1)
        self.kept = [kit.card(self.width - 2 * self.pad - 2, self.row, 7, mix(self.back, skin.text, 0.1), self.back)]
        self.mark = canvas.create_image(self.pad, 0, image=self.kept[0], anchor="nw", state="hidden")
        for gap in gaps:
            canvas.create_line(px(12), gap, self.width - px(12), gap, fill=mix(self.back, skin.text, 0.12))
        for item, top in self.items:
            middle, ink = top + self.row // 2, skin.danger if item.danger else skin.text
            if item.sign:
                self.kept.append(kit.sign(item.sign, 18, skin.danger if item.danger else skin.dim, ""))
                canvas.create_image(px(15), middle, image=self.kept[-1], anchor="w")
            canvas.create_text(px(44), middle - kit.lifts["small"], anchor="w", fill=ink, text=item.label,
                               font=kit.fonts["small"])
            canvas.create_text(self.width - px(16), middle - kit.lifts["small"], anchor="e", fill=skin.faint,
                               text=item.keys, font=kit.fonts["small"])
        self.at = -1
        bind = canvas.bind
        bind("<Motion>", lambda event: self._point(self._under(event)))
        bind("<ButtonRelease-1>", self._clicked)
        bind("<Button>", self._outside)
        bind("<Escape>", lambda event: self.close())
        bind("<Up>", lambda event: self._point(max(0, self.at - 1)))
        bind("<Down>", lambda event: self._point(min(len(self.items) - 1, self.at + 1)))
        for name in ("<Return>", "<space>"):
            bind(name, lambda event: self._choose())
        close_when_left(window, self.close)
        left, over, right, low = screen_around(owner)
        y = y - height if up else y
        x = max(left + px(4), min(x, right - self.width - px(4)))
        open_at(window, x, max(over + px(4), min(y, low - height - px(4))), self.width, height, line)
        window.update()
        if window.winfo_exists():
            window.grab_set()
            canvas.focus_force()

    def _under(self, event) -> int:
        inside = 0 <= event.x < self.width
        return next((n for n, (_, top) in enumerate(self.items) if inside and top <= event.y < top + self.row), -1)

    def _point(self, number: int) -> None:
        self.at = number
        self.canvas.itemconfigure(self.mark, state="normal" if number >= 0 else "hidden")
        if number >= 0:
            self.canvas.coords(self.mark, self.pad, self.items[number][1])

    def _outside(self, event) -> None:
        if not (0 <= event.x < self.canvas.winfo_width() and 0 <= event.y < self.canvas.winfo_height()):
            self.close()

    def _clicked(self, event) -> None:
        if (number := self._under(event)) >= 0:
            self._point(number)
            self._choose()

    def _choose(self) -> None:
        if self.at >= 0:
            item = self.items[self.at][0]
            self.close()
            item.click()

    def close(self) -> None:
        if self.window.winfo_exists():
            self.window.grab_release()
            self.window.destroy()
            if self.owner.winfo_exists():
                self.owner.focus_set()
