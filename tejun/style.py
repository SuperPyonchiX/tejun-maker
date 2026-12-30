"""色・フォント・折り返し。録音バーと本体の窓で同じものを使う。"""

# 前から順に、入っているものを使う。Noto Sans JP は、新しい Windows に入っている
FAMILIES = ["Noto Sans JP", "BIZ UDPGothic", "Yu Gothic UI", "Meiryo UI", "Noto Sans CJK JP"]
NO_LINE_START = "、。，．・：；！？」』）】〉》〕ー…々ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ,.!?:;)]}%"
NO_LINE_END = "「『（【〈《〔([{"
OPENERS = "「『（【〈《"           # 左半分が空いているかっこ
PARTICLES = "をにでとがはへのもてたるいなば"      # この後に別の言葉が来たら、折り返すのに向いた所


class Skin:
    """配色。dataclass は、読むだけで時間のかかる部品を連れてくるので使わない（起動が遅くなる）。"""
    # 本体の窓
    side: str                        # 左の列とタイトルバー
    back: str                        # 中身の地
    card: str
    field: str                       # 入力欄
    line: str
    text: str
    dim: str
    faint: str
    accent: str                      # accent から accent_end へのグラデーションで使う
    accent_end: str
    on_accent: str
    danger: str
    ok: str
    warn: str
    amber: str                       # 注意の地。地の色に、少しだけ混ぜる
    # 録音バー
    bar: tuple                       # 上から下へのグラデーション
    bar_line: str
    bar_button: str
    bar_hover: str
    record: str
    shadow: float
    dark: bool

    def __init__(self, **colors):
        assert colors.keys() == Skin.__annotations__.keys()
        vars(self).update(colors)


NIGHT = Skin(
    side="#0b0e14", back="#11161f", card="#181f2b", field="#0d1118", line="#242e3d",
    text="#e8eef7", dim="#93a0b4", faint="#7c89a0", accent="#4aa8ff", accent_end="#3fe0c5",
    on_accent="#071620", danger="#ff7a76", ok="#3ddc97", warn="#ffb648", amber="#ffb648",
    bar=("#1b2230", "#10151e", True), bar_line="#ffffff33", bar_button="#ffffff14",
    bar_hover="#ffffff2b", record="#ff5d5d", shadow=0.55, dark=True)

DAY = Skin(
    side="#e9edf3", back="#f8fafc", card="#ffffff", field="#ffffff", line="#dce2ea",
    text="#161c26", dim="#4e596b", faint="#606c81", accent="#176ad0", accent_end="#097d6d",
    on_accent="#ffffff", danger="#c4302b", ok="#0f7550", warn="#7d4a00", amber="#f5a51e",
    bar=("#ffffff", "#f6f8fb", True), bar_line="#0f172a1f", bar_button="#0f172a0d",
    bar_hover="#0f172a1f", record="#e23c3c", shadow=0.28, dark=False)


def skin_for(theme: str, dark_apps: bool) -> Skin:
    """設定の「色」に合う配色。dark_apps は、Windows の設定が暗い色かどうか。"""
    return NIGHT if theme == "dark" or theme == "auto" and dark_apps else DAY


def wrap(text: str, measure, width: float) -> list[str]:
    """width に収まる行に分ける。measure は1文字の幅を返す関数。

    「名古屋」と ／ 入力する、のように、なるべく助詞やかっこの後で折り返す。英単語の途中と、句読点の前では切らない。
    """
    lines = []
    for paragraph in text.split("\n"):
        begin, at, used = 0, 0, 0.0
        while at < len(paragraph):
            size = measure(paragraph[at])
            if at > begin and used + size > width:
                cut = _cut(paragraph, begin, at, measure, width)
                lines.append(paragraph[begin:cut].rstrip())
                while cut < at and paragraph[cut] == " ":
                    cut += 1
                begin, used = cut, sum(map(measure, paragraph[cut:at]))
                continue
            used, at = used + size, at + 1
        lines.append(paragraph[begin:])
    return lines


def _cut(text: str, begin: int, end: int, measure, width: float) -> int:
    """begin から end までの、どこで切るか。言葉の切れ目の良さから、行の余りを引いて比べる。"""
    best, most, used = end, None, sum(map(measure, text[begin:end]))
    for at in range(end, begin, -1):
        score = _break_at(text, at)
        if score is not None:
            score += used / width - (0.6 if len(text) - at < 3 else 0)      # 「る」だけを次の行に残さない
            if most is None or score > most:
                best, most = at, score
        used -= measure(text[at - 1])
    return best


def _break_at(text: str, at: int) -> float | None:
    """そこが、折り返すのにどれだけ向いているか。折り返せない所は None。"""
    if at == len(text):
        return 0.5
    before, after = text[at - 1], text[at]
    if after in NO_LINE_START or before in NO_LINE_END or "!" <= before <= "~" and "!" <= after <= "~":
        return None
    if before in " 　、。，．！？を" or after in NO_LINE_END:
        return 0.5 if after != "-" else 0.1
    kinds = _kind(before), _kind(after)
    if kinds[1] == "かな" or kinds[0] == kinds[1] or before.isdigit():
        return 0.0
    return 0.5 if before in PARTICLES or before in NO_LINE_START and kinds[0] == "" else 0.3


def phrases(text: str) -> list[str]:
    """折り返すのに向いた所で分ける。"""
    places = [at for at in range(1, len(text)) if (_break_at(text, at) or 0) >= 0.5]
    return [text[begin:end] for begin, end in zip([0, *places], [*places, len(text)])]


def _kind(char: str) -> str:
    return ("かな" if "ぁ" <= char <= "ゖ" else "カナ" if "ァ" <= char <= "ー" else "漢字" if "一" <= char <= "鿿" or char in "々〆"
            else "英数" if char.isascii() and char.isalnum() else "")
