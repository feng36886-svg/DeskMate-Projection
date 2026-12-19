"""The preview and the physical output share one pixel-coordinate renderer."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget

MINT = "#61f7ca"
GOLD = "#ffd364"
CYAN = "#46dfff"
WHITE = "#effcff"


def default_quad(board, aspect, rotation):
    ratio = board.width / board.height
    if rotation % 2:
        ratio = 1 / ratio
    w = min(0.82, 0.63 * ratio / aspect)
    h = w * aspect / ratio
    return [[0.5 + i * w / 2, 0.54 + j * h / 2] for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def valid_quad(q):
    if not isinstance(q, list) or len(q) != 4:
        return False
    try:
        if not all(0 <= v <= 1 for xy in q for v in xy):
            return False
        for i in range(4):
            (x, y), (a, b), (c, d) = q[i - 2], q[i - 1], q[i]
            if (a - x) * (d - b) - (b - y) * (c - a) < 0.001:
                return False
        return True
    except (ValueError, TypeError):
        return False


def transform(s):
    w, h = s.board.width, s.board.height
    src = QPolygonF([QPointF(*p) for p in [(0, 0), (w, 0), (w, h), (0, h)]])
    points = [QPointF(x * s.res[0], y * s.res[1]) for x, y in s.quad]
    order = [1, 0, 3, 2] if s.side == "bottom" else [0, 1, 2, 3]
    dst = QPolygonF([points[(i + s.rotation) % 4] for i in order])
    t = QTransform()
    if not QTransform.quadToQuad(src, dst, t):
        raise ValueError("四角无法构成有效平面。")
    return t


def paint(p, s):
    W, H = s.res
    scale = max(0.65, min(W / 1280, H / 720))
    t = transform(s)

    def point(xy):
        return t.map(QPointF(*xy))

    def pen(color, width=1.5, dash=False):
        pa = QPen(QColor(color), scale * width)
        if dash:
            pa.setStyle(Qt.DashLine)
        pa.setJoinStyle(Qt.RoundJoin)
        p.setPen(pa)
        p.setBrush(Qt.NoBrush)

    def path(xys):
        p.drawPolyline(QPolygonF([point(v) for v in xys]))

    def label(text, rect, size, color=WHITE):
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(max(9, round(size * scale)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(color))
        text = p.fontMetrics().elidedText(text, Qt.ElideRight, int(rect.width()))
        p.drawText(rect, Qt.AlignCenter, text)

    b = s.board
    pen("#58bf98", 1.25)
    for line in b.outline:
        path(line)
    if s.calibrating:
        pen("#368e82", 1)
        for i in range(5):
            path([(b.width * i / 4, 0), (b.width * i / 4, b.height)])
            path([(0, b.height * i / 4), (b.width, b.height * i / 4)])
        for i, (x, y) in enumerate(s.quad):
            c = QPointF(x * W, y * H)
            col = GOLD if i == s.corner else MINT
            pen(col, 2.5)
            for delta in (QPointF(20 * scale, 0), QPointF(0, 20 * scale)):
                p.drawLine(c - delta, c + delta)
            p.drawEllipse(c, 11 * scale, 11 * scale)
            offset = QPointF(30 * scale * (1 if x < 0.5 else -1), 28 * scale * (1 if y < 0.5 else -1))
            label(
                str(i + 1),
                QRectF(
                    c + offset - QPointF(19 * scale, 19 * scale),
                    c + offset + QPointF(19 * scale, 19 * scale),
                ),
                24,
                col,
            )
        # Check the centre and a real footprint before accepting the calibration.
        pen(WHITE, 1.5)
        p.drawEllipse(point((b.width / 2, b.height / 2)), 6 * scale, 6 * scale)
        for part in s.parts:
            pen(WHITE if part is s.current else "#627b84", 1)
            for a in part.pads:
                path(a.corners + [a.corners[0]])
        return
    title = detail = footer = ""
    if hasattr(s, "draw_guide"):
        title, detail, footer = s.draw_guide(p, t, scale)
    elif s.net_mode:
        net = b.nets.get(s.net)
        if net is None:
            return
        for opposite in (True, False):
            pen("#9996ff" if opposite else CYAN, 2.5 if opposite else 4, opposite)
            for layer, line in net.lines:
                if (layer != s.side) == opposite:
                    path(line)
        pen(GOLD, 2.3)
        for via in net.vias:
            p.drawEllipse(point(via), 4 * scale, 4 * scale)
        for a in net.pads:
            pen(WHITE if a.side == s.side else "#aaa4ff", 1.6, a.side != s.side)
            path(a.corners + [a.corners[0]])
            p.drawEllipse(point(a.center), 2.5 * scale, 2.5 * scale)
        title = "查线   " + s.net
        detail = f"{len(net.pads)} 个焊盘   ·   {len(net.vias)} 个过孔"
        footer = "实线为本面，虚线为其他层" if net.lines else "未读到走线，仅显示已知点位"
    elif s.current and s.current.ref in s.done:
        title = "本面已完成" if len(s.done) == len(s.parts) else f"{s.current.ref}   已完成"
        detail = f"已确认 {len(s.done)} / {len(s.parts)}"
    elif s.current:
        part = s.current
        for a in s.group:
            if part is a or a.ref in s.done:
                continue
            pen(CYAN, 2)
            if a.box:
                path(a.box + [a.box[0]])
            else:
                p.drawEllipse(point(a.center), 6 * scale, 6 * scale)
        center = point(part.center)
        color = GOLD if s.phase else "#e39c2b"
        if part.box:
            pen(color, 3)
            path(part.box + [part.box[0]])
            center = QPolygonF([point(v) for v in part.box]).boundingRect().center()
        else:
            pen(color, 3)
            p.drawEllipse(center, 8 * scale, 8 * scale)
        for pad in part.pads:
            pen(WHITE, 1.25)
            path(pad.corners + [pad.corners[0]])
            if pad.number == "1" and part.kind not in ("电阻", "电感"):
                pen("#ff80b4", 2)
                p.drawEllipse(point(pad.center), 4 * scale, 4 * scale)
        # The pointer never covers the landing point.
        direction = 1 if center.y() < H * 0.45 else -1
        pen(color, 2.7)
        d = QPointF(0, direction * scale)
        tip = center + d * (14 if s.phase else 20)
        p.drawLine(tip, tip + d * 35)
        for sign in (-1, 1):
            p.drawLine(tip, tip + QPointF(sign * 10 * scale, 10 * direction * scale))
        left = sum(a.ref not in s.done for a in s.group)
        title = f"{part.ref}    {part.kind}  {part.value or part.mpn or part.code or '规格待核对'}    ·    本组还需 {left} 颗"
        detail = "   ·   ".join(filter(None, [part.package, part.code, s.location()]))
        footer = "    ".join(("✓" if a.ref in s.done else "") + a.ref for a in s.group)
    if not title:
        return
    # Keep projected text outside the bounding rectangle, even after moving the board.
    above = min(y for x, y in s.quad) * H
    below = (1 - max(y for x, y in s.quad)) * H
    line = 32 * scale
    top = above >= below
    space = above if top else below
    n = min(3, int((space - 8 * scale) / line))
    start = (space - line * n) / 2 + (0 if top else H - space)
    for i, (text, size, c) in enumerate(
        [(title, 26, WHITE), (detail, 20, MINT), (footer, 18, WHITE)][: max(0, n)]
    ):
        label(text, QRectF(15, start + line * i, W - 30, line), size, c)


class Surface(QWidget):
    def __init__(self, host, output=False):
        super().__init__()
        self.s = host
        self.output = output
        self.drag = False
        if output:
            self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self.setCursor(Qt.BlankCursor)
            self.setWindowTitle("DeskMate · 投影")
        else:
            self.setMinimumSize(320, 190)

    def viewport(self):
        w, h = self.s.res
        k = min(self.width() / w, self.height() / h)
        return (self.width() - k * w) / 2, (self.height() - k * h) / 2, k

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            s = self.s
            p.fillRect(self.rect(), QColor("#000000" if self.output else "#11191f"))
            x, y, k = self.viewport()
            p.translate(x, y)
            p.scale(k, k)
            p.setRenderHint(QPainter.Antialiasing)
            bounds = QRectF(0, 0, *s.res)
            p.fillRect(bounds, Qt.black)
            p.setClipRect(bounds)
            if s.board and not s.black and (not self.output or s.calibrating or s.checked):
                paint(p, s)
        finally:
            p.end()

    def mousePressEvent(self, event):
        s = self.s
        if self.output or not s.board or s.black:
            return
        x, y, k = self.viewport()
        pos = (event.position() - QPointF(x, y)) / k
        if s.calibrating:
            d = [math.dist((u * s.res[0], v * s.res[1]), pos.toTuple()) for u, v in s.quad]
            if min(d) * k < 32:
                s.select_corner(d.index(min(d)))
                self.drag = True
        elif not s.net_mode and not hasattr(s, "draw_guide"):
            t = transform(s)
            choices = [
                (math.dist(t.map(QPointF(*part.center)).toTuple(), pos.toTuple()), i)
                for i, part in enumerate(s.parts)
            ]
            if choices and min(choices)[0] * k < 15:
                s.pick(min(choices)[1])

    def mouseMoveEvent(self, event):
        if not self.drag:
            return
        x, y, k = self.viewport()
        self.s.move_point(
            (event.position().x() - x) / (k * self.s.res[0]),
            (event.position().y() - y) / (k * self.s.res[1]),
        )

    def mouseReleaseEvent(self, event):
        self.drag = False

    def closeEvent(self, event):
        if self.output:
            self.s.disconnected()
        event.accept()
