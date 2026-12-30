"""「書き出す」を押すと出る、小さな窓。形式と場所を選んで書き出し、できたものを開く。"""

import logging
from pathlib import Path

from .draw import icon, mix
from .kit import View, bare_window, close_when_left, open_at, screen_around

log = logging.getLogger("sheet")
WIDTH = 424
KINDS = (("markdown", "Markdown", "あとから直す、Notion や GitHub に載せる", "document"),
         ("html", "HTML", "そのまま渡す、見ながら作業する、印刷する", "globe"),
         ("slides", "PowerPoint", "スライドで見せる", "slides"))


class ExportSheet:
    """x は右の端、y は上の端（画面での位置）。desk は Desk（desk.py）。"""

    def __init__(self, desk, x: int, y: int):
        self.desk, self.app, self.kit, self.guide = desk, desk.app, desk.kit, desk.guide
        kit, skin = self.kit, self.kit.skin
        self.state, self.done, self.error, self.made = "choose", (0, 1), "", []
        self.busy = False                    # 書き出している間と、場所を選ぶ窓を出している間は、閉じない
        self.line = mix(skin.card, skin.text, 0.22)
        self.window = bare_window(desk.main.window, self.line)
        self.view = View(kit, self.window, "card", self._build)
        self.view.canvas.pack(fill="both", expand=True, padx=1, pady=1)
        self.right, self.top = x, y
        self._fit()
        canvas = self.view.canvas
        self.window.bind("<Button>", self._outside)
        self.window.bind("<MouseWheel>", lambda event: self.view.scroll(-event.delta / 120 * 74))
        self.window.bind("<Escape>", lambda event: self.close())
        self.window.bind("<Return>", lambda event: self._enter())
        close_when_left(self.window, self.close)
        self.window.update()
        if self.alive:
            self.window.grab_set()
            canvas.focus_force()

    @property
    def alive(self) -> bool:
        return bool(self.window.winfo_exists())

    def _fit(self) -> None:
        """中身の高さに合わせて開く。画面に収まらなければ、画面いっぱいの高さにして、車輪で送れるようにする。"""
        width, edge = self.kit.px(WIDTH), self.kit.px(8)
        left, over, right, bottom = screen_around(self.desk.main.window)
        height = min(self.view.lay(width - 2) + 2, bottom - over - 2 * edge)
        x = max(left + edge, min(self.right, right - edge) - width)
        open_at(self.window, x, max(over + edge, min(self.top, bottom - height - edge)), width, height, self.line)
        self.view.redraw()

    def _to(self, state: str) -> None:
        self.state, self.view.focus = state, None
        self._fit()
        self.view.canvas.focus_force()       # 大きさを変えると、選んだ状態が外れることがある

    def _outside(self, event) -> None:
        x, y = event.x_root - self.window.winfo_rootx(), event.y_root - self.window.winfo_rooty()
        if not (0 <= x < self.window.winfo_width() and 0 <= y < self.window.winfo_height()):
            self.close()

    def close(self) -> None:
        if self.alive and not self.busy:
            self.window.grab_release()
            self.window.destroy()
            self.desk.stage.canvas.focus_set()
            self.desk.refresh()

    def _enter(self) -> None:
        """Tab で選んだ物が無ければ、いちばん大きなボタンを押したことにする。"""
        if self.view.focus is None and self.main_button:
            self.main_button()

    # --- 中身 ---

    def _build(self, view: View, width: int) -> int:
        self.main_button = None
        return getattr(self, f"_build_{self.state}")(view, self.kit.px(20), width - 2 * self.kit.px(20))

    def _build_choose(self, view: View, left: int, room: int) -> int:
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        view.text(left, px(32), "書き出す", "name")
        view.sign_button(left + room - px(26), px(32), "close", self.close, "閉じる\tEsc", size=32)
        y = px(58)
        unsure = [number for number, step in enumerate(self.guide.steps) if step["unsure"]]
        if unsure:
            some = "・".join(str(number + 1) for number in unsure[:5]) + ("…" if len(unsure) > 5 else "")
            return self._warn(view, left, y, room, f"手順 {some} に、パスワードなどが写っていないかを、先に確かめてください。",
                              "確かめる", lambda: (self.close(), self.desk.select(unsure[0]))) + px(18)
        if not self.guide.named:
            y = self._warn(view, left, y, room, f"題が「{self.guide.title or '（空）'}」のままです。ファイルの名前にもなります。",
                           "題を付ける", lambda: (self.close(), self.desk._rename())) + px(12)
        for name, label, note, sign in KINDS:
            self._kind(view, left, y, room, name, label, note, sign)
            y += px(62) + px(8)
        y += px(10)
        view.text(left, y + px(8), "場所", "label", skin.dim)
        wide = view.button(left + room, y + px(8), "変える", self._choose, kind="ghost", right=True, size="small")
        view.text(left + px(44), y + px(8), kit.fit(str(self.app.output), "small", room - px(56) - wide, 3), "small")
        from .export import last_folder
        before, note, end = last_folder(self.guide, self.app.output), "新しいフォルダーを作ります", "」を入れ替えます"
        if before:
            note = kit.fit(f"前の「{before.name}", "tiny", room - px(56) - kit.measure("tiny")(end)) + end
        view.text(left + px(44), y + px(30), note, "tiny", skin.dim)
        y += px(80)
        self.main_button = self._run
        view.button(left, y, "書き出す", self._run, "export", "primary", width=room, size="big")
        return y + px(23) + px(20)

    def _warn(self, view: View, left: int, y: int, room: int, text: str, label: str, click) -> int:
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        fill = mix(skin.card, skin.amber, 0.14)
        inner = room - px(30)
        high = px(14) + px(21) * len(kit.lines(text, "small", inner)) + px(8) + px(32) + px(12)
        view.picture(left, y, kit.card(room, high, 11, fill, skin.card, mix(skin.card, skin.amber, 0.45)))
        bottom = view.paragraph(left + px(15), y + px(12), text, inner, "small")
        view.button(left + px(15), bottom + px(8) + px(16), label, click, back=fill, size="small")
        return y + high

    def _kind(self, view: View, left: int, y: int, room: int, name: str, label: str, note: str, sign: str) -> None:
        """書き出す形式。いくつでも選べる。"""
        kit, skin, px, on, high = self.kit, self.kit.skin, self.kit.px, name in self.app.config["kinds"], self.kit.px(62)

        def look(level: int):
            fill = mix(skin.card, skin.accent, 0.14 if on else 0) if on else mix(skin.card, skin.text, 0.06 if level else 0.02)
            return kit.card(room, high, 11, mix(fill, skin.text, 0.04) if level else fill, skin.card,
                            mix(skin.card, skin.accent, 0.75) if on else skin.line)
        view.pressable(left, y, room, high, look, lambda: self._toggle(name), radius=11)
        middle = y + high // 2
        view.picture(left + px(16), middle, kit.sign(sign, 26, skin.accent if on else skin.dim, "", 1.6), "w")
        view.text(left + px(56), middle - px(11), label, "strong", None if on else skin.dim)
        view.text(left + px(56), middle + px(12), kit.fit(note, "small", room - px(106)), "small", skin.dim)
        side = px(22)

        def paint(s):
            s.circle(side / 2, side / 2, side / 2 - 1, skin.accent if on else mix(skin.card, skin.text, 0.12))
            if on:
                icon(s, "check", side * 0.16, side * 0.16, side * 0.68, skin.on_accent, 3.2)
        view.picture(left + room - px(16), middle, kit.image(("tick", on, skin.accent), side, side, "", paint), "e")

    def _toggle(self, name: str) -> None:
        now = self.app.config["kinds"]
        chosen = [one for one, *_ in KINDS if (one in now) != (one == name)]
        if chosen:                           # 1つは残す
            self.app.config.update(kinds=chosen)
            self.view.redraw()

    def _choose(self) -> None:
        self.busy = True
        self.window.grab_release()
        self.app.choose_output(self.window)
        self.busy = False
        self.window.grab_set()
        self.view.canvas.focus_force()
        self._fit()

    def _build_work(self, view: View, left: int, room: int) -> int:
        kit, skin, px, (done, whole) = self.kit, self.kit.skin, self.kit.px, self.done
        view.text(left, px(34), "書き出しています", "name")
        view.text(left + room, px(34), f"{done} / {whole}", "small", skin.dim, "e")
        high = px(8)
        view.picture(left, px(64), kit.card(room, high, 4, mix(skin.card, skin.text, 0.12), skin.card))
        long = max(high, round(room * done / max(1, whole)))
        view.picture(left, px(64), kit.image(("progress",), long, high, "", lambda s: s.round_rect(
            0, 0, long, high, high / 2, (skin.accent, skin.accent_end))))
        return px(96)

    def _tell(self, done: int, whole: int) -> None:
        self.done = done, whole
        self.view.redraw()
        self.window.update()                 # 長くかかっても、「応答なし」と出ないように

    def _run(self) -> None:
        self.busy, self.done = True, (0, 1)
        self._to("work")
        self.window.update()
        try:
            self.made, state = self.app.export(self.guide, self._tell), "done"
        except Exception as error:           # 何があっても、この窓を閉じられるようにする
            log.exception("書き出せませんでした")
            self.error, state = str(error) or type(error).__name__, "failed"
        self.busy = False
        self._to(state)

    def _build_done(self, view: View, left: int, room: int) -> int:
        kit, skin, px = self.kit, self.kit.skin, self.kit.px
        side = px(40)
        view.picture(left, px(24), kit.image(("done",), side, side, "", lambda s: (
            s.circle(side / 2, side / 2, side / 2, mix(skin.card, skin.ok, 0.25)),
            icon(s, "check", side * 0.24, side * 0.24, side * 0.52, skin.ok, 2.6))))
        view.text(left + px(54), px(35), "書き出しました", "name")
        folder = self.made[0].parent
        view.text(left + px(54), px(58), kit.fit(str(folder), "tiny", room - px(54), 3), "tiny", skin.dim)
        view.sign_button(left + room - px(26), px(32), "close", self.close, "閉じる\tEsc", size=32)
        y = px(108)
        page = next((path for path in self.made if path.suffix == ".html"), None)
        self.main_button = lambda: self._open(page or folder)
        if page:
            view.button(left, y, "ブラウザーで見る", lambda: self._open(page), "globe", "primary", width=room, size="big")
            y += px(56)
        view.button(left, y, "フォルダーを開く", lambda: self._open(folder), "folder", width=room, size="big")
        return y + px(23) + px(20)

    def _build_failed(self, view: View, left: int, room: int) -> int:
        skin, px = self.kit.skin, self.kit.px
        view.text(left, px(34), "書き出せませんでした", "name", skin.warn)
        y = view.paragraph(left, px(54), self.error, room, "small", skin.dim)
        view.button(left, y + px(34), "もう一度", lambda: self._to("choose"), width=room, size="big")
        return y + px(77)

    def _open(self, path: Path) -> None:
        self.close()
        self.app.open_folder(path)
