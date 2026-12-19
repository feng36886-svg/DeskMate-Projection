"""User-assigned stock positions on a photo of a rectangular bin grid."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImageReader, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget


class Rack(QWidget):
    def __init__(self, s):
        super().__init__()
        self.s = s
        self.setMinimumHeight(96)
        self.setCursor(Qt.PointingHandCursor)
        self.image = QPixmap()
        self.setToolTip("点一下格子，给当前这一组料记位置。再点同一格取消。")

    def photo(self, path):
        self.image = QPixmap()
        if path:
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid() and size.width() * size.height() < 80_000_000:
                reader.setScaledSize(size.scaled(1400, 1100, Qt.KeepAspectRatio))
                self.image = QPixmap.fromImage(reader.read())
        self.update()
        return not self.image.isNull()

    def area(self):
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if not self.image.isNull():
            size = self.image.size().scaled(r.size().toSize(), Qt.KeepAspectRatio)
            r = QRectF(0, 0, size.width(), size.height())
            r.moveCenter(QRectF(self.rect()).center())
        return r

    def paintEvent(self, event):
        p = QPainter(self)
        r = self.area()
        if not self.image.isNull():
            p.drawPixmap(r.toRect(), self.image)
        else:
            p.fillRect(r, QColor("#0c151a"))
        rows, cols = self.s.grid_size()
        cell = self.s.cell()
        for i in range(rows):
            for j in range(cols):
                sel = cell == [i, j]
                w, h = r.width() / cols, r.height() / rows
                box = QRectF(r.x() + j * w, r.y() + i * h, w, h)
                p.setPen(
                    QPen(
                        QColor(
                            "#ffd364" if sel else "#7998aa" if not self.image.isNull() else "#2d424c"
                        ),
                        2 if sel else 1,
                    )
                )
                p.drawRect(box)
                if sel or self.image.isNull():
                    if sel:
                        p.fillRect(box, QColor("#caffd364"))
                    p.setPen(QColor("#16191d" if sel else "#78939e"))
                    if h >= 15 and w >= 28:
                        p.drawText(box, Qt.AlignCenter, f"{i + 1}·{j + 1}")
        p.end()

    def mousePressEvent(self, event):
        s = self.s
        if not s.current or s.net_mode:
            return
        r = self.area()
        pos = event.position()
        if not r.contains(pos):
            return
        rows, cols = s.grid_size()
        i = min(rows - 1, int((pos.y() - r.y()) * rows / r.height()))
        j = min(cols - 1, int((pos.x() - r.x()) * cols / r.width()))
        s.assign([i, j])
