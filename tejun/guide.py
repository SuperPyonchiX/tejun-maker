"""手順書の中身と、その保存。1件が1つのフォルダーで、guide.json と画像が入る。"""

import copy
import json
import os
import re
import time
from pathlib import Path

DEFAULTS = {
    "theme": "dark",             # dark / light / auto（Windows に合わせる）
    "range": "window",           # window（使っている窓だけ）/ screen（画面全体）
    "kinds": ["markdown", "html"],        # markdown / html / slides。0.3 までの formats（既定がスライド入り）は引き継がない
    "typed": "write",            # write（打った文字を文に書く）/ hide（書かない）
    "output": "",                # 書き出す場所。空なら、ユーザーのフォルダーの「手順書」
    "window": "",                # 本体の窓の大きさと場所。「1240x760+100+80」か、最大化なら「zoomed」
    "bar": [],                   # 記録中のバーを動かした所。画面の中での割合 [横, 縦]
}
STEP = {
    "image": "", "kind": "click", "app": "", "text": "", "note": "",      # 画像の無い手順は、文だけ
    "size": [0, 0],              # 画像の幅と高さ
    "scale": 1.0,                # 撮った画面の拡大率。枠の太さに使う
    "box": None,                 # 赤い枠 [左, 上, 幅, 高さ]
    "side": "",                  # 番号を置く側（picture.SIDES）。空なら、置ける所に置く
    "crop": None,                # 見せる範囲。None なら全部
    "masks": [],                 # あとから塗りつぶす所。書き出すときに焼き込む
    "hidden": 0,                 # 撮ったときに塗りつぶしたパスワード欄の数。元の画像にも残っていない
    "read": "",                  # 名前を決めきれずに作った文。直されずに同じままなら、確かめてもらう
    "unsure": False,             # パスワード欄があるかを、確かめきれなかった
}
UNDO_LIMIT = 50


def data_dir() -> Path:
    base = os.environ.get("TEJUN_DATA")
    path = Path(base) if base else Path(
        os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "tejun-maker"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_folder() -> Path:
    """書き出す場所。「ドキュメント」は OneDrive に上がることがあるので、その外に置く。"""
    return Path(os.environ.get("TEJUN_OUTPUT") or Path.home() / "手順書")


def write_json(path: Path, value) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def read_json(path: Path, fallback):
    """壊れたファイルは消さずに別名で残す。"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return fallback
    except (OSError, ValueError):
        try:
            os.replace(path, path.with_suffix(".broken.json"))
        except OSError:
            pass
        return fallback


def new_name() -> str:
    """手順書のフォルダーの名前。並べると、作った順になる。"""
    return time.strftime("%Y%m%d-%H%M%S-") + os.urandom(4).hex()


def today() -> str:
    now = time.localtime()
    return f"{now.tm_mon}月{now.tm_mday}日"


def folded(text: str) -> str:
    """全角と半角、大文字と小文字の違いを無くす。"""
    import unicodedata
    return unicodedata.normalize("NFKC", text).casefold()


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "config.json"
        stored = read_json(self.path, {})
        stored = stored if isinstance(stored, dict) else {}
        self.values = {key: stored[key] if type(stored.get(key)) is type(default) else default
                       for key, default in DEFAULTS.items()}

    def __getitem__(self, key):
        return self.values[key]

    def update(self, **changes) -> None:
        for key in changes:
            if key not in DEFAULTS:
                raise KeyError(key)
        self.values.update(changes)
        write_json(self.path, self.values)


class Guide:
    def __init__(self, folder: Path, data: dict | None = None):
        self.folder = folder
        data = data or {}
        self.title = str(data.get("title", ""))
        self.goal = str(data.get("goal", ""))
        self.made = str(data.get("made", "")) or time.strftime("%Y-%m-%d %H:%M")
        self.system = str(data.get("system", ""))
        exported = data.get("exported")      # 最後の書き出し。{"folder": 場所, "files": {名前: 中身の印}, "of": 中身の印}
        self.exported = exported if isinstance(exported, dict) else {}
        self.steps = [{**copy.deepcopy(STEP), **step} for step in data.get("steps", [])
                      if isinstance(step, dict)]
        self.past: list = []
        self.future: list = []

    # --- 保存 ---

    @classmethod
    def new(cls, library: Path) -> "Guide":
        guide = cls(library / new_name())
        guide.title = f"{today()} の記録"
        guide.folder.mkdir(parents=True)
        guide.save()
        return guide

    @classmethod
    def load(cls, folder: Path) -> "Guide | None":
        data = read_json(folder / "guide.json", None)
        return cls(folder, data) if isinstance(data, dict) else None

    def save(self) -> None:
        write_json(self.folder / "guide.json", {
            "title": self.title, "goal": self.goal, "made": self.made, "system": self.system,
            "exported": self.exported, "steps": self.steps})

    def picture(self, step: dict) -> Path:
        return self.folder / step["image"]

    @property
    def named(self) -> bool:
        """題を付けたか。付けないまま書き出すと、何の手順書か分からない。"""
        return bool(self.title.strip()) and not re.fullmatch(r"(\d+月\d+日 (\d+:\d+ )?の記録|.*の操作（\d+月\d+日）)", self.title)

    def suggest(self) -> None:
        """記録し終えたとき、題がまだなら、いちばん多く使ったアプリの名前を入れる。"""
        apps = [step["app"] for step in self.steps if step["app"]]
        if apps and re.fullmatch(r"\d+月\d+日 の記録", self.title):
            self.title = f"{max(apps, key=apps.count)}の操作（{today()}）"

    def holds(self, words: str) -> bool:
        """空白で区切った言葉を、題・目的・手順のどこかに全部含むか。"""
        text = folded("\n".join([self.title, self.goal, *(f"{step['text']}\n{step['note']}" for step in self.steps)]))
        return all(word in text for word in folded(words).split())

    def stamp(self) -> str:
        """書き出すものの中身の印。変わっていれば、書き出した後に直したと分かる。"""
        import hashlib
        shown = [[step[name] for name in ("image", "text", "note", "box", "side", "crop", "masks")] for step in self.steps]
        return hashlib.sha256(json.dumps([self.title, self.goal, self.system, shown]).encode()).hexdigest()[:16]

    # --- 直す。change() の前に、元に戻すための控えを取る ---

    def _state(self):
        return copy.deepcopy((self.title, self.goal, self.system, self.steps))

    def mark(self) -> None:
        self.past.append(self._state())
        del self.past[:-UNDO_LIMIT]
        self.future.clear()

    def undo(self) -> bool:
        return self._travel(self.past, self.future)

    def redo(self) -> bool:
        return self._travel(self.future, self.past)

    def _travel(self, source: list, target: list) -> bool:
        if not source:
            return False
        target.append(self._state())
        self.title, self.goal, self.system, self.steps = source.pop()
        self.save()
        return True

    def change(self, step: dict, **values) -> None:
        self.mark()
        step.update(values)
        self.save()

    def put(self, at: int, **values) -> None:
        """自分で書いた手順を足す。"""
        self.mark()
        self.steps.insert(at, {**copy.deepcopy(STEP), **values})
        self.save()

    def alike(self, step: dict, area: list) -> list[dict]:
        """同じ大きさの画面で、area をまだ塗っていない、ほかの手順。同じ所に、同じものが写っていることが多い。"""
        return [one for one in self.steps if one is not step and one["image"] and one["size"] == step["size"]
                and area not in one["masks"]]

    def hide_in(self, steps: list[dict], area: list) -> None:
        """まとめて塗る。元に戻すときも、まとめて戻る。"""
        self.mark()
        for step in steps:
            step["masks"] = [*step["masks"], area]
        self.save()

    def remove(self, at: int) -> None:
        self.mark()
        del self.steps[at]
        self.save()

    def move(self, at: int, to: int) -> int:
        to = max(0, min(len(self.steps) - 1, to))
        if to != at:
            self.mark()
            self.steps.insert(to, self.steps.pop(at))
            self.save()
        return to

    def add(self, step: dict, at: int | None = None) -> None:
        """記録した手順を足す。控えは取らない（記録した画像は、元に戻す対象にしない）。"""
        self.steps.insert(len(self.steps) if at is None else at, {**copy.deepcopy(STEP), **step})
        self.past.clear()
        self.future.clear()
        self.save()

    def clean(self) -> None:
        """どの手順からも使われていない画像を消す。開き直したら、元に戻す控えは無いので安全。"""
        used = {step["image"] for step in self.steps}
        for path in self.folder.glob("*.png"):
            if path.name not in used:
                path.unlink(missing_ok=True)


def _remove(folder: Path) -> None:
    import shutil
    shutil.rmtree(folder, ignore_errors=True)


class Library:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or data_dir() / "guides"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.trash = self.folder.with_name(self.folder.name + "-trash")
        if self.trash.exists():              # 前に動かしたときに消した分
            _remove(self.trash)

    def guides(self) -> list[Guide]:
        """新しい順。"""
        folders = [path.parent for path in self.folder.glob("*/guide.json")]
        if len(folders) < 9:
            found = [Guide.load(folder) for folder in folders]
        else:                                # しばらく開いていないファイルは、1つずつだとウイルス対策の検査を待たされる
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(8) as pool:
                found = list(pool.map(Guide.load, folders))
        return sorted((guide for guide in found if guide), key=lambda g: g.folder.name, reverse=True)

    def new(self) -> Guide:
        return Guide.new(self.folder)

    def copy(self, guide: Guide) -> Guide:
        """写しを作る。書き出した場所は引き継がない。"""
        import shutil
        made = Guide(self.folder / new_name(), {})
        shutil.copytree(guide.folder, made.folder, copy_function=shutil.copyfile)
        made = Guide.load(made.folder)
        made.title, made.exported = f"{guide.title}（写し）", {}
        made.save()
        return made

    def throw(self, guide: Guide):
        """よけておき、次に起動したときに本当に消す。返す関数を呼ぶと、元に戻る。"""
        self.trash.mkdir(exist_ok=True)
        aside = self.trash / guide.folder.name
        os.replace(guide.folder, aside)
        return lambda: os.replace(aside, guide.folder)

    def remove(self, guide: Guide) -> None:
        """すぐに消す。中身の無い記録を片付けるときだけ使う。"""
        if guide.folder.parent == self.folder:
            _remove(guide.folder)
