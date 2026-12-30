"""紺のスライド（.pptx）を書き出す。見た目は visual-pptx-slides の navy に合わせる。

python-pptx は署名の無い DLL（lxml）を使い、Smart App Control のある PC で止められるので、
必要な XML だけを自分で書く。赤い枠と番号は図形のまま置くので、PowerPoint で動かせる。
"""

import tempfile
import unicodedata
import zipfile
from html import escape
from pathlib import Path

from . import picture
from .guide import Guide

EMU = 914400
WIDE, TALL = 13.333, 7.5
MARGIN = 0.55
NAVY, INK, SOFT, BAND, MUTED = "1F5A8C", "22303F", "E4EAF1", "E2EAEA", "5F6B78"
RED = picture.RED[1:].upper()
FONT = "Yu Gothic UI"
NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
PLAIN = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
         '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/>'
         '</a:xfrm></p:grpSpPr>')


def em(value: float) -> int:
    return round(value * EMU)


def clean(text: str) -> str:
    """XML に書けない制御文字を落とす。"""
    return "".join(c for c in text if c in "\t\n" or (ord(c) >= 32 and ord(c) not in (0xFFFE, 0xFFFF)
                                                     and not 0xD800 <= ord(c) <= 0xDFFF))


def quoted(text: str) -> str:
    return f'"{escape(text)}"'


def width_of(text: str, size: float) -> float:
    """1行にしたときの幅（インチ）の見積もり。"""
    return sum(1.0 if unicodedata.east_asian_width(c) in "WFA" else 0.56 for c in text) * size / 72


def lines_of(text: str, size: float, width: float) -> int:
    return sum(max(1, -(-width_of(line, size) // width)) for line in text.split("\n"))


def fit(text: str, width: float, sizes: tuple, lines: int) -> float:
    return next((size for size in sizes if lines_of(text, size, width * 0.97) <= lines), sizes[-1])


class Slide:
    def __init__(self):
        self.shapes, self.images = [], []

    def _id(self) -> int:
        return len(self.shapes) + 2

    def box(self, x, y, width, height, name, text="", size=14.0, color=INK, bold=False, fill="", line="",
            line_width=0.0, shape="rect", round_by=0, align="l", anchor="ctr", inset=0.0, holder="") -> None:
        text = clean(text)
        fills = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
        lines = (f'<a:ln w="{round(line_width * 12700)}"><a:solidFill><a:srgbClr val="{line}"/></a:solidFill>'
                 '<a:round/></a:ln>' if line else "<a:ln><a:noFill/></a:ln>")
        values = f'<a:gd name="adj" fmla="val {round_by}"/>' if shape == "roundRect" else ""
        run = (f'lang="ja-JP" altLang="en-US" sz="{round(size * 100)}" b="{int(bold)}"', color)
        look = (f'<a:solidFill><a:srgbClr val="{run[1]}"/></a:solidFill><a:latin typeface="{FONT}"/>'
                f'<a:ea typeface="{FONT}"/>')
        paragraphs = "".join(
            f'<a:p><a:pPr algn="{align}"/>'
            + (f"<a:r><a:rPr {run[0]}>{look}</a:rPr><a:t>{escape(one)}</a:t></a:r>" if one else
               f"<a:endParaRPr {run[0]}>{look}</a:endParaRPr>") + "</a:p>" for one in text.split("\n"))
        place = f'<p:nvPr><p:ph type="{holder}"/></p:nvPr>' if holder else "<p:nvPr/>"
        pad = em(inset)
        self.shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{self._id()}" name={quoted(name)}/><p:cNvSpPr/>{place}</p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{em(x)}" y="{em(y)}"/><a:ext cx="{em(width)}" cy="{em(height)}"/></a:xfrm>'
            f'<a:prstGeom prst="{shape}"><a:avLst>{values}</a:avLst></a:prstGeom>{fills}{lines}</p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square" lIns="{pad}" tIns="0" rIns="{pad}" bIns="0" anchor="{anchor}">'
            f'<a:noAutofit/></a:bodyPr><a:lstStyle/>{paragraphs}</p:txBody></p:sp>')

    def image(self, x, y, width, height, file: Path, text: str) -> None:
        self.images.append(file)
        self.shapes.append(
            f'<p:pic><p:nvPicPr><p:cNvPr id="{self._id()}" name="画面" descr={quoted(clean(text))}/>'
            '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
            f'<p:blipFill><a:blip r:embed="rId{len(self.images) + 1}"/><a:stretch><a:fillRect/></a:stretch>'
            f'</p:blipFill><p:spPr><a:xfrm><a:off x="{em(x)}" y="{em(y)}"/><a:ext cx="{em(width)}" '
            f'cy="{em(height)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            '<a:ln w="9525"><a:solidFill><a:srgbClr val="C3CCD6"/></a:solidFill></a:ln></p:spPr></p:pic>')

    def xml(self) -> str:
        return (f'{HEAD}<p:sld {NS}><p:cSld><p:spTree>{PLAIN}{"".join(self.shapes)}</p:spTree></p:cSld>'
                '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def cover(guide: Guide) -> Slide:
    slide, width = Slide(), WIDE - 2.4
    slide.box(0, 0, 0.32, TALL, "帯", fill=NAVY)
    size = fit(guide.title, width, (40, 34, 28, 24), 2)
    slide.box(1.2, 2.0, width, 1.5, "タイトル", guide.title, size, NAVY, True, anchor="b", holder="title")
    if guide.goal.strip():
        goal = guide.goal.strip()
        slide.box(1.2, 3.75, width, 1.4, "できること", goal, fit(goal, width, (20, 18, 16, 14), 4), INK,
                  anchor="t")
    facts = [f"手順 {len(guide.steps)}", f"{guide.made.partition(' ')[0]} に記録"]
    slide.box(1.2, 5.9, width, 0.7, "記録", "　｜　".join(facts + [guide.system] * bool(guide.system)), 14,
              MUTED, anchor="t")
    return slide


def step_slide(guide: Guide, step: dict, number: int, folder: Path) -> Slide:
    slide, room = Slide(), WIDE - 2 * MARGIN
    slide.box(MARGIN, 0.3, room - 2, 0.32, "パンくず", guide.title, 12, MUTED)
    slide.box(WIDE - MARGIN - 2, 0.3, 2, 0.32, "現在地", f"{number} / {len(guide.steps)}", 12, MUTED, align="r")
    words = " ".join(step["text"].split()) or "（手順の文がありません）"
    title = f"{number}. {words}"
    slide.box(MARGIN, 0.66, room, 0.72, "タイトル", title, fit(title, room, (26, 24, 22, 20, 18, 16), 1), NAVY,
              True, holder="title")
    note, bottom = step["note"].strip(), TALL - 0.4
    if note and not step["image"]:           # 文だけの手順では、補足を題のすぐ下に大きく置く
        size = fit(note, room - 0.9, (24, 22, 20, 18, 16, 14), 9)
        height = min(5.0, 0.6 + lines_of(note, size, (room - 0.9) * 0.97) * size / 72 * 1.35)
        slide.box(MARGIN, 1.7, room, height, "補足", note, size, INK, fill=BAND, shape="roundRect", round_by=4000, inset=0.45)
    elif note:
        size = fit(note, room - 0.5, (16, 14, 12), 3)
        height = min(1.6, 0.3 + lines_of(note, size, (room - 0.5) * 0.97) * size / 72 * 1.35)
        slide.box(MARGIN, bottom - height, room, height, "補足", note, size, INK, fill=BAND,
                  shape="roundRect", round_by=8000, inset=0.25)
        bottom -= height + 0.2
    top = 1.55
    if step["image"]:
        file = folder / f"{number:03}.png"
        wide, tall = picture.export(guide.picture(step), step, number, file, marked=False)
        # 小さな窓を引き伸ばしすぎると、画面の実物と違って見える
        scale = min(room / wide, (bottom - top) / tall, 1.6 / (96 * step["scale"]))
        x, y = (WIDE - wide * scale) / 2, top + (bottom - top - tall * scale) / 2
        slide.image(x, y, wide * scale, tall * scale, file, f"手順{number}の画面。{words}")
        found = picture.marks(step)
        if found:
            (bx, by, bw, bh), _, (cx, cy, _) = found
            slide.box(x + bx * scale, y + by * scale, bw * scale, bh * scale, "赤い枠", line=RED,
                      line_width=2.75, shape="roundRect", round_by=6000)
            side = 0.38                      # 画像の丸より大きいので、枠に重ならない所まで離す
            away = side * 0.62 / scale
            cx = min(cx, bx - away) if cx < bx else max(cx, bx + bw + away) if cx > bx + bw else cx
            cy = min(cy, by - away) if cy < by else max(cy, by + bh + away) if cy > by + bh else cy
            slide.box(x + cx * scale - side / 2, y + cy * scale - side / 2, side, side, "番号", str(number),
                      14 if number < 100 else 11, "FFFFFF", True, fill=RED, line="FFFFFF", line_width=1.25,
                      shape="ellipse", align="ctr")
    return slide


def write_slides(guide: Guide, path: Path, done=lambda: None) -> Path:
    """done は、1枚できるたびに呼ぶ。"""
    with tempfile.TemporaryDirectory(prefix="tejun-") as work:
        slides = [cover(guide)]
        for number, step in enumerate(guide.steps, 1):
            slides.append(step_slide(guide, step, number, Path(work)))
            done()
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, text in _package(guide, slides):
                archive.writestr(name, text)
            for number, slide in enumerate(slides, 1):
                for at, file in enumerate(slide.images, 1):
                    archive.write(file, f"ppt/media/image{number}_{at}.png", zipfile.ZIP_STORED)
    return path


def _rels(*items) -> str:
    return (f'{HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{n}" Type="{kind if "://" in kind else f"{REL}/{kind}"}" Target="{to}"/>'
                      for n, (kind, to) in enumerate(items, 1)) + "</Relationships>")


def _package(guide: Guide, slides: list[Slide]):
    """画像のほかの、すべての部品。"""
    main = "application/vnd.openxmlformats-officedocument.presentationml"
    office = "application/vnd.openxmlformats-officedocument"
    parts = [("/ppt/presentation.xml", f"{main}.presentation.main+xml"),
             ("/ppt/slideMasters/slideMaster1.xml", f"{main}.slideMaster+xml"),
             ("/ppt/slideLayouts/slideLayout1.xml", f"{main}.slideLayout+xml"),
             ("/ppt/theme/theme1.xml", f"{office}.theme+xml"),
             ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
             ("/docProps/app.xml", f"{office}.extended-properties+xml")]
    parts += [(f"/ppt/slides/slide{n}.xml", f"{main}.slide+xml") for n in range(1, len(slides) + 1)]
    yield "[Content_Types].xml", (
        f'{HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
        + "".join(f'<Override PartName="{name}" ContentType="{kind}"/>' for name, kind in parts) + "</Types>")
    yield "_rels/.rels", _rels(
        ("officeDocument", "ppt/presentation.xml"),
        ("http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
         "docProps/core.xml"), ("extended-properties", "docProps/app.xml"))
    # 作った人の名前は入れない
    yield "docProps/core.xml", (
        f'{HEAD}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{escape(clean(guide.title))}</dc:title>'
        "</cp:coreProperties>")
    yield "docProps/app.xml", (
        f'{HEAD}<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        f"<Application>Microsoft Office PowerPoint</Application><Slides>{len(slides)}</Slides></Properties>")
    yield "ppt/presentation.xml", (
        f'{HEAD}<p:presentation {NS} saveSubsetFonts="1"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/>'
        "</p:sldMasterIdLst><p:sldIdLst>"
        + "".join(f'<p:sldId id="{255 + n}" r:id="rId{n + 2}"/>' for n in range(1, len(slides) + 1))
        + f'</p:sldIdLst><p:sldSz cx="{em(WIDE)}" cy="{em(TALL)}"/><p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>")
    yield "ppt/_rels/presentation.xml.rels", _rels(
        ("slideMaster", "slideMasters/slideMaster1.xml"), ("theme", "theme/theme1.xml"),
        *(("slide", f"slides/slide{n}.xml") for n in range(1, len(slides) + 1)))
    title = (f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="タイトル"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
             f'<p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="{em(MARGIN)}" '
             f'y="{em(0.66)}"/><a:ext cx="{em(WIDE - 2 * MARGIN)}" cy="{em(0.72)}"/></a:xfrm>'
             '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr anchor="ctr"/>'
             '<a:lstStyle/><a:p><a:r><a:rPr lang="ja-JP"/><a:t>タイトル</a:t></a:r></a:p></p:txBody></p:sp>')
    style = (f'<a:solidFill><a:srgbClr val="{NAVY}"/></a:solidFill><a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/>')
    yield "ppt/slideMasters/slideMaster1.xml", (
        f'{HEAD}<p:sldMaster {NS}><p:cSld><p:bg><p:bgPr><a:gradFill><a:gsLst><a:gs pos="0"><a:srgbClr val="FFFFFF"/>'
        '</a:gs><a:gs pos="100000"><a:srgbClr val="F3F6FA"/></a:gs></a:gsLst><a:lin ang="5400000" scaled="0"/>'
        f"</a:gradFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{PLAIN}{title}</p:spTree></p:cSld>"
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
        'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst><p:txStyles><p:titleStyle>'
        f'<a:lvl1pPr algn="l"><a:defRPr sz="2600" b="1">{style}</a:defRPr></a:lvl1pPr></p:titleStyle>'
        "<p:bodyStyle/><p:otherStyle/></p:txStyles></p:sldMaster>")
    yield "ppt/slideMasters/_rels/slideMaster1.xml.rels", _rels(
        ("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml"))
    yield "ppt/slideLayouts/slideLayout1.xml", (
        f'{HEAD}<p:sldLayout {NS} type="titleOnly" preserve="1"><p:cSld name="手順"><p:spTree>{PLAIN}{title}</p:spTree>'
        "</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>")
    yield "ppt/slideLayouts/_rels/slideLayout1.xml.rels", _rels(("slideMaster", "../slideMasters/slideMaster1.xml"))
    yield "ppt/theme/theme1.xml", _theme()
    for number, slide in enumerate(slides, 1):
        yield f"ppt/slides/slide{number}.xml", slide.xml()
        yield f"ppt/slides/_rels/slide{number}.xml.rels", _rels(
            ("slideLayout", "../slideLayouts/slideLayout1.xml"),
            *(("image", f"../media/image{number}_{at}.png") for at in range(1, len(slide.images) + 1)))


def _theme() -> str:
    colors = {"dk1": INK, "lt1": "FFFFFF", "dk2": NAVY, "lt2": SOFT, "accent1": NAVY, "accent2": "9C5F33",
              "accent3": "4A7A64", "accent4": "8DA2BC", "accent5": "A9442C", "accent6": "9AA3AE",
              "hlink": NAVY, "folHlink": MUTED}
    font = f'<a:latin typeface="{FONT}"/><a:ea typeface="{FONT}"/><a:cs typeface=""/>'
    solid = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = f'<a:ln w="9525">{solid}</a:ln>'
    effect = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    return (f'{HEAD}<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="紺"><a:themeElements>'
            '<a:clrScheme name="紺">' + "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in colors.items())
            + f'</a:clrScheme><a:fontScheme name="紺"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont>'
            f'</a:fontScheme><a:fmtScheme name="紺"><a:fillStyleLst>{solid * 3}</a:fillStyleLst><a:lnStyleLst>{line * 3}'
            f'</a:lnStyleLst><a:effectStyleLst>{effect * 3}</a:effectStyleLst><a:bgFillStyleLst>{solid * 3}'
            "</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>")
