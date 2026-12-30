"""HTML の書き出し。画像も中に入れた1つのファイルで、開いても外のものは何も読み込まない。

印と拡大は CSS だけで動かす。スクリプトを使うと、開く側の設定によって止められる。
"""

import base64
import re
from html import escape
from pathlib import Path

from .guide import Guide
from .style import OPENERS, phrases

# 手順書に何が書かれていても、外と通信させない
GUARD = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; form-action 'none'"
CSS = """
:root{color-scheme:light;--ink:#1c2836;--soft:#5b6878;--line:#d9dfe7;--back:#f4f6f9;--card:#fff;--navy:#1f3a5f;--note:#fff7e0;--noteline:#e3b341}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--back);color:var(--ink);font:16px/1.75 "Noto Sans JP","Yu Gothic UI","Hiragino Sans","Noto Sans CJK JP",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
.page{max-width:1240px;margin:0 auto;padding:40px 28px 80px;counter-reset:done}
.edge{margin-left:-.45em}
h1{margin:0 0 8px;font-size:30px;line-height:1.4;color:var(--navy)}
.goal{margin:0;max-width:46em;white-space:pre-line}
.facts{margin:12px 0 0;color:var(--soft);font-size:14px}
.facts span{display:inline-block;margin-right:20px}
nav{margin:28px 0 36px;padding:16px 22px;background:var(--card);border:1px solid var(--line);border-radius:8px}
nav b{font-size:14px;color:var(--soft)}
nav ol{margin:6px 0 0;padding-left:1.6em;columns:2 340px;column-gap:40px}
nav li{break-inside:avoid;padding:1px 0 1px .4em}
nav a{color:inherit;text-decoration:none}
nav a:hover,nav a:focus-visible{text-decoration:underline;color:var(--navy)}
.how{margin:14px 0 0;padding-top:12px;border-top:1px solid var(--line);color:var(--soft);font-size:14px}
.step{display:grid;grid-template-columns:minmax(240px,330px) 1fr;gap:28px;padding:26px 0;border-top:1px solid var(--line);scroll-margin-top:12px}
.bare{grid-template-columns:minmax(0,46em)}
.words{position:sticky;top:20px;align-self:start}
.do{display:flex;gap:12px;font-weight:700;font-size:18px;line-height:1.6;cursor:pointer}
.say{min-width:0;padding-top:3px}
.no{flex:none;width:34px;height:34px;border-radius:50%;background:var(--navy);color:#fff;text-align:center;line-height:34px;font-size:16px}
.do input{position:absolute;opacity:0}
.do:hover .no{box-shadow:0 0 0 4px #1f3a5f22}
.do input:checked{counter-increment:done}
.do input:focus-visible+.no{outline:3px solid #8fb3e0;outline-offset:2px}
.do input:checked+.no{background:#2f7d57;font-size:0}
.do input:checked+.no::before{content:"✓";font-size:18px}
.do input:checked~.say{color:var(--soft);font-weight:400}
.note{margin:14px 0 0;padding:10px 14px;background:var(--note);border-left:4px solid var(--noteline);border-radius:0 6px 6px 0;font-size:15px;white-space:pre-line}
figure{margin:0}
figure img{display:block;max-width:100%;height:auto;border:1px solid var(--line);border-radius:6px;background:#fff}
figure label{display:block;cursor:zoom-in}
figure input{position:absolute;opacity:0}
figure input:focus-visible+img{outline:3px solid #8fb3e0}
.step:has(figure input:checked){grid-template-columns:1fr}
.step:has(figure input:checked) .words{position:static}
figure:has(input:checked) label{cursor:zoom-out}
.count{position:fixed;right:24px;bottom:20px;display:none;align-items:center;gap:14px;margin:0;padding:8px 10px 8px 20px;background:var(--navy);color:#fff;border-radius:24px;box-shadow:0 4px 16px #1c283640;font-size:15px}
.count b::before{content:counter(done)}
.count button{padding:4px 14px;border:0;border-radius:16px;background:#ffffff26;color:inherit;font:inherit;font-size:13px;cursor:pointer}
.count button:hover,.count button:focus-visible{background:#ffffff40}
.page:has(.do input:checked) .count{display:flex}
@media (max-width:860px){.page{padding:24px 16px 80px}h1{font-size:24px}.step{grid-template-columns:1fr;gap:14px}.words{position:static}}
@media print{body{background:#fff;font-size:11pt}.page{max-width:none;padding:0}nav,.page .count{display:none!important}.step{display:block;break-inside:avoid;padding:14px 0}.facts{margin-bottom:16px}.words{position:static;margin-bottom:10px}figure img{max-height:85mm}.no{background:#fff!important;color:var(--navy);border:1.5px solid var(--navy);line-height:31px;font-size:16px!important}.no::before{content:none!important}.do .say{color:inherit!important;font-weight:700!important}}
"""


def _text(text: str) -> str:
    return escape(re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text).strip())


def _words(text: str) -> str:
    """言葉の切れ目でだけ折り返すようにする。「 で始まる文は、かっこの左の余白の分だけ寄せて、頭をそろえる。"""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text).strip()
    words = "\n".join("<wbr>".join(map(escape, phrases(line))) for line in text.split("\n"))
    return f'<span class="edge">{words[0]}</span>{words[1:]}' if text[:1] in OPENERS and text else words


def _step(number: int, plain: str, words: str, note: str, image: str) -> str:
    parts = [f'<section class="step{"" if image else " bare"}" id="s{number}"><div class="words"><label class="do">'
             f'<input type="checkbox" aria-label="ステップ{number}を済みにする"><span class="no">{number}</span>'
             f'<span class="say">{words}</span></label>']
    if note:
        parts.append(f'<p class="note">{note}</p>')
    parts.append("</div>")
    if image:
        parts.append(f'<figure><label><input type="checkbox" aria-label="ステップ{number}の画面を大きくする">'
                     f'<img alt="ステップ{number}の画面。{plain}" src="data:image/png;base64,{image}"></label></figure>')
    return "".join(parts) + "</section>"


def write_page(guide: Guide, path: Path, images: Path) -> Path:
    """images は、赤い枠と番号を描いた画像の置き場。"""
    title = _text(guide.title) or "手順書"
    goal = _words(guide.goal)
    facts = [_text(guide.system), f"記録した日 {guide.made.partition(' ')[0]}", f"手順 {len(guide.steps)}"]
    said = [" ".join(step["text"].split()) or "（手順の文がありません）" for step in guide.steps]
    with path.open("w", encoding="utf-8", newline="\n") as out:
        out.write(f'<!DOCTYPE html>\n<html lang="ja"><head><meta charset="utf-8">'
                  f'<meta http-equiv="Content-Security-Policy" content="{GUARD}">'
                  f'<meta name="viewport" content="width=device-width,initial-scale=1">'
                  f'<title>{title}</title><style>{CSS}</style></head><body><main><form class="page">\n'
                  f'<button disabled hidden></button><h1>{_words(guide.title) or title}</h1>'
                  + (f'<p class="goal">{goal}</p>' if goal else "")
                  + '<p class="facts">' + "".join(f"<span>{fact}</span>" for fact in facts if fact) + "</p>\n"
                  + '<nav aria-label="手順の一覧"><b>手順の一覧</b><ol>'
                  + "".join(f'<li><a href="#s{number}">{words}</a></li>' for number, words in enumerate(map(_words, said), 1))
                  + '</ol><p class="how">番号を押すと、済んだ印が付きます。画面を押すと、大きくなります。</p></nav>\n')
        for number, (step, words) in enumerate(zip(guide.steps, said), 1):
            image = base64.b64encode((images / f"{number:02}.png").read_bytes()).decode("ascii") if step["image"] else ""
            out.write(_step(number, _text(words), _words(words), _words(step["note"]), image) + "\n")
        out.write(f'<p class="count"><span><b></b> / {len(said)} 済み</span><button type="reset">印を消す</button></p>'
                  "</form></main></body></html>\n")
    return path
