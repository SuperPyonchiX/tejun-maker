"""長い手順書（120手順）と、たくさんの手順書（61件）で、待たせないかを測る（Windows だけ。20秒ほど。窓が前に出る）。

    python tests/speed_check.py <結果を置くフォルダー>

手順書は、いつもの場所ではなく結果のフォルダーに作る。終了コードは、0 が全部、決めた時間の中、1 が超えたものあり。
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
STEPS, GUIDES, SIZE = 120, 60, (1920, 1140)
late: list[str] = []


def took(name: str, limit: int, run, times: int = 1) -> None:
    """1回あたりの時間（ミリ秒）を出す。limit を超えたら不合格。"""
    begin = time.perf_counter()
    for _ in range(times):
        run()
    spent = (time.perf_counter() - begin) * 1000 / times
    late.extend([name] * (spent > limit))
    print(f"{'合格' if spent <= limit else '不合格'}  {name}: {spent:.1f} ミリ秒（{limit} まで）", flush=True)


def watch(ready, seconds: float = 20) -> None:
    until = time.perf_counter() + seconds
    while not ready() and time.perf_counter() < until:
        time.sleep(0.005)


def fill(guide, title: str, count: int, screen: Path) -> None:
    from tejun.guide import STEP
    guide.title = title
    for number in range(count):
        shutil.copyfile(screen, guide.folder / f"s{number}.png")
        guide.steps.append({**STEP, "image": f"s{number}.png", "size": list(SIZE), "box": [100 + number, 300, 200, 40], "crop": None,
                            "masks": [], "text": f"「{number + 1}番目の、少し長い名前のボタン」をクリックして、次の画面へ進む"})
    guide.save()


def main() -> int:
    output = Path(sys.argv[1]).resolve()
    shutil.rmtree(output / "data", ignore_errors=True)
    output.mkdir(parents=True, exist_ok=True)
    os.environ["TEJUN_DATA"], os.environ["TEJUN_OUTPUT"] = str(output / "data"), str(output / "書き出し")
    import tejun.app
    from tejun.draw import Font, Surface
    from tejun.style import FAMILIES
    from tejun.win import user32
    user32.SetProcessDPIAware()
    if tejun.app.running_window():           # 2つめは、動いているほうを前に出して終わる
        print("飛ばし  起動して、窓が出るまで（アプリが動いています）")
    else:
        shown = lambda: (window := tejun.app.running_window()) and user32.IsWindowVisible(window)
        begun = subprocess.Popen([sys.executable, "-E", "-s", str(ROOT / "app.pyw")])
        took("起動して、窓が出るまで", 3000, lambda: watch(shown))
        user32.PostMessageW(tejun.app.running_window(), 0x0010, 0, 0)
        try:
            begun.wait(10)
        finally:
            begun.kill()
    app = tejun.app.App()
    main, desk, update = app.main, app.main.desk, app.root.update
    screen, font = Surface(*SIZE), Font(FAMILIES, 18)
    screen.clear("#f4f6f9")
    for number in range(200):
        screen.text(20 + number % 10 * 190, 30 + number // 10 * 55, f"項目 {number} の説明", font, "#202830")
    screen.save(output / "screen.png")
    for number in range(GUIDES):
        fill(app.library.new(), f"手順書 {number}", 2, output / "screen.png")
    long = app.library.new()
    fill(long, "長い手順書", STEPS, output / "screen.png")

    def wait(seen: bool = False) -> None:
        """小さな絵が、全部そろうまで。seen なら、見えている所の分だけ。"""
        thumbs, until = main.thumbs, time.perf_counter() + 20
        while time.perf_counter() < until and (
                any(not thumbs.away(key) for key in thumbs.waiting) if seen else thumbs.waiting or thumbs.job):
            update()
            time.sleep(0.001)

    def end(view) -> None:
        """いちばん下へ送って、そこの小さな絵がそろうまで。"""
        view.scroll(1e6)
        wait(True)

    def typed() -> None:
        desk.words.insert("end", "あ")
        desk._typed(desk.words)
        update()
    took(f"{GUIDES + 1} 件を初めて読む", 1500, app.library.guides)       # ウイルス対策の検査で、大きく揺れる
    took(f"{GUIDES + 1} 件の一覧が出る", 500, lambda: (main.show("home"), app.root.update_idletasks()))
    took("見えている所の小さな絵がそろう", 1000, lambda: wait(True))
    took("いちばん下へ送って、そこの小さな絵がそろう", 1000, lambda: end(main.home.board))
    took("一覧の小さな絵がそろう", 6000, wait)
    took("一覧の描き直し", 100, lambda: (main.home.board.redraw(), update()), 5)
    took(f"{STEPS} 手順の手順書が出る", 800, lambda: (main.edit(long), app.root.update_idletasks()))
    took("並びの、見えている所の小さな絵がそろう", 1000, lambda: wait(True))
    took("並びの小さな絵がそろう", 9000, wait)
    took("次の手順へ移る", 300, lambda: (desk.select(desk.at + 1), update()), 10)
    took("1文字打つ", 100, typed, 20)
    took("並びを送る", 50, lambda: (desk.list.scroll(80), update()), 20)
    took("元に戻す", 300, lambda: (desk.undo(None, "undo"), update()))
    took("保存する", 50, long.save, 5)
    app.root.destroy()
    shutil.rmtree(output / "data", ignore_errors=True)
    print(f"{'全部、決めた時間の中' if not late else '超えたもの: ' + '、'.join(late)}")
    return 1 if late else 0


if __name__ == "__main__":
    sys.exit(main())
