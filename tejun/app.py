"""起動と、各部品のつなぎ込み。"""

import ctypes
import logging
import os
import threading
import tkinter as tk
from collections import deque
from pathlib import Path

from . import APP_ID, APP_NAME, VERSION, logo
from .guide import Config, Guide, Library, data_dir, default_folder
from .style import skin_for
from .win import area_at, kernel32, shell32, user32, uses_dark_apps, work_area
from .window import MainWindow

log = logging.getLogger("app")
POLL_MS = 40


class App:
    def __init__(self):
        self.config, self.library = Config(), Library()
        self.events = deque()                # 記録する側のスレッドから届く、(出来事, 値)
        self.recorder = self.overlay = self.guide = None
        self.first = self.at = 0             # 今回の記録の、最初の手順の番号と、次の手順を入れる所
        self.known: dict = {}                # パスワード欄の場所。記録し直しても忘れない（「表示」で見えたままのことがある）
        self.redo = None                     # 撮り直す手順の番号。撮り直しでなければ None
        self.root = start_tk()
        self.root.withdraw()
        self.root.report_callback_exception = lambda *error: log.error("画面の処理", exc_info=error)
        self.root.iconbitmap(default=str(icon_file()))
        self.scale = self.root.winfo_fpixels("1i") / 96
        self.main = MainWindow(self.root, self.scale, self, self._skin())
        self.main.open()
        self.root.after(300, threading.Thread(target=read_rest, daemon=True).start)

    @property
    def output(self) -> Path:
        """書き出す場所。"""
        return Path(self.config["output"]) if self.config["output"] else default_folder()

    def _skin(self):
        return skin_for(self.config["theme"], uses_dark_apps())

    def work_area(self) -> tuple:
        return work_area(user32.GetForegroundWindow())

    @staticmethod
    def area_at(x: int, y: int) -> tuple | None:
        return area_at(x, y)

    def change(self, **values) -> None:
        self.config.update(**values)
        if "theme" in values:
            self.main.dress(self._skin())
        else:
            self.main.refresh()

    def quit(self) -> None:
        self.finish(show=False)
        self.main.desk.close()
        self.root.destroy()

    # --- 記録 ---

    def record(self, guide: Guide | None, after: int | None = None, redo: int | None = None) -> None:
        """guide が None なら、新しい手順書を作る。after の後に足すか、最後に足す。redo なら、その手順の画面だけを撮り直す。"""
        from .overlay import Overlay
        from .recorder import Recorder
        from .screen import system_name
        if self.recorder:
            return
        area = self.work_area()
        self.guide = guide or self.library.new()
        self.redo = redo
        self.first = self.at = redo if redo is not None else len(self.guide.steps) if after is None else after + 1
        if not self.guide.system:
            self.guide.system = system_name()
        self.main.window.withdraw()
        self.root.update()                   # 本体の窓が消えてから始める
        recorder = Recorder(self.guide.folder, self.config["range"] == "screen",
                            lambda what, value: self.events.append((what, value)), self.config["typed"] == "write", self.known)
        try:
            recorder.start()
            self.recorder = recorder
            self.overlay = Overlay(self.root, self.scale, self._skin(), area, self._pressed, self.config["bar"],
                                   lambda share: self.config.update(bar=share))
        except OSError as error:
            log.exception("記録を始められませんでした")
            self.finish()
            self.main.notice(f"記録を始められませんでした（{error}）", "alert")
            return
        self.overlay.update(count=self.at, retake=redo is not None,
                            text="" if redo is None else "撮り直す所を、1回操作してください")
        self._poll()

    def _pressed(self, name: str) -> None:
        if name == "done":
            self.finish()
        elif name == "pause":
            self.recorder.paused = not self.recorder.paused
            self._tell("止めています" if self.recorder.paused else "")
            self.overlay.update(paused=self.recorder.paused)
        elif name == "undo":
            self._take_back()
        elif name == "camera":
            try:
                self.recorder.take()
            except OSError as error:
                self._tell(f"撮れませんでした（{error}）", True)

    def _take_back(self) -> None:
        """間違えて操作した、直前の手順を取り消す。前からある手順には触らない。"""
        self._drain()
        if self.redo is None and self._last():
            self.at -= 1
            step = self.guide.steps.pop(self.at)
            if step["image"]:
                (self.guide.folder / step["image"]).unlink(missing_ok=True)
            self.guide.save()
            self._tell("直前の手順を取り消しました")

    def _poll(self) -> None:
        if self.recorder:
            self._drain()
            self.root.after(POLL_MS, self._poll)

    def _drain(self) -> None:
        while self.events:
            what, value = self.events.popleft()
            if self.redo is not None:
                if what == "step":
                    self._replace(value)
                elif what == "problem":
                    self._tell(value, True)
            elif what == "step":
                self._keep(value)
            elif what == "merge" and (last := self._last()) and last.get("double"):
                last["kind"], last["text"] = "double", last["double"]
                last["read"] = last["read"] and last["text"]
                self.guide.save()
                self._tell(last["text"])
            elif what == "problem":
                self._tell(value, True)

    def _last(self) -> dict | None:
        """今回の記録で、最後に足した手順。"""
        return self.guide.steps[self.at - 1] if self.at > self.first else None

    def _replace(self, step: dict) -> None:
        """撮り直した画面に入れ替える。文と補足は、直してあるかもしれないので残す。"""
        at, self.redo = self.redo, -1        # 2つめからは使わない
        if at < 0:
            (self.guide.folder / step["image"]).unlink(missing_ok=True)
            return
        if not self.guide.steps[at]["text"].strip():
            self.guide.steps[at]["text"] = step["text"]      # 画面を後から撮った、文の無い手順
        self.guide.change(self.guide.steps[at], crop=None, masks=[], **{
            name: step[name] for name in ("image", "kind", "app", "size", "scale", "box", "side", "hidden", "unsure")})
        self.root.after_idle(self.finish)

    def _keep(self, step: dict) -> None:
        self.at, end = self._place(step), self.at
        size = len(self.guide.steps)
        self._put(step)
        self.at = end + len(self.guide.steps) - size

    def _place(self, step: dict) -> int:
        """手順を入れる所。ほかの所を押してから届いた、表のセルの入力は、その前に入れる。"""
        at = self.at
        while step["when"] and at > self.first and self.guide.steps[at - 1].get("at", 0) > step["when"]:
            at -= 1
        return at

    def _put(self, step: dict) -> None:
        last = self._last()
        if last and step["choice"] and step["choice"] == last.get("choice") and {step["kind"], last["kind"]} == {"click", "type"}:
            # 「種類」で「定期便」を選ぶ、の文と、押した項目に枠の付いた画面を残す
            by_value, by_click = (step, last) if step["kind"] == "type" else (last, step)
            by_click["text"], by_click["choice"] = by_value["text"], ""
            (self.guide.folder / by_value["image"]).unlink(missing_ok=True)
            self.guide.steps[self.at - 1] = {**last, **by_click}
            self.guide.save()
            self._tell(by_click["text"])
            return
        clicked = step["kind"] == "click" and step["text"].endswith("に入力する")
        if last and step["field"] and step["field"] == last.get("field") and not last["sent"]:
            if clicked and (last["kind"] == "type" or last["text"].endswith(step["text"])):
                (self.guide.folder / step["image"]).unlink(missing_ok=True)
                return                       # 同じ欄をもう1度押しただけ
            if step["kind"] == "type" and (last["kind"] == "type" or last["text"].endswith(("に入力する", "を選ぶ"))):
                # 欄を押してから打ったら、打ち終わったほうだけを残す。「〇〇で」は前の文から引き継ぐ
                lead = last["text"].partition("「")[0] if step["text"].startswith("「") else ""
                step["text"] = lead + step["text"]
                (self.guide.folder / last["image"]).unlink(missing_ok=True)
                self.at -= 1
                del self.guide.steps[self.at]
        self.guide.add(step, self.at)
        self.at += 1
        if self.overlay:
            self.overlay.light()
        self._tell(step["text"])

    def _tell(self, text: str, warn: bool = False) -> None:
        if self.overlay:
            self.overlay.update(count=self.at, text=text, warn=warn, back=self.at > self.first)

    def finish(self, show: bool = True) -> None:
        recorder, self.recorder = self.recorder, None
        if self.overlay:
            self.overlay.close()
            self.overlay = None
        if recorder:
            recorder.stop()                  # 最後に押した分を保存し終えるまで待つ
            self._drain()
        # 何も足さずに終えたら、もとの手順を選んだままにする
        shown = self.first if self.at > self.first or self.redo is not None else self.first - 1
        guide, self.guide, self.redo = self.guide, None, None
        if not guide:
            return
        for step in guide.steps:
            for extra in "double", "field", "sent", "choice", "when", "at":
                step.pop(extra, None)
        guide.suggest()
        guide.save()
        if not guide.steps and not guide.goal:       # 何も撮らずに終えた
            self.library.remove(guide)
            if show:
                self.main.leave()
                self.main.open()
        elif show:
            self.main.edit(guide, shown)
            self.main.open()

    # --- 書き出し ---

    def export(self, guide: Guide, tell=lambda done, whole: None) -> list[Path]:
        """作ったファイルを返す。"""
        from .export import export
        return export(guide, self.config["kinds"], self.output, tell)

    def choose_output(self, parent) -> None:
        """書き出す場所を選んでもらう。"""
        from tkinter import filedialog
        start = next((folder for folder in (self.output, *self.output.parents) if folder.is_dir()), "")
        name = filedialog.askdirectory(parent=parent, title="書き出す場所", initialdir=str(start), mustexist=True)
        if name:
            self.change(output=str(Path(name)))

    def open_output(self) -> None:
        self.output.mkdir(parents=True, exist_ok=True)
        self.open_folder(self.output)

    def open_folder(self, path: Path) -> None:
        """フォルダーかファイルを、いつものアプリで開く。"""
        try:
            os.startfile(path)
        except OSError as error:
            log.warning("開けませんでした（%s）", error)
            self.main.notice("開けませんでした", "alert")


def start_tk():
    """使わない部品（別の見た目のボタンなどの ttk と、メッセージの翻訳）は読ませない。Tk の準備の時間の、大半がこれだった。"""
    root = tk.Tk(useTk=False)
    root.tk.eval("""
        package ifneeded msgcat 1 {error skip}
        namespace eval ::ttk {variable library {}}
        trace add variable ::ttk::library write {apply {args {set ::ttk::library {}}}}""")
    root.loadtk()
    return root


def icon_file() -> Path:
    """窓の印。入れたときに作ってある。ソースから動かすときは、初めの1回だけ作る。"""
    found = Path(__file__).resolve().parent.parent / "app.ico"
    if not found.exists():
        found = data_dir() / "app.ico"
    if not found.exists():
        found.write_bytes(logo.ico())
    return found


def read_rest() -> None:
    """最初の画面に要らない部品。始めに読むと窓が出るのが遅れるので、出してから裏で読んでおく。"""
    from . import export, overlay, recorder


def running_window():
    return user32.FindWindowW("TkTopLevel", APP_NAME)


def start_log() -> None:
    """動いた記録。大きくなったら、1つ前の分だけを残して、書き直す。"""
    path = data_dir() / "app.log"
    try:
        if path.exists() and path.stat().st_size > 500_000:
            os.replace(path, path.with_name("app.log.1"))
    except OSError:
        pass                                 # 次に起動したときに分ける
    logging.basicConfig(filename=path, encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")


def main() -> int:
    main.mutex = kernel32.CreateMutexW(None, False, f"Local\\{APP_ID}")
    if ctypes.get_last_error() == 183:       # もう動いている。その窓を前に出す
        window = running_window()
        if window and user32.IsWindowVisible(window):    # 記録中は隠れている。出すと写り込む
            user32.ShowWindow(window, 9)
            user32.SetForegroundWindow(window)
        return 0
    start_log()
    user32.SetProcessDPIAware()
    shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    log.info("%s を始めます", VERSION)
    app = App()
    app.root.mainloop()
    return 0
