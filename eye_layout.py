"""The field view only exposes actions that make sense for the current image."""

import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from projection import Surface
from ui import button, combo, label, panel, row

EYE_STYLE = """
QLabel#headline {font-size:29px;font-weight:650;color:#f5faf9;}
QLabel#byline {font-size:15px;color:#adbfc6;}
QLabel#feedback {font-size:15px;color:#e8f5f1;}
QLabel#warning {font-size:14px;color:#ffd384;}
QPushButton#flat {border:none;background:transparent;color:#a7c4ce;padding:9px;}
QPushButton#flat:hover {color:#87f2d0;background:#19272e;}
QPushButton#go {border:1px solid #81e9c2;background:#81e9c2;color:#0b2520;font-size:16px;font-weight:650;border-radius:10px;padding:12px 24px;}
QPushButton#go:hover {background:#abf6dc;}
QPushButton#select {font-size:16px;border-radius:10px;padding:12px 24px;}
QPushButton#go:disabled {background:#24343f;color:#91a7b4;border-color:#24343f;}
QLineEdit#ask {font-size:15px;padding:11px 15px;background:#14232b;border-radius:8px;}
QLineEdit#ask:focus {border-color:#78cdb3;}
QPushButton#busy {background:#472c30;color:#ffbcbc;border-color:#68444b;}
QDialog {background:#0d161b;}
QMenu {padding:5px;border:1px solid #40515f;}
QMenu::item {padding:9px 18px;}
QMenu::item:selected {background:#25534b;}
"""


def focus_symbol():
    pic = QPixmap(116, 100)
    pic.fill(Qt.transparent)
    p = QPainter(pic)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#142e2b"))
    p.drawRoundedRect(QRectF(13, 5, 90, 90), 26, 26)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#6de4bc"), 3.5, Qt.SolidLine, Qt.RoundCap))
    for sx in (-1, 1):
        for sy in (-1, 1):
            a = QPointF(58 + 24 * sx, 50 + 24 * sy)
            p.drawLine(a, a - QPointF(12 * sx, 0))
            p.drawLine(a, a - QPointF(0, 12 * sy))
    p.drawEllipse(QPointF(58, 50), 12, 12)
    p.setBrush(QColor("#ffcc70"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(58, 50), 4.5, 4.5)
    p.end()
    icon = label()
    icon.setPixmap(pic)
    return icon


def bar(layout):
    w = QWidget()
    layout.setContentsMargins(0, 0, 0, 0)
    w.setLayout(layout)
    return w


def link(title, action):
    b = button(title, action)
    b.setObjectName("flat")
    return b


class Hardware(QDialog):
    """Opening the guide does not turn on a camera, start a model or send a frame."""

    def __init__(self, s):
        super().__init__(s)
        self.s = s
        self.setWindowTitle("连接设备")
        self.setFixedWidth(540)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(15)
        box.addWidget(label("连接工作台", "logo"))
        box.addWidget(label("摄像头  →  USB  →  电脑  →  HDMI  →  投影仪", "hint"))
        panel1, l = panel()
        box.addWidget(panel1)
        self.camera = label()
        l.addLayout(row(label("摄像头", "section"), None, self.camera))
        l.addWidget(label("用支架固定在桌面上方，镜头朝下。先看清最小的字，再加柔光。"))
        s.device = QSpinBox()
        s.device.setRange(0, 12)
        s.device.setValue(0)
        s.device.setToolTip("换编号前请关闭摄像头")
        s.quality = combo(["高清  1280 × 720", "全高清  1920 × 1080"])
        l.addLayout(row(label("摄像头编号"), s.device, None, s.quality))
        panel2, l = panel()
        box.addWidget(panel2)
        self.monitor = label()
        l.addLayout(row(label("投影仪   ·   可选", "section"), None, self.monitor))
        self.how = label()
        self.how.setWordWrap(True)
        l.addWidget(self.how)
        s.screen = combo([])
        s.screen.currentIndexChanged.connect(s.screen_change)
        l.addWidget(s.screen)
        l.addWidget(label("选购前核对近距离能否合焦，以及安装高度下的实际画幅。"))
        panel3, l = panel()
        box.addWidget(panel3)
        self.model = label()
        l.addLayout(row(label("本机识别", "section"), None, self.model))
        l.addWidget(label("本机处理无需共享。只有主动授权后，外部助手才能按需取图。"))
        box.addLayout(row(None, button("完成", self.accept, True)))

    def refresh(self):
        s = self.s
        active = s.camera is not None
        s.device.setEnabled(not active)
        s.quality.setEnabled(not active)
        if active and s.board and s.scene.live:
            self.camera.setText(f"正在使用   {s.board.width} × {s.board.height}")
        else:
            self.camera.setText("连接中" if active else "未开启")
        extra = len(s.monitors) > 1
        self.monitor.setText(f"可选 {len(s.monitors)} 块屏幕" if extra else "未发现扩展屏")
        self.how.setText(
            "选择一块扩展屏。回到画面点「投到桌面」，再按提示对齐四角。"
            if extra
            else "接好 HDMI 后按 Win + P 选择「扩展」。没有投影仪也能在电脑上看标记。"
        )
        s.screen.setVisible(extra)
        s.screen.setEnabled(not s.output)
        self.model.setText(
            "已配置" if s.vision.settings.is_file() or os.getenv("DESK_VISION_PORT") else "未配置"
        )

    def display(self):
        self.refresh()
        self.exec()


def build_field(s, viewer):
    s.setStyleSheet(EYE_STYLE)
    s.setAcceptDrops(True)
    s.settings = Hardware(s)
    root = QWidget()
    root.setObjectName("root")
    s.setCentralWidget(root)
    layout = QVBoxLayout(root)
    layout.setContentsMargins(22, 15, 22, 18)
    layout.setSpacing(14)
    s.power = button("投到桌面", s.toggle_output, toggle=True)
    s.pause = button("暂停投影  B", s.blank, toggle=True)
    s.share = button("共享给助手", s.authorize, toggle=True)
    s.devices_btn = button("连接设备", s.settings.display)
    s.projects = link("图纸与 PCB  ›", s.show_projects)
    s.state = label("", "hint")
    s.state.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    s.back = button("更换画面", s.detach)
    s.header = label("DeskMate", "logo")
    layout.addLayout(
        row(s.header, s.back, s.state, s.share, s.power, s.pause, s.devices_btn, s.projects)
    )
    s.pages = QStackedWidget()
    layout.addWidget(s.pages, 1)
    start = QWidget()
    home = QVBoxLayout(start)
    home.setSpacing(12)
    home.addStretch(4)
    home.addWidget(focus_symbol(), 0, Qt.AlignHCenter)
    home.addWidget(label("查看工作台", "headline"), 0, Qt.AlignHCenter)
    home.addWidget(label("点一下放大细节，或让本机 AI 帮你找东西。", "byline"), 0, Qt.AlignHCenter)
    home.addSpacing(14)
    s.camera_btn = button("打开摄像头", s.camera_click, True)
    s.camera_btn.setObjectName("go")
    s.file_btn = button("打开照片", s.photo)
    s.file_btn.setObjectName("select")
    home.addLayout(row(None, s.camera_btn, s.file_btn, None))
    s.try_btn = link("用示例图试一试  ›", s.example)
    home.addWidget(s.try_btn, 0, Qt.AlignHCenter)
    s.error = label("", "warning")
    s.error.setAlignment(Qt.AlignCenter)
    s.error.setWordWrap(True)
    home.addWidget(s.error)
    home.addStretch(5)
    s.pages.addWidget(start)

    active = QWidget()
    view = QVBoxLayout(active)
    view.setSpacing(11)
    view.setContentsMargins(0, 0, 0, 0)
    s.tabs = QStackedWidget()
    s.monitor_view = viewer(s)
    s.preview = Surface(s)
    s.tabs.addWidget(s.monitor_view)
    s.tabs.addWidget(s.preview)
    view.addWidget(s.tabs, 1)
    s.hint = label()
    s.hint.setWordWrap(True)
    s.hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    s.align = button("重新对齐", s.calibrate)
    s.confirm_btn = button("确认对齐", s.confirm, True)
    s.undo_pick = button("退回一角", s.undo_corner)
    s.clearbtn = button("清除标记  Esc", s.withdraw)
    s.cancel = button("撤回请求", s.clear)
    s.cancel.setObjectName("busy")
    view.addLayout(row(s.hint, s.clearbtn, s.cancel, s.undo_pick, s.align, s.confirm_btn))
    s.query = QLineEdit()
    s.query.setObjectName("ask")
    s.query.setMaxLength(300)
    s.query.setPlaceholderText("输入要找的东西，或想做的事")
    s.query.returnPressed.connect(s.inspect)
    s.inspect_btn = button("帮我找", s.inspect, True)
    s.check_btn = button("带我做", s.begin_task)
    s.check_btn.setToolTip("先列准备项，每次只说一步，等你确认后再看。")
    s.actions = bar(row(s.query, s.inspect_btn, s.check_btn))
    view.addWidget(s.actions)
    s.message = label("", "feedback")
    s.message.setWordWrap(True)
    s.message.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    view.addWidget(s.message)
    s.read_btn = link("朗读", s.read_aloud)
    s.end_btn = link("结束指引", s.end_task)
    s.continue_btn = button("确认，继续", s.continue_task, True)
    s.feedback = bar(row(s.read_btn, None, s.end_btn, s.continue_btn))
    view.addWidget(s.feedback)
    s.log = label("", "hint")
    view.addWidget(s.log)
    s.pages.addWidget(active)
    s.mode = QMenu(s)
    for key, title in (("object", "指这里"), ("suspect", "标为疑点"), ("closer", "请近看")):
        s.mode.addAction(title).setData(key)
    s.mode.addSeparator()
    s.mode.addAction("让本机 AI 检查异常").setData("check")
