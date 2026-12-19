"""Regenerate the paper target with python -m examples.print_sheet [path-to-Chinese-TTF]."""

import sys
from io import BytesIO
from pathlib import Path

from fontTools.ttLib import TTFont as FontFile
from fontTools.varLib.instancer import instantiateVariableFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from loader import load

out = Path("output/pdf")
out.mkdir(exist_ok=True, parents=True)
font = FontFile(sys.argv[1] if len(sys.argv) > 1 else "NotoSansSC-VF.ttf")
if "fvar" in font:
    font = instantiateVariableFont(font, {"wght": 430})
data = BytesIO()
font.save(data)
data.seek(0)
pdfmetrics.registerFont(TTFont("SC", data))
b = load(Path(__file__).with_name("FirstLight.kicad_pcb"))
c = canvas.Canvas(str(out / "FirstLight.pdf"), pagesize=A4, invariant=1)
c.setTitle("DeskMate PCB | FirstLight")
c.setAuthor("DeskMate contributors")
ink = "#152932"
gray = "#52646d"
mint = "#087960"


def text(x, y, words, size=11, col=ink, font="SC"):
    c.setFillColor(colors.HexColor(col))
    c.setFont(font, size)
    c.drawString(x * mm, (297 - y) * mm, words)


def line(x, y, u, v, width=0.18, col=ink):
    c.setLineWidth(width * mm)
    c.setStrokeColor(colors.HexColor(col))
    c.line(x * mm, (297 - y) * mm, u * mm, (297 - v) * mm)


text(21, 22, "DESKMATE    /    FIRST LIGHT", 11, mint, "Helvetica-Bold")
text(156, 22, "PCB     100 x 60 mm", 10, gray, "Helvetica")
line(21, 28, 189, 28, 0.35)
text(21, 43, "实物投影校准纸", 23)
text(21, 54, "A4 纸按实际大小 100% 打印，关闭「适合页面」。先量下方的标尺，再校准投影。", 10.5, gray)
line(21, 68, 71, 68, 0.32)
for i in range(11):
    line(21 + 5 * i, 68, 21 + 5 * i, 68 - (4 if i % 2 == 0 else 2))
text(76, 69, "50 mm", 11, ink, "Helvetica-Bold")
text(149, 69, "顶面  /  旋转 0°", 11, mint)
x, y = 55, 92
for i, (dx, dy) in enumerate([(0, 0), (100, 0), (100, 60), (0, 60)]):
    u, v = x + dx, y + dy
    line(u - 3, v, u + 3, v, 0.23)
    line(u, v - 3, u, v + 3, 0.23)
    text(u + (-6 if not dx else 4), v + (-3 if not dy else 6), str(i + 1), 11, mint, "Helvetica-Bold")
c.setLineWidth(0.16 * mm)
c.rect(x * mm, (297 - y - b.height) * mm, b.width * mm, b.height * mm)
for _, path in b.nets["SIGNAL"].lines:
    (u, v), (m, n) = path
    line(x + u, y + v, x + m, y + n, 0.28, "#83919a")
for part in b.parts:
    for pad in part.pads:
        u, v = pad.corners[0]
        m, n = pad.corners[2]
        c.setFillColor(colors.HexColor("#455961"))
        c.rect((x + u) * mm, (297 - y - n) * mm, (m - u) * mm, (n - v) * mm, stroke=0, fill=1)
    text(x + part.center[0] - 2.6, y + part.center[1] - 2.3, part.ref, 7, ink, "Helvetica-Bold")
line(103, 122, 107, 122, 0.16)
line(105, 120, 105, 124, 0.16)
text(21, 182, "用同一份工程检查三个位置", 15)
for i, (title, body) in enumerate(
    [
        ("四角", "在软件首页打开「纸上校准板」，选择投影屏幕。拖动四角，让十字和编号对应。"),
        ("焊盘", "确认对齐后，选 22Ω 电阻。检查 R12、R19 两端，再切到 C1 检查中间区域。"),
        ("线路", "点「查线路」，选 SIGNAL。青色路径应沿着灰线折转。GND 只有焊盘，没有走线。"),
    ]
):
    v = 198 + i * 22
    text(21, v, f"0{i + 1}", 11, mint, "Helvetica-Bold")
    text(31, v, title, 11, mint)
    text(31, v + 7, body, 10, ink)
line(21, 266, 189, 266, 0.2, gray)
text(21, 275, "仅供纸面验证。放上真板后，请按实板高度、位置和方向重新校准。", 10, gray)
c.showPage()
c.save()
