"""Deleted cards for the current SuperTask file."""
from datetime import datetime, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLineEdit, QScrollArea, QWidget

from archive import day_title
from store import PRIORITIES
from ui import BLUE, FG, MUTED, Elide, box, button, icon, label


class Trash(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        layout = box(self, margins=(0, 0, 12, 0), gap=10)
        self.search = QLineEdit()
        self.search.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.search.setPlaceholderText("Поиск в корзине")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(360)
        layout.addWidget(self.search)
        hint = label("Задачи удаляются окончательно через 7 дней с момента удаления.", 13, MUTED)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(self.area, 1)
        self.search.textChanged.connect(self.render)

    def render(self, *_):
        pos = self.area.verticalScrollBar().value()
        panel = QWidget()
        layout = box(panel, margins=(0, 0, 8, 16))
        words = self.search.text().casefold().split()
        previous = None
        tasks = self.host.store.deleted_tasks()
        for task in tasks:
            origin = task["origin"]
            source = origin["boards"]["name"] + "  ›  " + origin["lanes"]["name"]
            if task["done"]:
                source = "Выполнено  ·  " + source
            text = " ".join((task["name"], task["note"], source)).casefold()
            if not all(word in text for word in words):
                continue
            stamp = datetime.fromisoformat(task["deleted_at"])
            day = stamp.astimezone().date()
            if previous != day:
                heading = label(day_title(day), 15, FG, True)
                heading.setFixedHeight(38)
                layout.addWidget(heading)
                previous = day
            line = QWidget()
            line.setFixedHeight(68)
            row = box(line, True, gap=12)
            stripe = QFrame()
            stripe.setFixedWidth(3)
            stripe.setStyleSheet("background:" + origin["boards"]["color"])
            row.addWidget(stripe)
            col = box(margins=(0, 3, 0, 3))
            title = Elide(task["name"])
            title.setStyleSheet("color:" + (PRIORITIES[task.get("priority", "")][1] or FG))
            col.addWidget(title)
            info = Elide(source, 13)
            info.setStyleSheet("color:" + MUTED)
            col.addWidget(info)
            row.addLayout(col, 1)
            expiry = (stamp + timedelta(days=7)).astimezone()
            when = label("До " + expiry.strftime("%d.%m %H:%M"), 13, MUTED)
            when.setToolTip("Удалено " + stamp.astimezone().strftime("%d.%m.%Y %H:%M:%S"))
            row.addWidget(when)
            restore = button("Восстановить", lambda i=task["id"]: self.restore(i), "restore")
            restore.setStyleSheet(f"QPushButton{{color:{BLUE};font-size:14px;padding:7px;}}")
            row.addWidget(restore)
            layout.addWidget(line)
            rule = QFrame()
            rule.setFixedHeight(1)
            rule.setStyleSheet("background:#292929")
            layout.addWidget(rule)
        if previous is None:
            layout.addSpacing(30)
            layout.addWidget(label("Корзина пуста" if not tasks else "Задач не найдено", 15, MUTED))
        layout.addStretch()
        self.host.replace(self.area, panel)
        self.area.verticalScrollBar().setValue(pos)

    def restore(self, ident):
        self.host.store.restore_task(ident)
        self.host.refresh()
