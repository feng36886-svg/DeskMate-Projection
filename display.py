"""Shared physical screen selection, four-point calibration and output lifecycle."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QGuiApplication

from projection import Surface, default_quad, valid_quad


class DisplayControls:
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

    def blank(self):
        if not self.board:
            return
        self.black = not self.black
        self.sync_controls()
        self.refresh()
