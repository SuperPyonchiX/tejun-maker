"""押した物から、手順の1行を作る。Windows には触らない。"""

import re
from dataclasses import dataclass, replace

from .spell import agreed, alike, plain, same

# UI Automation の部品の種類
BUTTON, CHECK, COMBO, EDIT, LINK, LIST_ITEM = 50000, 50002, 50003, 50004, 50005, 50007
MENU_ITEM, RADIO, SPINNER, TAB, TREE_ITEM = 50011, 50013, 50016, 50019, 50024
DATA_ITEM, DOCUMENT, SPLIT, HEADER_ITEM = 50029, 50030, 50031, 50035
PRESSABLE = {BUTTON, CHECK, COMBO, EDIT, LINK, LIST_ITEM, MENU_ITEM, RADIO, SPINNER, TAB, TREE_ITEM,
             DATA_ITEM, SPLIT, HEADER_ITEM}
WHOLE = {50032, 50033}                       # 窓と、その中の区画。何もない所を押すと、これになる
CHOSEN = {LIST_ITEM, TREE_ITEM, DATA_ITEM, RADIO}
LABELED = {BUTTON, SPLIT, MENU_ITEM, TAB, LINK}     # 画面に名前がそのまま書いてあるはずの物
UNREADABLE = {EDIT, COMBO, SPINNER, DOCUMENT} | WHOLE    # 見えている文字は、名前ではなく中身
LONGEST = 40
WHOLE_VALUE = 60                             # 欄の中身がこれより長いときは、足した所だけを書く
SHORTCUT = re.compile(r"[\s,、（(]+(?:(?:(?:Ctrl|Shift|Alt|Win)\s*\+\s*)+\S{1,12}?|F\d{1,2})[)）]?$", re.I)


@dataclass(frozen=True)
class Target:
    """押した物。rect は画面での (左, 上, 右, 下)。"""
    name: str = ""
    role: int = 0
    rect: tuple = ()
    password: bool = False
    tip: str = ""                            # 指していると出る説明
    guessed: bool = False                    # 画像の文字と比べて、名前を決めきれなかった


def tidy(name: str) -> str:
    """「保存(&S)...\\tCtrl+S」を「保存」にする。"""
    name = name.partition("\t")[0]
    name = re.sub(r"\s+", " ", name).strip()
    name = SHORTCUT.sub("", name)
    name = re.sub(r"\s*[（(]&?[A-Za-z0-9][)）]", "", name)
    name = re.sub(r"&(?=\w)", "", name)
    name = re.sub(r"(\.\.\.|…)$", "", name).strip()
    return name if len(name) <= LONGEST else name[:LONGEST - 1] + "…"


def _telling(text: str) -> bool:
    """名前として使えそうな文字か。絵を文字と読み違えた1〜2文字や、数字だけのものは使わない。"""
    letters = [c for c in text if c.isalpha()]
    return len(letters) * 2 >= len(plain(text)) and len(letters) >= (2 if any(ord(c) > 0x2FF for c in letters) else 3)


def settle(target: Target, readings: list[list], x: int) -> Target:
    """アプリが答えた名前を、画面に見える文字と比べて決める。違う名前を答えるアプリや、名前を答えないアプリがある。

    readings は、押した物の中に見える文字を何度か読んだ結果。1回分は (左, 右, 文字) の並び。x は押した所。
    """
    if target.password or target.role in UNREADABLE:
        return target
    texts = []
    for seen in readings:
        parts = [part for part in seen if _telling(part[2])]
        if target.role in LABELED:
            texts.append(" ".join(part[2] for part in parts))
        else:                                # 横に長い一覧の行は、押した所にいちばん近い文字だけ
            texts.append(min(parts, key=lambda part: max(part[0] - x, x - part[1], 0), default=(0, 0, ""))[2])
    told = bool(tidy(target.name))
    if told and target.role not in LABELED:
        return target
    text, sure = agreed(texts)
    seen = [alike(target.name, one) for one in texts if one]
    if told and (same(target.name, text) if sure else sum(seen) * 2 >= len(seen) > 0):
        return target
    if told and not sure and not any(ord(c) > 0x2FF for c in target.name):
        return target                        # 日本語の読み取りは、英字をよく間違える。よく使う言葉のときだけ信じる
    if text:
        return replace(target, name=text, guessed=not sure)
    if told:                                 # 違う文字が見えているのに、読み切れなかった
        return replace(target, guessed=any(texts))
    return replace(target, name=tidy(target.tip.strip().partition("\n")[0]))


def written(base: str, value: str) -> str:
    """欄の中身が base から value に変わったときに、打った文字とみなす所。"""
    if len(value) <= WHOLE_VALUE and "\n" not in value.strip():
        return value.strip()
    start = 0
    while start < min(len(base), len(value)) and base[start] == value[start]:
        start += 1
    end = 0
    while end < min(len(base), len(value)) - start and base[-1 - end] == value[-1 - end]:
        end += 1
    return value[start:len(value) - end].strip()


def typed(target: Target, text: str, app: str = "", cleared: bool = False) -> str:
    """文字を打った手順の文。text は打った文字で、分からなければ空。cleared は、もとの文字を消して空にしたとき。"""
    name = "" if target.role in WHOLE else tidy(target.name)
    where = f"「{name}」" if name else "パスワードの欄" if target.password else "赤い枠の所"
    lead, text = f"{app}で" if app else "", re.sub(r"\s+", " ", text).strip()
    if cleared and not text:
        return f"{lead}{where}の文字を消す"
    if not text:
        return f"{lead}{where}に" + ("入力する" if name or target.password else "文字を入力する")
    text = text if len(text) <= LONGEST else text[:LONGEST - 1] + "…"
    if target.role == COMBO:
        return f"{lead}{where}で「{text}」を選ぶ"
    return f"{lead}{where}に「{text}」と入力する"


def sentence(kind: str, target: Target, app: str = "") -> str:
    """app は、前の手順と違うアプリに移ったときだけ渡す。"""
    name = "" if target.role in WHOLE else tidy(target.name)
    lead = f"{app}で" if app else ""
    if kind == "shot":
        return f"{app}の画面を確かめる" if app else "画面を確かめる"
    if not name:
        what = "パスワードの欄" if target.password else "赤い枠の所"
        if target.password or (target.role == EDIT and kind == "click"):
            return f"{lead}{what}に入力する"
        return lead + what + {"right": "を右クリックする", "double": "をダブルクリックする",
                              "drag": "からドラッグする"}.get(kind, "をクリックする")
    quoted = f"「{name}」"
    if kind == "drag":
        return f"{lead}{quoted}をドラッグする"
    if target.password or (target.role in (EDIT, SPINNER) and kind in ("click", "double")):
        return f"{lead}{quoted}に入力する"
    if kind == "right":
        return f"{lead}{quoted}を右クリックする"
    if kind == "double":
        return f"{lead}{quoted}をダブルクリックする"
    if target.role == CHECK:
        return f"{lead}{quoted}のチェックを切り替える"
    if target.role == COMBO:
        return f"{lead}{quoted}の一覧を開く"
    if target.role == TAB:
        return f"{lead}{quoted}のタブを開く"
    if target.role in CHOSEN:
        return f"{lead}{quoted}を選ぶ"
    return f"{lead}{quoted}をクリックする"


def frame_for(rect: tuple, point: tuple, picture: tuple, scale: float, big: bool = False) -> list[int]:
    """赤い枠の (左, 上, 幅, 高さ)。押した物が大きすぎる・分からないときは、押した所のまわりを囲む。

    big なら、大きくてもそのまま囲む。rect・point・picture は画面での位置。返すのは picture の左上からの位置。
    """
    left, top, right, bottom = picture
    width, height = right - left, bottom - top
    fits = rect and rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]
    if fits:
        wide, tall = rect[2] - rect[0], rect[3] - rect[1]
        fits = 4 <= wide and 4 <= tall and (big or wide * tall <= width * height * 0.35)
    if fits:
        pad = round(4 * scale)
        box = [rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad]
    else:
        half = round(26 * scale)
        box = [point[0] - half, point[1] - half, point[0] + half, point[1] + half]
    x, y = max(left, box[0]), max(top, box[1])
    x2, y2 = min(right, box[2]), min(bottom, box[3])
    return [x - left, y - top, max(1, x2 - x), max(1, y2 - y)]
