"""記録中に出す小さなバーの絵。窓は overlay.py。"""

import functools

from .draw import Font, Surface, icon, mix
from .style import FAMILIES, Skin

WIDTH, HEIGHT, MARGIN = 580, 54, 14
TIPS = {"undo": "直前の手順を取り消す", "camera": "押さずに、いまの画面を撮る", "pause": "記録を一時停止する",
        "done": "記録を終えて、できた手順を見る", "grip": "つまんで動かせます"}


class Bar:
    def __init__(self, scale: float, skin: Skin):
        self.scale, self.skin = scale, skin
        self.width, self.height = round((WIDTH + 2 * MARGIN) * scale), round((HEIGHT + 2 * MARGIN) * scale)
        self.count, self.text, self.paused, self.warn, self.hover = 0, "", False, False, ""
        self.retake = self.lit = False       # 撮り直し中か。いま1枚撮れたところか
        self.back = False                    # 取り消せる手順があるか
        self.spots: dict[str, tuple] = {}
        self.strong, self.small = Font(FAMILIES, 14 * scale, True), Font(FAMILIES, 13 * scale)

    @functools.lru_cache(64)
    def _fit(self, text: str, room: float) -> str:
        if self.small.measure(text) <= room:
            return text
        while text and self.small.measure(text + "…") > room:
            text = text[:-1]
        return text + "…"

    def hit(self, x: float, y: float) -> str:
        """指しているボタン。ボタンの無い所は grip で、つまんで動かせる。"""
        return next((name for name, (left, top, wide, tall) in self.spots.items()
                     if left <= x < left + wide and top <= y < top + tall), "grip" if self.inside(x, y) else "")

    def inside(self, x: float, y: float) -> bool:
        edge = MARGIN * self.scale
        return edge <= x < self.width - edge and edge <= y < self.height - edge

    def paint(self, s: Surface) -> None:
        k, skin, left, top = self.scale, self.skin, MARGIN * self.scale, MARGIN * self.scale
        wide, tall, middle = WIDTH * k, HEIGHT * k, (MARGIN + HEIGHT / 2) * k
        s.clear()
        s.shadow(left, top + 3 * k, wide, tall, tall / 2, 10 * k, "#000000", skin.shadow)
        s.round_rect(left, top, wide, tall, tall / 2, skin.bar, skin.accent if self.lit else skin.bar_line, k)
        for row in range(3):
            for column in range(2):
                s.circle(left + (18 + 5 * column) * k, middle + 5 * (row - 1) * k, 1.4 * k,
                         skin.text if self.hover == "grip" else skin.faint)
        x = left + 42 * k
        if self.paused:
            icon(s, "pause", x - 9 * k, middle - 9 * k, 18 * k, skin.warn, 2.4)
        else:
            s.circle(x, middle, 9 * k, skin.record + "33")
            s.circle(x, middle, 5.5 * k, skin.record)
        x += 18 * k
        head = "撮り直し" if self.retake else f"手順 {self.count}" if self.count else "記録中"
        s.text(x, middle, head, self.strong, skin.text)
        x += max(self.strong.measure(head), 50 * k) + 14 * k

        side, gap, self.spots = 38 * k, 4 * k, {}
        done = self.strong.measure("やめる" if self.retake else "完了") + 34 * k
        end = left + wide - 8 * k - done
        self._button(s, "done", end, middle, done, side)
        for name in ("pause", "camera") if self.retake else ("pause", "camera", "undo"):
            end -= side + gap
            self._button(s, name, end, middle, side, side)

        tip = "撮り直さずに戻る" if self.retake and self.hover == "done" else \
            "記録を再開する" if self.paused and self.hover == "pause" else TIPS.get(self.hover, "")
        words = tip or self.text or ("止めています" if self.paused else "いつもどおり操作してください")
        color = skin.dim if tip else skin.warn if self.warn else skin.text if self.text else skin.dim
        s.text(x, middle, self._fit(words, end - x - 10 * k), self.small, color)

    def _button(self, s: Surface, name: str, x, middle, width, height) -> None:
        k, skin, lit, y = self.scale, self.skin, self.hover == name, middle - height / 2
        self.spots[name] = x, y, width, height
        if name == "done":
            if self.retake:
                s.round_rect(x, y, width, height, height / 2, skin.bar_hover if lit else skin.bar_button)
            else:
                colors = [mix(c, "#ffffff", 0.18 if lit else 0) for c in (skin.accent, skin.accent_end)]
                s.round_rect(x, y, width, height, height / 2, tuple(colors))
            s.text(x + width / 2, middle, "やめる" if self.retake else "完了", self.strong,
                   skin.text if self.retake else skin.on_accent, "c")
            return
        on = name != "undo" or self.back
        if on:
            s.round_rect(x, y, width, height, height / 2, skin.bar_hover if lit else skin.bar_button)
        sign = "play" if name == "pause" and self.paused else name
        icon(s, sign, x + 9 * k, y + 9 * k, height - 18 * k, skin.text if on else mix(skin.bar[1], skin.text, 0.25), 1.9)
