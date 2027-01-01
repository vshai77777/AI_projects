"""Completed tasks across all categories, grouped by local completion date."""
from datetime import datetime, date
from itertools import groupby

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QTextDocument
from PySide6.QtWidgets import QWidget, QComboBox, QScrollArea, QFrame, QLabel

from board import MONTHS
from store import PRIORITIES
from ui import box, button, label, icon, tool, Elide, MUTED


def day_title(day):
    delta = (date.today() - day).days
    weekday = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")[day.weekday()]
    prefix = {0: "Сегодня", 1: "Вчера"}.get(delta, day.strftime("%d.%m.%Y"))
    return f"{prefix} {weekday}"


def due_text(task):
    if not task["due"]:
        return ""
    due = date.fromisoformat(task["due"])
    if due.year == date.today().year:
        return f"  {due.day} {MONTHS[due.month - 1]}"
    return due.strftime("  %d.%m.%Y")


class Archive(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.folded = set()
        layout = box(self)
        filters = box(horizontal=True, margins=(0, 0, 10, 4), gap=8)
        layout.addLayout(filters)
        self.period, self.category, self.status = QComboBox(), QComboBox(), QComboBox()
        for combo, width in zip((self.period, self.category, self.status), (106, 122, 145)):
            combo.setFixedSize(width, 26)
            arrow = QLabel(combo)
            arrow.setAttribute(Qt.WA_TransparentForMouseEvents)
            arrow.setPixmap(icon("down", "#999999").pixmap(12, 12))
            arrow.move(width - 18, 7)
            combo.setStyleSheet("""
                QComboBox{font-size:13px;color:#ddd;padding:2px 6px;background:#191919;border-color:#494949;}
                QComboBox:hover{background:#282828;}
                QComboBox::drop-down{border:none;width:18px;}
            """)
            filters.addWidget(combo)
        filters.addStretch()
        for name, days in [("Всё время", 0), ("Сегодня", 1), ("7 дней", 7), ("30 дней", 30), ("90 дней", 90)]:
            self.period.addItem(name, days)
        self.status.addItems(["Все завершённые", "В срок", "С опозданием", "Без срока"])
        for combo in (self.period, self.category, self.status):
            combo.currentIndexChanged.connect(self.render)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.verticalScrollBar().setSingleStep(32)
        layout.addWidget(self.area)

    def sync(self, boards):
        previous = self.category.currentData()
        self.colors = {b["id"]: b["color"] for b in boards}
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("Все списки", 0)
        for b in boards:
            self.category.addItem(b["name"], b["id"])
        self.category.setCurrentIndex(max(0, self.category.findData(previous)))
        self.category.blockSignals(False)
        self.render(keep_scroll=True)

    def groups(self):
        rows = []
        days = self.period.currentData()
        board = self.category.currentData()
        status = self.status.currentIndex()
        for task in self.host.store.all_tasks():
            if not task["done"] or (board and board != task["board_id"]):
                continue
            moment = datetime.fromisoformat(task["completed_at"]).astimezone()
            if days and (date.today() - moment.date()).days >= days:
                continue
            kind = 3 if not task["due"] else (1 if moment.date().isoformat() <= task["due"] else 2)
            if not status or status == kind:
                rows.append((moment, task))
        rows.sort(key=lambda pair: pair[0], reverse=True)
        for day, entries in groupby(rows, key=lambda pair: pair[0].date()):
            yield day, [task for _, task in entries]

    def render(self, *_args, keep_scroll=False):
        pos = self.area.verticalScrollBar().value() if keep_scroll else 0
        panel = QWidget()
        layout = box(panel, margins=(0, 0, 16, 16))
        self.print_lines = []
        for day, tasks in self.groups():
            title = day_title(day)
            self.print_lines.append(f"\n{title}   {len(tasks)}")
            head = button("", lambda d=day: self.fold(d), "group")
            head.setFixedHeight(39)
            row = box(head, True, gap=7)
            arrow = label("")
            arrow.setPixmap(icon("next" if day in self.folded else "down", "#888888").pixmap(12, 12))
            row.addWidget(arrow)
            row.addWidget(label(title, 15, bold=True))
            row.addWidget(label(str(len(tasks)), 13, MUTED))
            row.addStretch()
            layout.addWidget(head)
            for task in tasks:
                meta = task["board_name"] + due_text(task)
                self.print_lines.append(f'{task["name"]}   —   {meta}')
                if day not in self.folded:
                    layout.addWidget(self.entry(task, meta))
        if not self.print_lines:
            layout.addSpacing(28)
            text = "Здесь появятся выполненные задачи" if not any(
                t["done"] for t in self.host.store.all_tasks()) else "Нет задач по выбранным фильтрам"
            layout.addWidget(label(text, 15, MUTED))
            layout.addWidget(label("Срок хранения — 180 дней с момента выполнения.", 13, "#888888"))
        layout.addStretch()
        self.host.replace(self.area, panel)
        self.area.verticalScrollBar().setValue(pos)

    def entry(self, task, meta):
        line = QWidget()
        line.setFixedHeight(40)
        row = box(line, True, gap=6)
        marker = QFrame()
        marker.setFixedWidth(3)
        color = QColor(self.colors[task["board_id"]]).darker(220).name()
        marker.setStyleSheet(f"background:{color}")
        row.addWidget(marker)
        row.addSpacing(4)
        tint = PRIORITIES[task.get("priority", "")][1] or "#aaa"
        check = tool("check", "Вернуть в работу", lambda: self.host.toggle(task), 20, tint)
        check.setIconSize(QSize(14, 14))
        check.setStyleSheet("QToolButton{background:#343434;border-radius:5px;} QToolButton:hover{background:#456499;}")
        row.addWidget(check)
        edit = button("", lambda: self.host.task_dialog(task["lane"], task, task["board_id"]), "archived")
        edit.setFixedHeight(40)
        edit.setStyleSheet("QPushButton{border-radius:0;border-bottom:1px solid #252525;}")
        inner = box(edit, True, (0, 0, 8, 0), 10)
        name = Elide(task["name"])
        name.setStyleSheet(f"color:{tint}")
        info = Elide(meta, 13)
        info.setStyleSheet("color:#818181")
        info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        info.setMaximumWidth(info.fontMetrics().horizontalAdvance(meta) + 3)
        for widget in (name, info):
            widget.setAttribute(Qt.WA_TransparentForMouseEvents)
        inner.addWidget(name, 2)
        inner.addWidget(info, 1)
        edit.setAccessibleName(task["name"])
        edit.setToolTip(task["name"] + " · " + meta)
        row.addWidget(edit, 1)
        return line

    def fold(self, day):
        self.folded.symmetric_difference_update({day})
        self.render(keep_scroll=True)

    def print_list(self):
        from PySide6.QtPrintSupport import QPrinter, QPrintDialog
        printer = QPrinter()
        if QPrintDialog(printer, self).exec():
            document = QTextDocument()
            document.setPlainText("Архив выполненных\n" + "\n".join(self.print_lines))
            document.print_(printer)
