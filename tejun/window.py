"""本体の窓。最初の画面と設定（home.py）、1件を直す画面（desk.py）を切り替える。"""

import os
import re
import tkinter as tk

from . import APP_NAME
from .desk import Desk
from .home import Home
from .kit import Kit
from .style import Skin
from .thumbs import Thumbs

SIZE, LEAST = (1240, 780), (1000, 540)


class MainWindow:
    """app は App（app.py）。page は home / settings / edit。"""

    def __init__(self, root: tk.Tk, scale: float, app, skin: Skin):
        self.app, self.config, self.library = app, app.config, app.library
        self.kit = Kit(root, scale, skin)
        self.thumbs = Thumbs(self.kit)
        window = self.window = tk.Toplevel(root)
        window.withdraw()
        window.title(APP_NAME)
        window.minsize(*map(self.kit.px, LEAST))
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.page, self.placed = "home", False
        self.filled = False                  # 画面が小さいので、いっぱいに開いた
        self.home, self.desk = Home(self), Desk(self)
        window.bind("<Escape>", lambda event: self._now().escape())
        window.bind("<MouseWheel>", self._wheel)
        window.bind("<Shift-MouseWheel>", lambda event: self._wheel(event, True))
        for keys, run in self.desk.shortcuts().items():
            window.bind(keys, lambda event, run=run: run(event) if self.page == "edit" else None)
        window.bind("<Control-n>", lambda event: self.app.record(None) if self.page == "home" else None)
        window.bind("<Control-f>", lambda event: self.home.find() if self.page == "home" else None)
        self.dress(skin)

    @property
    def guide(self):
        """直している手順書。"""
        return self.desk.guide

    def _now(self):
        return self.desk if self.page == "edit" else self.home

    # --- 開く・閉じる・色 ---

    def open(self) -> None:
        if not self.placed:
            self.placed = True
            self._place()
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()
        self.window.update_idletasks()
        self.refresh()

    def close(self) -> None:
        if self.desk.sheet and self.desk.sheet.busy:
            return                           # 書き出している間は、終わるまで待ってもらう
        self.desk.stop_typing()
        self.keep_place()
        self.app.quit()

    def _place(self) -> None:
        """前に閉じたときの大きさと場所で開く。その画面がもう無ければ、真ん中に開く。小さな画面では、いっぱいに開く。"""
        px, (left, top, right, bottom) = self.kit.px, self.app.work_area()
        width, height = min(px(SIZE[0]), right - left - px(40)), min(px(SIZE[1]), bottom - top - px(60))
        self.filled = height < px(660) or width < px(1080)
        x, y = (left + right - width) // 2, (top + bottom - height - px(32)) // 2
        kept = self.config["window"]
        found = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", kept)
        if found:
            wide, tall, across, down = map(int, found.groups())
            area = self.app.area_at(across + wide // 2, down + px(20))
            if area and wide <= area[2] - area[0] and tall <= area[3] - area[1]:
                width, height, x, y = wide, tall, across, max(down, area[1])
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        if kept == "zoomed" or self.filled:
            self.window.state("zoomed")

    def keep_place(self) -> None:
        state = self.window.state()
        if state == "normal" or state == "zoomed" and not self.filled:
            self.config.update(window="zoomed" if state == "zoomed" else self.window.geometry())

    def dress(self, skin: Skin) -> None:
        self.kit.dress(skin)
        self.window.configure(bg=skin.side)
        self.home.dress()
        self.desk.dress()
        if os.name == "nt":
            from .win import dress_title_bar
            self.window.update_idletasks()
            dress_title_bar(int(self.window.wm_frame(), 16), skin.dark, skin.side)
        self.show(self.page)

    def show(self, page: str) -> None:
        self.desk.stop_typing()
        self.kit.tip.hide()
        self.page = page
        shown, other = (self.desk, self.home) if page == "edit" else (self.home, self.desk)
        other.frame.pack_forget()
        shown.frame.pack(fill="both", expand=True)
        if page == "home":
            self.home.load()
        self.window.update_idletasks()
        self.refresh()

    def refresh(self) -> None:
        self._now().refresh()

    def edit(self, guide, at: int = 0) -> None:
        self.desk.open(guide, at)
        self.show("edit")
        self.desk.stage.canvas.focus_set()

    def leave(self) -> None:
        """直す画面から、最初の画面へ戻る。"""
        self.desk.close()
        self.show("home")

    def notice(self, *arguments) -> None:
        """いま見えている画面に、お知らせを出す。"""
        self._now().board.notice(*arguments)

    def _wheel(self, event, across: bool = False) -> None:
        x, y = self.window.winfo_pointerxy()
        under = self.window.winfo_containing(x, y)
        for view in self._now().views:
            if under is view.canvas or under in view.hosted:
                self._now().wheel(view, -event.delta / 120, across)
