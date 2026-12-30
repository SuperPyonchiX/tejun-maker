"""テストと見た目の確認に使う、見本の手順書。画面の絵も自分で描くので、実際の画面は写らない。"""

from tejun.draw import Font, Surface
from tejun.guide import Library
from tejun.style import FAMILIES

W, H = 1180, 760


def _screen(path, title, rows, button):
    s = Surface(W, H)
    s.clear("#ffffff")
    s.round_rect(0, 0, W, 48, 0, "#e6eaf0")
    small, body = Font(FAMILIES, 19), Font(FAMILIES, 21)
    s.text(22, 24, title, small, "#1c2430")
    for number, (label, value) in enumerate(rows):
        y = 100 + 120 * number
        s.text(90, y, label, body, "#475063")
        s.round_rect(90, y + 24, 900, 50, 6, "#2a3240" if value is None else "#ffffff", "#b9c2cf", 1.5)
        s.text(108, y + 49, value or "", body, "#1c2430")
    s.round_rect(850, 640, 140, 54, 6, "#1b74e0")
    s.text(920, 667, button, body, "#ffffff", "c")
    s.save(path)


def make(folder):
    guide = Library(folder).new()
    guide.title, guide.goal = "共有フォルダーにつなぐ", "部署の共有フォルダーを、エクスプローラーから開けるようになる。"
    guide.system = "Windows 11（ビルド 26200）"
    form = [("フォルダー", r"\\sample-server\share"), ("ユーザー名", "sample-user"), ("パスワード", None)]
    steps = [
        ("エクスプローラーで「フォルダー」に入力する", "", [90, 124, 900, 50], form[:1], "次へ", 0),
        ("「ネットワーク ドライブの割り当て」をクリックする", "ボタンが見えないときは、「…」を押すと出る。",
         [850, 640, 140, 54], form[:1], "割り当て", 0),
        ("「ユーザー名」に入力する", "", [90, 244, 900, 50], form[:2], "接続", 0),
        ("「パスワード」に入力する", "3回間違えると、30分つなげなくなる。\n分からないときは管理者に聞く。",
         [90, 364, 900, 50], form, "接続", 1),
        ("「接続」をクリックする", "", [850, 640, 140, 54], form, "接続", 1)]
    for number, (text, note, box, rows, button, hidden) in enumerate(steps, 1):
        name = f"s{number}.png"
        _screen(guide.folder / name, "共有フォルダーへの接続", rows, button)
        guide.add({"image": name, "text": text, "note": note, "size": [W, H], "box": box, "hidden": hidden})
    return guide
