"""DeskMate PCB · local projection controller."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from board import natural
from loader import candidates, load
from projection import Surface, default_quad, valid_quad
from rack import Rack
from style import STYLE

SAMPLE = Path(__file__).resolve().parent / "examples" / "FirstLight.kicad_pcb"


def label(text="", name="sub"):
    l = QLabel(text)
    l.setTextFormat(Qt.PlainText)
    l.setObjectName(name)
    return l


def button(text, fn, primary=False, toggle=False):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if primary:
        b.setObjectName("primary")
    b.setCheckable(toggle)
    b.clicked.connect(lambda _: fn())
    return b


def panel():
    frame = QFrame()
    frame.setObjectName("panel")
    box = QVBoxLayout(frame)
    box.setContentsMargins(16, 14, 16, 14)
    box.setSpacing(10)
    return frame, box


def row(*widgets):
    box = QHBoxLayout()
    box.setSpacing(8)
    for w in widgets:
        if w is None:
            box.addStretch()
        else:
            box.addWidget(w, 1 if w.sizePolicy().horizontalPolicy() == QSizePolicy.Ignored else 0)
    return box


def spin(limit=99):
    w = QSpinBox()
    w.setRange(1, limit)
    return w


def combo(items):
    box = QComboBox()
    box.addItems(items)
    return box


class Cancelled(Exception):
    pass


def choose(labels):
    names = [str(i + 1) + "   " + text for i, text in enumerate(labels)]
    name, ok = QInputDialog.getItem(None, "选择电路板", "工程中有多块板", names, 0, False)
    if not ok:
        raise Cancelled()
    return names.index(name)


class Desk(QMainWindow):
    def __init__(self, storage=None):
        super().__init__()
        self.setWindowTitle("DeskMate  ·  PCB 实物投影助手")
        self.resize(1300, 850)
        self.setAcceptDrops(True)
        self.storage = Path(
            storage or QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
        )
        self.board = None
        self.output = None
        self.black = self.checked = self.calibrating = self.net_mode = False
        self.corner = self.rotation = 0
        self.side = "top"
        self.phase = True
        self.res = (1280, 720)
        self.parts = self.groups = self.group = []
        self.current = None
        self.quad = []
        self.net = ""
        self.done = set()
        self.meta = {}
        self.history = []
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 15, 20, 14)
        layout.setSpacing(13)
        self.screen = combo([])
        self.screen.setMaximumWidth(265)
        self.screen.currentIndexChanged.connect(self.screen_change)
        self.power = button("打开投影", self.toggle_output, toggle=True)
        self.pause = button("黑屏  B", self.blank, toggle=True)
        self.openbtn = button("打开工程", self.browse)
        self.exportbtn = button("导出清单", self.export)
        self.helpbtn = button("使用说明", self.help)
        layout.addLayout(
            row(
                label("◈  DeskMate", "logo"),
                label("PCB 实物投影"),
                None,
                self.openbtn,
                self.exportbtn,
                self.helpbtn,
                self.screen,
                self.power,
                self.pause,
            )
        )
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        home, box = panel()
        box.addStretch()
        for text, name in [
            ("01    导入板图        /        02    对齐实物        /        03    取料贴装", "hint"),
            ("把电路板工程拖到这里", "logo"),
            (
                "嘉立创 EDA 专业版    .epcb2    .eprj3    .epro2       或       KiCad    .kicad_pcb",
                "sub",
            ),
        ]:
            box.addWidget(label(text, name), 0, Qt.AlignHCenter)
        box.addSpacing(12)
        box.addWidget(button("   选择 PCB 文件   ", self.browse, True), 0, Qt.AlignHCenter)
        box.addWidget(button("打开工程文件夹", self.folder), 0, Qt.AlignHCenter)
        box.addWidget(
            button("试用纸上校准板   ·   100 × 60 mm", lambda: self.open(SAMPLE)), 0, Qt.AlignHCenter
        )
        box.addWidget(button("打开配套校准纸   PDF", self.paper), 0, Qt.AlignHCenter)
        box.addSpacing(20)
        box.addWidget(
            label("投影仪用 HDMI 接到电脑，按 Win + P 选择「扩展」。单屏可以先检查工程。"),
            0,
            Qt.AlignHCenter,
        )
        box.addStretch()
        self.stack.addWidget(home)
        content = QWidget()
        self.stack.addWidget(content)
        both = QHBoxLayout(content)
        both.setContentsMargins(0, 0, 0, 0)
        both.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(12)
        both.addLayout(left, 7)
        view, controls = panel()
        left.addWidget(view, 5)
        self.title = label("", "section")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.sidebox = combo(["顶面", "底面 · 翻板"])
        self.sidebox.currentIndexChanged.connect(self.flip)
        self.boardno = spin(999)
        self.boardno.valueChanged.connect(self.change_copy)
        self.turn = button("旋转 0°", self.rotate)
        controls.addLayout(row(self.title, label("板号"), self.boardno, self.sidebox, self.turn))
        self.preview = Surface(self)
        controls.addWidget(self.preview, 1)
        self.calbutton = button("对齐四角", self.calibrate, toggle=True)
        self.resetbutton = button("复位", self.reset_quad)
        self.savebutton = button("确认对齐", self.confirm, True)
        self.info = label("", "hint")
        self.info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        controls.addLayout(row(self.info, self.calbutton, self.resetbutton, self.savebutton))
        self.method = label()
        controls.addWidget(self.method)
        guide, g = panel()
        left.addWidget(guide)
        self.instruction = label("", "instruction")
        self.detail = label("", "sub")
        self.loc = label("", "hint")
        self.count = label("", "section")
        for l in [self.instruction, self.detail, self.loc]:
            l.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        g.addLayout(row(self.instruction, self.count))
        g.addWidget(self.detail)
        g.addWidget(self.loc)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        g.addWidget(self.progress)
        self.prev = button("上一件", lambda: self.step(-1))
        self.next = button("下一件", lambda: self.step(1))
        self.undo = button("撤销", self.revert)
        self.finish = button("完成并下一件   Space", self.advance, True)
        g.addLayout(row(self.prev, self.next, self.undo, None, self.finish))
        right, r = panel()
        both.addWidget(right, 4)
        right.setMinimumWidth(382)
        self.by_part = button("取料贴装", lambda: self.mode(False), toggle=True)
        self.by_net = button("查线路", lambda: self.mode(True), toggle=True)
        self.report = button("解析详情", self.details)
        r.addLayout(row(self.by_part, self.by_net, None, self.report))
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.select_search)
        r.addWidget(self.search)
        self.table = QTableWidget(0, 3)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(37)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(2, 69)
        self.table.cellClicked.connect(self.select_row)
        r.addWidget(self.table, 4)
        self.refbox = combo([])
        self.refbox.activated.connect(self.choose_ref)
        self.refbox.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        r.addWidget(self.refbox)
        self.rack_controls = QWidget()
        rackbox = QVBoxLayout(self.rack_controls)
        rackbox.setContentsMargins(0, 0, 0, 0)
        self.page = spin(50)
        self.page.valueChanged.connect(self.show_rack)
        self.rows = spin(20)
        self.cols = spin(20)
        self.rows.valueChanged.connect(self.resize_grid)
        self.cols.valueChanged.connect(self.resize_grid)
        rackbox.addLayout(
            row(
                label("料盘", "section"),
                self.page,
                button("载入照片", self.photo),
                None,
                self.rows,
                label("行"),
                self.cols,
                label("列"),
            )
        )
        self.rack = Rack(self)
        rackbox.addWidget(self.rack, 1)
        self.racknote = label("点格子记住取料位置，再点一次取消。")
        rackbox.addWidget(self.racknote)
        r.addWidget(self.rack_controls, 3)
        self.status = label("所有板图和料盘照片均在本机读取。")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addLayout(row(self.status, label("Esc  关闭投影     ·     B  黑屏")))
        self.power.setEnabled(False)
        self.exportbtn.setEnabled(False)
        self.pause.setEnabled(False)
        self.screens()
        app = QApplication.instance()
        app.installEventFilter(self)
        app.screenAdded.connect(self.screens)
        app.screenRemoved.connect(self.screens)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.pulse)
        self.timer.start(530)

    def paper(self):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        path = Path(__file__).resolve().parent / "output" / "pdf" / "FirstLight.pdf"
        if not path.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(self, "无法打开校准纸", "请使用 PDF 阅读器打开 FirstLight.pdf。")

    def browse(self):
        path = QFileDialog.getOpenFileName(
            self, "选择电路板", "", "PCB 工程 (*.epcb2 *.eprj3 *.epro2 *.kicad_pcb)"
        )[0]
        if path:
            self.open(path)

    def folder(self):
        path = QFileDialog.getExistingDirectory(self, "选择包含 pcb 文件夹的工程")
        if path:
            self.open(path)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.open(event.mimeData().urls()[0].toLocalFile())

    def open(self, path):
        try:
            files = candidates(path)
            f = files[choose([p.name for p in files])] if len(files) > 1 else files[0]
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                b = load(f, choose)
            finally:
                QApplication.restoreOverrideCursor()
        except Cancelled:
            return
        except Exception as e:
            QMessageBox.warning(
                self, "无法打开工程", str(e)[:400] + "\n\n请检查格式及板框，保留原始 PCB 设计数据。"
            )
            return
        self.stop()
        self.black = False
        self.board = b
        self.file = self.storage / (b.fingerprint + ".json")
        try:
            self.meta = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            self.meta = {}
        self.rotation = self.meta.get("rotation", 0)
        self.turn.setText(f"旋转 {self.rotation * 90}°")
        self.title.setText(f"{b.name[:20]}   ·   {b.width:.2f} × {b.height:.2f} mm")
        self.title.setToolTip(f"{b.name}   ·   {b.width:.2f} × {b.height:.2f} mm")
        self.stack.setCurrentIndex(1)
        self.exportbtn.setEnabled(True)
        self.power.setEnabled(True)
        self.pause.setEnabled(True)
        self.net = ""
        self.net_mode = False
        with QSignalBlocker(self.boardno):
            self.boardno.setValue(1)
        idx = 0 if b.groups("top") or not b.groups("bottom") else 1
        with QSignalBlocker(self.sidebox):
            self.sidebox.setCurrentIndex(idx)
        with QSignalBlocker(self.page):
            self.page.setValue(1)
        self.show_rack()
        self.flip()
        if f.resolve() == SAMPLE.resolve() and not self.history:
            self.select_row(1)
        self.notify()

    def notify(self):
        b = self.board
        if not b:
            return
        msg = f"{len(b.parts)} 个器件   ·   {len(b.nets)} 条网络   ·   "
        msg += f"有 {len(b.warnings)} 条解析提示，请查看「解析详情」" if b.warnings else "清单已就绪"
        self.status.setText(msg)

    def persist(self):
        if not self.board:
            return
        self.meta["rotation"] = self.rotation
        try:
            self.storage.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.meta, ensure_ascii=False), "utf-8")
            tmp.replace(self.file)
        except OSError as e:
            self.status.setText("无法保存进度  " + str(e))

    def details(self):
        b = self.board
        rows = [
            b.name,
            f"板框   {b.width:.3f} × {b.height:.3f} mm",
            f"顶面 {sum(map(len, b.groups('top')))} 件    底面 {sum(map(len, b.groups('bottom')))} 件",
            f"{len(b.nets)} 条网络    {sum(len(n.lines) for n in b.nets.values())} 段走线",
            "未列入贴装   " + ("、".join(p.ref for p in b.parts if not p.loaded) or "无"),
        ]
        QMessageBox.information(self, "工程解析", "\n".join(rows + [""] + b.warnings[:10])[:1000])

    def export(self):
        b = self.board
        path = QFileDialog.getSaveFileName(self, "导出板图、元件和网络", "board.json", "JSON (*.json)")[
            0
        ]
        if not path:
            return
        if Path(path).suffix.lower() != ".json":
            path += ".json"
        data = {
            "version": 1,
            "name": b.name,
            "units": "mm",
            "origin": "outline top-left, x right, y down",
            "width": b.width,
            "height": b.height,
            "outline": b.outline,
            "warnings": b.warnings,
            "parts": [{**asdict(p), "kind": p.kind, "bin": self.bin_for(p)} for p in b.parts],
            "nets": {key: asdict(net) for key, net in b.nets.items()},
        }
        try:
            Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        except OSError as e:
            QMessageBox.warning(self, "导出失败", str(e))
        else:
            self.status.setText("已导出原始板面坐标、料位、焊盘和网络   " + path)

    def help(self):
        QMessageBox.information(
            self,
            "三步开始",
            "1    打开 PCB 工程。按 Win + P 选扩展，选择投影仪，点「打开投影」。\n\n"
            "2    把板固定在平面上，选好板面和方向。拖动预览的四个十字，对准板框外接矩形四角。"
            "数字 1 至 4 选角，方向键微调。检查中心和远端焊盘后再确认。移动设备或实板后重新对齐。\n\n"
            "3    选择一组物料。可载入裁好的料盘照片，点格子关联。青框表示同料待贴，黄框表示当前件。"
            "粉圈标出编号 1 的焊盘，极性请核对丝印和规格书。空格确认，左右键只切换。\n\n"
            "查线路时，青色实线指本面，紫色虚线指其余层，黄圈是过孔。仅显示读到的数据。"
            "所有提示均为设计位置，装配结果由你确认。",
        )

    def flip(self):
        self.side = ("top", "bottom")[self.sidebox.currentIndex()]
        self.groups = self.board.groups(self.side)
        self.parts = [p for group in self.groups for p in group]
        self.current = None
        self.group = []
        self.load_quad()
        self.change_copy()
        self.mode(not self.parts)

    def change_copy(self):
        self.copy = f"{self.side}/{self.boardno.value()}"
        self.history = self.meta.setdefault("completed", {}).setdefault(self.copy, [])
        self.done = set(self.history)
        self.pick(next((i for i, a in enumerate(self.parts) if a.ref not in self.done), 0))
        if self.checked or self.output:
            self.calibrate()

    def mode(self, net):
        self.net_mode = net
        self.by_part.setChecked(not net)
        self.by_net.setChecked(net)
        self.rack_controls.setVisible(not net)
        self.by_part.setEnabled(bool(self.parts))
        self.by_net.setEnabled(bool(self.board.nets))
        self.search.setPlaceholderText(
            "找网络或所连位号，如 GND、U1" if net else "找位号、规格、封装、供应商编号"
        )
        with QSignalBlocker(self.search):
            self.search.clear()
        self.networks = sorted(self.board.nets, key=natural)
        if not self.net and self.networks:
            self.net = max(self.networks, key=lambda n: len(self.board.nets[n].lines))
        self.table.setHorizontalHeaderLabels(
            ["网络", "连接位号", "线段"] if net else ["物料", "位号", "待贴"]
        )
        self.table.setRowCount(len(self.networks if net else self.groups))
        self.indexes = []
        for i in range(self.table.rowCount()):
            if net:
                key = self.networks[i]
                n = self.board.nets[key]
                refs = sorted(set(a.ref for a in n.pads if a.ref), key=natural)
                values = [key, "  ".join(refs), str(len(n.lines))]
                info = " ".join(values[:2])
            else:
                group = self.groups[i]
                p = group[0]
                values = [
                    p.value or p.mpn or p.code or p.kind,
                    "  ".join(a.ref for a in group),
                    str(len(group)),
                ]
                info = " ".join(values[:2] + [p.kind, p.package, p.code, p.mpn, p.description])
            self.indexes.append(info.casefold())
            for j, v in enumerate(values):
                item = QTableWidgetItem(v)
                item.setToolTip(info[:600])
                self.table.setItem(i, j, item)
        self.filter()
        self.sync_controls()
        self.refresh()

    def filter(self):
        needle = self.search.text().strip().casefold()
        for i, words in enumerate(self.indexes):
            self.table.setRowHidden(i, needle not in words)

    def select_row(self, index, column=0):
        if self.net_mode:
            self.net = self.networks[index]
            self.refresh()
        else:
            group = self.groups[index]
            needle = self.search.text().strip().casefold()
            match = next((p for p in group if p.ref.casefold() == needle), None)
            self.pick(
                self.parts.index(match or next((p for p in group if p.ref not in self.done), group[0]))
            )

    def select_search(self):
        first = None
        for i in range(self.table.rowCount()):
            if self.table.isRowHidden(i):
                continue
            if first is None:
                first = i
            needle = self.search.text().strip().casefold()
            if (self.net_mode and self.networks[i].casefold() == needle) or (
                not self.net_mode and any(p.ref.casefold() == needle for p in self.groups[i])
            ):
                first = i
                break
        if first is not None:
            self.select_row(first)
            self.search.clearFocus()

    def choose_ref(self, i):
        if not self.net_mode:
            self.pick(self.parts.index(self.group[i]))

    def pick(self, i):
        if self.parts:
            self.idx = i % len(self.parts)
            self.current = self.parts[self.idx]
            self.group = next(g for g in self.groups if g[0].key == self.current.key)
            assigned = self.bin_for(self.current)
            if assigned:
                self.page.setValue(assigned[0])
        if hasattr(self, "indexes") and getattr(self, "shown_groups", None) is self.groups:
            self.refresh()
        else:
            self.redraw()

    def step(self, delta):
        if self.net_mode:
            if self.networks:
                self.select_row((self.networks.index(self.net) + delta) % len(self.networks))
        elif self.parts:
            self.pick(self.idx + delta)

    def advance(self):
        if not self.current or self.net_mode or self.calibrating or self.black:
            return
        if len(self.done) == len(self.parts):
            return
        if self.current.ref not in self.done:
            self.history.append(self.current.ref)
            self.done.add(self.current.ref)
            self.persist()
        for d in range(1, len(self.parts) + 1):
            j = (self.idx + d) % len(self.parts)
            if self.parts[j].ref not in self.done:
                self.pick(j)
                return
        self.refresh()

    def revert(self):
        if self.net_mode or not self.history:
            return
        ref = self.history.pop()
        self.done.discard(ref)
        self.persist()
        self.pick(next((i for i, p in enumerate(self.parts) if p.ref == ref), 0))

    def refresh(self):
        self.shown_groups = self.groups
        self.refbox.clear()
        self.refbox.setEnabled(not self.net_mode)
        p = self.current
        if self.net_mode:
            self.prev.setText("上一条")
            self.next.setText("下一条")
            n = self.board.nets.get(self.net)
            if n:
                self.table.selectRow(self.networks.index(self.net))
                self.instruction.setText("查线   " + self.net)
                self.count.setText(f"{len(n.lines)} 段")
                self.detail.setText(
                    f"{len(n.pads)} 个焊盘   ·   {len(n.vias)} 个过孔   ·   仅显示已解析的几何图形"
                )
                self.loc.setText(
                    "青色实线为本面，紫色虚线为其他层，黄圈是过孔。"
                    if n.lines
                    else "没有读到走线，只标点位，不推测路径。"
                )
                self.refbox.addItem(
                    "连接点    " + "   ".join(a.ref + "." + a.number for a in n.pads if a.ref)
                )
            else:
                self.instruction.setText("本面没有待贴元件，也没有网络")
                for w in (self.detail, self.loc, self.count):
                    w.clear()
        elif p:
            for i, group in enumerate(self.groups):
                self.table.item(i, 2).setText(str(sum(a.ref not in self.done for a in group)))
            self.table.selectRow(self.groups.index(self.group))
            self.refbox.addItems(
                [
                    ("✓   " if a.ref in self.done else "○   ")
                    + a.ref
                    + f"      X {a.center[0]:.2f}    Y {a.center[1]:.2f} mm"
                    for a in self.group
                ]
            )
            self.refbox.setCurrentIndex(self.group.index(p))
            self.prev.setText("上一件")
            self.next.setText("下一件")
            remaining = sum(a.ref not in self.done for a in self.group)
            take = f"取 {remaining} 颗" if remaining else "本组已贴完"
            spec = p.value or p.mpn or p.code or "规格待核对"
            prefix = "已完成" if p.ref in self.done else take
            self.instruction.setText(f"{prefix}    {spec[:19]} {p.kind}    →    {p.ref}")
            self.detail.setText("   ·   ".join(filter(None, [p.package, p.code, p.mpn, p.description])))
            location = self.location() or "料位未关联"
            tip = "仅有中心，请核实封装" if not p.box else "黄色指当前件，青框指同组待贴"
            if p.kind not in ("电阻", "电感") and any(a.number == "1" for a in p.pads):
                tip = "粉圈为 1 号焊盘，请核对方向和极性"
            self.loc.setText(location + "    ·    " + tip)
            self.count.setText(f"{len(self.done)} / {len(self.parts)}")
            self.progress.setRange(0, len(self.parts))
            self.progress.setValue(len(self.done))
        for l in (self.detail, self.instruction, self.loc):
            l.setToolTip(l.text())
        self.progress.setVisible(not self.net_mode)
        self.undo.setVisible(not self.net_mode)
        self.undo.setEnabled(bool(self.history))
        self.finish.setVisible(not self.net_mode)
        end = len(self.done) == len(self.parts)
        self.finish.setText("本面已完成" if end else "完成并下一件   Space")
        self.finish.setEnabled(not (self.calibrating or self.black or end))
        self.redraw()

    def grid_size(self):
        return self.rows.value(), self.cols.value()

    def bin_for(self, p):
        return self.meta.get("bins", {}).get(json.dumps(p.key)) if p else None

    def cell(self):
        pos = self.bin_for(self.current)
        return pos[1:] if pos and pos[0] == self.page.value() else None

    def location(self):
        pos = self.bin_for(self.current)
        return f"料盘 {pos[0]}  ·  第 {pos[1] + 1} 行 第 {pos[2] + 1} 列" if pos else ""

    def assign(self, cell):
        bins = self.meta.setdefault("bins", {})
        key = json.dumps(self.current.key)
        if self.cell() == cell:
            bins.pop(key, None)
        else:
            bins[key] = [self.page.value(), *cell]
        self.persist()
        self.refresh()

    def tray(self):
        return self.meta.setdefault("trays", {}).setdefault(str(self.page.value()), {})

    def show_rack(self):
        tray = self.tray()
        with QSignalBlocker(self.rows), QSignalBlocker(self.cols):
            self.rows.setValue(tray.get("rows", 6))
            self.cols.setValue(tray.get("cols", 5))
        path = tray.get("path")
        ok = self.rack.photo(path)
        self.racknote.setText(
            "找不到照片，请重新载入。" if path and not ok else "点格子记住本组料的位置，再点一次取消。"
        )

    def resize_grid(self):
        rows, cols = self.grid_size()
        if any(
            i >= rows or j >= cols
            for page, i, j in self.meta.get("bins", {}).values()
            if page == self.page.value()
        ):
            self.show_rack()
            self.racknote.setText("已有料位超出新范围，请先取消该格关联。")
            return
        self.tray().update(rows=rows, cols=cols)
        self.rack.update()
        self.persist()

    def photo(self):
        path = QFileDialog.getOpenFileName(
            self, "选择已裁到料盘边缘的照片", "", "图片 (*.png *.jpg *.jpeg *.bmp *.webp)"
        )[0]
        if not path:
            return
        if self.rack.photo(path):
            self.tray()["path"] = path
            self.persist()
        else:
            QMessageBox.warning(self, "读取失败", "请检查照片格式和尺寸。")
        self.show_rack()

    def screens(self, *_):
        self.stop()
        self.monitors = list(QGuiApplication.screens())
        with QSignalBlocker(self.screen):
            self.screen.clear()
            for i, m in enumerate(self.monitors):
                w, h = self.resolution(m)
                self.screen.addItem(
                    f"屏幕 {i + 1}   ·   {w} × {h}"
                    + ("   主屏" if m == QGuiApplication.primaryScreen() else "")
                )
                try:
                    m.geometryChanged.connect(self.geometry_changed, Qt.UniqueConnection)
                except (RuntimeError, TypeError):
                    pass
            self.screen.setCurrentIndex(
                next((i for i, m in enumerate(self.monitors) if m != QGuiApplication.primaryScreen()), 0)
            )
        self.screen_change()

    def geometry_changed(self, *_):
        self.stop()
        self.screen_change()

    def resolution(self, m):
        return (
            round(m.size().width() * m.devicePixelRatio()),
            round(m.size().height() * m.devicePixelRatio()),
        )

    def screen_change(self):
        if self.screen.currentIndex() < 0:
            return
        self.stop()
        self.monitor = self.monitors[self.screen.currentIndex()]
        self.res = self.resolution(self.monitor)
        if self.board:
            self.load_quad()
            self.refresh()

    def quadkey(self):
        return f"{self.monitor.name()} {self.res} {self.side} {self.rotation}"

    def load_quad(self):
        self.checked = False
        self.calibrating = False
        self.corner = 0
        self.quad = self.meta.get("quads", {}).get(self.quadkey())
        if not valid_quad(self.quad):
            self.quad = default_quad(self.board, self.res[0] / self.res[1], self.rotation)
        if self.output:
            self.calibrating = True
        self.sync_controls()

    def rotate(self):
        self.rotation = (self.rotation + 1) % 4
        self.turn.setText(f"旋转 {self.rotation * 90}°")
        self.load_quad()
        self.calibrate()

    def reset_quad(self):
        self.quad = default_quad(self.board, self.res[0] / self.res[1], self.rotation)
        self.calibrate()

    def calibrate(self):
        self.calibrating = True
        self.checked = False
        self.black = False
        self.sync_controls()
        if self.shown_groups is self.groups:
            self.refresh()

    def select_corner(self, i):
        self.corner = i
        self.sync_controls()

    def move_point(self, x, y):
        if not self.calibrating:
            return
        test = self.quad.copy()
        test[self.corner] = [min(1, max(0, x)), min(1, max(0, y))]
        if valid_quad(test):
            self.quad = test
        self.redraw()

    def confirm(self):
        if self.black or not self.calibrating or not valid_quad(self.quad):
            return
        self.meta.setdefault("quads", {})[self.quadkey()] = [v.copy() for v in self.quad]
        self.calibrating = False
        self.checked = bool(self.output)
        self.persist()
        self.sync_controls()
        self.refresh()

    def toggle_output(self):
        if self.output:
            self.stop()
            return
        if not self.board:
            return
        self.output = Surface(self, True)
        self.output.setScreen(self.monitor)
        self.output.setGeometry(self.monitor.geometry())
        self.output.showFullScreen()
        self.power.setChecked(True)
        self.power.setText("关闭投影")
        self.calibrate()
        if self.monitor != self.screen_handle():
            self.activateWindow()

    def screen_handle(self):
        return self.windowHandle().screen() if self.windowHandle() else QGuiApplication.primaryScreen()

    def stop(self):
        if self.output:
            self.output.close()

    def disconnected(self):
        old = self.output
        self.output = None
        if old:
            old.deleteLater()
        self.power.setChecked(False)
        self.power.setText("打开投影")
        self.checked = self.black = self.calibrating = False
        if self.board:
            self.sync_controls()
            if hasattr(self, "shown_groups"):
                self.refresh()

    def blank(self):
        if not self.board:
            return
        self.black = not self.black
        self.sync_controls()
        self.refresh()

    def sync_controls(self):
        self.calbutton.setChecked(self.calibrating)
        self.savebutton.setVisible(self.calibrating)
        self.resetbutton.setVisible(self.calibrating)
        self.savebutton.setEnabled(not self.black)
        self.pause.setChecked(self.black)
        self.pause.setText("恢复  B" if self.black else "黑屏  B")
        if self.black:
            msg = "已黑屏    ·    按 B 恢复"
        elif self.calibrating:
            msg = f"调整第 {self.corner + 1} 角   ·   拖动十字或按方向键"
        elif self.checked:
            msg = "投影中   ·   已确认对齐"
        else:
            msg = "仅预览   ·   打开投影后确认位置"
        self.info.setText(msg)
        if self.calibrating:
            self.method.setText("1–4 选角，Shift 加速。检查板边和中间焊盘，按 Enter 确认。")
        elif self.net_mode:
            self.method.setText("选择右侧网络查看走向。没有实际线段时仅显示已知端点。")
        else:
            self.method.setText("黄框是当前件，青框是同料待贴位置。左右键切换，空格确认。")
        self.redraw()

    def redraw(self):
        self.preview.update()
        self.rack.update()
        if self.output:
            self.output.update()

    def pulse(self):
        if self.board and not self.net_mode and not self.black and not self.calibrating:
            self.phase = not self.phase
            self.preview.update()
            if self.output:
                self.output.update()

    def eventFilter(self, obj, event):
        if event.type() != QEvent.KeyPress or QApplication.activeModalWidget() or not self.board:
            return False
        key = event.key()
        if key == Qt.Key_Escape:
            if self.output:
                self.stop()
            elif self.calibrating:
                self.load_quad()
                self.refresh()
            else:
                self.search.clearFocus()
            return True
        if isinstance(obj, (QLineEdit, QSpinBox)) and obj.hasFocus() and not self.calibrating:
            return False
        if event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        if key == Qt.Key_B:
            if not event.isAutoRepeat():
                self.blank()
            return True
        if self.black:
            return False
        arrows = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if self.calibrating:
            if Qt.Key_1 <= key <= Qt.Key_4:
                self.select_corner(key - Qt.Key_1)
            elif key in arrows:
                dx, dy = arrows[key]
                step = 10 if event.modifiers() & Qt.ShiftModifier else 1
                x, y = self.quad[self.corner]
                self.move_point(x + dx * step / self.res[0], y + dy * step / self.res[1])
            elif key in (Qt.Key_Return, Qt.Key_Enter):
                self.confirm()
            else:
                return False
        elif key in (Qt.Key_Up, Qt.Key_Down) and obj == self.table:
            step = 1 if key == Qt.Key_Down else -1
            i = self.table.currentRow() + step
            while 0 <= i < self.table.rowCount():
                if not self.table.isRowHidden(i):
                    self.select_row(i)
                    break
                i += step
        elif key == Qt.Key_Space:
            if not event.isAutoRepeat():
                self.advance()
        elif key in (Qt.Key_Left, Qt.Key_Right):
            self.step(arrows[key][0])
        else:
            return False
        return True

    def closeEvent(self, event):
        self.stop()
        QApplication.instance().removeEventFilter(self)
        event.accept()


def main():
    testing = sys.argv[1:] == ["--self-test"]
    if testing:
        import os

        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv)
    app.setApplicationName("DeskMatePCB")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    pix = QPixmap(64, 64)
    pix.fill(QColor("#13232a"))
    p = QPainter(pix)
    p.setPen(QPen(QColor("#77e7c0"), 5))
    p.drawRoundedRect(9, 9, 46, 46, 7, 7)
    p.setPen(QPen(QColor("#ffd364"), 4))
    p.drawEllipse(24, 24, 16, 16)
    p.end()
    app.setWindowIcon(QIcon(pix))
    if testing:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            window = Desk(tmp)
            if len(load(SAMPLE).parts) != 8:
                return 2
            window.open(SAMPLE)
            window.toggle_output()
            window.confirm()
            window.advance()
            ok = window.current.ref == "R13" and not window.output.grab().isNull()
            window.mode(True)
            ok = ok and window.net == "SIGNAL" and not window.output.grab().isNull()
            window.close()
            return 0 if ok else 3
    window = Desk()
    size = app.primaryScreen().availableGeometry().size()
    if size.width() < 1320 or size.height() < 880:
        window.showMaximized()
    else:
        window.show()
    if len(sys.argv) > 1:
        window.open(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
