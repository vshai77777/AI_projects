"""Shared widgets, icons and dark theme."""
import ctypes
import sys
from functools import lru_cache

from PySide6.QtCore import Qt, QSize, QByteArray, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QFont, QColor, QPalette
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget, QToolButton, QMenu)

BG = "#191919"
FG = "#efefef"
BLUE = "#508aff"
MUTED = "#ababab"
RED = "#ff6359"
PATHS = {
    "priority": "M5 21V4Q9 1 13 4T21 4V14Q17 17 13 14T5 14",
    "reset": "M4 4l16 16M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0",
    "repeat": "M3 11V9a4 4 0 0 1 4-4h13m-4-4 4 4-4 4M21 13v2a4 4 0 0 1-4 4H4m4-4-4 4 4 4",
    "down": "M5 9l7 7 7-7",
    "next": "M9 5l7 7-7 7",
    "archive": "M3 4h18v5H3zM5 9v11h14V9M9 14l2 2 4-4",
    "print": "M6 8V3h12v5M6 17H2V8h20v9h-4M6 14h12v7H6zM17 11h1",
    "settings": "M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M11 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
    "list": "M4 5h16M4 12h16M4 19h16",
    "side": "M3 4h18M3 12h10M3 20h18M21 9l-3 3 3 3",
    "open": "M3 4h18M3 12h10M3 20h18M18 9l3 3-3 3",
    "add": "M4 12h16M12 4v16",
    "more": "M4 12h.2M12 12h.2M20 12h.2",
    "sort": "M8 20V4L4 8M16 4v16l4-4",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6",
    "note": "M6 3h12q3 0 3 3v12q0 3-3 3H6q-3 0-3-3V6q0-3 3-3M8 8h8M8 12h8M8 16h4",
    "edit": "M4 16L16 4q2-2 4 0t0 4L8 20l-5 1zM14 6l4 4",
    "trash": "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7",
    "check": "M4 12l5 5L20 6",
    "full": "M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6",
    "left": "M20 12H4l6-6M4 12l6 6",
    "right": "M4 12h16l-6-6M20 12l-6 6",
    "close": "M5 5l14 14M5 19L19 5",
    "calendar": "M4 5h16v16H4zM8 3v4M16 3v4M4 10h16",
}


def logo(size):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 32, size / 32)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#407cf4"))
    p.drawRoundedRect(QRectF(0, 0, 32, 32), 7, 7)
    p.setBrush(QColor("white"))
    for x, height in [(6, 14), (14, 20), (22, 10)]:
        p.drawRoundedRect(QRectF(x, 6, 4, height), 1.6, 1.6)
    p.end()
    return pix


@lru_cache(None)
def icon(key, color="#d2d2d2"):
    width = 3.2 if key == "more" else 1.75
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{PATHS[key]}" stroke="{color}" stroke-width="{width}" '
           'stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>')
    pic = QPixmap(72, 72)
    pic.fill(Qt.transparent)
    painter = QPainter(pic)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(pic)


def dark_frame(widget):
    if sys.platform == "win32":
        hwnd = ctypes.c_void_p(int(widget.winId()))
        for key, value in [(20, 1), (35, 0x191919)]:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, key, ctypes.byref(ctypes.c_int(value)), 4)


def font(size=15, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    if bold:
        f.setWeight(QFont.Bold)
    return f


def setup():
    app = QApplication.instance()
    app.setStyle("Fusion")
    app.setFont(font())
    app.setWindowIcon(QIcon(logo(128)))
    palette = QPalette()
    for role, color in [(QPalette.Window, BG), (QPalette.Base, "#232323"),
                        (QPalette.Button, "#303030"), (QPalette.Text, FG),
                        (QPalette.WindowText, FG), (QPalette.ButtonText, FG),
                        (QPalette.Highlight, "#386ac7"), (QPalette.HighlightedText, "white"),
                        (QPalette.PlaceholderText, "#888888"), (QPalette.AlternateBase, "#282828")]:
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet("""
        QToolTip {color:#eeeeee; background:#323232; border:1px solid #444444; padding:4px;}
        QToolButton, QPushButton {border:none; background:transparent; border-radius:6px; text-align:left;}
        QToolButton:hover, QPushButton:hover {background:#323232;}
        QToolButton:pressed, QPushButton:pressed {background:#383838;}
        QPushButton:focus, QToolButton:focus {border:1px solid #4976b1;}
        QPushButton#button, QPushButton#primary, QPushButton#danger {
            background:#353535; padding:7px 16px; text-align:center; font-size:14px;}
        QPushButton#button:hover {background:#414141;}
        QPushButton#primary {background:#316ee6; color:white;}
        QPushButton#primary:hover {background:#437ff7;}
        QPushButton#danger {background:#b33939; color:white;}
        QPushButton#danger:hover {background:#d04141;}
        QPushButton:disabled, QPushButton#primary:disabled {background:#303030; color:#777777;}
        QLineEdit, QPlainTextEdit, QComboBox, QDateEdit, QListWidget {
            background:#242424; border:1px solid #414141; border-radius:6px; padding:7px;}
        QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus {border-color:#477fe0;}
        QComboBox QAbstractItemView {background:#292929; selection-background-color:#394c6d;}
        QCalendarWidget QWidget {color:#eeeeee; background:#242424;}
        QCalendarWidget QToolButton {padding:5px;}
        QCalendarWidget QAbstractItemView {selection-background-color:#316ee6;}
        QListWidget::item {padding:9px; border-radius:5px;}
        QListWidget::item:hover {background:#303030;}
        QListWidget::item:selected {background:#334566;}
        QMenu {background:#262626; border:1px solid #404040; padding:5px; font-size:14px;}
        QMenu::item {padding:7px 22px 7px 28px; border-radius:5px;}
        QMenu::item:selected {background:#373737;}
        QMenu::item:disabled {color:#777777;}
        QMenu::separator {height:1px; background:#404040; margin:4px;}
        QScrollArea {border:none; background:transparent;}
        QScrollBar {border:none; background:transparent;}
        QScrollBar:vertical {width:8px;}
        QScrollBar:horizontal {height:9px;}
        QScrollBar::handle {background:#424242; border-radius:4px; min-height:32px; min-width:32px;}
        QScrollBar::handle:hover {background:#626262;}
        QScrollBar::add-line, QScrollBar::sub-line {width:0px; height:0px;}
        QScrollBar::add-page, QScrollBar::sub-page {background:transparent;}
    """)


def box(parent=None, horizontal=False, margins=(0, 0, 0, 0), gap=0):
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    layout.setContentsMargins(*margins)
    layout.setSpacing(gap)
    return layout


def label(text, size=15, color=FG, bold=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setFont(font(size, bold))
    widget.setStyleSheet(f"background:transparent;color:{color}")
    return widget


def tool(key, tip, action, size=28, color="#d2d2d2"):
    b = QToolButton()
    b.setIcon(icon(key, color))
    b.setIconSize(QSize(18, 18))
    b.setFixedSize(size, size)
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)
    b.clicked.connect(lambda: action())
    return b


def button(text, action, variant="button"):
    b = QPushButton(text)
    b.setObjectName(variant)
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: action())
    return b


def item(menu, key, text, callback, enabled=True):
    a = menu.addAction(icon(key, RED if key == "trash" else "#cccccc"), text)
    a.setEnabled(enabled)
    a.triggered.connect(lambda: callback())
    return a


def popup(owner, build, point=None):
    menu = QMenu(owner)
    build(menu)
    menu.exec(point or owner.mapToGlobal(owner.rect().bottomLeft()))
    menu.deleteLater()


class Elide(QLabel):
    def __init__(self, text, size=15, bold=False):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setFont(font(size, bold))
        self.full = text
        self.setMinimumWidth(0)
        self.setSizePolicy(self.sizePolicy().Policy.Ignored, self.sizePolicy().Policy.Preferred)

    def resizeEvent(self, e):
        short = self.fontMetrics().elidedText(self.full, Qt.ElideRight, self.width())
        self.setText(short)
        self.setToolTip(self.full if short != self.full else "")
        super().resizeEvent(e)
