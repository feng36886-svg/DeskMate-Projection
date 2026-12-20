"""Live inspection window. No camera opens until the local user presses Start."""

import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QSpinBox,
    QWidget,
)

from display import DisplayControls
from eye_core import KINDS, SHARE, Scene, jpeg
from eye_layout import build_field
from eye_link import EyeLink
from eye_model import LocalVision
from field_steps import Speaker, Walkthrough
from guide_data import raster
from projection import valid_quad


def qimage(frame):
    h, w = frame.shape[:2]
    return QImage(frame.data, w, h, frame.strides[0], QImage.Format_BGR888).copy()


def as_frame(image):
    rgb = image.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(rgb.constBits(), dtype=np.uint8).reshape(rgb.height(), rgb.width(), 4)
    return cv2.cvtColor(a, cv2.COLOR_RGBA2BGR)


class Camera(threading.Thread):
    def __init__(self, index, resolution):
        super().__init__(daemon=True)
        self.index = index
        self.resolution = resolution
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
            stream.set(cv2.CAP_PROP_FRAME_WIDTH, self.resolution[0])
            stream.set(cv2.CAP_PROP_FRAME_HEIGHT, self.resolution[1])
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
            text = m.label if m.source == "手动" else KINDS[m.kind] + "   " + m.label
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
            if not s.zoom.isNull():
                edge = min(198, self.width() * 0.24, self.height() * 0.38)
                left = self.width() - edge - 18 if c.x() < self.width() / 2 else 18
                top = self.height() - edge - 18 if c.y() < self.height() / 2 else 18
                target = QRectF(left, top, edge, edge)
                p.setPen(QPen(QColor("#52626f"), 1))
                p.setBrush(QColor("#101922"))
                p.drawRoundedRect(target.adjusted(-6, -32, 6, 6), 10, 10)
                p.setPen(QColor("#b8d0d7"))
                p.drawText(
                    QRectF(left + 4, top - 30, edge - 6, 26), Qt.AlignLeft | Qt.AlignVCenter, "局部放大"
                )
                # Magnify the chosen point even on a large monitor.
                side = min(s.zoom.width(), edge * self.image.width() / max(1, b.width()) / 2.3)
                x0 = max(0, min(m.x * self.image.width() - side / 2, self.image.width() - side))
                y0 = max(0, min(m.y * self.image.height() - side / 2, self.image.height() - side))
                p.drawImage(target, s.zoom, QRectF(x0, y0, side, side))
        p.end()

    def mousePressEvent(self, e):
        b = self.box()
        if self.image.isNull() or not b.contains(e.position()):
            return
        x, y = (e.position().x() - b.x()) / b.width(), (e.position().y() - b.y()) / b.height()
        if e.button() == Qt.LeftButton:
            self.s.click_at(x, y)
        elif e.button() == Qt.RightButton and not self.s.picking and not self.s.black:
            anchor = self.s.scene.snap()
            act = self.s.mode.exec(e.globalPosition().toPoint())
            if act and act.data() == "check":
                self.s.inspect(True)
            elif act and self.s.scene.epoch == anchor.epoch:
                self.s.click_at(x, y, act.data(), anchor)


class EyeWindow(DisplayControls, QMainWindow):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("DeskMate  ·  现场助手")
        self.return_to_desk = True
        self.resize(1140, 760)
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
        self.zoom = QImage()
        self.started_at = 0
        self.request_epoch = None
        self.speaker = Speaker()
        self.walk = None
        self.problem = ""
        build_field(self, Monitor)
        self.screens()
        self.sync_controls()
        app = QApplication.instance()
        app.installEventFilter(self)
        app.screenAdded.connect(self.screens)
        app.screenRemoved.connect(self.screens)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(34)

    def show_projects(self):
        self.return_to_desk = True
        self.close()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if (
            len(urls) == 1
            and urls[0].isLocalFile()
            and Path(urls[0].toLocalFile()).suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".webp")
        ):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.load_photo(event.mimeData().urls()[0].toLocalFile())

    def undo_corner(self):
        if self.picking and self.picks:
            self.picks.pop()
            self.sync_controls()

    def detach(self):
        self.walk = None
        self.speaker.stop()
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
        self.problem = ""
        self.query.clear()
        self.state.clear()
        self.message.clear()
        self.sync_controls()

    def camera_click(self):
        active = self.camera
        self.detach()
        if active:
            return
        self.camera = Camera(
            self.device.value(), [(1280, 720), (1920, 1080)][self.quality.currentIndex()]
        )
        self.camera.start()
        self.received = 0
        self.sync_controls()

    def photo(self, continue_walk=False):
        path = QFileDialog.getOpenFileName(
            self, "选择现场照片", "", "照片 (*.jpeg *.jpg *.png *.webp *.bmp)"
        )[0]
        if not path:
            return
        self.load_photo(path, continue_walk)

    def load_photo(self, path, continue_walk=False):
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
        previous = self.walk
        self.load_still(im)
        if continue_walk and previous:
            self.walk = previous
            self.query.setText(previous.goal)
            self.inspect(guided=True)

    def example(self):
        from guide import DEMO
        from guide_data import read_plan

        self.load_still(read_plan(DEMO).image)
        self.query.setText("左侧深色键帽中，向上的那一颗在哪？")
        self.state.setText("示例图")
        self.message.clear()
        self.redraw()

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
            self.problem = cam.error
            self.sync_controls()
        elif cam and cam.frame:
            stamp, im = cam.frame
            if stamp > self.received and now - stamp < 1:
                self.received = stamp
                self.frame(im, True)
        self.scene.tick()
        if self.scene.image is None and self.board:
            self.detach()
            self.problem = "摄像头已断开，投影和共享已停止。"
            self.sync_controls()
        if not self.scene.shared_until and self.link.server.isListening():
            self.link.stop()
            self.sync_controls()
        if not self.answers.empty():
            self.result(*self.answers.get_nowait())
        if now - self.last_tick > 0.33 or self.last_marker is not self.scene.marker:
            self.last_tick = now
            self.phase = not self.phase
            self.redraw()

    def read_aloud(self):
        try:
            self.speaker.read(self.message.text())
        except Exception:
            QMessageBox.information(self, "朗读不可用", "请检查 Windows 是否安装中文语音。")

    def end_task(self):
        self.walk = None
        self.clear()
        self.query.clear()
        self.sync_controls()

    def begin_task(self):
        goal = self.query.text().strip()
        if not goal:
            self.query.setFocus()
            self.query.setPlaceholderText("先写目标，例如「给吸尘器换电池」")
            return
        self.walk = Walkthrough(goal)
        self.inspect(guided=True)

    def continue_task(self):
        if not self.walk or self.busy:
            return
        if self.scene.live:
            self.inspect(guided=True)
        else:
            self.photo(continue_walk=True)

    def inspect(self, review=False, guided=False):
        if self.busy or self.scene.image is None or self.calibrating or self.picking or self.black:
            return
        if not guided:
            self.walk = None
        task = self.walk if guided else None
        self.clear()
        self.query.clearFocus()
        try:
            anchor = self.scene.snap()
        except ValueError:
            self.detach()
            self.problem = "画面中断，请重新连接摄像头。"
            self.sync_controls()
            return
        self.request_epoch = anchor.epoch
        self.started_at = time.monotonic()
        data = jpeg(self.scene.image)
        question = self.query.text().strip() or "识别图中主要物品，指出最相关的一处。"
        if review:
            question = (
                "仅检查可见异常，指出最值得复核的一处，没有明显异常请不要猜测。" + self.query.text()
            )
        self.busy = True
        self.message.clear()
        self.sync_controls()
        answers, vision = self.answers, self.vision

        def run():
            try:
                answers.put((anchor, vision.inspect(data, question, walkthrough=task), None))
            except Exception as e:
                answers.put((anchor, None, str(e)[:150]))

        threading.Thread(target=run, daemon=True).start()

    def result(self, anchor, data, error):
        self.busy = False
        self.request_epoch = None
        self.sync_controls()
        if self.scene.epoch != anchor.epoch:
            return
        if error or not isinstance(data, dict):
            self.message.setText("识别未完成。" + (error or "返回格式不正确。"))
            self.redraw()
            return
        obs = str(data.get("observation", ""))[:180]
        reason = str(data.get("reason", ""))[:150]
        if self.walk:
            if self.scene.live:
                from eye_core import changed, coordinate

                try:
                    x, y = coordinate(data.get("x")), coordinate(data.get("y"))
                except ValueError:
                    x, y = 0.5, 0.5
                if changed(anchor.sample, self.scene.sample, x, y):
                    self.message.setText("画面已变化，请重新观察。")
                    self.redraw()
                    return
            if self.walk.service and not self.walk.has_target(data):
                data = dict(data, x=None, y=None)
            obs = self.walk.explain(data)
        if data.get("x") is None or data.get("y") is None:
            self.message.setText(obs or reason or "没有找到可确认的位置，请换个角度。")
            self.redraw()
            return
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
            self.message.setText(obs or reason or str(data.get("label", "")))
        except ValueError as e:
            self.message.setText("本机观察    " + obs + "  " + str(e))
        self.redraw()

    def withdraw(self):
        self.scene.clear()
        self.redraw()

    def clear(self):
        self.speaker.stop()
        self.scene.clear()
        self.message.clear()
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
                self.redraw()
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
            self.speaker.stop()
            self.walk = None
            self.message.clear()
        if req["op"] in ("point", "closer"):
            self.message.setText(self.scene.marker.note)
            result["projection"] = self.projectable()
        self.redraw()
        return result

    def click_at(self, x, y, kind="object", anchor=None):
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
            self.scene.mark(
                anchor or self.scene.snap(),
                x * 1000,
                y * 1000,
                kind,
                {"object": "选中位置", "suspect": "请复核", "closer": "请近看"}[kind],
                "请对准此处补拍细节。" if kind == "closer" else "手动选择的位置。",
                "手动",
            )
            if not self.walk:
                self.message.clear()
        except ValueError as e:
            self.message.setText(str(e))
        self.redraw()

    def calibrate(self):
        if not self.board:
            return
        self.clear()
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
        self.message.clear()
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
        self.clear()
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
        connecting = bool(self.camera) and not ready
        self.pages.setCurrentIndex(int(ready))
        self.back.setVisible(ready)
        self.back.setText("关闭摄像头" if self.camera else "换画面")
        self.projects.setVisible(not ready)
        self.devices_btn.setVisible(not self.output)
        self.camera_btn.setText("取消连接" if connecting else "打开摄像头")
        self.error.setText("正在连接摄像头…" if connecting else self.problem)
        self.share.setEnabled(ready)
        self.share.setVisible(
            ready and (not self.picking and not self.calibrating or bool(self.scene.shared_until))
        )
        self.share.setChecked(bool(self.scene.shared_until))
        self.share.setText("停止共享" if self.scene.shared_until else "共享给助手")
        self.power.setVisible(ready and (bool(self.output) or len(self.monitors) > 1))
        self.power.setEnabled(bool(self.output) or self.monitor != self.screen_handle())
        self.power.setToolTip("请在连接设备中选择另一块屏幕" if not self.power.isEnabled() else "")
        self.power.setText("关闭投影" if self.output else "投到桌面")
        self.align.setVisible(bool(self.output) and not self.black and not self.picking)
        self.undo_pick.setVisible(self.picking and bool(self.picks) and not self.black)
        self.pause.setVisible(bool(self.output))
        self.pause.setChecked(self.black)
        self.pause.setText("恢复投影" if self.black else "暂停投影")
        self.confirm_btn.setVisible(self.calibrating and not self.black)
        self.actions.setVisible(not (self.picking or self.calibrating or self.black))
        self.inspect_btn.setEnabled(not self.busy)
        self.check_btn.setEnabled(not self.busy)
        if self.settings.isVisible():
            self.settings.refresh()
        self.redraw()

    def redraw(self):
        self.monitor_view.update()
        self.preview.update()
        if self.output:
            self.output.update()
        m = self.scene.marker
        if m is not self.last_marker:
            self.last_marker = m
            self.zoom = self.monitor_view.image if m else QImage()
        running = self.busy and self.request_epoch == self.scene.epoch
        self.cancel.setVisible(running)
        self.clearbtn.setVisible(bool(m))
        if self.black:
            hint = "已暂停投影和助手取图。按 B 恢复。"
        elif self.picking:
            corner = ("左上", "右上", "右下", "左下")[len(self.picks)]
            hint = f"第 1 步   在画面中点工作区的{corner}角    ·    {len(self.picks) + 1} / 4"
        elif self.calibrating:
            hint = (
                f"第 2 步   拖动十字对准实物四角。按 1–4 选角，方向键微调。当前第 {self.corner + 1} 角。"
            )
        elif running:
            elapsed = int(time.monotonic() - self.started_at)
            hint = f"本机正在识别   {elapsed} 秒    ·    首次加载可能需要几十秒"
        elif m:
            seconds = max(0, round(m.until - time.monotonic()))
            if m.source == "手动":
                hint = "手动标记"
            else:
                hint = f"{m.source}   ·   {m.label}"
            if self.checked:
                hint += "   ·   " + ("已投到桌面" if self.projectable() else "超出工作区，仅屏幕可见")
            hint += f"    ·    {seconds} 秒后清除"
        elif self.busy:
            hint = "已撤回，等待本机完成上一帧。你仍然可以点图查看。"
        elif self.scene.reason:
            hint = self.scene.reason
        elif self.checked:
            hint = "已对齐。点击工作区投出光圈，移动设备后请重新对齐。"
        else:
            hint = "点击画面放大细节，右键可标出疑点。"
        self.hint.setText(hint)
        self.message.setVisible(bool(self.message.text()) and not self.black)
        talk = bool(self.message.text()) and not self.black and not (self.picking or self.calibrating)
        guiding = bool(self.walk) and talk and not self.busy
        self.feedback.setVisible(talk)
        self.end_btn.setVisible(guiding)
        self.continue_btn.setVisible(guiding and not self.walk.finished())
        self.continue_btn.setText("确认，继续" if self.scene.live else "补一张照片继续")
        self.actions.setVisible(not (self.picking or self.calibrating or self.black or guiding))
        self.log.setVisible(bool(self.scene.shared_until))
        if self.scene.shared_until:
            left = max(0, round(self.scene.shared_until - time.monotonic()))
            self.log.setText(f"共享剩余 {left // 60}:{left % 60:02d}    " + self.bridge_log)

    def eventFilter(self, obj, e):
        if e.type() != QEvent.KeyPress or QApplication.activeModalWidget():
            return False
        k = e.key()
        if k == Qt.Key_Escape:
            if self.scene.marker:
                self.withdraw()
            elif self.busy and self.scene.epoch == self.request_epoch:
                self.clear()
            elif self.output:
                self.stop()
            else:
                self.clear()
            return True
        if isinstance(obj, (QLineEdit, QSpinBox)) and obj.hasFocus():
            return False
        if k == Qt.Key_B and self.output:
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
        self.owner.eye = None
        if self.return_to_desk:
            self.owner.show()
        else:
            self.owner.close()
        e.accept()
