"""Kanban columns with individually scrollable task lists."""
from html import escape
from store import PRIORITIES
from datetime import date, timedelta
from math import ceil

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer
from PySide6.QtGui import (QColor, QCursor, QPainter, QPen, QTextLayout,
                           QTextOption)
from PySide6.QtWidgets import (QApplication, QFrame, QScrollArea, QWidget, QLabel,
                               QGraphicsOpacityEffect)

from ui import BLUE, FG, MUTED, RED, Elide, box, button, font, icon, label, popup, tool

MONTHS = "янв фев мар апр мая июн июл авг сен окт ноя дек".split()


def deadline(value):
    day = date.fromisoformat(value)
    today = date.today()
    if day == today:
        return "Сегодня"
    if day == today + timedelta(days=1):
        return "Завтра"
    if day.year == today.year:
        return f"{day.day} {MONTHS[day.month - 1]}"
    return day.strftime("%d.%m.%Y")


class Card(QWidget):
    def __init__(self, host, task, width):
        super().__init__()
        self.host = host
        self.task = task
        self.start = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.TabFocus)
        priority, self.tint = PRIORITIES[task.get("priority", "")]
        self.setAccessibleName(task["name"] + ", " + priority)
        self.setCursor(Qt.PointingHandCursor)
        if task["note"]:
            self.setToolTip("<p>" + escape(task["note"][:400]).replace("\n", "<br>") + "</p>")
        self.measure(width)

    def measure(self, width):
        f = font()
        f.setStrikeOut(bool(self.task["done"]))
        self.text = QTextLayout(self.task["name"], f)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.text.setTextOption(option)
        self.text.beginLayout()
        y = 0
        while True:
            line = self.text.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width - 54)
            line.setPosition(QPointF(0, y))
            y += max(21, ceil(line.height()))
        self.text.endLayout()
        self.meta = y + 10
        self.setFixedSize(width, y + 21 + (22 if self.task["due"] or self.task["note"] else 0))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hover = self.underMouse()
        p.setPen(QColor(BLUE if self.hasFocus() else "#505050" if hover else "#3a3a3a"))
        p.setBrush(QColor("#2a2a2a" if hover else "#222222"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        done = self.task["done"]
        over_box = hover and self.mapFromGlobal(QCursor.pos()).x() < 41
        p.setPen(QPen(QColor(self.tint or (BLUE if over_box or done else "#808080")),
                      1.6 if self.tint else 1.15))
        p.setBrush(QColor(BLUE) if done else Qt.NoBrush)
        p.drawRoundedRect(QRectF(21.5, 14.5, 13.5, 13.5), 3, 3)
        if done:
            icon("check", "#ffffff").paint(p, 21, 14, 15, 15)
        p.setPen(QColor(self.tint or (MUTED if done else FG)))
        self.text.draw(p, QPointF(43, 10))
        x = 43
        if self.task["due"]:
            due = self.task["due"]
            color = RED if due < date.today().isoformat() else BLUE
            p.setPen(QColor(MUTED if done else color))
            p.setFont(font(13))
            text = deadline(due)
            p.drawText(x, self.meta + 16, text)
            x += p.fontMetrics().horizontalAdvance(text) + 8
        if self.task.get("repeat"):
            icon("repeat", "#969696").paint(p, x, self.meta + 4, 14, 14)
            x += 21
        if self.task["note"]:
            icon("note", "#999999").paint(p, x, self.meta + 4, 13, 13)
        p.end()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.start = e.position().toPoint()

    def mouseMoveEvent(self, e):
        self.update()
        if self.start is None or not e.buttons() & Qt.LeftButton:
            return
        if self.host.drag is None:
            if (self.start - e.position().toPoint()).manhattanLength() < QApplication.startDragDistance():
                return
            self.host.drag = Drag(self)
        self.host.drag.track(e.globalPosition().toPoint())

    def mouseReleaseEvent(self, e):
        point = e.position().toPoint()
        if e.button() != Qt.LeftButton or self.start is None:
            return
        if self.host.drag:
            self.host.drag.track(e.globalPosition().toPoint())
            self.host.drag.finish(drop=True)
            return
        check = self.start.x() < 41 and self.start.y() < 43
        self.start = None
        if self.rect().contains(point):
            if check:
                self.host.toggle(self.task)
            else:
                self.host.task_dialog(self.task["lane"], self.task)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space:
            self.host.toggle(self.task)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.host.task_dialog(self.task["lane"], self.task)
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        popup(self, lambda menu: self.host.task_menu(menu, self.task), e.globalPos())


class Drag(QLabel):
    """Keep the original card as mouse grabber even when the board scrolls."""
    def __init__(self, card):
        super().__init__(card.host)
        self.card = card
        self.host = card.host
        self.target = None
        self.setPixmap(card.grab())
        self.resize(card.size())
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(.72)
        self.setGraphicsEffect(effect)
        self.show()
        self.raise_()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.scroll)
        self.timer.start(32)

    def track(self, point):
        self.point = point
        self.move(self.host.mapFromGlobal(point) - self.card.start)
        if self.target:
            self.target.content.line.hide()
        self.target = None
        view = self.host.board_area.viewport()
        if view.rect().contains(view.mapFromGlobal(point)):
            for lane in self.host.lanes:
                pos = lane.mapFromGlobal(point)
                if -7 <= pos.x() < lane.width() + 7:
                    self.target = lane
                    self.before = lane.content.mark(lane.content.mapFromGlobal(point).y())
                    break

    def scroll(self):
        view = self.host.board_area.viewport()
        pt = view.mapFromGlobal(self.point)
        if not view.rect().contains(pt):
            return
        bar = self.host.board_area.horizontalScrollBar()
        if pt.x() < 38 or pt.x() > view.width() - 38:
            bar.setValue(bar.value() + (-14 if pt.x() < 38 else 14))
        if self.target:
            area = self.target.area
            vbar = area.verticalScrollBar()
            y = area.viewport().mapFromGlobal(self.point).y()
            if y < 38 or y > area.viewport().height() - 38:
                vbar.setValue(vbar.value() + (-14 if y < 38 else 14))
        self.track(self.point)

    def finish(self, drop=False):
        self.timer.stop()
        self.hide()
        self.deleteLater()
        self.host.drag = None
        self.card.start = None
        if self.target:
            self.target.content.line.hide()
            if drop:
                self.host.move_task(self.card.task["id"], self.target.data["id"], self.before)


class DropArea(QWidget):
    def __init__(self, lane):
        super().__init__()
        self.lane = lane
        self.line = QFrame(self)
        self.line.setStyleSheet("background:#508aff;border-radius:1px")
        self.line.hide()

    def mark(self, y):
        top = 2
        before = None
        for card in self.lane.cards:
            if y < card.geometry().center().y():
                before = card.task["id"]
                break
            top = card.geometry().bottom() + 4
        self.line.setGeometry(3, top, self.width() - 6, 2)
        self.line.raise_()
        self.line.show()
        return before


class Lane(QWidget):
    def __init__(self, host, data, tasks, width, index, total):
        super().__init__()
        self.host = host
        self.data = data
        self.setFixedWidth(width + 10)
        layout = box(self)
        head = box(horizontal=True, margins=(0, 0, 10, 7))
        title = Elide(data["name"], 15, True)
        title.setMaximumWidth(title.fontMetrics().horizontalAdvance(title.full) + 2)
        title.setFixedHeight(34)
        head.addWidget(title, 1)
        head.addSpacing(7)
        head.addWidget(label(str(sum(not t["done"] for t in tasks)), 13, MUTED))
        head.addStretch(0)
        head.addWidget(tool("add", "Добавить задачу", lambda: host.task_dialog(data["id"]), 30))
        more = tool("more", "Действия со столбцом", lambda: menu())
        head.addWidget(more)
        layout.addLayout(head)

        def menu(point=None):
            popup(more, lambda m: host.lane_menu(m, data, index, total), point)
        title.setContextMenuPolicy(Qt.CustomContextMenu)
        title.customContextMenuRequested.connect(lambda p: menu(title.mapToGlobal(p)))

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.verticalScrollBar().setSingleStep(30)
        layout.addWidget(self.area)
        self.content = DropArea(self)
        stack = box(self.content, margins=(0, 4, 0, 12), gap=8)
        self.cards = []
        for task in tasks:
            if task["done"]:
                continue
            card = Card(host, task, width)
            self.cards.append(card)
            stack.addWidget(card)
        if not self.cards:
            add = button("  Добавить задачу", lambda: host.task_dialog(data["id"]), "empty")
            add.setIcon(icon("add", MUTED))
            add.setFixedSize(width, 42)
            add.setStyleSheet("QPushButton{padding-left:17px;border:1px dashed #464646;color:#aaa;border-radius:9px;}")
            stack.addWidget(add)
        stack.addStretch()
        self.area.setWidget(self.content)

    def fit(self, width):
        if self.width() == width + 10:
            return
        self.setFixedWidth(width + 10)
        for card in self.cards:
            card.measure(width)
        if not self.cards:
            self.content.layout().itemAt(0).widget().setFixedWidth(width)
