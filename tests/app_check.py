"""ふだんのアプリ（Edge・Excel・Word）で、文字の入力が手順になるかを確かめる。合わせて2分ほど、マウスとキーボードに触らない。

    python tests/app_check.py <結果を置くフォルダー> [--wait 秒] [edge] [excel] [word]

開くのは、結果のフォルダーに作った確認用のファイルだけ。Edge は新しい設定で開き、いつもの設定や履歴は使わない。
Excel と Word は、もう開いていれば飛ばす。打つ文字は、確認用の窓が前に出ているときだけ送る。
終了コードは、0 が全部合格、1 が不合格あり、2 が途中で中止。3 は、合格したが飛ばしたアプリがある。
"""

import contextlib
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OFFICE = "http://schemas.openxmlformats.org"
KANJI = r"[^\x00-\x7f」]+"        # 変換した文字。候補の並びは PC によって違う


def make_file(path: Path, cells: str = "") -> Path:
    """空の .xlsx か .docx。cells は、表に入れておくセルの XML。"""
    sheet = path.suffix == ".xlsx"
    folder, main, kind = ("xl", "workbook.xml", "spreadsheetml.sheet") if sheet else (
        "word", "document.xml", "wordprocessingml.document")
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    office = "application/vnd.openxmlformats-officedocument."
    parts = {"_rels/.rels": f'<Relationships xmlns="{OFFICE}/package/2006/relationships"><Relationship Id="rId1" '
                            f'Type="{OFFICE}/officeDocument/2006/relationships/officeDocument" Target="{folder}/{main}"/>'
                            "</Relationships>"}
    types = f'<Override PartName="/{folder}/{main}" ContentType="{office}{kind}.main+xml"/>'
    if sheet:
        name = f'xmlns="{OFFICE}/spreadsheetml/2006/main" xmlns:r="{OFFICE}/officeDocument/2006/relationships"'
        parts["xl/workbook.xml"] = f'<workbook {name}><sheets><sheet name="確認" sheetId="1" r:id="rId1"/></sheets></workbook>'
        parts["xl/worksheets/sheet1.xml"] = f"<worksheet {name}><sheetData>{cells}</sheetData></worksheet>"
        parts["xl/_rels/workbook.xml.rels"] = (
            f'<Relationships xmlns="{OFFICE}/package/2006/relationships"><Relationship Id="rId1" '
            f'Type="{OFFICE}/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        types += f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{office}spreadsheetml.worksheet+xml"/>'
    else:
        parts["word/document.xml"] = (f'<w:document xmlns:w="{OFFICE}/wordprocessingml/2006/main"><w:body><w:p/><w:p/>'
                                      "</w:body></w:document>")
    parts["[Content_Types].xml"] = (
        f'<Types xmlns="{OFFICE}/package/2006/content-types"><Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{types}</Types>')
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in parts.items():
            archive.writestr(name, head + text)
    return path


def program(name: str) -> str:
    import winreg
    for root in winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER:
        try:
            with winreg.OpenKey(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}") as key:
                return winreg.QueryValueEx(key, "")[0].strip('"')
        except OSError:
            continue
    return ""


class Stage:
    """開いたアプリの窓と、その間の記録。"""

    def __init__(self, name: str, output: Path, title: str, command: list):
        from tejun import recorder, screen
        from tejun.win import user32
        from windows_check import Driver
        self.name, self.title, self.command, self.screen, self.user32 = name, title, command, screen, user32
        self.folder = output / name
        self.folder.mkdir(parents=True, exist_ok=True)
        self.drive = Driver(SimpleNamespace(root=SimpleNamespace(update=lambda: None)))
        self.events: list = []
        self.maker = recorder.Recorder(self.folder, False, lambda what, value: self.events.append((what, value)))
        enter = self.maker.typist._enter

        def noted(looker, thing, target, window, now):
            field = enter(looker, thing, target, window, now)
            print(f"    打つ所: {field.kind or '（対象外）'}  種類 {target.role}  名前 {target.name[:30]!r}  {target.rect}")
            return field
        self.maker.typist._enter = noted
        watch, seen = self.maker.typist._watch, [None]

        def traced(looker, field, keyed, now):
            """欄の中身の移り変わり。不合格のときに、もう一度動かさなくても原因をたどれるように残す。"""
            watch(looker, field, keyed, now)
            pending = self.maker.typist.pending
            rect, choosing = field.target.rect, screen.choosing()
            over = screen.over(self.user32.GetAncestor(field.window, 2), rect, rect, screen.scale_at(rect[:2]), os.getpid())
            names = [sorted({f"{screen.class_of(one)}（{screen.program_of(screen.process_of(one))}）" for _, one in places})
                     for places in (pending.over if pending else [], over)]
            self.chosen |= choosing or bool(names[1])        # 候補の窓が名乗る種類は、Windows の版で違う
            state = len(field.value), looker.composing(field.thing), choosing, field.still, bool(pending), *names
            if state != seen[0]:
                seen[0] = state
                print(f"      {time.monotonic() % 1000:.3f}  文字数 {state[0]}  変換中 {state[1]}  候補 {state[2]}  "
                      f"変わらない操作 {state[3]}  手順の候補 {state[4]}  重なる窓 写し {state[5]} いま {state[6]}")
        self.maker.typist._watch = traced
        self.recording = self.kana = False       # kana は、日本語入力をオンにして打つ間
        self.chosen = False                  # 変換の候補の窓を見つけられたか

    def find(self):
        return next((one for one, _ in self.screen.layers(os.getpid())
                     if self.title in self.screen.title_of(one)), None)

    def open(self) -> bool:
        subprocess.Popen(self.command)
        if not self.drive.wait(self.find, 40):
            print(f"{self.name} の窓が開きませんでした")
            return False
        self.drive.pump(4)
        self.drive.lift(self.find())
        return True

    def start(self, at: tuple) -> bool:
        if self.screen.root_at(at) != self.find():
            print(f"{self.name} の窓が、ほかの窓に隠れています")
            return False
        self.maker.start()
        self.recording = True
        self.drive.click(*at)
        self.drive.pump(0.6)
        if self.user32.GetForegroundWindow() != self.find():
            print(f"{self.name} が前に出ませんでした")
            return False
        self.drive.only = self.find()
        return True

    def type(self, text: str, gap: float = 0.04) -> None:
        """英数字を打つ。日本語入力がオンのまま始まるアプリもある（Word）。"""
        from windows_check import Ime
        with Ime(self.drive, False) if not self.kana else contextlib.nullcontext():
            self.drive.type(text, gap)
        self.drive.pump(0.5)

    def steps(self) -> list[dict]:
        return [value for what, value in self.events if what == "step"]

    def close(self, save: bool) -> None:
        import ctypes
        if self.recording:
            self.maker.stop()
        self.drive.pump(0.5)
        window = self.find()
        if window and save and self.user32.GetForegroundWindow() == window:      # 保存を聞かれないように
            for code, flag in (0x11, 0), (0x53, 0), (0x53, 2), (0x11, 2):
                ctypes.windll.user32.keybd_event(code, 0, flag, 0)
                self.drive.pump(0.05)
            self.drive.pump(3)
        if window:
            self.user32.PostMessageW(window, 0x0010, 0, 0)
            if not self.drive.wait(lambda: not self.find(), 10):
                print(f"{self.name} の確認用の窓が、閉じずに残りました")

    def report(self) -> list[str]:
        for step in self.steps():
            print(f"  {step['kind']}  {step['text']}  枠 {step['box']}  画像 {step['image']}")
        for what, value in self.events:
            if what == "problem":
                print("  注意:", value)
        return [step["text"] for step in self.steps() if step["kind"] == "type"]


def edge(output: Path) -> bool:
    from windows_check import HOME, Ime, check
    path = program("msedge.exe")
    if not path:
        return False
    stage = Stage("edge", output, "確認用のページ", [
        path, f"--user-data-dir={output / 'edge-data'}", "--no-first-run", "--disable-sync", "--window-size=700,640",
        "--window-position=20,10", f"--app={(ROOT / 'tests/page.html').as_uri()}"])
    try:
        if not stage.open():
            return False
        left, top, right, _ = stage.screen.rect_of(stage.find())
        if not stage.start(((left + right) // 2, top + round(90 * stage.screen.scale_at((left + 50, top + 50))))):
            return False
        for text in "abc 123", "\tsecret9", "\tline one", "\tmemo text", "\tok\n", "y\n", f"abc{HOME}\b", "xyz":
            stage.type(text)
        with Ime(stage.drive) as ime:
            if ime.on:
                stage.kana = True
                ime.give_up("aiueo")
                ime.convert("kaigi")
                stage.type("\n")
    finally:
        stage.close(False)
    texts = stage.report()
    chat = f"xyz{KANJI}" if ime.on else "xyz"
    for wanted in ("「件名」に「abc 123」と", "「合言葉」に", "「本文」に「line one」と", "「メモ」に「memo text」と",
                   "「チャット」に「ok」と", "「チャット」に「y」と", f"「チャット」に「{chat}」と"):
        check(f"Edge: {wanted}入力する", any(re.search(wanted + "入力する$", text) for text in texts))
    check("Edge: 打った手順は7つだけ", len(texts) == 7, len(texts))
    check("Edge: パスワードの文字が残らない", "secret" not in json.dumps(stage.steps()))
    check("Edge: パスワード欄が塗られている", all(step["hidden"] for step in stage.steps()),
          [step["hidden"] for step in stage.steps()])
    return True


def excel(output: Path) -> bool:
    from tejun.look import Looker
    from tejun.words import DATA_ITEM
    from windows_check import ESCAPE, Ime, check, popup
    path = program("excel.exe")
    if not path or popup("XLMAIN"):
        return False
    file = make_file(output / "確認用の表.xlsx")
    stage = Stage("excel", output, file.stem, [path, "/x", str(file)])
    try:
        if not stage.open():
            return False
        left, top, right, bottom = stage.screen.rect_of(stage.find())
        looker, cell = Looker(), None
        for y in range(top + 100, bottom - 40, 8):       # 表のいちばん上のセルを探す
            found = looker.at((left + 80, y))
            if found.role == DATA_ITEM and re.fullmatch(r"[A-Z]+\d+", found.name):    # 列の見出しは、名前が英字だけ
                cell = found
                break
        if not cell:
            print("セルが見つかりませんでした", left, top, right, bottom)
            return False
        print("    最初のセル:", cell)
        x, y, high = (cell.rect[0] + cell.rect[2]) // 2, (cell.rect[1] + cell.rect[3]) // 2, cell.rect[3] - cell.rect[1]
        if not stage.start((x, y)):
            return False
        for text in "abc\n", "=1+2\n", f"zzz{ESCAPE}":
            stage.type(text)
        with Ime(stage.drive) as ime:
            if ime.on:
                stage.kana = True
                ime.convert("kaigi")
                stage.type("\n")
        stage.kana = False
        stage.type("last")
        stage.drive.click(x, y + high * 8)
    finally:
        stage.close(True)
    texts = stage.report()
    for wanted in ("「abc」と", r"「=1\+2」と", *([f"「{KANJI}」と"] if ime.on else []), "「last」と"):
        check(f"Excel: {wanted}入力する", any(re.search(f"」に{wanted}入力する$", text) for text in texts))
    check("Excel: やめた入力は残らない", not any("zzz" in text for text in texts))
    check("Excel: 打った手順の数", len(texts) == 3 + ime.on, len(texts))
    from tejun.app import App
    from tejun.guide import Library
    app = App.__new__(App)                   # 手順の並べ方だけを使う
    app.guide, app.at, app.first, app.overlay = Library(output / "excel-guide").new(), 0, 0, None
    for step in stage.steps():
        app._keep(dict(step))
    ordered = [step["text"] for step in app.guide.steps]
    check("Excel: 打った順に並ぶ", "「last」と" in ordered[-2] and ordered[-1].endswith("を選ぶ"), ordered)
    return True


def word(output: Path) -> bool:
    from windows_check import Ime, check, popup
    path = program("winword.exe")
    if not path or popup("OpusApp"):
        return False
    file = make_file(output / "確認用の文書.docx")
    stage = Stage("word", output, file.stem, [path, "/w", str(file)])
    try:
        if not stage.open():
            return False
        left, top, right, bottom = stage.screen.rect_of(stage.find())
        at = (left + right) // 2, top + (bottom - top) * 6 // 10
        if not stage.start(at):
            return False
        stage.type("abc def")
        with Ime(stage.drive) as ime:
            if ime.on:
                ime.give_up("aiueo")
                ime.convert("kaigi")
        stage.drive.click(at[0], at[1] + 60)
        stage.drive.pump(0.8)
    finally:
        stage.close(True)
    texts = stage.report()
    check("Word: 打った文字が文に入る", any(re.search("「abc def" + KANJI * ime.on + "」と入力する$", text, re.I)
                                 for text in texts), texts)
    check("Word: 変換の候補の窓を見つけられる", stage.chosen or not ime.on)
    check("Word: やめた変換は残らない", not any("あいう" in text for text in texts))
    return True


def main() -> int:
    from tejun.win import user32
    from windows_check import Moved, results, wait_for_screen
    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if "--wait" in sys.argv and not wait_for_screen(float(sys.argv[sys.argv.index("--wait") + 1])):
        print("画面がつながりませんでした")
        return 2
    user32.SetProcessDPIAware()
    skipped = []
    for run in [one for one in (edge, excel, word) if one.__name__ in sys.argv] or (edge, excel, word):
        print(f"■ {run.__name__}  {time.strftime('%H:%M:%S')}", flush=True)
        try:
            if not run(output):
                skipped.append(run.__name__)
        except Moved as error:
            print(f"中止しました: {error}")
            return 2
    print(f"{sum(results)} / {len(results)} 合格", f"  飛ばしたもの: {'、'.join(skipped)}" if skipped else "")
    return 1 if not all(results) else 3 if skipped else 0


if __name__ == "__main__":
    sys.exit(main())
