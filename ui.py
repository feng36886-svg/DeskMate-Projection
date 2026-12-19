from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
)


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
