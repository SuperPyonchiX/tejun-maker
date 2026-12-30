"""書き出し。前に書き出した所は、手直しされていなければ入れ替え、手直しされていれば触らずに新しいフォルダーを作る。"""

import hashlib
import re
import shutil
import tempfile
from pathlib import Path

from . import picture
from .guide import Guide
from .page import write_page

ENDINGS = {"markdown": ".md", "html": ".html", "slides": ".pptx"}


def safe_name(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", title).strip(" .")[:60].strip(" .") or "手順書"
    return "_" + name if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", name) else name


def fresh_folder(parent: Path, name: str) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    for number in range(1, 1000):
        folder = parent / (name if number == 1 else f"{name}_{number}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise OSError(f"{parent} に同じ名前のフォルダーが多すぎます")


def _mark(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def last_folder(guide: Guide, parent: Path) -> Path | None:
    """入れ替えてよい、前の書き出し。題か場所を変えたとき、中のファイルが手直しされているときは None。"""
    files, name = guide.exported.get("files"), safe_name(guide.title)
    folder = Path(guide.exported.get("folder") or "")
    if not files or folder.parent != parent or not re.fullmatch(re.escape(name) + r"(_\d+)?", folder.name) \
            or not folder.is_dir():
        return None
    try:
        for file, mark in files.items():
            path = folder / file
            if path.exists():
                if _mark(path) != mark:
                    return None
                with open(path, "r+b"):      # ほかのアプリで開いていると、ここで失敗する
                    pass
    except OSError:
        return None
    return folder


def export(guide: Guide, kinds: list[str], parent: Path, tell=lambda done, whole: None) -> list[Path]:
    """作ったファイルを返す。先頭のファイルのフォルダーを開けば、全部見える。tell には、進み具合を渡す。"""
    name, whole = safe_name(guide.title), len(guide.steps) * (1 + ("slides" in kinds))
    with tempfile.TemporaryDirectory(prefix="tejun-") as work:
        made, done = Path(work), 0

        def step_done():
            nonlocal done
            done += 1
            tell(done, whole)
        images = made / "images"
        images.mkdir()
        for number, step in enumerate(guide.steps, 1):
            if step["image"]:
                try:
                    picture.export(guide.picture(step), step, number, images / f"{number:02}.png")
                except OSError as error:
                    raise OSError(f"手順 {number} の画像を書き出せません。撮り直すか、手順を消してください（{error}）") from error
            step_done()
        for kind, write in (("markdown", write_markdown), ("html", write_page)):
            if kind in kinds:
                write(guide, made / f"{name}{ENDINGS[kind]}", images)
        if "slides" in kinds:
            from .slides import write_slides
            write_slides(guide, made / f"{name}{ENDINGS['slides']}", step_done)
        if "markdown" not in kinds:
            shutil.rmtree(images)
        return _place(guide, made, name, parent, kinds)


def _place(guide: Guide, made: Path, name: str, parent: Path, kinds: list[str]) -> list[Path]:
    files = {path.relative_to(made).as_posix(): _mark(path) for path in made.rglob("*") if path.is_file()}
    folder = last_folder(guide, parent)
    if folder:
        for old in set(guide.exported["files"]) - set(files):
            (folder / old).unlink(missing_ok=True)
        if not any((folder / "images").glob("*")) and (folder / "images").is_dir():
            (folder / "images").rmdir()
    else:
        folder = fresh_folder(parent, name)
    for file in files:
        (folder / file).parent.mkdir(exist_ok=True)
        shutil.copyfile(made / file, folder / file)
    guide.exported = {"folder": str(folder), "files": files, "of": guide.stamp()}
    guide.save()
    return [folder / f"{name}{ending}" for kind, ending in ENDINGS.items() if kind in kinds]


def _escape(text: str) -> str:
    """Markdown の記号として読まれないようにする。"""
    text = re.sub(r"([\\`*_\[\]<>|])", r"\\\1", text)
    return re.sub(r"(?m)^(\s*)([#>+-]|\d+\.)(\s)", r"\1\\\2\3", text)


def _lines(text: str) -> str:
    """改行を、そのまま改行として残す。"""
    return "  \n".join(_escape(line) for line in text.strip().split("\n"))


def write_markdown(guide: Guide, path: Path, images: Path) -> Path:
    """見出しの並びは markdown-doc の手順書に合わせる。文書の題はファイル名が持つので、見出しにしない。

    記録から分からないこと（必要なもの・うまくいかないとき）は、作り話になるので書かない。
    """
    day = guide.made.partition(" ")[0]
    parts = ["# はじめに", "",
             _lines(guide.goal) if guide.goal.strip() else f"「{_escape(guide.title)}」の手順を示す。", "",
             "| 項目 | 内容 |", "|---|---|"]
    if guide.system:
        parts.append(f"| 対象環境 | {_escape(guide.system)} |")
    parts += [f"| 動作確認日 | {day}（操作を記録した日） |", f"| 手順の数 | {len(guide.steps)} |", "",
              "# 手順", ""]
    for number, step in enumerate(guide.steps, 1):
        words = " ".join(step["text"].split()) or "（手順の文がありません）"
        parts += [f"## ステップ{number}：{_escape(words)}", ""]
        if step["note"].strip():
            parts += [_lines(step["note"]), ""]
        if step["image"]:
            alt = re.sub(r"[\[\]\\]", "", words)
            parts += [f"![ステップ{number}の画面。{alt}]({images.name}/{number:02}.png)", ""]
    path.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8", newline="\n")
    return path
