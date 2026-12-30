"""手順の画像に、塗りつぶし・赤い枠・番号を描く。"""

import struct

from .draw import Font, Image, Path, Surface
from .style import FAMILIES

RED = "#e23c3c"
MASK = "#2a3240"
LARGEST = 2560                   # 手元の画像を入れるときの、長いほうの辺。写真はとても大きいので、縮めて持つ


# 番号を置く側。枠から見た向きと、その側の辺に沿った位置（0 が左か上の端、1 が右か下の端）
SIDES = {"left": (-1, 0, 0.5), "right": (1, 0, 0.5), "above": (0, -1, 1), "below": (0, 1, 0),
         "below-right": (0, 1, 1), "above-left": (0, -1, 0)}


def view_of(step: dict) -> tuple:
    """見せる範囲 (左, 上, 幅, 高さ)。"""
    return tuple(step.get("crop") or (0, 0, *step["size"]))


def close_up(step: dict, shape: float) -> dict:
    """押した所のまわりだけを見せる step。小さな絵にしても、何を押したかが分かるように。shape は、幅 ÷ 高さ。"""
    left, top, wide, tall = view_of(step)
    found = _frame(step)
    x, y, width, height = found[0] if found else (0, 0, wide, tall)
    side = max(width * 1.35, height * 1.5 * shape, wide * 0.25) if found else max(wide, tall * shape)
    side = min(side, wide, tall * shape)
    room = side, side / shape
    at = [max(0, min(middle - part / 2, whole - part)) for middle, part, whole in (
        (x + width / 2, room[0], wide), (y + height / 2 if found else 0, room[1], tall))]
    return {**step, "crop": [left + at[0], top + at[1], *room]}


def _frame(step: dict) -> tuple | None:
    """((左, 上, 幅, 高さ), 線の太さ)。見せる範囲の左上からの位置。"""
    if not step["box"]:
        return None
    left, top, wide, tall = view_of(step)
    x, y, width, height = step["box"]
    x, y = x - left, y - top
    right, bottom = min(wide, x + width), min(tall, y + height)
    x, y = max(0, x), max(0, y)
    if right - x < 2 or bottom - y < 2:
        return None                          # 切り抜いて、枠が見えなくなった
    # 書き出した紙やスライドで同じ太さに見えるよう、見せる範囲の広さにも合わせる
    return (x, y, right - x, bottom - y), max(2.5 * step["scale"], wide / 420)


def _places(step: dict, frame: tuple, radius: float) -> dict:
    """番号の丸が、見せる範囲からはみ出さずに置ける側と、その中心。"""
    (x, y, width, height), (_, _, wide, tall) = frame, view_of(step)
    away, found = radius * 1.35, {}
    for side, (across, down, along) in SIDES.items():
        if across:
            at = x - away if across < 0 else x + width + away, y + height * along
        else:
            begin, end = x + radius, x + width - radius
            at = begin + max(0, end - begin) * along, y - away if down < 0 else y + height + away
        if radius <= at[0] <= wide - radius and radius <= at[1] <= tall - radius:
            found[side] = at
    return found


def marks(step: dict) -> tuple | None:
    """枠と番号の置き場所。((左, 上, 幅, 高さ), 線の太さ, (中心x, 中心y, 半径))。見せる範囲の左上からの位置。"""
    found = _frame(step)
    if not found:
        return None
    frame, line = found
    radius, (_, _, wide, tall) = line * 5, view_of(step)
    places = _places(step, frame, radius)
    # 枠の外に置ける側が無ければ、枠の左上の角に重ねる
    at = places.get(step.get("side")) or next(iter(places.values()), (max(frame[0], radius), max(frame[1], radius)))
    return frame, line, (min(at[0], max(radius, wide - radius)), min(at[1], max(radius, tall - radius)), radius)


def quiet_side(step: dict, surface: Surface) -> str:
    """番号が、文字や部品にいちばん重ならない側。surface は、切り抜く前の画像。"""
    found = _frame(step)
    if not found:
        return ""
    frame, line = found
    left, top, _, _ = view_of(step)
    data, best = surface.pixels(), ("", 1.0)
    for side, (x, y) in _places(step, frame, line * 5).items():
        reach = line * 5
        colors: dict = {}
        for row in range(int(top + y - reach), int(top + y + reach) + 1):
            for column in range(int(left + x - reach), int(left + x + reach) + 1):
                if 0 <= row < surface.height and 0 <= column < surface.width:
                    at = (row * surface.width + column) * 4
                    color = data[at:at + 3]
                    colors[color] = colors.get(color, 0) + 1
        busy = 1 - max(colors.values()) / sum(colors.values())
        if busy < best[1] - 0.03:            # ほとんど同じなら、先に挙げた側にする
            best = side, busy
    return best[0]


def side_in(step: dict, source) -> str:
    """保存してある画像を開いて、番号を置く側を決め直す。"""
    image = Image(source)
    surface = Surface(image.width, image.height)
    surface.picture(image, 0, 0, image.width, image.height)
    return quiet_side(step, surface)


def hide(surface: Surface, x, y, width, height) -> None:
    """下の絵がうっすら残らないよう、角は丸めず、なめらかに描かれるふちの分だけ広げる。"""
    surface.fill(Path().round_rect(x - 1, y - 1, width + 2, height + 2, 0), MASK)


def paint(surface: Surface, image: Image, step: dict, number: int, x: float, y: float, zoom: float,
          marked: bool = True) -> None:
    """見せる範囲を、(x, y) を左上に zoom 倍で描く。number が 0 なら、枠だけで番号は描かない。"""
    left, top, wide, tall = view_of(step)
    size = max(1, round(wide * zoom)), max(1, round(tall * zoom))      # 右と下の端の画素に、地の色が混ざらないように
    surface.picture(image, x, y, *size, (left, top, wide, tall))
    surface.clip(Path().round_rect(x, y, *size, 0))
    for mx, my, mw, mh in step["masks"]:
        hide(surface, x + (mx - left) * zoom, y + (my - top) * zoom, mw * zoom, mh * zoom)
    found = marks(step) if marked else None
    if found:
        (bx, by, bw, bh), line, (cx, cy, radius) = found
        line = max(2.0 if number else 1.5, line * zoom)
        if not number:                       # 小さな絵では、枠の中が見えるように外へ広げる
            bx, by, bw, bh = bx - line / zoom, by - line / zoom, bw + 2 * line / zoom, bh + 2 * line / zoom
        radius = max(8.0, radius * zoom)
        surface.stroke(Path().round_rect(x + bx * zoom + line / 2, y + by * zoom + line / 2,
                                         max(1, bw * zoom - line), max(1, bh * zoom - line),
                                         line * 1.6), RED, line)
        if number:
            cx, cy = x + cx * zoom, y + cy * zoom
            surface.circle(cx, cy, radius, "#ffffff")
            surface.circle(cx, cy, radius * 0.9, RED)
            font = Font(FAMILIES, radius * (1.1 if number < 10 else 0.95), True)
            surface.text(cx, cy, str(number), font, "#ffffff", "c")
    surface.clip(None)


def bring(source, target) -> list[int]:
    """手元の画像や写真を、手順の画像として target に置く。幅と高さを返す。"""
    image = Image(source, upright=True)
    shrink = min(1, LARGEST / max(image.width, image.height))
    size = [max(1, round(side * shrink)) for side in (image.width, image.height)]
    surface = Surface(*size)
    surface.clear("#ffffff")
    surface.picture(image, 0, 0, *size)
    surface.save(target)
    return size


def bitmap_file(data: bytes) -> bytes:
    """コピーした画像（Windows の CF_DIB）を、BMP ファイルの中身にする。説明の部分は、どのアプリでも読める40バイトの形にそろえる。"""
    head, _, _, _, depth, packing, _, _, _, colors = struct.unpack_from("<IiiHHIIiiI", data)
    masks = 12 if packing == 3 else 0        # 色の並び順。長い形でも、同じ所にある
    table = max(head, 40 + masks)
    dots = table + 4 * (colors or (1 << depth if depth <= 8 else 0))
    lead = struct.pack("<I", 40) + data[4:40 + masks] + data[table:dots]
    return struct.pack("<2sIHHI", b"BM", 14 + len(lead) + len(data) - dots, 0, 0, 14 + len(lead)) + lead + data[dots:]


def export(source, step: dict, number: int, target, marked: bool = True) -> tuple[int, int]:
    """書き出す画像を target に作る。塗りつぶしは画素ごと置き換わり、下の絵は残らない。"""
    _, _, wide, tall = map(round, view_of(step))
    surface = Surface(wide, tall)
    surface.clear("#ffffff")
    paint(surface, Image(source), step, number, 0, 0, 1, marked)
    surface.save(target)
    return wide, tall
