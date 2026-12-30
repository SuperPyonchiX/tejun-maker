"""ほかのアプリで、どんな手順の文になるかを、押さずに確かめる。マウスを動かして指すだけ。

    python tests/name_check.py <窓の題名の一部> <x,y> [<x,y> ...] [--wait 秒]

x,y は窓の左上からの位置。アプリが答えた名前・画像から読んだ文字・指すと出る説明と、決まった文を1行ずつ出す。
画像は保存しない。終了コードは、0 が最後まで見た、2 が窓が無い・画面がつながっていない・マウスが動かされた。
"""

import ctypes
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
RESTS = 0.0, 1.5                             # 指してすぐと、説明が出るまで待ったとき


def main() -> int:
    from tejun import recorder, screen
    from windows_check import wait_for_screen
    title, *places = sys.argv[1:]
    if "--wait" in places:
        at = places.index("--wait")
        if not wait_for_screen(float(places[at + 1])):
            print("画面がつながりませんでした")
            return 2
        del places[at:at + 2]
    screen.see_real_pixels()
    window = next((one for one, _ in screen.layers(os.getpid()) if title in screen.title_of(one)), None)
    if not window:
        print("その題名の窓が見えていません")
        return 2
    maker = recorder.Recorder(Path("."), False, print)
    looker = maker.namer.get()
    left, top, _, _ = screen.rect_of(window)
    for place in places:
        x, y = (int(part) for part in place.split(","))
        point = left + x, top + y
        for rest in RESTS:
            ctypes.windll.user32.SetCursorPos(left + 5, top + 5) if not rest else None
            time.sleep(0.3 if not rest else 0)
            if not ctypes.windll.user32.SetCursorPos(*point):
                print("画面がつながっていません")
                return 2
            time.sleep(rest)
            if screen.root_at(point) != window:
                print(f"{place}: ほかの窓に隠れています")
                break
            told = maker._with_tip(looker.at(point), point)
            shot = screen.Shot(screen.rect_of(window))
            click = SimpleNamespace(shot=shot, point=point, scale=screen.scale_at(point),
                                    tips=[area for one, area in screen.layers(os.getpid()) if screen.is_tip(one)])
            surface, start = shot.surface(), time.monotonic()
            final = maker._read(click, told, surface)
            spent = (time.monotonic() - start) * 1000
            rect = told.rect and [told.rect[0] - left, told.rect[1] - top, told.rect[2] - left, told.rect[3] - top]
            print(f"{place} {rest}秒  答え「{told.name}」 種類 {told.role} 範囲 {rect} 説明「{told.tip}」"
                  f" → {recorder.sentence('click', final)}{"（要確認）" if final.guessed else ""}  読み取り {spent:.0f} ミリ秒", flush=True)
            del surface
    return 0


if __name__ == "__main__":
    sys.exit(main())
