"""Author and run a portable, ordered visual guide on a registered plane."""

import json
import math
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from display import DisplayControls
from guide_data import LIMIT, Step, read_plan
from projection import CYAN, GOLD, Surface, default_quad
from ui import button, combo, label, panel, row

DEMO = Path(__file__).resolve().parent / "examples" / "ArrowKeys.svg"


def open_plan(parent, path):
    def choose(n):
        page, ok = QInputDialog.getInt(parent, "选择图纸", "使用哪一页作为底图？", 1, 1, n)
        return page - 1 if ok else None

    try:
        return read_plan(path, choose)
    except Exception as exc:
        QMessageBox.warning(parent, "无法打开说明书", str(exc)[:320])
        return None


def marks(p, step, board, t, scale, phase=True):
    """Use the same reference coordinates for the drawing, preview and projector."""

    def box(r, color, dashed):
        if r is None:
            return None
        x, y, u, v = r
        quad = QPolygonF(
            [
                t.map(QPointF(i * board.width, j * board.height))
                for i, j in [(x, y), (u, y), (u, v), (x, v)]
            ]
        )
        p.setBrush(Qt.NoBrush)
        for col, width in [("#162633", 7), (color, 4)]:
            pen = QPen(QColor(col), scale * width)
            pen.setJoinStyle(Qt.RoundJoin)
            if dashed:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawPolygon(quad)
        return quad.boundingRect()

    start = box(step.source, CYAN, True)
    end = box(step.target, GOLD if phase else "#ffa433", False)
    if not end:
        return
    c = end.center()
    if start:
        v = c - start.center()
        length = math.hypot(v.x(), v.y())
        if length < 1:
            return
        direction = v / length

        def radius(r):
            return (
                min(
                    r.width() / max(abs(direction.x()), 0.0001),
                    r.height() / max(abs(direction.y()), 0.0001),
                )
                / 2
            )

        origin = start.center() + direction * (radius(start) + 6 * scale)
        tip = c - direction * (radius(end) + 6 * scale)
        if QPointF.dotProduct(tip - origin, direction) < 20 * scale:
            return
    else:
        direction = QPointF(
            0, 1 if c.y() > t.map(QPointF(board.width / 2, board.height / 2)).y() else -1
        )
        tip = c - direction * (end.height() / 2 + 5 * scale)
        origin = tip - direction * 36 * scale
    normal = QPointF(-direction.y(), direction.x())
    for col, width in [("#172831", 7), (GOLD, 3)]:
        pen = QPen(QColor(col), scale * width)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawLine(origin, tip)
        for sign in [-1, 1]:
            p.drawLine(tip, tip - direction * 14 * scale + normal * 9 * scale * sign)


class Editor(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.start = None
        self.temp = None
        self.setMinimumSize(330, 230)
        self.setCursor(Qt.CrossCursor)

    def area(self):
        b = self.host.board
        ratio = min((self.width() - 12) / b.width, (self.height() - 12) / b.height)
        w = b.width * ratio
        h = b.height * ratio
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, event):
        p = QPainter(self)
        r = self.area()
        b = self.host.board
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(r, Qt.white)
        p.drawImage(r, b.image)
        t = QTransform()
        t.translate(r.x(), r.y())
        t.scale(r.width() / b.width, r.height() / b.height)
        if not self.host.finished:
            marks(p, self.host.active, b, t, 0.85)
        if self.temp:
            p.setPen(QPen(QColor(CYAN if self.host.tool == "source" else GOLD), 3))
            p.drawRect(self.temp)
        p.end()

    def bounded(self, pos):
        r = self.area()
        return QPointF(min(r.right(), max(r.left(), pos.x())), min(r.bottom(), max(r.top(), pos.y())))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.area().contains(e.position()):
            self.start = e.position()

    def mouseMoveEvent(self, e):
        if self.start is not None:
            self.temp = QRectF(self.start, self.bounded(e.position())).normalized()
            self.update()

    def mouseReleaseEvent(self, e):
        if self.start is None:
            return
        r = self.area()
        q = QRectF(self.start, self.bounded(e.position())).normalized()
        if q.width() < 5 or q.height() < 5:
            q = QRectF(self.start - QPointF(13, 13), self.start + QPointF(13, 13)).intersected(r)
        rect = [
            (q.left() - r.left()) / r.width(),
            (q.top() - r.top()) / r.height(),
            (q.right() - r.left()) / r.width(),
            (q.bottom() - r.top()) / r.height(),
        ]
        setattr(self.host.active, self.host.tool, [max(0, min(a, 1)) for a in rect])
        self.start = self.temp = None
        self.host.changed()
        if self.host.tool == "source":
            self.host.choose_tool("target")


class GuideWindow(DisplayControls, QMainWindow):
    def __init__(self, owner, plan, path):
        super().__init__()
        self.owner = owner
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("DeskMate   ·   视觉说明书")
        self.resize(1280, 820)
        self.board = plan
        self.idx = 0
        self.tool = "target"
        self.finished = False
        self.dirty = False
        self.path = Path(path) if Path(path).suffix.lower() == ".dguide" else None
        self.file = owner.storage / ("guide-" + plan.fingerprint + ".json")
        try:
            self.meta = json.loads(self.file.read_text("utf-8"))
        except (ValueError, OSError):
            self.meta = {}
        self.rotation = 0
        self.side = "top"
        self.parts = []
        self.current = None
        self.black = self.net_mode = self.checked = self.calibrating = False
        self.output = None
        self.phase = True
        self.res = (1280, 720)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(14)
        self.screen = combo([])
        self.screen.currentIndexChanged.connect(self.screen_change)
        self.screen.setMaximumWidth(245)
        self.power = button("打开投影", self.toggle_output, toggle=True)
        self.pause = button("黑屏  B", self.blank, toggle=True)
        self.savebtn = button("保存说明书", self.save, True)
        layout.addLayout(
            row(
                button("‹  返回", self.close),
                label("视觉说明书", "logo"),
                None,
                self.savebtn,
                button("另存为", lambda: self.save(True)),
                self.screen,
                self.power,
                self.pause,
            )
        )
        body = QHBoxLayout()
        body.setSpacing(14)
        layout.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left, 7)
        pane, main = panel()
        left.addWidget(pane, 1)
        self.drawing = button("图纸标注", self.edit, toggle=True)
        self.proj = button("投影预览", self.preview_mode, toggle=True)
        name = label(plan.name, "section")
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        main.addLayout(row(name, self.drawing, self.proj))
        self.canvas = QStackedWidget()
        self.editor = Editor(self)
        self.preview = Surface(self)
        self.canvas.addWidget(self.editor)
        self.canvas.addWidget(self.preview)
        main.addWidget(self.canvas, 1)
        self.tools = QWidget()
        toolrow = QHBoxLayout(self.tools)
        toolrow.setContentsMargins(0, 0, 0, 0)
        self.frombtn = button("①  取件框", lambda: self.choose_tool("source"), toggle=True)
        self.tobtn = button("②  落位框", lambda: self.choose_tool("target"), toggle=True)
        toolrow.addLayout(row(self.frombtn, self.tobtn, button("清除当前框", self.clear_box), None))
        main.addWidget(self.tools)
        self.alignment = QWidget()
        c = QHBoxLayout(self.alignment)
        c.setContentsMargins(0, 0, 0, 0)
        self.accept = button("确认对齐", self.confirm, True)
        self.turn = button("旋转 0°", self.rotate)
        c.addLayout(
            row(
                self.turn,
                button("对齐四角", self.calibrate),
                button("复位", self.reset),
                None,
                self.accept,
            )
        )
        main.addWidget(self.alignment)
        self.tip = label("", "hint")
        self.tip.setWordWrap(True)
        main.addWidget(self.tip)
        guide, g = panel()
        left.addWidget(guide)
        self.now = label("", "instruction")
        self.check = label("", "hint")
        for l in (self.now, self.check):
            l.setWordWrap(True)
            l.setMaximumHeight(81)
            g.addWidget(l)
        self.prev = button("上一步", lambda: self.go(-1))
        self.next = button("下一步", lambda: self.go(1))
        self.done = button("确认并继续   Space", self.advance, True)
        g.addLayout(row(self.prev, self.next, None, self.done))
        side, sidebar = panel()
        side.setMinimumWidth(330)
        body.addWidget(side, 3)
        self.count = label("", "section")
        sidebar.addLayout(row(self.count, None, button("＋ 添加步骤", self.add)))
        self.list = QListWidget()
        self.list.setStyleSheet(
            "QListWidget{background:#0e181e;border:0;} QListWidget::item{padding:11px;} QListWidget::item:selected{background:#1d4843;color:#9affdf;}"
        )
        self.list.currentRowChanged.connect(self.select)
        sidebar.addWidget(self.list, 1)
        sidebar.addLayout(
            row(
                button("上移", lambda: self.reorder(-1)),
                button("下移", lambda: self.reorder(1)),
                None,
                button("删除这步", self.remove),
            )
        )
        self.fields = {}
        for key, text, placeholder in [
            ("name", "拿什么", "例如 ↑ 键帽"),
            ("action", "怎么做", "把键帽放到黄色框里"),
            ("check", "怎么确认", "检查箭头朝向和间距"),
        ]:
            field = QLineEdit()
            field.setPlaceholderText(placeholder)
            field.setMaxLength(200)
            field.textEdited.connect(lambda v, k=key: self.change_text(k, v))
            self.fields[key] = field
            sidebar.addWidget(label(text))
            sidebar.addWidget(field)
        sidebar.addWidget(label("青色虚框取件    →    黄色实框落位", "hint"))
        self.status = label("底图仅在电脑上显示。保存会把整张底图和所有步骤打包在一起。")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addLayout(row(self.status, label("Esc  关闭投影    ·    B  黑屏")))
        self.fill()
        self.screens()
        self.select(0)
        app = QApplication.instance()
        app.installEventFilter(self)
        app.screenAdded.connect(self.screens)
        app.screenRemoved.connect(self.screens)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.pulse)
        self.timer.start(520)

    @property
    def active(self):
        return self.board.steps[self.idx]

    def fill(self):
        with QSignalBlocker(self.list):
            self.list.clear()
            for i, s in enumerate(self.board.steps):
                self.list.addItem(self.caption(i))

    def caption(self, i):
        s = self.board.steps[i]
        return f"{i + 1:02d}    {s.name or '未命名'}" + ("    · 待标位置" if not s.target else "")

    def select(self, i):
        if not 0 <= i < len(self.board.steps):
            return
        self.finished = False
        self.idx = i
        with QSignalBlocker(self.list):
            self.list.setCurrentRow(i)
        for k, f in self.fields.items():
            f.setText(getattr(self.active, k))
        self.refresh()

    def add(self):
        if len(self.board.steps) >= LIMIT:
            return
        self.board.steps.insert(self.idx + 1, Step())
        self.fill()
        self.select(self.idx + 1)
        self.changed()
        self.edit()
        self.choose_tool("target")
        self.fields["name"].setFocus()

    def remove(self):
        if QMessageBox.question(self, "删除步骤", "删除当前步骤及标记？") != QMessageBox.Yes:
            return
        self.board.steps.pop(self.idx)
        if not self.board.steps:
            self.board.steps.append(Step())
        self.fill()
        self.select(min(self.idx, len(self.board.steps) - 1))
        self.changed()

    def reorder(self, d):
        i = self.idx + d
        steps = self.board.steps
        if not 0 <= i < len(steps):
            return
        steps.insert(i, steps.pop(self.idx))
        self.fill()
        self.select(i)
        self.changed()

    def change_text(self, key, v):
        setattr(self.active, key, v)
        self.changed()

    def changed(self):
        self.dirty = True
        self.finished = False
        self.list.item(self.idx).setText(self.caption(self.idx))
        self.savebtn.setText("保存说明书  •")
        self.refresh()

    def save(self, copy=False):
        path = self.path
        if copy or path is None:
            name = QFileDialog.getSaveFileName(
                self, "保存底图和步骤", "我的说明书.dguide", "说明书 (*.dguide)"
            )[0]
            if not name:
                return False
            path = Path(name if name.lower().endswith(".dguide") else name + ".dguide")
        try:
            self.board.save(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "保存失败", str(e))
            return False
        self.path = path
        self.dirty = False
        self.savebtn.setText("保存说明书")
        self.status.setText("已保存底图和步骤    " + str(path))
        return True

    def go(self, d):
        self.select(self.idx + d)

    def advance(self):
        if self.finished:
            self.select(0)
            return
        if self.calibrating or self.black or not self.active.target:
            return
        if self.idx + 1 < len(self.board.steps):
            self.go(1)
        else:
            self.finished = True
            self.refresh()

    def choose_tool(self, mode):
        self.tool = mode
        self.sync_controls()

    def clear_box(self):
        setattr(self.active, self.tool, None)
        self.changed()

    def edit(self):
        if self.calibrating:
            self.stop()
        self.calibrating = False
        self.canvas.setCurrentIndex(0)
        self.refresh()

    def preview_mode(self):
        self.canvas.setCurrentIndex(1)
        self.refresh()

    def rotate(self):
        self.rotation = (self.rotation + 1) % 4
        self.turn.setText(f"旋转 {self.rotation * 90}°")
        self.load_quad()
        self.calibrate()

    def reset(self):
        self.quad = default_quad(self.board, self.res[0] / self.res[1], self.rotation)
        self.calibrate()

    def calibrate(self):
        self.calibrating = True
        self.black = self.checked = False
        self.preview_mode()

    def disconnected(self):
        old = self.output
        self.output = None
        if old:
            old.deleteLater()
        self.power.setText("打开投影")
        self.power.setChecked(False)
        self.checked = self.calibrating = self.black = False
        self.refresh()

    def persist(self):
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps(self.meta), "utf-8")
        except OSError:
            self.status.setText("本次对齐有效，但无法保存到本机。")

    def sync_controls(self):
        edit = self.canvas.currentIndex() == 0
        self.drawing.setChecked(edit)
        self.proj.setChecked(not edit)
        self.tools.setVisible(edit)
        self.alignment.setVisible(not edit)
        self.accept.setVisible(self.calibrating)
        self.accept.setEnabled(not self.black)
        self.frombtn.setChecked(self.tool == "source")
        self.tobtn.setChecked(self.tool == "target")
        self.pause.setChecked(self.black)
        self.pause.setText("恢复  B" if self.black else "黑屏  B")
        if self.black:
            msg = "投影已黑屏，按 B 恢复。"
        elif self.calibrating:
            msg = f"拖动四角对准整个底图范围。按 1–4 选角，方向键微调。当前为第 {self.corner + 1} 角。"
        elif edit:
            msg = (
                "拖框标出从哪里拿，画完自动切换到落位框。"
                if self.tool == "source"
                else "拖框标出放在哪里，或单击标出一个小位置。取件框可选。"
            )
            if self.output:
                msg += "  修改会同步投影。"
        else:
            msg = (
                "已对齐，按空格继续。"
                if self.checked
                else "仅预览。请将投影仪设为扩展屏，打开投影后再对齐。"
            )
        self.tip.setText(msg)
        self.redraw()

    def refresh(self):
        s = self.active
        n = len(self.board.steps)
        self.count.setText(f"步骤    {self.idx + 1} / {n}")
        self.now.setText(
            "已走完全部步骤"
            if self.finished
            else f"{self.idx + 1:02d}    {s.action or s.name or '请标出落位位置'}"
        )
        self.check.setText("" if self.finished else s.check or "确认位置后再继续")
        self.done.setText(
            "从头再来" if self.finished else "确认并继续   Space" if s.target else "请先标注落位框"
        )
        self.done.setEnabled(bool(s.target) and not (self.calibrating or self.black))
        self.prev.setEnabled(self.idx > 0)
        self.next.setEnabled(self.idx + 1 < n)
        self.sync_controls()

    def redraw(self):
        self.editor.update()
        self.preview.update()
        if self.output:
            self.output.update()

    def pulse(self):
        if self.calibrating or self.black:
            return
        self.phase = not self.phase
        self.preview.update()
        if self.output:
            self.output.update()

    def draw_guide(self, p, t, scale):
        if self.finished:
            return "已走完全部步骤", "", ""
        s = self.active
        if not s.target:
            return "待标注落位位置", "", ""
        marks(p, s, self.board, t, scale, self.phase)
        return f"{self.idx + 1} / {len(self.board.steps)}    {s.name}", s.action, s.check

    def eventFilter(self, obj, event):
        if event.type() != QEvent.KeyPress or QApplication.activeModalWidget():
            return False
        k = event.key()
        if k == Qt.Key_Escape:
            if self.output:
                self.stop()
            elif self.calibrating:
                self.load_quad()
                self.refresh()
            elif QApplication.focusWidget():
                QApplication.focusWidget().clearFocus()
            return True
        if isinstance(obj, QLineEdit) and obj.hasFocus():
            return False
        if event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        if k == Qt.Key_B:
            if not event.isAutoRepeat():
                self.blank()
            return True
        if self.black:
            return False
        arrows = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if self.calibrating:
            if Qt.Key_1 <= k <= Qt.Key_4:
                self.select_corner(k - Qt.Key_1)
            elif k in arrows:
                dx, dy = arrows[k]
                unit = 10 if event.modifiers() & Qt.ShiftModifier else 1
                x, y = self.quad[self.corner]
                self.move_point(x + dx * unit / self.res[0], y + dy * unit / self.res[1])
            elif k in (Qt.Key_Return, Qt.Key_Enter):
                self.confirm()
            else:
                return False
        elif k == Qt.Key_Space:
            if not event.isAutoRepeat():
                self.advance()
        elif k in (Qt.Key_Left, Qt.Key_Right):
            self.go(arrows[k][0])
        else:
            return False
        return True

    def closeEvent(self, event):
        self.stop()
        if self.dirty:
            ans = QMessageBox.question(
                self,
                "未保存的说明书",
                "要保存底图和步骤吗？",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            )
            if ans == QMessageBox.Cancel or (ans == QMessageBox.Save and not self.save()):
                event.ignore()
                return
        QApplication.instance().removeEventFilter(self)
        self.owner.show()
        self.owner.guide = None
        event.accept()
