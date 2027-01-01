import json
from datetime import date, datetime, timedelta, timezone
from store import next_due
import sqlite3
from unittest.mock import patch
import os
import tempfile
import unittest
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QPoint, Qt, QTimer, QDate, QEvent
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QPushButton
from main import Window
from dialogs import TaskDialog, Search
from ui import setup
from store import Store, COLORS, Location


class StorageTests(unittest.TestCase):
    def test_trash_expires_after_seven_days(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "tasks.json"
            s = Store(path)
            s.clear_examples()
            ident = s.add_task(1, "Временная")
            s.remove_task(ident)
            s = Store(path)
            self.assertFalse(s.all_tasks())
            expiry = datetime.fromisoformat(s.deleted_tasks()[0]["deleted_at"]) + timedelta(days=7)
            self.assertEqual(s.cleanup(expiry - timedelta(seconds=1)), 0)
            self.assertEqual(s.cleanup(expiry), 1)
            self.assertFalse(Store(path).deleted_tasks())
            self.assertFalse(s.restore_task(ident))

    def test_restore_deleted_board_and_lane(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "tasks.json"
            s = Store(path)
            s.clear_examples()
            ident = s.add_task(1, "Тест", "Заметки", "2032-05-01", "monthly", "high")
            done = s.add_task(2, "Архив")
            s.complete(done, True)
            s.remove_lane(s.lanes(1)[0])
            s.remove_board(1)
            s = Store(path)
            self.assertEqual(len(s.deleted_tasks()), 2)
            other = s.add_board("Новая", COLORS[0])
            self.assertNotEqual(other, 1)
            new = s.add_task(s.lanes(other)[0]["id"], "Новая")
            self.assertGreater(new, done)
            self.assertTrue(s.restore_task(ident))
            self.assertTrue(s.restore_task(done))
            s = Store(path)
            task = s.tasks(1)[0]
            self.assertEqual((task["note"], task["repeat"], task["priority"]), ("Заметки", "monthly", "high"))
            self.assertTrue(s.tasks(2)[0]["done"])
            self.assertEqual(len(s.lanes(1)), 2)
            self.assertFalse(s.deleted_tasks())
            s.cleanup(datetime.now(timezone.utc) + timedelta(days=181))
            self.assertFalse(s.deleted_tasks())

    def test_priority_then_due(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "tasks.json"
            s = Store(path)
            s.clear_examples()
            today = date.today()
            def due(days):
                return (today + timedelta(days=days)).isoformat()
            for name, days, level in [
                ("Нет даты", None, "high"), ("Позже", 5, "high"), ("Ниже", -10, "low"),
                ("Сегодня", 0, "high"), ("Вчера", -1, "high"), ("Раньше", -3, "high"),
                ("Без приоритета", None, ""), ("Без цвета", -2, ""), ("Срочная", None, "urgent"),
            ]:
                s.add_task(1, name, due=due(days) if days is not None else "", priority=level)
            s.sort(1, "priority")
            s.add_task(1, "Завтра", due=due(1), priority="high")
            s.add_task(1, "Тоже завтра", due=due(1), priority="high")
            s = Store(path)
            self.assertEqual([t["name"] for t in s.tasks(1)], [
                "Срочная", "Раньше", "Вчера", "Сегодня", "Завтра", "Тоже завтра",
                "Позже", "Нет даты", "Ниже", "Без цвета", "Без приоритета"])
            task = s.tasks(1)[7]
            s.edit_task(task, 1, "Новый срок", "", due(-4), False)
            self.assertEqual(s.tasks(1)[1]["id"], task["id"])
            s.edit_task(task, 1, "Без срока", "", "", False)
            self.assertEqual(s.tasks(1)[7]["id"], task["id"])

    def test_auto_priority_per_board(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "tasks.json"
            s = Store(path)
            s.clear_examples()
            other = s.add_board("Ручная", COLORS[2])
            outside = s.lanes(other)[0]["id"]
            s.sort(1, "priority")
            s = Store(path)
            self.assertEqual([b["auto_priority"] for b in s.boards()], [True, False])
            plain = s.add_task(1, "Без цвета")
            high = s.add_task(1, "Важно", priority="high")
            self.assertEqual(s.tasks(1)[0]["id"], high)
            s.set_priority(plain, "urgent")
            self.assertEqual(s.tasks(1)[0]["id"], plain)
            s.add_task(2, "Обычная")
            s.move_task(high, 2)
            self.assertEqual(s.tasks(2)[0]["id"], high)
            s.add_task(outside, "Первая")
            s.move_task(plain, outside)
            self.assertEqual(s.tasks(outside)[-1]["id"], plain)
            s.edit_task(s.tasks(outside)[-1], 2, "Срочно", "", "", False)
            self.assertEqual(s.tasks(2)[0]["id"], plain)
            s.complete(plain, True)
            s.complete(plain, False)
            self.assertEqual(s.tasks(2)[0]["id"], plain)
            s.sort(1, "manual")
            s.sort(other, "priority")
            s = Store(path)
            self.assertEqual([b["auto_priority"] for b in s.boards()], [False, True])
            s.move_task(plain, 2)
            self.assertEqual(s.tasks(2)[-1]["id"], plain)
            s.move_task(plain, outside)
            self.assertEqual(s.tasks(outside)[0]["id"], plain)
            s.sort(other, "name")
            self.assertFalse(Store(path).boards()[1]["auto_priority"])

    def test_priority_sort(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "tasks.json"
            s = Store(path)
            s.clear_examples()
            other = s.add_board("Другая", COLORS[1])
            outside = s.lanes(other)[0]["id"]
            for lane in (1, 2, outside):
                for i, level in enumerate(["", "low", "high", "medium", "urgent", "high", "normal", ""]):
                    s.add_task(lane, str(i), priority=level)
            s.sort(1, "priority")
            s = Store(path)
            for lane in (1, 2):
                self.assertEqual([t["name"] for t in s.tasks(lane)], list("42536107"))
            self.assertEqual([t["name"] for t in s.tasks(outside)], list("01234567"))

    def test_calendar(self):
        for start, repeat, today, expected in [
            ("2028-01-31", "monthly", "2028-01-30", "2028-02-29"),
            ("2027-01-31", "quarterly", "2027-02-01", "2027-04-30"),
            ("2028-02-29", "yearly", "2028-02-29", "2029-02-28"),
            ("2027-01-01", "weekdays", "2027-01-01", "2027-01-04"),
            ("2027-01-01", "weekly", "2027-01-15", "2027-01-22"),
            ("2027-01-01", "biweekly", "2027-01-16", "2027-01-29"),
            ("2027-01-01", 3, "2027-01-05", "2027-01-07"),
            ("2027-01-01", "daily", "2027-01-08", "2027-01-09"),
        ]:
            with self.subTest(repeat=repeat):
                self.assertEqual(next_due(start, repeat, today=date.fromisoformat(today)), expected)

    def test_recurring_history(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "tasks.json"
            s = Store(path)
            s.clear_examples()
            ident = s.add_task(1, "Отчёт", "Заметка", "2096-01-31", "monthly", priority="high")
            s.complete(ident, True)
            s.complete(ident, True)
            s = Store(path)
            history, current = s.tasks(1)
            self.assertEqual(history["priority"], "high")
            self.assertEqual(current["priority"], "high")
            self.assertTrue(history["done"])
            self.assertEqual(history["due"], "2096-01-31")
            self.assertEqual(current["due"], "2096-02-29")
            self.assertEqual(current["note"], "Заметка")
            self.assertNotIn("completed_at", current)
            self.assertFalse(current["done"])
            s.complete(ident, False)
            s.complete(ident, True)
            self.assertEqual(len(s.tasks(1)), 2)
            s.edit_task(current, 2, "Отчёт", "Текст", current["due"], True, repeat="monthly")
            last = Store(path).tasks(2)[-1]
            self.assertEqual(last["due"], "2096-03-31")
            self.assertEqual(last["note"], "Текст")
            s.edit_task(last, 2, "Отчёт", "", last["due"], True, repeat="")
            self.assertTrue(all(t["done"] for t in s.all_tasks()))

    def test_retention_and_reopen(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "tasks.json"
            s = Store(path)
            s.clear_examples()
            s.add_task(1, "Архив")
            s.add_task(2, "Открытая")
            s.edit_task(s.tasks(1)[0], 1, "Архив", "", "", True)
            task = Store(path).tasks(1)[0]
            start = datetime.fromisoformat(task["completed_at"])
            s.edit_task(task, 1, "Изменено", "", "", True)
            self.assertEqual(task["completed_at"], s.tasks(1)[0]["completed_at"])
            s.complete(s.tasks(2)[0]["id"], True)
            s.complete(s.tasks(2)[0]["id"], False)
            self.assertNotIn("completed_at", s.tasks(2)[0])
            self.assertEqual(s.cleanup(start + timedelta(days=180, seconds=-1)), 0)
            self.assertEqual(s.cleanup(start + timedelta(days=180)), 1)
            self.assertEqual([t["name"] for t in Store(path).all_tasks()], ["Открытая"])

    def test_legacy_and_expired(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "old.json"
            data = Store().data
            first, second = data["boards"][0]["lanes"][0]["tasks"][:2]
            first["done"] = True
            second.update(done=True, completed_at=(datetime.now(timezone.utc)-timedelta(days=181)).isoformat())
            path.write_text(json.dumps(data))
            stamp = Store(path).tasks(1)[0]["completed_at"]
            s = Store(path)
            self.assertEqual(stamp, s.tasks(1)[0]["completed_at"])
            self.assertNotIn(second["id"], [t["id"] for t in s.all_tasks()])

    def test_import_once(self):
        with tempfile.TemporaryDirectory() as root:
            location = Location(Path(root))
            source = Path(root) / "tasks.sqlite3"
            db = sqlite3.connect(source)
            db.executescript("""
                CREATE TABLE settings(key,value);
                INSERT INTO settings VALUES ('active','7'),('side','0');
                CREATE TABLE boards(id,name,color,sample);
                INSERT INTO boards VALUES (7,'Доска','#1585ff',0);
                CREATE TABLE lanes(id,board,name,pos);
                INSERT INTO lanes VALUES (8,7,'Б',2),(10,7,'А',1);
                CREATE TABLE tasks(id,lane,name,note,due,done,pos,sample);
                INSERT INTO tasks VALUES (12,8,'Раз','Текст','2031-02-01',1,1,0),
                                         (15,8,'Два','','',0,0,1);
            """)
            db.close()
            old = source.read_bytes()
            s = location.load()
            self.assertEqual(s.get("side"), "0")
            self.assertEqual([l["id"] for l in s.lanes(7)], [10, 8])
            self.assertEqual([t["id"] for t in s.tasks(8)], [15, 12])
            self.assertTrue(s.tasks(8)[1]["done"])
            self.assertEqual(s.tasks(8)[1]["due"], "2031-02-01")
            self.assertIn("Текст", location.default.read_text(encoding="utf-8"))
            s.clear_examples()
            self.assertEqual(len(location.load().tasks(8)), 1)
            self.assertEqual(old, source.read_bytes())

    def test_failed_write_and_missing_file(self):
        with tempfile.TemporaryDirectory() as root:
            location = Location(Path(root))
            s = location.load()
            previous = s.path.read_bytes()
            with patch.object(Path, "replace", side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    s.remove_board(1)
            self.assertEqual(s.path.read_bytes(), previous)
            self.assertEqual(s.boards()[0]["id"], 1)
            self.assertFalse(list(Path(root).glob("*.tmp")))
            s.path.rename(Path(root) / "moved.json")
            with self.assertRaises(FileNotFoundError):
                location.load()
            self.assertFalse(s.path.exists())

    def test_examples(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "tasks.json"
            store = Store(path)
            store.complete(1, True)
            store.move_task(2, 6)
            store.add_task(3, "Моя задача", "Моя заметка", "2030-01-03")
            store.edit_board(3, "Планы", COLORS[4])
            store.clear_examples()
            store = Store(path)
            self.assertEqual(len(store.boards()), 3)
            self.assertEqual(store.boards()[-1]["name"], "Планы")
            self.assertEqual(len(store.all_tasks()), 3)
            self.assertEqual(store.tasks(3)[0]["note"], "Моя заметка")
            self.assertEqual(store.tasks(3)[0]["due"], "2030-01-03")
            self.assertTrue(store.tasks(1)[0]["done"])
            self.assertFalse(store.has_examples())
            for b in store.boards():
                store.remove_board(b["id"])
            self.assertFalse(store.all_tasks())
            store = Store(path)
            self.assertFalse(store.boards())

    def test_order_and_delete(self):
        s = Store()
        s.clear_examples()
        a, b, c = [s.add_task(1, name) for name in ("Я", "А", "В")]
        s.move_task(c, 1, a)
        self.assertEqual([r["id"] for r in s.tasks(1)], [c, a, b])
        s.move_task(a, 2)
        s.move_task(c, 2)
        s.sort(1, "name")
        self.assertEqual([r["id"] for r in s.tasks(2)], [c, a])
        lane = s.lanes(1)[1]
        s.move_lane(lane, -1)
        self.assertEqual(s.lanes(1)[0]["id"], 2)
        s.remove_lane(lane)
        self.assertEqual([r["id"] for r in s.all_tasks()], [b])
        with self.assertRaises(ValueError):
            s.edit_task(s.tasks(1)[0], 3, "   ", "", "", False)
        self.assertEqual(s.tasks(1)[0]["id"], b)


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        for name in ["segoeui", "segoeuib"]:
            QFontDatabase.addApplicationFont(f"C:/Windows/Fonts/{name}.ttf")
        setup()

    def setUp(self):
        self.s = Store()
        self.w = Window(self.s)
        self.w.resize(1280, 740)
        self.w.show()
        self.pump()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()
        self.pump()

    def pump(self):
        for _ in range(4):
            self.app.processEvents()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def form(self, action, callback):
        errors = []

        def fill():
            dialog = self.app.activeModalWidget()
            try:
                callback(dialog)
            except Exception as exc:
                errors.append(exc)
            finally:
                if dialog and dialog.isVisible():
                    dialog.reject()
        QTimer.singleShot(0, fill)
        action()
        self.pump()
        if errors:
            raise errors[0]

    def test_add_and_edit(self):
        def create(dialog):
            dialog.name.setText("Моя задача")
            dialog.note.setPlainText("текст заметки")
            dialog.has_due.setChecked(True)
            dialog.due.setDate(QDate(2030, 5, 1))
            QTest.keyClick(dialog.name, Qt.Key_Return)
        self.form(self.w.new_task, create)
        row = self.s.tasks(1)[-1]
        self.assertEqual(row["due"], "2030-05-01")
        search = Search(self.w, self.s)
        search.name.setText("ТЕКСТ заметки")
        self.assertEqual(search.matches.count(), 1)

        def edit(dialog):
            dialog.board.setCurrentIndex(1)
            self.assertEqual(dialog.lane.currentData(), 6)
            dialog.completed.setChecked(True)
            dialog.save_button.click()
        card = self.w.lanes[0].cards[-1]
        self.form(lambda: QTest.mouseClick(card, Qt.LeftButton, pos=QPoint(65, 20)), edit)
        self.assertEqual(self.w.active, 2)
        self.assertTrue(self.s.tasks(6)[-1]["done"])
        self.assertNotIn(row["id"], [c.task["id"] for c in self.w.lanes[0].cards])
        self.assertEqual(self.s.tasks(6)[-1]["id"], row["id"])
        self.form(self.w.new_task, lambda d: d.reject())

    def test_auto_sort_menu(self):
        w = self.w
        menu = QMenu()
        w.sort_menu(menu)
        menu.actions()[0].trigger()
        self.pump()
        last = w.lanes[0].cards[-1].task
        self.assertEqual(last["due"], "")
        self.assertEqual(w.lanes[0].cards[0].task["due"], date.today().isoformat())
        w.set_priority(last, "urgent")
        self.assertEqual(w.lanes[0].cards[0].task["id"], last["id"])
        w.switch(2)
        self.assertFalse(w.current["auto_priority"])
        w.switch(1)
        self.assertTrue(w.current["auto_priority"])
        menu = QMenu()
        w.sort_menu(menu)
        self.assertTrue(menu.actions()[0].isChecked())
        menu.actions()[1].trigger()
        self.assertFalse(w.current["auto_priority"])

    def test_priority(self):
        def create(dialog):
            dialog.name.setText("Цвет")
            dialog.swatches.button(1).click()
            dialog.save_button.click()
        self.form(self.w.new_task, create)
        card = self.w.lanes[0].cards[-1]
        self.assertEqual(card.tint, "#ff7171")
        menu = QMenu()
        self.w.task_menu(menu, card.task)
        choices = menu.findChild(QMenu)
        self.assertTrue(choices.actions()[1].isChecked())
        choices.actions()[-1].trigger()
        self.pump()
        self.assertEqual(self.w.lanes[0].cards[-1].tint, "#74b4ff")
        def reset(dialog):
            self.assertEqual(dialog.priority(), "low")
            dialog.swatches.button(0).click()
            dialog.save_button.click()
        self.form(lambda: self.w.task_dialog(1, self.s.tasks(1)[-1]), reset)
        self.assertFalse(self.w.lanes[0].cards[-1].tint)

    def test_repeating_card(self):
        def create(dialog):
            dialog.name.setText("Полив")
            dialog.repeat.setCurrentIndex(dialog.repeat.findData("custom"))
            dialog.interval.setValue(5)
            self.assertTrue(dialog.has_due.isChecked())
            dialog.save_button.click()
        self.form(self.w.new_task, create)
        original = self.w.lanes[0].cards[-1]
        old_id = original.task["id"]
        QTest.mouseClick(original, Qt.LeftButton, pos=QPoint(25, 20))
        self.pump()
        active = self.w.lanes[0].cards[-1].task
        self.assertNotEqual(active["id"], old_id)
        self.assertEqual(active["due"], (date.today() + timedelta(days=5)).isoformat())
        self.assertEqual(active["repeat"], 5)
        self.w.completed.click()
        self.assertEqual([t["id"] for _, tasks in self.w.archive.groups() for t in tasks], [old_id])

    def test_trash_view(self):
        w = self.w
        self.form(lambda: w.remove_task(self.s.tasks(1)[0]), QDialog.accept)
        w.trash_button.click()
        self.pump()
        self.assertTrue(w.trash.isVisible())
        self.assertFalse(w.board_area.isVisible())
        w.trash.search.setText("нет такой задачи")
        self.assertFalse(w.trash.area.widget().findChildren(QPushButton, "restore"))
        w.trash.search.clear()
        w.trash.area.widget().findChild(QPushButton, "restore").click()
        self.pump()
        self.assertFalse(self.s.deleted_tasks())
        w.completed.click()
        self.assertTrue(w.archive.isVisible())
        self.assertFalse(w.trash.isVisible())
        w.switch(1)
        self.assertEqual(w.lanes[0].cards[0].task["id"], 1)

    def test_archive_filters(self):
        w = self.w
        self.s.complete(1, True)
        self.s.complete(45, True)
        w.completed.click()
        self.pump()
        self.assertTrue(w.archive.isVisible())
        self.assertEqual(len(list(w.archive.groups())[0][1]), 2)
        w.archive.category.setCurrentIndex(2)
        tasks = list(w.archive.groups())[0][1]
        self.assertEqual([t["id"] for t in tasks], [45])
        w.toggle(tasks[0])
        self.assertEqual(list(w.archive.groups()), [])
        w.switch(1)
        self.assertTrue(w.board_area.isVisible())

    def test_storage_settings(self):
        with tempfile.TemporaryDirectory() as root:
            loc = Location(Path(root))
            self.w.location = loc
            self.w.store = loc.load()
            self.w.refresh()
            new = Path(root) / "Мои задачи.json"

            def choose(path):
                def fill(d):
                    d.path.setText(str(path))
                    d.apply.click()
                self.form(self.w.settings, fill)

            choose(new)
            self.assertEqual(self.w.store.path, new)
            self.assertEqual(json.loads(new.read_bytes()), json.loads(loc.default.read_bytes()))
            self.w.store.add_task(1, "Только в копии")
            self.assertEqual(loc.load().tasks(1)[-1]["name"], "Только в копии")
            self.assertNotEqual(Store(loc.default).tasks(1)[-1]["name"], "Только в копии")
            invalid = Path(root) / "damaged.json"
            invalid.write_text('{"boards":', encoding="utf-8")
            choose(invalid)
            self.assertEqual(loc.load().path, new)
            self.assertEqual(invalid.read_text(), '{"boards":')
            choose(loc.default)
            self.assertEqual(self.w.store.path, loc.default)
            self.assertEqual(loc.load().path, loc.default)
            self.w.store = self.s

    def test_categories(self):
        def create(d):
            d.name.setText("Тест")
            d.colors.button(4).click()
            d.save_button.click()
        self.form(self.w.category_dialog, create)
        self.assertEqual(self.w.current["color"], COLORS[4])
        self.assertEqual(len(self.w.lanes), 3)
        board = self.w.active
        for lane in self.s.lanes(board):
            self.s.remove_lane(lane)
        d = TaskDialog(self.w, self.s, 1, 1, self.s.tasks(1)[0])
        d.board.setCurrentIndex(d.board.findData(board))
        self.assertFalse(d.save_button.isEnabled())
        d.board.setCurrentIndex(0)
        self.assertTrue(d.save_button.isEnabled())
        self.form(self.w.lane_dialog, lambda d: (d.name.setText("Планы"), d.save_button.click()))
        self.assertEqual(self.w.lanes[0].data["name"], "Планы")
        self.form(lambda: self.w.remove_board(self.w.current), QDialog.accept)
        self.assertEqual(self.w.active, 1)

    def test_drag_with_mouse(self):
        w = self.w
        top = w.windowHandle()
        a = w.lanes[0].cards[0]
        b = w.lanes[1].cards[1]
        start = a.mapTo(w, QPoint(64, 18))
        end = b.mapTo(w, QPoint(60, 10))
        QTest.mousePress(top, Qt.LeftButton, pos=start)
        QTest.mouseMove(top, end)
        QTest.qWait(45)
        self.assertIs(w.drag.target, w.lanes[1])
        QTest.mouseRelease(top, Qt.LeftButton, pos=end)
        self.pump()
        self.assertIsNone(w.drag)
        self.assertEqual(self.s.tasks(2)[1]["id"], 1)
        self.assertEqual(w.lanes[1].cards[1].task["id"], 1)

    def test_card_actions_and_layout(self):
        w = self.w
        count = w.current["remaining"]
        QTest.mouseClick(w.lanes[0].cards[0], Qt.LeftButton, pos=QPoint(25, 20))
        self.pump()
        self.assertEqual(w.current["remaining"], count - 1)
        self.assertEqual(len(w.lanes[0].cards), 8)
        self.assertNotIn(1, [t["id"] for t in Search(w, self.s).rows])
        w.completed.click()
        self.assertEqual([t["id"] for t in Search(w, self.s, archived=True).rows], [1])
        w.toggle(list(w.archive.groups())[0][1][0])
        self.assertEqual(list(w.archive.groups()), [])
        w.switch(1)
        self.assertEqual(w.lanes[0].cards[0].task["id"], 1)
        before = w.lanes[1].content.mark(2)
        w.move_task(2, 2, before)
        self.pump()
        self.assertEqual(w.lanes[1].cards[0].task["id"], 2)
        w.resize(1871, 1018)
        self.pump()
        self.assertEqual(w.lanes[0].cards[0].width(), 258)
        self.assertEqual(w.board_area.horizontalScrollBar().maximum(), 0)
        w.resize(820, 510)
        self.pump()
        self.assertGreater(w.board_area.horizontalScrollBar().maximum(), 0)
        QTest.keyClick(w, Qt.Key_F11)
        self.pump()
        self.assertTrue(w.isFullScreen())
        QTest.keyClick(w, Qt.Key_Escape)
        self.pump()
        self.assertFalse(w.isFullScreen())


if __name__ == "__main__":
    unittest.main()
