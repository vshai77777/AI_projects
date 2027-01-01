from pathlib import Path

from PySide6.QtCore import QDate, Qt, QEvent, QSize
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QLineEdit, QPlainTextEdit, QDateEdit, QCheckBox,
                               QComboBox, QButtonGroup, QToolButton, QListWidget,
                               QListWidgetItem, QFileDialog, QSpinBox)
from store import COLORS, Store, REPEATS, PRIORITIES, next_due
from ui import MUTED, RED, box, button, dark_frame, icon, label, tool


class Dialog(QDialog):
    def __init__(self, parent, caption, width=420):
        super().__init__(parent)
        self.setWindowTitle(caption)
        self.setFixedWidth(width)
        self.form = box(self, margins=(22, 18, 22, 22), gap=12)
        dark_frame(self)

    def field(self, value="", placeholder="", limit=100):
        self.name = QLineEdit(value)
        self.name.setMaxLength(limit)
        self.name.setPlaceholderText(placeholder)
        self.form.addWidget(self.name)
        self.name.selectAll()
        self.name.setFocus()

    def footer(self, text="Сохранить", danger=False):
        self.form.addSpacing(4)
        row = box(horizontal=True, gap=8)
        row.addStretch()
        row.addWidget(button("Отмена", self.reject))
        save = button(text, self.accept, "danger" if danger else "primary")
        if not danger:
            save.setDefault(True)
            save.setEnabled(bool(self.name.text().strip()))
            self.name.textChanged.connect(lambda value: save.setEnabled(bool(value.strip())))
        self.save_button = save
        row.addWidget(save)
        self.form.addLayout(row)
        return row



def confirm(parent, caption, message, action="Удалить"):
    d = Dialog(parent, caption)
    body = label(message)
    body.setWordWrap(True)
    d.form.addWidget(body)
    d.footer(action, True)
    answer = bool(d.exec())
    d.deleteLater()
    return answer


class StorageDialog(Dialog):
    def __init__(self, parent, location, current=None, error=None):
        super().__init__(parent, "Настройки", 550)
        self.location = location
        self.current = current
        self.selected = None
        self.form.addWidget(label("Файл данных", 18, bold=True))
        if error:
            message = label(f"Не удалось загрузить данные. Выберите доступный файл SuperTask.\n{error}", 14, RED)
            message.setWordWrap(True)
            self.form.addWidget(message)
        self.form.addWidget(label("Путь к JSON-файлу", 13, MUTED))
        row = box(horizontal=True, gap=8)
        self.path = QLineEdit(str(current.path if current else location.default))
        self.path.setCursorPosition(0)
        row.addWidget(self.path, 1)
        row.addWidget(button("Обзор…", self.browse))
        self.form.addLayout(row)
        self.hint = label("", 14, MUTED)
        self.hint.setWordWrap(True)
        self.hint.setMinimumHeight(46)
        self.form.addWidget(self.hint)
        actions = box(horizontal=True, gap=8)
        actions.addWidget(button("По умолчанию", lambda: self.path.setText(str(location.default))))
        actions.addStretch()
        actions.addWidget(button("Отмена", self.reject))
        self.apply = button("Сохранить", self.save, "primary")
        actions.addWidget(self.apply)
        self.form.addLayout(actions)
        self.path.textChanged.connect(self.update_hint)
        self.update_hint()

    def browse(self):
        initial = self.path.text().strip() or str(self.location.default)
        if self.current:
            name, _ = QFileDialog.getSaveFileName(
                self, "Выберите или укажите файл данных", initial, "JSON (*.json)",
                options=QFileDialog.DontConfirmOverwrite)
        else:
            name, _ = QFileDialog.getOpenFileName(self, "Открыть файл данных", initial, "JSON (*.json)")
        if name:
            path = Path(name)
            if not path.suffix:
                path = path.with_suffix(".json")
            self.path.setText(str(path))

    def update_hint(self):
        path = Path(self.path.text().strip())
        self.create_copy = False
        self.hint.setStyleSheet(f"color:{MUTED}")
        self.apply.setEnabled(False)
        self.apply.setText("Сохранить")
        if not path.is_absolute() or path.suffix.lower() != ".json" or path == self.location.config:
            self.hint.setText("Укажите полный путь к файлу данных с расширением .json.")
        elif self.current and path == self.current.path:
            self.hint.setText("Здесь сохраняются все доски. Выберите другой файл или укажите новое имя для копии.")
        elif path.is_file():
            self.hint.setText("Откроются доски выбранного файла. Данные не объединяются. Исходный файл останется на месте.")
            self.apply.setText("Открыть")
            self.apply.setEnabled(True)
        elif self.current and path.parent.is_dir() and not path.exists():
            self.create_copy = True
            self.hint.setText("Все доски будут скопированы в новый файл. Дальнейшие изменения будут сохраняться в нём.")
            self.apply.setText("Создать копию")
            self.apply.setEnabled(True)
        else:
            self.hint.setText("Проверьте путь к папке и имя файла.")

    def save(self):
        try:
            path = Path(self.path.text().strip()).resolve()
            if path == self.location.config or (self.current and path == self.current.path):
                raise ValueError("Выберите другой файл.")
            if self.create_copy:
                selected = self.current.copy_to(path)
            else:
                selected = Store(path, existing=True)
            self.location.remember(path)
        except (OSError, ValueError) as exc:
            self.hint.setText(f"Не удалось выбрать файл. {exc}")
            self.hint.setStyleSheet("color:#ff776e")
            return
        self.selected = selected
        self.accept()


class NameDialog(Dialog):
    def __init__(self, parent, caption, name="", color=None):
        super().__init__(parent, caption)
        self.field(name, "Название")
        if color:
            self.form.addWidget(label("Цвет категории", 13, MUTED))
            self.colors = QButtonGroup(self)
            row = box(horizontal=True, gap=8)
            for i, value in enumerate(COLORS):
                dot = QToolButton()
                dot.setFixedSize(28, 28)
                dot.setCursor(Qt.PointingHandCursor)
                dot.setCheckable(True)
                dot.setAccessibleName(f"Цвет {i+1}")
                dot.setStyleSheet(f"""
                    QToolButton {{background:{value}; border-radius:14px; border:3px solid #191919;}}
                    QToolButton:checked {{border:3px solid #eeeeee;}}
                    QToolButton:hover {{border-color:#aaaaaa;}}""")
                self.colors.addButton(dot, i)
                dot.setChecked(value == color)
                row.addWidget(dot)
            row.addStretch()
            self.form.addLayout(row)
        self.footer("Сохранить" if name else "Создать")


class TaskDialog(Dialog):
    def __init__(self, parent, store, board, lane, task=None):
        super().__init__(parent, "Задача" if task else "Новая задача", 496)
        self.store = store
        self.deleted = False
        self.field(task["name"] if task else "", "Название задачи", 500)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText("Заметки")
        self.note.setPlainText(task["note"] if task else "")
        self.note.setFixedHeight(118)
        self.form.addWidget(self.note)

        row = box(horizontal=True, gap=12)
        self.board = QComboBox()
        self.lane = QComboBox()
        for b in store.boards():
            self.board.addItem(b["name"], b["id"])
        self.board.setCurrentIndex(self.board.findData(board))
        self.board.currentIndexChanged.connect(self.load_lanes)
        for text, widget in [("Категория", self.board), ("Столбец", self.lane)]:
            col = box(gap=5)
            col.addWidget(label(text, 13, MUTED))
            widget.setMinimumContentsLength(8)
            widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            col.addWidget(widget)
            row.addLayout(col, 1)
        self.form.addLayout(row)
        due_row = box(horizontal=True, gap=10)
        self.has_due = QCheckBox("Срок")
        self.due = QDateEdit(QDate.currentDate())
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat("dd.MM.yyyy")
        self.due.setMinimumWidth(146)
        self.has_due.toggled.connect(self.due.setEnabled)
        self.due.setEnabled(False)
        if task and task["due"]:
            self.has_due.setChecked(True)
            self.due.setDate(QDate.fromString(task["due"], Qt.ISODate))
        due_row.addWidget(self.has_due)
        due_row.addWidget(self.due)
        due_row.addStretch()
        self.completed = QCheckBox("Выполнено")
        if task:
            self.completed.setChecked(bool(task["done"]))
            due_row.addWidget(self.completed)
        self.form.addLayout(due_row)
        self.original = task or {}
        colors = box(horizontal=True, gap=7)
        colors.addWidget(label("Приоритет"))
        colors.addSpacing(5)
        self.swatches = QButtonGroup(self)
        self.priority_name = label("", 13)
        for index, (key, (name, color)) in enumerate(PRIORITIES.items()):
            dot = QToolButton()
            dot.setCheckable(True)
            dot.setFixedSize(26, 26)
            dot.setToolTip(name)
            dot.setAccessibleName(name)
            dot.setCursor(Qt.PointingHandCursor)
            dot.setProperty("priority", key)
            dot.setStyleSheet(f"""
                QToolButton {{background:{color or "#333333"};border-radius:13px;border:3px solid #191919;}}
                QToolButton:hover {{border-color:#666;}}
                QToolButton:checked {{border-color:#eee;}}
            """)
            dot.setIcon(icon("check", "#222222") if key else icon("reset"))
            if key:
                dot.setIconSize(QSize(0, 0))
                dot.toggled.connect(lambda checked, b=dot: b.setIconSize(QSize(16, 16) if checked else QSize(0, 0)))
            self.swatches.addButton(dot, index)
            colors.addWidget(dot)
        colors.addStretch()
        colors.addWidget(self.priority_name)
        self.form.addLayout(colors)
        self.swatches.buttonToggled.connect(self.show_priority)
        self.swatches.button(list(PRIORITIES).index(self.original.get("priority", ""))).setChecked(True)
        self.repeat = QComboBox()
        for key, text in REPEATS.items():
            self.repeat.addItem(text, key)
        rule = self.original.get("repeat", "")
        self.interval = QSpinBox()
        self.interval.setRange(1, 3650)
        self.interval.setSuffix(" дн.")
        self.interval.setStyleSheet("QSpinBox{padding:6px;border:1px solid #414141;border-radius:6px;}")
        if isinstance(rule, int):
            self.interval.setValue(rule)
            rule = "custom"
        self.repeat.setCurrentIndex(self.repeat.findData(rule))
        repeat_row = box(horizontal=True, gap=10)
        repeat_row.addWidget(label("Повтор"))
        repeat_row.addWidget(self.repeat, 1)
        repeat_row.addWidget(self.interval)
        self.preview = label("", 13, MUTED)
        if not self.original.get("done"):
            self.form.addLayout(repeat_row)
            self.form.addWidget(self.preview)
        else:
            self.repeat.hide()
            self.interval.hide()
            self.preview.hide()
        actions = self.footer("Сохранить" if task else "Добавить")
        if task:
            actions.insertWidget(0, tool("trash", "Удалить задачу", self.remove, 34, RED))
        self.name.textChanged.connect(self.validate)
        self.load_lanes()
        self.lane.setCurrentIndex(self.lane.findData(lane))
        self.repeat.currentIndexChanged.connect(self.update_schedule)
        self.interval.valueChanged.connect(self.update_schedule)
        self.due.dateChanged.connect(self.update_schedule)
        self.update_schedule()
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.submit)

    def show_priority(self, dot, checked):
        if checked:
            name, tint = PRIORITIES[dot.property("priority")]
            self.priority_name.setText(name)
            self.priority_name.setStyleSheet(f"color:{tint or MUTED}")

    def priority(self):
        return self.swatches.checkedButton().property("priority")

    def rule(self):
        key = self.repeat.currentData()
        return self.interval.value() if key == "custom" else key

    def update_schedule(self):
        rule = self.rule()
        self.interval.setVisible(self.repeat.currentData() == "custom")
        self.preview.setVisible(bool(rule))
        self.has_due.setEnabled(not rule)
        self.valid_schedule = True
        if rule:
            self.has_due.setChecked(True)
            due = self.due.date().toString(Qt.ISODate)
            anchor = None
            if due == self.original.get("due") and rule == self.original.get("repeat"):
                anchor = self.original.get("anchor")
            try:
                upcoming = next_due(due, rule, anchor)
                text = QDate.fromString(upcoming, Qt.ISODate).toString("dd.MM.yyyy")
                self.preview.setText(f"Следующий срок при выполнении сегодня — {text}")
            except (ValueError, OverflowError):
                self.preview.setText("Дата следующего повторения выходит за допустимые пределы.")
                self.valid_schedule = False
        self.validate()

    def validate(self):
        self.save_button.setEnabled(self.lane.currentData() is not None and bool(self.name.text().strip())
                                    and getattr(self, "valid_schedule", True))

    def load_lanes(self):
        self.lane.clear()
        for lane in self.store.lanes(self.board.currentData()):
            self.lane.addItem(lane["name"], lane["id"])
        self.lane.setPlaceholderText("Нет столбцов")
        if self.lane.count():
            self.lane.setCurrentIndex(0)
        self.validate()

    def submit(self):
        if self.save_button.isEnabled():
            self.accept()

    def remove(self):
        if confirm(self, "Удалить задачу?", "Задача вместе с заметками попадёт в корзину на 7 дней."):
            self.deleted = True
            self.accept()

    def values(self):
        due = self.due.date().toString(Qt.ISODate) if self.has_due.isChecked() else ""
        return self.lane.currentData(), self.name.text(), self.note.toPlainText(), due


class Search(Dialog):
    def __init__(self, parent, store, archived=False):
        super().__init__(parent, "Поиск в архиве" if archived else "Поиск открытых задач", 550)
        self.rows = [t for t in store.all_tasks() if t["done"] == archived]
        self.result = None
        self.field("", "Название задачи или текст заметки", 500)
        self.name.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.name.setClearButtonEnabled(True)
        self.name.installEventFilter(self)
        self.matches = QListWidget()
        self.matches.setFixedHeight(340)
        self.matches.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.form.addWidget(self.matches)
        self.status = label("", 13, MUTED)
        self.form.addWidget(self.status)
        self.matches.itemActivated.connect(self.open_item)
        self.matches.itemClicked.connect(self.open_item)
        self.name.returnPressed.connect(lambda: self.open_item(self.matches.currentItem()))
        self.name.textChanged.connect(self.search)
        self.search("")

    def search(self, query):
        self.matches.clear()
        words = query.casefold().split()
        for idx, row in enumerate(self.rows):
            text = (row["name"] + " " + row["note"]).casefold()
            if all(word in text for word in words):
                prefix = "✓  " if row["done"] else ""
                entry = QListWidgetItem(prefix + row["name"] + "\n" +
                                        row["board_name"] + "  ›  " + row["lane_name"])
                entry.setData(Qt.UserRole, idx)
                self.matches.addItem(entry)
        self.matches.setCurrentRow(0)
        n = self.matches.count()
        self.status.setText(f"Найдено задач: {n}" if n else "Задач не найдено")

    def eventFilter(self, obj, e):
        if obj is self.name and e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Down, Qt.Key_Up):
            delta = 1 if e.key() == Qt.Key_Down else -1
            index = max(0, min(self.matches.count()-1, self.matches.currentRow()+delta))
            self.matches.setCurrentRow(index)
            return True
        return super().eventFilter(obj, e)

    def open_item(self, item):
        if item:
            self.result = self.rows[item.data(Qt.UserRole)]
            self.accept()
