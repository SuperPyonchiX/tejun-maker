"""手順の画面を小さくした絵。大きな画像を開くのは遅いので、手の空いたときに、見えている所から1枚ずつ作る。"""

import logging
from collections import OrderedDict

from . import picture
from .draw import Image
from .kit import Kit

log = logging.getLogger("thumbs")
KEEP = 1200                      # とっておく数。1枚につき2つ（塗り方や切り抜き方まで同じもの、その画像でいちばん新しいもの）


class Thumbs:
    def __init__(self, kit: Kit):
        self.kit, self.job = kit, None
        self.made: OrderedDict = OrderedDict()
        self.waiting: dict = {}              # 絵: (作り方, 置く所の一覧)

    def put(self, view, x: float, y: float, width: int, height: int, guide, step: dict, near: bool, tags=()) -> None:
        """置く所を先に決めて、絵はできてから入れる。near なら、押した所のまわりだけを写す。"""
        key = (str(guide.folder), step["image"], width, height, near, str(step["crop"]), str(step["box"]),
               str(step["masks"]))
        item, last = view.canvas.create_image(x, y, anchor="nw", tags=tags), key[:5]
        for known in (key, last):            # 塗った直後などは、新しい絵ができるまで、前の絵を見せておく
            if known in self.made:
                self.made.move_to_end(known)
                view.kept.add(self.made[known])
                view.canvas.itemconfigure(item, image=self.made[known])
                break
        if key in self.made:
            return
        shown = dict(step)                   # 作るまでの間に変わっても、いまの形で作る
        self.waiting.setdefault(key, (lambda: self._draw(guide.picture(step), shown, width, height, near),
                                      []))[1].append((view, item))
        if not self.job:
            self.job = self.kit.root.after(1, self._next)

    def _draw(self, path, step: dict, width: int, height: int, near: bool):
        image = Image(path)
        step = picture.close_up(step, width / height) if near else {**step, **_top(step, width / height)}
        return self.kit.draw(width, height, "#ffffff", lambda s: picture.paint(
            s, image, step, 0, 0, 0, width / picture.view_of(step)[2]))

    def away(self, key: tuple) -> float:
        """見えている所からの遠さ。いま見えているものは 0。"""
        view, item = self.waiting[key][1][-1]
        at, top = view.canvas.coords(item), view.canvas.canvasy(0)
        if not at:
            return 0                         # もう画面に無い。すぐに片付ける
        far = max(0, top - at[1] - key[3], at[1] - top - view.room)
        return far if view.canvas.winfo_viewable() else far + 1e6

    def _next(self) -> None:
        """1枚作る。もう画面に無い分は飛ばす。"""
        self.job = None
        while self.waiting:
            key = min(self.waiting, key=self.away)
            make, places = self.waiting.pop(key)
            places = [(view, item) for view, item in places if view.canvas.winfo_exists() and view.canvas.type(item)]
            if not places:
                continue
            try:
                image = self.made[key] = self.made[key[:5]] = make()
            except OSError as error:
                log.warning("小さな絵を作れませんでした（%s）", error)
                continue
            while len(self.made) > KEEP:
                self.made.popitem(last=False)
            for view, item in places:
                view.kept.add(image)
                view.canvas.itemconfigure(item, image=image)
            break
        if self.waiting:
            self.job = self.kit.root.after(1, self._next)


def _top(step: dict, shape: float) -> dict:
    """画面の上のほうを、shape（幅 ÷ 高さ）の形に切り取る範囲。"""
    left, top, wide, tall = picture.view_of(step)
    width = min(wide, tall * shape)
    return {"crop": [left, top, width, width / shape]}
