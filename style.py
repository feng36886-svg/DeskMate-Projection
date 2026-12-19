STYLE = """
* {font-family:'Microsoft YaHei UI','Segoe UI';font-size:14px;color:#e9f3f6;}
QMainWindow, QWidget#root {background:#0b1116;}
QFrame#panel {border-radius:12px;background:#131e26;border:1px solid #24343f;}
QLabel {background:transparent;border:none;}
QLabel#logo {font-size:21px;font-weight:700;color:#7ce9c6;}
QLabel#sub {font-size:13px;color:#98b1bd;}
QLabel#section {font-size:15px;font-weight:600;}
QLabel#instruction {font-size:21px;font-weight:600;color:#ffd364;}
QLabel#hint {font-size:14px;color:#81e6cb;}
QPushButton, QComboBox,QLineEdit,QSpinBox {
 background:#1b2b35;border:1px solid #314552;border-radius:7px;padding:7px 11px;
}
QPushButton:hover,QComboBox:hover {background:#29414f;border-color:#4e777d;}
QPushButton:pressed {background:#365865;}
QPushButton:checked {background:#25443f;color:#9affdf;border:1px solid #56cda8;}
QPushButton#primary {background:#77e7c0;color:#0b2b25;font-weight:700;border-color:#77e7c0;}
QPushButton#primary:hover {background:#99f7d4;}
QPushButton:disabled,QPushButton#primary:disabled {color:#72848c;background:#16222b;border-color:#24333d;}
QSpinBox {padding:4px 2px 4px 6px;min-width:41px;}
QComboBox {padding-right:19px;}
QComboBox QAbstractItemView,QMenu,QToolTip,QMessageBox,QInputDialog {background:#162530;color:white;selection-background-color:#275547;}
QTableWidget {background:#101a21;border:0;outline:0;selection-background-color:#21433f;selection-color:#90f6d2;}
QTableWidget::item {padding:3px;border-bottom:1px solid #1d2b36;}
QHeaderView::section {background:#1b2b35;border:0;padding:6px;color:#a6bdc9;text-align:left;}
QScrollBar:vertical {background:#12202a;width:9px;}
QScrollBar::handle:vertical {background:#385462;min-height:30px;border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QProgressBar {background:#263943;border:none;border-radius:3px;max-height:6px;}
QProgressBar::chunk {border-radius:3px;background:#77e7c0;}
"""
