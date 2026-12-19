"""Render the arrow-key paper exercise from the actual guide artwork."""

import sys
from io import BytesIO
from pathlib import Path

from fontTools.ttLib import TTFont as FontFile
from fontTools.varLib.instancer import instantiateVariableFont
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtWidgets import QApplication
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from guide_data import read_plan

app = QApplication([])
out = Path("output/pdf")
out.mkdir(exist_ok=True, parents=True)
font = FontFile(sys.argv[1] if len(sys.argv) > 1 else "NotoSansSC-VF.ttf")
if "fvar" in font:
    font = instantiateVariableFont(font, {"wght": 450})
data = BytesIO()
font.save(data)
data.seek(0)
pdfmetrics.registerFont(TTFont("SC", data))
c = canvas.Canvas(str(out / "ArrowKeys.pdf"), pagesize=A4, invariant=1)
c.setTitle("DeskMate | Arrow Keys")
c.setAuthor("DeskMate contributors")
ink = "#182f37"
mint = "#087960"


def text(x, y, s, size=11, color=ink, font="SC"):
    c.setFillColor(colors.HexColor(color))
    c.setFont(font, size)
    c.drawString(x * mm, (297 - y) * mm, s)


def line(x, y, u, v, w=0.22):
    c.setStrokeColor(colors.HexColor(ink))
    c.setLineWidth(w * mm)
    c.line(x * mm, (297 - y) * mm, u * mm, (297 - v) * mm)


text(20, 21, "DESKMATE    /    PAPER LAB", 11, mint, "Helvetica-Bold")
text(158, 21, "01    /    KEYCAPS", 10, ink, "Helvetica")
line(20, 27, 190, 27)
text(20, 43, "用四张纸片，试一次投影装配", 21)
text(20, 54, "按 A4 实际大小打印。剪下底部的四枚纸键帽，照箭头方向放到左侧深色方格。", 10.5)
plan = read_plan(Path(__file__).with_name("ArrowKeys.svg"))
png = QByteArray()
buf = QBuffer(png)
buf.open(QIODevice.WriteOnly)
plan.image.save(buf, "PNG")
buf.close()
x, y, w, h = 20, 72, 170, 88.4
c.drawImage(ImageReader(BytesIO(png.data())), x * mm, (297 - y - h) * mm, w * mm, h * mm)
c.setLineWidth(0.18 * mm)
c.rect(x * mm, (297 - y - h) * mm, w * mm, h * mm)
for i, (u, v) in enumerate([(x, y), (x + w, y), (x + w, y + h), (x, y + h)]):
    line(u - 3, v, u + 3, v)
    line(u, v - 3, u, v + 3)
    text(u + (-6 if u == x else 4), v + (-3 if v == y else 6), str(i + 1), 11, mint, "Helvetica-Bold")
text(20, 180, "让投影框对齐四个十字", 14)
for i, body in enumerate(
    [
        "在 DeskMate 首页点「试用方向键装配」，选择扩展屏，再点「打开投影」。",
        "拖动四角，让十字和编号对应。检查中间位置，确认对齐。只用电脑也能看「投影预览」。",
        "从青色虚框里拿起纸键帽，沿箭头放进黄色实框。检查方向，按空格开始下一步。",
    ]
):
    text(20, 193 + i * 10, str(i + 1).zfill(2), 10, mint, "Helvetica-Bold")
    text(31, 193 + i * 10, body, 10)
c.setDash(3, 3)
line(14, 227, 196, 227)
c.setDash()
text(20, 240, "沿方框剪下四枚纸键帽", 12)
text(144, 240, "每格 14 × 14 mm", 10, mint)
for i, angle in enumerate((0, 90, 180, 270)):
    c.saveState()
    c.translate((42 + i * 42) * mm, 36 * mm)
    c.rotate(angle)
    c.setLineWidth(0.2 * mm)
    c.rect(-7 * mm, -7 * mm, 14 * mm, 14 * mm)
    c.setLineWidth(0.85 * mm)
    for a, b in ((0, -3.4), (-3, 0), (3, 0)):
        c.line(0, 3.3 * mm, a * mm, b * mm)
    c.restoreState()
text(20, 284, "把这一页平放固定，保持投影仪和纸张的位置不变。", 9, mint)
c.showPage()
c.save()
