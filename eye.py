"""Live inspection window. No camera opens until the local user presses Start."""

import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from display import DisplayControls
from eye_core import KINDS, SHARE, Scene, crop, jpeg
from eye_link import EyeLink
from eye_model import LocalVision
from guide_data import raster
from projection import Surface, valid_quad
from ui import button, combo, label, panel, row


def qimage(frame):
    h, w = frame.shape[:2]
    return QImage(frame.data, w, h, frame.strides[0], QImage.Format_BGR888).copy()


def as_frame(image):
    rgb = image.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(rgb.constBits(), dtype=np.uint8).reshape(rgb.height(), rgb.width(), 4)
    return cv2.cvtColor(a, cv2.COLOR_RGBA2BGR)


class Camera(threading.Thread):
    def __init__(self, index):
        super().__init__(daemon=True)
        self.index = index
        self.halt = threading.Event()
        self.frame = None
        self.error = ""

    def run(self):
        stream = None
        try:
            stream = cv2.VideoCapture(self.index)
            if not stream.isOpened():
                self.error = "没有打开摄像头。请检查设备、权限或换一个编号，也可打开照片。"
                return
            stream.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            stream.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            failures = 0
            while not self.halt.is_set():
                ok, im = stream.read()
                if not ok or im is None:
                    failures += 1
                    if failures >= 6:
                        self.error = "摄像头连接中断。"
                        return
                    self.halt.wait(0.08)
                    continue
                failures = 0
                self.frame = (time.monotonic(), im)
        except Exception:
            self.error = "摄像头读取失败，请检查设备。"
        finally:
            if stream is not None:
                stream.release()


def reticle(p, c, scale, on=True):
    p.setBrush(Qt.NoBrush)
    for col, width in [("#210f19", 6), ("#ff435e" if on else "#ff8791", 3)]:
        p.setPen(QPen(QColor(col), width * scale))
        p.drawEllipse(c, 17 * scale, 17 * scale)
        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            d = QPointF(dx * scale, dy * scale)
            p.drawLine(c + d * 12, c + d * 25)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ff3658"))
    p.drawEllipse(c, 3 * scale, 3 * scale)


class Monitor(QWidget):
    def __init__(self, host):
        super().__init__()
        self.s = host
        self.setMinimumSize(325, 250)
        self.setCursor(Qt.CrossCursor)
        self.image = QImage()

    def box(self):
        w, h = self.image.width(), self.image.height()
        ratio = min(self.width() / max(1, w), self.height() / max(1, h))
        return QRectF(
            (self.width() - w * ratio) / 2, (self.height() - h * ratio) / 2, w * ratio, h * ratio
        )

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#091016"))
        if self.image.isNull():
            p.setPen(QColor("#a2bcc9"))
            p.drawText(
                self.rect(), Qt.AlignCenter, "打开摄像头或照片，直接看现场。\n\n不需要图纸或操作步骤。"
            )
            p.end()
            return
        s = self.s
        b = self.box()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(b, self.image)

        def pos(x, y):
            return QPointF(b.x() + x * b.width(), b.y() + y * b.height())

        if s.picking or (s.checked and s.output):
            dots = [pos(x, y) for x, y in s.picks]
            p.setPen(QPen(QColor("#40f4ce"), 2, Qt.DashLine))
            if len(dots) > 1:
                p.drawPolyline(QPolygonF(dots + ([dots[0]] if len(dots) == 4 else [])))
            if s.picking:
                for i, d in enumerate(dots):
                    p.setPen(QPen(QColor("#56ffdd"), 2))
                    p.setBrush(QColor("#142c33"))
                    p.drawEllipse(d, 12, 12)
                    p.drawText(QRectF(d.x() - 12, d.y() - 12, 24, 24), Qt.AlignCenter, str(i + 1))
        m = s.scene.marker
        if m and not s.black and not s.picking and not s.calibrating:
            c = pos(m.x, m.y)
            reticle(p, c, 1, s.phase)
            text = KINDS[m.kind] + "   " + m.label
            width = min(b.width() - 5, p.fontMetrics().horizontalAdvance(text) + 24)
            x = max(b.left(), min(c.x() - width / 2, b.right() - width))
            y = c.y() - 65 if c.y() > b.top() + 68 else c.y() + 30
            r = QRectF(x, y, width, 31)
            p.setBrush(QColor("#f01e222a"))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor("#ffe0b5"))
            p.drawText(
                r, Qt.AlignCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(width - 8))
            )
        p.end()

    def mousePressEvent(self, e):
        b = self.box()
        if e.button() != Qt.LeftButton or self.image.isNull() or not b.contains(e.position()):
            return
        x, y = (e.position().x() - b.x()) / b.width(), (e.position().y() - b.y()) / b.height()
        self.s.click_at(x, y)


class EyeWindow(DisplayControls, QMainWindow):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("DeskMate  ·  现场助手")
        self.resize(1280, 805)
        self.scene = Scene()
        self.link = EyeLink(self, self.remote)
        self.camera = None
        self.received = 0
        self.vision = LocalVision(owner.storage)
        self.answers = queue.Queue()
        self.busy = False
        self.output = self.board = None
        self.meta = {}
        self.side = "top"
        self.rotation = 0
        self.picks = []
        self.parts = []
        self.current = None
        self.net_mode = self.picking = self.calibrating = self.checked = self.black = False
        self.phase = True
        self.res = (1280, 720)
        self.last_marker = None
        self.last_tick = 0
        self.bridge_log = ""
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)
        self.screen = combo([])
        self.screen.setMaximumWidth(236)
        self.screen.currentIndexChanged.connect(self.screen_change)
        self.power = button("打开投影", self.toggle_output, toggle=True)
        self.pause = button("黑屏  B", self.blank, toggle=True)
        self.share = button("授权助手", self.authorize, toggle=True)
        layout.addLayout(
            row(
                button("‹  返回", self.close),
                label("现场助手", "logo"),
                None,
                self.share,
                self.screen,
                self.power,
                self.pause,
            )
        )
        body = QHBoxLayout()
        body.setSpacing(14)
        layout.addLayout(body, 1)
        pane, l = panel()
        body.addWidget(pane, 7)
        self.device = QSpinBox()
        self.device.setRange(0, 12)
        self.device.setToolTip("有多个摄像头时，关闭后切换编号再打开")
        self.camera_btn = button("打开摄像头", self.camera_click, True)
        self.state = label("等待画面", "hint")
        l.addLayout(
            row(
                self.state,
                None,
                label("设备"),
                self.device,
                self.camera_btn,
                button("打开照片", self.photo),
                button("试用", self.example),
            )
        )
        self.tabs = QStackedWidget()
        self.monitor_view = Monitor(self)
        self.preview = Surface(self)
        self.tabs.addWidget(self.monitor_view)
        self.tabs.addWidget(self.preview)
        l.addWidget(self.tabs, 1)
        self.hint = label()
        self.hint.setWordWrap(True)
        l.addWidget(self.hint)
        self.align = button("标定工作区", self.calibrate)
        self.confirm_btn = button("确认对齐", self.confirm, True)
        self.mode = combo(["指这里", "可能有问题", "需要近看"])
        self.clearbtn = button("撤回标记  Esc", self.clear)
        l.addLayout(row(self.mode, self.clearbtn, None, self.align, self.confirm_btn))
        pane, r = panel()
        pane.setMinimumWidth(336)
        body.addWidget(pane, 3)
        r.addWidget(label("看一眼", "section"))
        self.query = QLineEdit()
        self.query.setMaxLength(300)
        self.query.setPlaceholderText("想让我找什么，或者检查哪里？")
        self.query.returnPressed.connect(self.inspect)
        r.addWidget(self.query)
        self.inspect_btn = button("本机识别", self.inspect, True)
        self.check_btn = button("找可疑处", lambda: self.inspect(True))
        r.addLayout(row(self.inspect_btn, self.check_btn))
        self.message = label("点击画面可以直接指位置。本机识别只处理你选中的这一帧。")
        self.message.setWordWrap(True)
        self.message.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        r.addWidget(self.message)
        r.addSpacing(8)
        self.badge = label("局部细节", "section")
        r.addWidget(self.badge)
        self.magnifier = label("标记后在这里放大")
        self.magnifier.setAlignment(Qt.AlignCenter)
        self.magnifier.setMinimumHeight(135)
        self.magnifier.setStyleSheet("background:#0c151b;border-radius:9px;")
        r.addWidget(self.magnifier, 1)
        self.description = label("暂无标记", "hint")
        self.description.setWordWrap(True)
        self.description.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        r.addWidget(self.description)
        self.log = label("助手共享已关闭。画面留在本机。")
        self.log.setWordWrap(True)
        self.log.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        r.addWidget(self.log)
        self.foot = label("指示方式    红色光圈  /  平面投影      ·      未连接实体激光器")
        layout.addLayout(row(self.foot, None, label("Esc  撤回 / 退出投影")))
        self.screens()
        self.sync_controls()
        app = QApplication.instance()
        app.installEventFilter(self)
        app.screenAdded.connect(self.screens)
        app.screenRemoved.connect(self.screens)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(34)

    def detach(self):
        self.stop()
        self.link.stop()
        self.scene.reset()
        self.board = None
        self.picks = []
        self.picking = self.calibrating = self.black = self.checked = False
        self.tabs.setCurrentIndex(0)
        if self.camera:
            self.camera.halt.set()
        self.camera = None
        self.monitor_view.image = QImage()
        self.camera_btn.setText("打开摄像头")
        self.device.setEnabled(True)
        self.state.setText("等待画面")
        self.message.setText("选择画面后可提问或手动指点。")
        self.sync_controls()

    def camera_click(self):
        active = self.camera
        self.detach()
        if active:
            return
        self.camera = Camera(self.device.value())
        self.camera.start()
        self.received = 0
        self.camera_btn.setText("关闭摄像头")
        self.device.setEnabled(False)
        self.state.setText("正在连接")

    def photo(self):
        path = QFileDialog.getOpenFileName(
            self, "选择现场照片", "", "照片 (*.jpeg *.jpg *.png *.webp *.bmp)"
        )[0]
        if not path:
            return
        try:
            f = Path(path)
            if f.stat().st_size > 64 * 1024 * 1024:
                raise ValueError("照片过大。")
            im = raster(f.read_bytes())
            if im.isNull():
                raise ValueError("无法读取照片。")
        except Exception as exc:
            QMessageBox.warning(self, "打开失败", str(exc)[:150])
            return
        self.load_still(im)

    def example(self):
        from guide_data import read_plan
        from guide import DEMO

        self.load_still(read_plan(DEMO).image)
        self.query.setText("左侧深色键帽中，向上的那一颗在哪？")
        self.message.setText("这是示例图。点「本机识别」找键帽，也可以直接点图标记。")

    def load_still(self, image):
        self.detach()
        self.frame(as_frame(image), False)

    def frame(self, im, live):
        h, w = im.shape[:2]
        if self.board and (self.board.width, self.board.height) != (w, h):
            self.stop()
            self.scene.reset()
            self.link.stop()
            self.board = None
        self.scene.put(im, live)
        self.monitor_view.image = qimage(im)
        if not self.board:
            self.board = SimpleNamespace(width=w, height=h, outline=[])
            self.load_quad()
            self.state.setText(("实时摄像头" if live else "静态照片") + f"   ·   {w} × {h}")
            self.sync_controls()
        self.monitor_view.update()

    def tick(self):
        now = time.monotonic()
        cam = self.camera
        if cam and cam.error:
            self.detach()
            self.message.setText(cam.error)
        elif cam and cam.frame:
            stamp, im = cam.frame
            if stamp > self.received and now - stamp < 1:
                self.received = stamp
                self.frame(im, True)
        self.scene.tick()
        if self.scene.image is None and self.board:
            self.detach()
            self.message.setText("连接中断。标记、投影和共享都已停止。")
        if not self.scene.shared_until and self.link.server.isListening():
            self.link.stop()
            self.sync_controls()
        if not self.answers.empty():
            self.result(*self.answers.get_nowait())
        if now - self.last_tick > 0.33 or self.last_marker is not self.scene.marker:
            self.last_tick = now
            self.phase = not self.phase
            self.redraw()

    def inspect(self, review=False):
        if self.busy or self.scene.image is None or self.calibrating or self.picking:
            return
        self.clear()
        anchor = self.scene.snap()
        data = jpeg(self.scene.image)
        question = self.query.text().strip() or "识别图中主要物品，指出最相关的一处。"
        if review:
            question = (
                "仅检查可见异常，指出最值得复核的一处，没有明显异常请不要猜测。" + self.query.text()
            )
        self.busy = True
        self.message.setText("本机正在观察这一帧，首次加载可能需要几十秒。")
        self.sync_controls()
        answers, vision = self.answers, self.vision

        def run():
            try:
                answers.put((anchor, vision.inspect(data, question), None))
            except Exception as e:
                answers.put((anchor, None, str(e)[:150]))

        threading.Thread(target=run, daemon=True).start()

    def result(self, anchor, data, error):
        self.busy = False
        self.sync_controls()
        if self.scene.epoch != anchor.epoch:
            return
        if error or not isinstance(data, dict):
            self.message.setText("识别未完成。" + (error or "返回格式不正确。"))
            return
        obs = str(data.get("observation", ""))[:180]
        reason = str(data.get("reason", ""))[:150]
        try:
            self.scene.mark(
                anchor,
                data.get("x"),
                data.get("y"),
                data.get("kind", "object"),
                data.get("label", "请复核"),
                reason,
                "本机估计",
            )
            self.message.setText("本机估计    " + obs)
        except ValueError as e:
            self.message.setText("先前一帧    " + obs + "  " + str(e))
        self.redraw()

    def clear(self):
        self.scene.clear()
        self.message.setText("已撤回标记。")
        self.redraw()

    def authorize(self):
        if self.scene.shared_until:
            self.scene.revoke()
            self.link.stop()
        elif self.scene.image is not None:
            self.share.setChecked(False)
            if (
                QMessageBox.question(
                    self,
                    "共享当前画面  ·  10 分钟",
                    "允许当前电脑同一账户下的助手插件按需读取画面和标记位置？\n\n"
                    "助手读取的图片和局部会进入它所在的对话，可能由云端处理。打开投影并确认对齐后，标记也会投到工作区。"
                    "切换来源或关闭此窗口都会停止共享。",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
            if self.scene.image is None:
                return
            try:
                self.link.start()
            except ValueError as exc:
                self.message.setText(str(exc))
                return
            self.scene.shared_until = time.monotonic() + SHARE
            self.bridge_log = "已授权，等待助手读取。"
        self.sync_controls()

    def remote(self, req):
        if (self.calibrating or self.picking or self.black) and req.get("op") != "clear":
            raise ValueError("正在校准或黑屏，共享暂时停用。")
        result = self.scene.remote(req)
        self.bridge_log = (
            time.strftime("%H:%M:%S")
            + "  "
            + {
                "look": "助手读取了一帧",
                "point": "助手指出一处位置",
                "closer": "助手请求近看",
                "clear": "助手撤回了标记",
            }[req["op"]]
        )
        if req["op"] != "look":
            self.message.setText(self.bridge_log)
        if req["op"] in ("point", "closer"):
            result["projection"] = self.projectable()
        self.redraw()
        return result

    def click_at(self, x, y):
        if self.black:
            return
        if self.picking:
            self.picks.append([x, y])
            if len(self.picks) == 4:
                if not valid_quad(self.picks):
                    self.picks = []
                    self.message.setText("请按顺时针标定四个角，避免交叉或重合。")
                else:
                    self.picking = False
                    self.calibrating = True
                    self.corner = 0
                    self.tabs.setCurrentIndex(1)
            self.sync_controls()
            return
        try:
            kind = list(KINDS)[self.mode.currentIndex()]
            self.scene.mark(
                self.scene.snap(),
                x * 1000,
                y * 1000,
                kind,
                self.query.text() or KINDS[kind],
                "请对准此处补拍细节。" if kind == "closer" else "手动选择的位置。",
                "手动",
            )
            self.message.setText("已标出当前位置。")
        except ValueError as e:
            self.message.setText(str(e))
        self.redraw()

    def calibrate(self):
        if not self.board:
            return
        self.scene.clear()
        self.checked = self.black = self.calibrating = False
        self.picking = True
        self.picks = []
        self.tabs.setCurrentIndex(0)
        self.sync_controls()

    def confirm(self):
        if self.black or len(self.picks) != 4 or not self.calibrating:
            return
        self.calibrating = False
        self.checked = True
        self.tabs.setCurrentIndex(0)
        self.scene.clear()
        self.message.setText("仅在已对齐的平面内指示。相机或物体移动后请重新标定。")
        self.sync_controls()

    def to_plane(self, x, y):
        if len(self.picks) != 4 or not self.board:
            return None
        src = QPolygonF([QPointF(*p) for p in self.picks])
        dst = QPolygonF([QPointF(*p) for p in [(0, 0), (1, 0), (1, 1), (0, 1)]])
        point = QPointF(x, y)
        t = QTransform()
        if not src.containsPoint(point, Qt.OddEvenFill) or not QTransform.quadToQuad(src, dst, t):
            return None
        out = t.map(point)
        if not (0 <= out.x() <= 1 and 0 <= out.y() <= 1):
            return None
        return QPointF(out.x() * self.board.width, out.y() * self.board.height)

    def projectable(self):
        m = self.scene.marker
        return bool(
            self.output and self.checked and not self.black and m and self.to_plane(m.x, m.y) is not None
        )

    def draw_guide(self, p, t, scale):
        if self.projectable():
            m = self.scene.marker
            pos = t.map(self.to_plane(m.x, m.y))
            p.save()
            p.setClipRegion(self.clip_region(), Qt.IntersectClip)
            reticle(p, pos, scale, self.phase)
            p.restore()
        return "", "", ""

    def clip_region(self):
        from PySide6.QtGui import QRegion

        return QRegion(
            QPolygonF([QPointF(x * self.res[0], y * self.res[1]) for x, y in self.quad]).toPolygon()
        )

    def blank(self):
        self.scene.clear()
        self.black = not self.black
        self.sync_controls()

    def disconnected(self):
        old = self.output
        self.output = None
        if old:
            old.deleteLater()
        self.scene.clear()
        self.power.setChecked(False)
        self.power.setText("打开投影")
        self.checked = self.calibrating = self.picking = self.black = False
        self.picks = []
        self.tabs.setCurrentIndex(0)
        self.sync_controls()

    def refresh(self):
        self.sync_controls()

    def sync_controls(self):
        ready = self.board is not None
        marking = ready and not (self.picking or self.calibrating or self.black)
        self.share.setEnabled(ready)
        self.share.setChecked(bool(self.scene.shared_until))
        self.share.setText("停止共享" if self.scene.shared_until else "授权助手")
        self.power.setEnabled(ready)
        self.align.setVisible(bool(self.output))
        self.mode.setEnabled(marking)
        self.pause.setEnabled(ready)
        self.pause.setChecked(self.black)
        self.pause.setText("恢复  B" if self.black else "黑屏  B")
        self.confirm_btn.setVisible(self.calibrating)
        self.confirm_btn.setEnabled(not self.black)
        self.inspect_btn.setEnabled(marking and not self.busy)
        self.check_btn.setEnabled(marking and not self.busy)
        if self.black:
            hint = "指示关闭，共享暂停。按 B 恢复。"
        elif self.picking:
            hint = f"在相机画面点工作区的四个角。请点第 {len(self.picks) + 1} 角，顺序为左上、右上、右下、左下。"
        elif self.calibrating:
            hint = (
                f"拖动投影十字，对准刚才的四角。按 1–4 选角，方向键微调。当前第 {self.corner + 1} 角。"
            )
        elif self.checked:
            hint = "投影已启用。仅光圈投向框内的平面。移动支架后请重新标定。"
        else:
            hint = "点击画面指位置。可请求近看，也能标出需要复核的地方。"
        self.hint.setText(hint)
        self.redraw()

    def redraw(self):
        self.monitor_view.update()
        self.preview.update()
        if self.output:
            self.output.update()
        m = self.scene.marker
        if m is not self.last_marker:
            self.last_marker = m
            if m:
                im = qimage(crop(self.scene.image, m.x, m.y))
                self.magnifier.setPixmap(
                    QPixmap.fromImage(im).scaled(208, 208, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
            else:
                self.magnifier.setText("标记后在这里放大")
        if m:
            seconds = max(0, round(m.until - time.monotonic()))
            self.badge.setText(f"{KINDS[m.kind]}    ·    {m.source}    ·    {seconds} 秒")
            msg = m.label + "\n" + m.note
            if self.checked and not self.projectable():
                msg += "\n超出标定区，仅在屏幕显示。"
            self.description.setText(msg)
        else:
            self.badge.setText("局部细节")
            self.description.setText(self.scene.reason or "暂无标记")
        if self.scene.shared_until:
            left = max(0, round(self.scene.shared_until - time.monotonic()))
            self.log.setText(f"共享剩余 {left // 60}:{left % 60:02d}    " + self.bridge_log)
        else:
            self.log.setText("助手共享已关闭。画面留在本机。")

    def eventFilter(self, obj, e):
        if e.type() != QEvent.KeyPress or QApplication.activeModalWidget():
            return False
        k = e.key()
        if k == Qt.Key_Escape:
            if self.scene.marker or (self.busy and not self.output):
                self.clear()
            elif self.output:
                self.stop()
            else:
                self.clear()
            return True
        if isinstance(obj, (QLineEdit, QSpinBox)) and obj.hasFocus():
            return False
        if k == Qt.Key_B and self.board:
            if not e.isAutoRepeat():
                self.blank()
            return True
        if not self.calibrating or self.black:
            return False
        arrows = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if Qt.Key_1 <= k <= Qt.Key_4:
            self.select_corner(k - Qt.Key_1)
        elif k in arrows:
            dx, dy = arrows[k]
            step = 10 if e.modifiers() & Qt.ShiftModifier else 1
            x, y = self.quad[self.corner]
            self.move_point(x + dx * step / self.res[0], y + dy * step / self.res[1])
        elif k in (Qt.Key_Return, Qt.Key_Enter):
            self.confirm()
        else:
            return False
        return True

    def closeEvent(self, e):
        self.timer.stop()
        self.detach()
        self.vision.close()
        QApplication.instance().removeEventFilter(self)
        self.owner.show()
        self.owner.eye = None
        e.accept()
