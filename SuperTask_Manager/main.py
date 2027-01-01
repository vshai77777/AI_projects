"""SuperTask for Windows."""
import sys
import traceback
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSize, QLocale, QStandardPaths, QLockFile, QByteArray, QEvent
from PySide6.QtGui import QKeySequence, QShortcut, QPainter, QColor
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QScrollArea,
                               QPushButton, QMessageBox, QFrame, QMenu)
from board import Lane
from archive import Archive
from trash import Trash
from dialogs import NameDialog, TaskDialog, Search, StorageDialog, confirm
from store import Store, COLORS, Location, PRIORITIES
from ui import (FG, BLUE, MUTED, box, button, dark_frame, font, icon, item, label,
                logo, popup, setup, tool, Elide)


class Category(QPushButton):
    def __init__(self, host, data):
        super().__init__()
        self.data = data
        self.host = host
        self.setFixedHeight(36)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(data["name"])
        self.setToolTip(data["name"] + " · Правой кнопкой — изменить или удалить")
        self.setFocusPolicy(Qt.TabFocus)
        self.clicked.connect(lambda: host.switch(data["id"]))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        active = self.data["id"] == self.host.active and not self.host.archived and not self.host.in_trash
        p.setPen(QColor(BLUE) if self.hasFocus() else Qt.NoPen)
        if active or self.underMouse() or self.hasFocus():
            p.setBrush(QColor("#2b2b2b" if active else "#242424"))
            p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 9, 9)
        icon("list").paint(p, 13, 9, 18, 18)
        p.setFont(font(13))
        p.setPen(QColor("#cccccc"))
        count = str(self.data["remaining"])
        p.drawText(self.rect().adjusted(0, 0, -9, 0), Qt.AlignRight | Qt.AlignVCenter, count)
        dot = self.width() - 21 - max(14, p.fontMetrics().horizontalAdvance(count))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.data["color"]))
        p.drawEllipse(dot - 4, 14, 8, 8)
        p.setPen(QColor(FG))
        p.setFont(font())
        name = p.fontMetrics().elidedText(self.data["name"], Qt.ElideRight, dot - 52)
        p.drawText(self.rect().adjusted(40, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, name)
        p.end()

    def contextMenuEvent(self, e):
        popup(self, lambda m: self.host.category_menu(m, self.data), e.globalPos())


def scroll_area():
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return area


class Window(QMainWindow):
    def __init__(self, store, location=None):
        super().__init__()
        self.store = store
        self.location = location
        self.setWindowTitle("SuperTask")
        self.active = int(store.get("active", 0))
        self.was_max = False
        self.drag = None
        self.lanes = []
        self.position = {}
        self.archived = self.in_trash = False
        self.setMinimumSize(670, 440)
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1680, int(screen.width()*.92)), min(940, int(screen.height()*.9)))
        if store.get("geometry"):
            self.restoreGeometry(QByteArray.fromHex(store.get("geometry").encode()))
        root = QWidget()
        self.setCentralWidget(root)
        row = box(root, horizontal=True)
        self.sidebar = QWidget()
        self.sidebar.setFixedWidth(245)
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setStyleSheet("#sidebar {border-right:1px solid #252525;}")
        row.addWidget(self.sidebar)
        self.build_sidebar()
        self.sidebar.setVisible(store.get("side", "1") == "1")
        main = box(margins=(24, 0, 0, 0))
        row.addLayout(main, 1)
        self.head = QWidget()
        main.addWidget(self.head)
        self.board_area = scroll_area()
        self.board_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.board_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.board_area.horizontalScrollBar().setSingleStep(40)
        main.addWidget(self.board_area, 1)
        self.archive = Archive(self)
        self.archive.hide()
        main.addWidget(self.archive, 1)
        self.trash = Trash(self)
        self.trash.hide()
        main.addWidget(self.trash, 1)
        self.refresh()
        root.setFocus()
        for key, action in [("F11", self.full), ("Esc", self.leave_full),
                            ("Ctrl+F", self.search), ("Ctrl+B", self.toggle_sidebar),
                            ("Ctrl+Shift+N", self.category_dialog), ("Ctrl+N", self.new_task)]:
            QShortcut(QKeySequence(key), self, activated=action)
        dark_frame(self)
        self.today = date.today()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.check_day)
        self.clock.start(30000)

    def check_day(self):
        if QApplication.activeModalWidget() or QApplication.activePopupWidget() or self.drag:
            return
        if self.store.cleanup() or date.today() != self.today:
            self.today = date.today()
            self.refresh()

    def build_sidebar(self):
        layout = box(self.sidebar, margins=(8, 0, 8, 12))
        brand = box(horizontal=True, margins=(14, 18, 10, 14), gap=10)
        mark = label("")
        mark.setPixmap(logo(24))
        brand.addWidget(mark)
        brand.addWidget(label("SuperTask", 17, FG, True))
        brand.addStretch()
        layout.addLayout(brand)
        find = button("  Поиск", self.search, "search")
        find.setFixedHeight(36)
        find.setIcon(icon("search", "#acacac"))
        find.setIconSize(QSize(18, 18))
        find.setStyleSheet("QPushButton{padding-left:12px;color:#c5c5c5;}")
        hint = label("Ctrl+F", 12, "#929292")
        hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        find_row = box(find, True, (0, 0, 11, 0))
        find_row.addStretch()
        find_row.addWidget(hint)
        layout.addWidget(find)
        layout.addSpacing(15)
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet("background:#272727;")
        layout.addWidget(rule)
        head = box(horizontal=True, margins=(14, 13, 4, 4))
        head.addWidget(label("Список", 13, "#969696", True))
        head.addStretch()
        head.addWidget(tool("add", "Новая категория  Ctrl+Shift+N", self.category_dialog))
        layout.addLayout(head)
        self.categories = scroll_area()
        layout.addWidget(self.categories, 1)
        self.completed = button("  Архив выполненных", self.toggle_archive, "archive")
        self.completed.setIcon(icon("archive"))
        self.completed.setFixedHeight(36)
        self.completed.setCheckable(True)
        self.completed.setStyleSheet("QPushButton{padding-left:13px;font-size:14px;} QPushButton:checked{background:#2b2b2b;}")
        layout.addWidget(self.completed)
        self.trash_button = button("  Корзина", self.toggle_trash, "trash")
        self.trash_button.setIcon(icon("trash"))
        self.trash_button.setFixedHeight(36)
        self.trash_button.setCheckable(True)
        self.trash_button.setStyleSheet(self.completed.styleSheet())
        layout.addWidget(self.trash_button)
        settings = button("  Настройки", self.settings, "settings")
        settings.setIcon(icon("settings"))
        settings.setFixedHeight(35)
        settings.setStyleSheet("QPushButton{color:#ccc;font-size:14px;padding-left:13px;}")
        layout.addWidget(settings)
        self.clear = button("  Убрать примеры", self.clear_examples, "clear")
        self.clear.setIcon(icon("trash", "#999999"))
        self.clear.setFixedHeight(35)
        self.clear.setStyleSheet("QPushButton{color:#aaa;font-size:13px;padding-left:13px;}")
        layout.addWidget(self.clear)

    def build_head(self, board):
        old = self.head
        self.head = QWidget()
        old.parentWidget().layout().replaceWidget(old, self.head)
        old.hide()
        old.deleteLater()
        top = box(self.head, True, (0, 6, 16, 8), 4)
        self.head.setFixedHeight(50)
        top.addWidget(tool("open" if self.sidebar.isHidden() else "side",
                           "Боковая панель  Ctrl+B", self.toggle_sidebar))
        if self.in_trash:
            top.addWidget(Elide("Корзина", 22, True), 1)
            top.addWidget(tool("close", "Вернуться к доске", self.toggle_trash))
            return
        if self.archived:
            top.addWidget(Elide("Выполнено", 22, True), 1)
            top.addWidget(tool("print", "Печать списка", self.archive.print_list))
            top.addWidget(tool("close", "Вернуться к доске", self.toggle_archive))
            return
        title = Elide(board["name"] if board else "Категории", 22, True)
        top.addWidget(title, 1)
        if board:
            sort = tool("sort", "Сортировать задачи", lambda: popup(sort, self.sort_menu))
            if board["auto_priority"]:
                sort.setIcon(icon("sort", BLUE))
                sort.setToolTip("Автосортировка по приоритету, затем по сроку")
            top.addWidget(sort)
        more = tool("more", "Меню доски", lambda: popup(more, self.board_menu))
        top.addWidget(more)

    def remember(self):
        if self.active:
            self.position[self.active] = (self.board_area.horizontalScrollBar().value(),
                {w.data["id"]: w.area.verticalScrollBar().value() for w in self.lanes})

    def toggle_trash(self):
        self.archived = False
        self.in_trash = not self.in_trash
        if self.in_trash:
            self.store.cleanup()
            self.trash.search.clear()
        self.refresh()

    def toggle_archive(self):
        self.in_trash = False
        self.archived = not self.archived
        self.refresh()

    def switch(self, board):
        self.archived = self.in_trash = False
        self.remember()
        self.active = board
        self.refresh(remember=False)

    def refresh(self, remember=True, target=None, end=False):
        if self.drag:
            self.drag.finish()
        if remember:
            self.remember()
        boards = self.store.boards()
        current = next((b for b in boards if b["id"] == self.active), boards[0] if boards else None)
        self.active = current["id"] if current else 0
        self.store.set("active", self.active)
        self.current = current
        self.completed.setChecked(self.archived)
        self.trash_button.setChecked(self.in_trash)
        self.trash.setVisible(self.in_trash)
        if self.in_trash:
            self.trash.render()
        self.board_area.setVisible(not self.archived and not self.in_trash)
        self.archive.setVisible(self.archived)
        if self.archived:
            self.archive.sync(boards)
        self.build_head(current)
        side_pos = self.categories.verticalScrollBar().value()
        categories = QWidget()
        stack = box(categories, gap=2)
        for data in boards:
            entry = Category(self, data)
            stack.addWidget(entry)
        stack.addStretch()
        self.clear.setVisible(self.store.has_examples())
        self.replace(self.categories, categories)
        self.categories.verticalScrollBar().setValue(side_pos)

        data = self.store.lanes(self.active)
        self.lanes = []
        panel = QWidget()
        layout = box(panel, True, (0, 0, 16, 0), 14)
        width = self.card_width(len(data))
        for index, lane in enumerate(data):
            column = Lane(self, lane, self.store.tasks(lane["id"]), width, index, len(data))
            layout.addWidget(column)
            self.lanes.append(column)
        action = self.lane_dialog if current else self.category_dialog
        text = " Новый столбец" if current else " Новая категория"
        add = button(text, action, "new")
        add.setIcon(icon("add", BLUE))
        add.setIconSize(QSize(18, 18))
        add.setStyleSheet(f"QPushButton{{color:{BLUE};padding:0px 6px;}}")
        add.setFixedSize(162, 34)
        layout.addWidget(add, 0, Qt.AlignTop)
        layout.addStretch()
        self.replace(self.board_area, panel)
        x, ys = self.position.get(self.active, (0, {}))

        def restore():
            if self.board_area.widget() is not panel:
                return
            bar = self.board_area.horizontalScrollBar()
            bar.setValue(bar.maximum() if end else x)
            for column in self.lanes:
                column.area.verticalScrollBar().setValue(ys.get(column.data["id"], 0))
                if target:
                    for card in column.cards:
                        if card.task["id"] == target:
                            self.board_area.ensureWidgetVisible(column, 4, 0)
                            column.area.ensureWidgetVisible(card, 0, 10)
                            break
        QTimer.singleShot(0, self, restore)

    @staticmethod
    def replace(area, widget):
        old = area.takeWidget()
        if old:
            old.hide()
            old.deleteLater()
        area.setWidget(widget)

    def card_width(self, count):
        available = self.width() - (0 if self.sidebar.isHidden() else 245) - 24
        fit = min(max(1, count), max(1, (available + 12) // 234))
        return min(258, max(210, (available + 12) // fit - 24))

    def fit_columns(self):
        width = self.card_width(len(self.lanes))
        for lane in self.lanes:
            lane.fit(width)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "sidebar"):
            self.fit_columns()

    def toggle_sidebar(self):
        show = self.sidebar.isHidden()
        self.sidebar.setVisible(show)
        self.store.set("side", int(show))
        self.build_head(self.current)
        self.fit_columns()

    def full(self):
        if self.isFullScreen():
            self.leave_full()
        else:
            self.was_max = self.isMaximized()
            self.showFullScreen()

    def leave_full(self):
        if self.drag:
            self.drag.finish()
        elif self.isFullScreen():
            self.showMaximized() if self.was_max else self.showNormal()

    def changeEvent(self, event):
        if event.type() == QEvent.ActivationChange and not self.isActiveWindow() and self.drag:
            self.drag.finish()
        super().changeEvent(event)

    def category_menu(self, menu, data):
        item(menu, "edit", "Изменить категорию", lambda: self.category_dialog(data))
        item(menu, "trash", "Удалить категорию…", lambda: self.remove_board(data))

    def board_menu(self, menu):
        if self.current:
            self.category_menu(menu, self.current)
            menu.addSeparator()
            item(menu, "add", "Новый столбец", self.lane_dialog)
        item(menu, "add", "Новая категория", self.category_dialog)
        menu.addSeparator()
        item(menu, "search", "Поиск задач    Ctrl+F", self.search)
        item(menu, "settings", "Настройки", self.settings)
        item(menu, "archive", "Архив выполненных", self.toggle_archive)
        item(menu, "trash", "Корзина", self.toggle_trash)
        text = "Выйти из полноэкранного режима" if self.isFullScreen() else "На весь экран"
        item(menu, "full", text + "    F11", self.full)

    def settings(self):
        if not self.location:
            return
        dialog = StorageDialog(self, self.location, self.store)
        if dialog.exec():
            self.archived = self.in_trash = False
            self.archive.folded.clear()
            self.archive.category.setCurrentIndex(0)
            self.archive.period.setCurrentIndex(0)
            self.archive.status.setCurrentIndex(0)
            self.store = dialog.selected
            self.active = int(self.store.get("active", 0))
            self.sidebar.setVisible(self.store.get("side", "1") == "1")
            self.position.clear()
            self.refresh(remember=False)
        dialog.deleteLater()

    def sort_menu(self, menu):
        auto = self.current["auto_priority"]
        for mode, name, selected in (("priority", "По приоритету и сроку автоматически", auto),
                                     ("manual", "Ручной порядок", not auto)):
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(selected)
            action.triggered.connect(lambda checked, key=mode: self.sort(key))
        menu.addSeparator()
        item(menu, "calendar", "По сроку один раз", lambda: self.sort("due"))
        item(menu, "sort", "По названию один раз", lambda: self.sort("name"))

    def sort(self, key):
        self.store.sort(self.active, key)
        self.refresh()

    def lane_menu(self, menu, lane, index, total):
        item(menu, "add", "Добавить задачу", lambda: self.task_dialog(lane["id"]))
        item(menu, "edit", "Переименовать", lambda: self.lane_dialog(lane))
        item(menu, "left", "Сдвинуть влево", lambda: self.shift(lane, -1), index > 0)
        item(menu, "right", "Сдвинуть вправо", lambda: self.shift(lane, 1), index < total - 1)
        menu.addSeparator()
        item(menu, "trash", "Удалить столбец…", lambda: self.remove_lane(lane))

    def task_menu(self, menu, task):
        item(menu, "edit", "Изменить или перенести", lambda: self.task_dialog(task["lane"], task))
        current = task.get("priority", "")
        priorities = QMenu("Приоритет", menu)
        priorities.setIcon(icon("priority", PRIORITIES[current][1] or MUTED))
        menu.addMenu(priorities)
        for key, (name, color) in PRIORITIES.items():
            action = priorities.addAction(icon("priority" if key else "reset", color or MUTED), name)
            action.setCheckable(True)
            action.setChecked(key == current)
            action.triggered.connect(lambda checked, value=key: self.set_priority(task, value))
        item(menu, "check", "Вернуть в работу" if task["done"] else "Выполнить",
             lambda: self.toggle(task))
        item(menu, "trash", "Удалить задачу…", lambda: self.remove_task(task))

    def set_priority(self, task, value):
        if task.get("priority", "") != value:
            self.store.set_priority(task["id"], value)
            self.refresh()

    def category_dialog(self, data=None):
        d = NameDialog(self, "Изменить категорию" if data else "Новая категория",
                       data["name"] if data else "",
                       data["color"] if data else COLORS[len(self.store.boards()) % len(COLORS)])
        if d.exec():
            values = d.name.text(), COLORS[d.colors.checkedId()]
            if data:
                self.store.edit_board(data["id"], *values)
                self.refresh()
            else:
                self.switch(self.store.add_board(*values))
                self.categories.verticalScrollBar().setValue(self.categories.verticalScrollBar().maximum())
        d.deleteLater()

    def remove_board(self, data):
        if confirm(self, "Удалить категорию?",
                   f'Категория «{data["name"]}» и её столбцы будут удалены. Задачи попадут в корзину на 7 дней.'):
            self.store.remove_board(data["id"])
            self.refresh()

    def lane_dialog(self, lane=None):
        d = NameDialog(self, "Переименовать столбец" if lane else "Новый столбец",
                       lane["name"] if lane else "")
        if d.exec():
            if lane:
                self.store.edit_lane(lane, d.name.text())
            else:
                self.store.add_lane(self.active, d.name.text())
            self.refresh(end=not lane)
        d.deleteLater()

    def remove_lane(self, lane):
        if confirm(self, "Удалить столбец?",
                   f'Столбец «{lane["name"]}» будет удалён. Задачи попадут в корзину на 7 дней.'):
            self.store.remove_lane(lane)
            self.refresh()

    def shift(self, lane, delta):
        self.store.move_lane(lane, delta)
        self.refresh()

    def new_task(self):
        if self.lanes:
            self.task_dialog(self.lanes[0].data["id"])
        elif self.current:
            self.lane_dialog()
        else:
            self.category_dialog()

    def task_dialog(self, lane, task=None, board=None):
        d = TaskDialog(self, self.store, board or self.active, lane, task)
        if d.exec():
            target = None
            if d.deleted:
                self.store.remove_task(task["id"])
            else:
                if task:
                    self.store.edit_task(task, *d.values(), d.completed.isChecked(),
                                         repeat=d.rule(), priority=d.priority())
                    target = task["id"]
                else:
                    target = self.store.add_task(*d.values(), repeat=d.rule(), priority=d.priority())
                self.remember()
                self.active = d.board.currentData()
            self.refresh(remember=d.deleted, target=target)
        d.deleteLater()

    def remove_task(self, task):
        if confirm(self, "Удалить задачу?", f'Задача «{task["name"]}» попадёт в корзину на 7 дней.'):
            self.store.remove_task(task["id"])
            self.refresh()

    def toggle(self, task):
        self.store.complete(task["id"], not task["done"])
        self.refresh()

    def move_task(self, task, lane, before):
        self.store.move_task(task, lane, before)
        QTimer.singleShot(0, self, self.refresh)

    def search(self):
        if self.in_trash:
            self.trash.search.setFocus()
            self.trash.search.selectAll()
            return
        d = Search(self, self.store, archived=self.archived)
        if d.exec():
            task = d.result
            self.task_dialog(task["lane"], task, task["board_id"])
        d.deleteLater()

    def clear_examples(self):
        if confirm(self, "Убрать примеры?",
                   "Исходные примеры задач и опустевшие демонстрационные категории исчезнут. "
                   "Ваши задачи, а также изменённые или перемещённые карточки останутся.", "Убрать"):
            self.store.clear_examples()
            self.refresh()

    def closeEvent(self, e):
        if self.isFullScreen():
            self.leave_full()
        self.store.set("geometry", self.saveGeometry().toHex().data().decode())
        super().closeEvent(e)


def error_dialog(kind, value, tb):
    if sys.stderr:
        traceback.print_exception(kind, value, tb)
    QMessageBox.critical(None, "Ошибка SuperTask", f"Не удалось выполнить действие.\n{value}")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("SuperTask")
    QLocale.setDefault(QLocale(QLocale.Russian, QLocale.Russia))
    setup()
    if "--smoke-test" in sys.argv:
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as root:
            loc = Location(Path(root))
            window = Window(loc.load(), loc)
            window.setAttribute(Qt.WA_DontShowOnScreen)
            window.show()
            app.processEvents()
            dialog = StorageDialog(window, loc, window.store)
            dialog.path.setText(str(Path(root) / "Доски.json"))
            dialog.apply.click()
            task_dialog = TaskDialog(window, window.store, 1, 1)
            task_dialog.name.setText("Проверка повтора")
            task_dialog.repeat.setCurrentIndex(task_dialog.repeat.findData("weekly"))
            task_dialog.swatches.button(1).click()
            task_id = window.store.add_task(*task_dialog.values(), repeat=task_dialog.rule(),
                                            priority=task_dialog.priority())
            window.store.complete(task_id, True)
            successor = window.store.tasks(1)[-1]
            window.completed.click()
            app.processEvents()
            ok = (successor.get("repeat") == "weekly" and successor["id"] != task_id
                  and successor.get("priority") == "urgent"
                  and dialog.selected and loc.load().path == dialog.selected.path
                  and window.archive.print_lines and not window.grab().isNull())
            window.store.remove_task(successor["id"])
            window.trash_button.click()
            app.processEvents()
            ok = ok and window.trash.isVisible() and window.store.restore_task(successor["id"])
            window.close()
            return 0 if ok else 1
    sys.excepthook = error_dialog
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    folder.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(folder / "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, "SuperTask", "SuperTask уже открыт или папка данных занята.")
        return 0
    location = Location(folder)
    try:
        store = location.load()
    except Exception as exc:
        dialog = StorageDialog(None, location, error=exc)
        if not dialog.exec():
            lock.unlock()
            return 1
        store = dialog.selected
    window = Window(store, location)
    window.show()
    code = app.exec()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())
