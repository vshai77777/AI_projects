"""Nested UTF-8 JSON. Array order is the order shown on the board."""
import json
from calendar import monthrange
import os
from contextlib import closing, contextmanager
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

COLORS = ("#cee500", "#bbdacc", "#33d577", "#ff655e", "#1585ff", "#4ca5ff",
          "#b288ff", "#ffae43", "#f577af", "#25c7c7")
COLUMNS = ("Отложенные", "Общий список", "К выполнению", "В процессе", "Покупки")
PRIORITIES = {
    "": ("Без приоритета", ""),
    "urgent": ("Срочный", "#ff7171"),
    "high": ("Высокий", "#ffad52"),
    "medium": ("Средний", "#f0d563"),
    "normal": ("Обычный", "#60d995"),
    "low": ("Низкий", "#74b4ff"),
}
PRIORITY_RANK = {key: i for i, key in enumerate(PRIORITIES) if key}
REPEATS = {"": "Не повторять", "daily": "Каждый день", "weekdays": "По будням",
           "weekly": "Каждую неделю", "biweekly": "Раз в две недели",
           "monthly": "Каждый месяц", "quarterly": "Раз в квартал",
           "yearly": "Каждый год", "custom": "Свой интервал"}


def next_due(due, repeat, anchor=None, today=None):
    """First occurrence after both the scheduled date and the completion day."""
    start = date.fromisoformat(due)
    after = max(start, today or date.today())
    if repeat == "weekdays":
        result = after + timedelta(days=1)
        if result.weekday() > 4:
            result += timedelta(days=7 - result.weekday())
    elif repeat in ("monthly", "quarterly", "yearly"):
        step = {"monthly": 1, "quarterly": 3, "yearly": 12}[repeat]
        elapsed = (after.year - start.year) * 12 + after.month - start.month
        months = max(step, (elapsed // step) * step)
        while True:
            year, month = divmod(start.month - 1 + months, 12)
            year += start.year
            month += 1
            result = date(year, month, min(anchor or start.day, monthrange(year, month)[1]))
            if result > after:
                break
            months += step
    else:
        step = {"daily": 1, "weekly": 7, "biweekly": 14}.get(repeat, repeat)
        if type(step) is not int or not 1 <= step <= 3650:
            raise ValueError("Недопустимый интервал повторения")
        result = start + timedelta(days=((after - start).days // step + 1) * step)
    return result.isoformat()


def title(text):
    text = text.strip()
    if not text:
        raise ValueError("Введите название")
    return text


def import_sqlite(path):
    """Read the previous version once, without modifying the original database."""
    import sqlite3
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        settings = dict(db.execute("SELECT key,value FROM settings"))
        settings.pop("initialized", None)
        boards = []
        for b in db.execute("SELECT * FROM boards ORDER BY id"):
            board = dict(b, sample=bool(b["sample"]), lanes=[])
            boards.append(board)
            for l in db.execute("SELECT * FROM lanes WHERE board=? ORDER BY pos,id", (b["id"],)):
                lane = dict(id=l["id"], name=l["name"], tasks=[])
                board["lanes"].append(lane)
                for t in db.execute("SELECT * FROM tasks WHERE lane=? ORDER BY pos,id", (l["id"],)):
                    lane["tasks"].append(dict(id=t["id"], name=t["name"], note=t["note"],
                                              due=t["due"], done=bool(t["done"]), sample=bool(t["sample"])))
        return {"version": 1, "settings": settings, "boards": boards}


def check_data(data):
    ids = {key: set() for key in ("boards", "lanes", "tasks")}

    def rows(parent, key):
        if not isinstance(parent[key], list):
            raise ValueError(key)
        for row in parent[key]:
            ident = row["id"]
            if type(ident) is not int or ident <= 0 or ident in ids[key]:
                raise ValueError(f"{key}: неверный или повторяющийся id")
            ids[key].add(ident)
            title(row["name"])
            if type(row.get("sample", False)) is not bool:
                raise ValueError("sample")
            yield row

    if data["version"] != 1:
        raise ValueError("Неизвестная версия данных")
    if not isinstance(data["settings"], dict) or not all(
            isinstance(v, str) for v in data["settings"].values()):
        raise ValueError("settings")
    int(data["settings"].get("active", "0"))
    def validate_task(t):
        if not isinstance(t["note"], str) or type(t["done"]) is not bool:
            raise ValueError("note / done")
        if t["due"] != "":
            date.fromisoformat(t["due"])
        if t.get("priority", "") not in PRIORITIES:
            raise ValueError("Неизвестный приоритет")
        if t.get("repeat"):
            rule, day = t["repeat"], t.get("anchor", 1)
            if not t["due"] or type(day) is not int or not 1 <= day <= 31:
                raise ValueError("Некорректная дата повторения")
            if not (type(rule) is int and 1 <= rule <= 3650) and (
                    rule not in REPEATS or rule == "custom"):
                raise ValueError("Некорректный интервал повторения")
        if t.get("completed_at") and datetime.fromisoformat(t["completed_at"]).tzinfo is None:
            raise ValueError("completed_at")

    for b in rows(data, "boards"):
        if type(b.get("auto_priority", False)) is not bool:
            raise ValueError("auto_priority")
        if not isinstance(b["color"], str):
            raise ValueError("color")
        for lane in rows(b, "lanes"):
            for t in rows(lane, "tasks"):
                validate_task(t)
    for task in rows({"tasks": data.get("trash", [])}, "tasks"):
        validate_task(task)
        if datetime.fromisoformat(task["deleted_at"]).tzinfo is None:
            raise ValueError("deleted_at")
        origin = task["origin"]
        for key in ("boards", "lanes"):
            ident = origin[key]["id"]
            if type(ident) is not int or ident <= 0:
                raise ValueError("origin")
            title(origin[key]["name"])
            ids[key].add(ident)
        if not isinstance(origin["boards"]["color"], str) or type(origin["index"]) is not int:
            raise ValueError("origin")
    return {key: max(values, default=0) for key, values in ids.items()}


def write_json(path, data, *, create=False):
    f = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False,
                           prefix=".supertask-", suffix=".tmp")
    temp = Path(f.name)
    try:
        with f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        if create:
            # Windows rename fails if the destination appeared during the copy.
            if path.exists():
                raise FileExistsError(path)
            temp.rename(path)
        else:
            temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class Location:
    """Keep the data path separate so it can be found before opening a board."""
    def __init__(self, folder):
        self.config = folder / "settings.json"
        self.default = folder / "tasks.json"

    def load(self):
        if self.config.exists():
            path = json.loads(self.config.read_text(encoding="utf-8-sig"))["data_file"]
            if not isinstance(path, str) or not Path(path).is_absolute():
                raise ValueError(f"Проверьте путь в {self.config}")
            return Store(path, existing=True)
        store = Store(self.default, legacy=self.default.with_suffix(".sqlite3"))
        self.remember(store.path)
        return store

    def remember(self, path):
        write_json(self.config, {"data_file": str(path.resolve())})


class Store:
    def __init__(self, path=None, *, legacy=None, existing=False):
        self.path = Path(path) if path else None
        self.data = {"version": 1, "settings": {}, "boards": []}
        self.ids = check_data(self.data)
        if self.path and (existing or self.path.exists()):
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8-sig"))
                self.ids = check_data(self.data)
            except (KeyError, ValueError, TypeError, AttributeError, RecursionError) as exc:
                raise ValueError(f"Некорректный файл SuperTask: {self.path}\n{exc}") from exc
        else:
            if legacy and legacy.exists():
                self.data = import_sqlite(legacy)
                self.ids = check_data(self.data)
            else:
                self._examples()
            if self.path:
                write_json(self.path, self.data, create=True)
        self.cleanup()
        self._apply_priority()

    def cleanup(self, now=None):
        now = now or datetime.now(timezone.utc)
        cutoff = now - timedelta(days=180)
        expired = set()
        missing = []
        for lane in self._lanes():
            for task in lane["tasks"]:
                if not task["done"]:
                    continue
                if not task.get("completed_at"):
                    missing.append(task)
                elif datetime.fromisoformat(task["completed_at"]) <= cutoff:
                    expired.add(task["id"])
        trash = self.data.get("trash", [])
        kept = [t for t in trash if datetime.fromisoformat(t["deleted_at"]) > now - timedelta(days=7)]
        removed = len(trash) - len(kept)
        if expired or missing or removed:
            with self.change():
                if removed:
                    self.data["trash"] = kept
                for task in missing:
                    task["completed_at"] = now.isoformat()
                for lane in self._lanes():
                    lane["tasks"] = [t for t in lane["tasks"] if t["id"] not in expired]
        return len(expired) + removed

    @staticmethod
    def _schedule(row, due, repeat):
        if not repeat:
            row.pop("repeat", None)
            row.pop("anchor", None)
        else:
            if not due:
                raise ValueError("Выберите дату первого повторения")
            if due != row["due"] or repeat != row.get("repeat"):
                row["anchor"] = date.fromisoformat(due).day
            next_due(due, repeat, row.get("anchor"))
            row["repeat"] = repeat
        row["due"] = due

    def _status(self, items, row, done):
        if done and not row["done"]:
            row["completed_at"] = datetime.now(timezone.utc).isoformat()
            if row.get("repeat"):
                due = next_due(row["due"], row["repeat"], row.get("anchor"))
                successor = dict(row, id=self._new_id("tasks"), due=due, done=False, sample=False)
                successor.pop("completed_at")
                items.insert(items.index(row) + 1, successor)
                # Only the active occurrence owns the schedule. Reopening history
                # must not fork a second recurring series.
                self._schedule(row, row["due"], "")
        elif not done:
            row.pop("completed_at", None)
        row.update(done=bool(done), sample=False)

    def copy_to(self, path):
        write_json(path, self.data, create=True)
        return Store(path, existing=True)

    @contextmanager
    def change(self):
        previous = deepcopy(self.data)
        try:
            yield
            self._apply_priority()
            if self.path and previous != self.data:
                write_json(self.path, self.data)
        except Exception:
            self.data = previous
            raise

    def get(self, key, default=None):
        return self.data["settings"].get(key, default)

    def set(self, key, value):
        if self.get(key) != str(value):
            with self.change():
                self.data["settings"][key] = str(value)

    def _new_id(self, key):
        self.ids[key] += 1
        return self.ids[key]

    def _boards(self):
        return self.data["boards"]

    def _lanes(self):
        for b in self._boards():
            yield from b["lanes"]

    def _find(self, kind, ident):
        parents = {"boards": [self.data], "lanes": self._boards(), "tasks": self._lanes()}
        for parent in parents[kind]:
            for row in parent[kind]:
                if row["id"] == ident:
                    return parent[kind], row
        raise ValueError(f"Запись {kind} №{ident} не найдена")

    def boards(self):
        return [dict(id=b["id"], name=b["name"], color=b["color"],
                     auto_priority=b.get("auto_priority", False),
                     remaining=sum(not t["done"] for l in b["lanes"] for t in l["tasks"]))
                for b in self._boards()]

    def lanes(self, board):
        return [dict(id=l["id"], name=l["name"], board=board)
                for b in self._boards() if b["id"] == board for l in b["lanes"]]

    def tasks(self, lane):
        return [dict(t, lane=lane) for l in self._lanes() if l["id"] == lane for t in l["tasks"]]

    def all_tasks(self):
        rows = [dict(t, lane=l["id"], board_id=b["id"], board_name=b["name"], lane_name=l["name"])
                for b in self._boards() for l in b["lanes"] for t in l["tasks"]]
        return sorted(rows, key=lambda row: row["done"])

    def _board(self, name, color, columns, sample=False):
        b = dict(id=self._new_id("boards"), name=title(name), color=color, sample=bool(sample),
                 lanes=[self._lane(col) for col in columns])
        self._boards().append(b)
        return b["id"]

    def add_board(self, name, color):
        with self.change():
            return self._board(name, color, COLUMNS[1:4])

    def edit_board(self, board, name, color):
        with self.change():
            self._find("boards", board)[1].update(name=title(name), color=color, sample=False)

    def remove_board(self, board):
        with self.change():
            items, row = self._find("boards", board)
            for lane in row["lanes"]:
                self._trash_tasks(row, lane)
            items.remove(row)

    def _keep_board(self, board):
        b = self._find("boards", board)[1]
        b["sample"] = False
        return b

    def _lane(self, name):
        return dict(id=self._new_id("lanes"), name=title(name), tasks=[])

    def add_lane(self, board, name):
        with self.change():
            lane = self._lane(name)
            self._keep_board(board)["lanes"].append(lane)
            return lane["id"]

    def edit_lane(self, lane, name):
        with self.change():
            self._keep_board(lane["board"])
            self._find("lanes", lane["id"])[1]["name"] = title(name)

    def remove_lane(self, lane):
        with self.change():
            board = self._keep_board(lane["board"])
            items, row = self._find("lanes", lane["id"])
            self._trash_tasks(board, row)
            items.remove(row)

    def move_lane(self, lane, delta):
        with self.change():
            self._keep_board(lane["board"])
            items, row = self._find("lanes", lane["id"])
            idx = items.index(row)
            items.insert(max(0, idx + delta), items.pop(idx))

    def _task(self, lane, name, note="", due="", sample=False):
        if due:
            date.fromisoformat(due)
        task = dict(id=self._new_id("tasks"), name=title(name), note=note.strip(),
                    due=due, done=False, sample=bool(sample))
        self._find("lanes", lane)[1]["tasks"].append(task)
        return task["id"]

    @staticmethod
    def _priority(row, key):
        if key not in PRIORITIES:
            raise ValueError("Неизвестный приоритет")
        if key:
            row["priority"] = key
        else:
            row.pop("priority", None)

    def set_priority(self, task, key):
        with self.change():
            row = self._find("tasks", task)[1]
            self._priority(row, key)
            row["sample"] = False

    def add_task(self, lane, name, note="", due="", repeat="", priority=""):
        with self.change():
            ident = self._task(lane, name, note, due)
            row = self._find("tasks", ident)[1]
            self._schedule(row, due, repeat)
            self._priority(row, priority)
            return ident

    def edit_task(self, task, lane, name, note, due, done, repeat=None, priority=None):
        if due:
            date.fromisoformat(due)
        with self.change():
            if task["lane"] != lane:
                self._move(task["id"], lane, None)
            items, row = self._find("tasks", task["id"])
            self._schedule(row, due, row.get("repeat") if repeat is None else repeat)
            if priority is not None:
                self._priority(row, priority)
            row.update(name=title(name), note=note.strip())
            self._status(items, row, done)

    def complete(self, task, done):
        with self.change():
            self._status(*self._find("tasks", task), done)

    def remove_task(self, task):
        with self.change():
            items, row = self._find("tasks", task)
            board, lane = next((b, l) for b in self._boards() for l in b["lanes"] if l["tasks"] is items)
            self._trash_tasks(board, lane, task)
            items.remove(row)

    def _trash_tasks(self, board, lane, ident=None):
        stamp = datetime.now(timezone.utc).isoformat()
        for index, task in enumerate(lane["tasks"]):
            if ident is not None and task["id"] != ident:
                continue
            origin = dict(boards={k: v for k, v in board.items() if k != "lanes"},
                          lanes={"id": lane["id"], "name": lane["name"]}, index=index)
            self.data.setdefault("trash", []).append(dict(task, deleted_at=stamp, origin=origin))

    def deleted_tasks(self):
        return sorted(self.data.get("trash", []), key=lambda t: t["deleted_at"], reverse=True)

    def restore_task(self, ident):
        self.cleanup()
        trash = self.data.get("trash", [])
        task = next((t for t in trash if t["id"] == ident), None)
        if task is None:
            return False
        with self.change():
            trash.remove(task)
            origin = task.pop("origin")
            task.pop("deleted_at")
            board = next((b for b in self._boards() if b["id"] == origin["boards"]["id"]), None)
            if board is None:
                board = dict(origin["boards"], lanes=[], sample=False)
                self._boards().append(board)
            lane = next((l for l in board["lanes"] if l["id"] == origin["lanes"]["id"]), None)
            if lane is None:
                lane = dict(origin["lanes"], tasks=[])
                board["lanes"].append(lane)
            if task["done"] and datetime.fromisoformat(task["completed_at"]) <= datetime.now(timezone.utc) - timedelta(days=180):
                self._status(task, False)
            task["sample"] = False
            lane["tasks"].insert(origin["index"], task)
        return True

    def _move(self, task, lane, before):
        if task == before:
            return
        items, row = self._find("tasks", task)
        target = self._find("lanes", lane)[1]["tasks"]
        items.remove(row)
        idx = next((i for i, t in enumerate(target) if t["id"] == before), len(target))
        target.insert(idx, row)
        row["sample"] = False

    def move_task(self, task, lane, before=None):
        with self.change():
            self._move(task, lane, before)

    @staticmethod
    def _order_open(board, key):
        for lane in board["lanes"]:
            tasks = lane["tasks"]
            ordered = iter(sorted((t for t in tasks if not t["done"]), key=key))
            lane["tasks"] = [t if t["done"] else next(ordered) for t in tasks]

    def _apply_priority(self):
        def priority_then_due(task):
            rank = PRIORITY_RANK.get(task.get("priority"), len(PRIORITIES))
            return rank, not task["due"], task["due"]

        for board in self._boards():
            if board.get("auto_priority"):
                self._order_open(board, priority_then_due)

    def sort(self, board, by):
        with self.change():
            row = self._find("boards", board)[1]
            row["auto_priority"] = by == "priority"
            if by not in ("manual", "priority"):
                key = {"due": lambda t: t["due"] or "9999-12-31",
                       "name": lambda t: t["name"].casefold()}[by]
                self._order_open(row, key)

    def has_examples(self):
        return any(t.get("sample") for l in self._lanes() for t in l["tasks"])

    def clear_examples(self):
        with self.change():
            for lane in self._lanes():
                lane["tasks"] = [t for t in lane["tasks"] if not t.get("sample")]
            self.data["boards"] = [b for b in self._boards()
                                   if not b.get("sample") or any(l["tasks"] for l in b["lanes"])]

    def _examples(self):
        board = self._board("Основное", COLORS[0], COLUMNS)
        content = [
            [("Обслуживание колонки",), ("Налоговый вычет", 14),
             ("Почистить компьютер и заменить кулер", 24, "Проверить размеры вентилятора"),
             ("Новый коврик",), ("Забрать обувь из ремонта", 5),
             ("Постирать накидки на диван", 11), ("Замена счётчика", 46),
             ("Выбрать фильм на вечер", 0), ("Справка для бассейна", 7)],
            [("Тревожный рюкзак",), ("Разобрать старые фото",), ("Порядок в кладовке",),
             ("Отдать коробки с книгами",), ("Обновить телефон",),
             ("Мышь вертикальная",), ("Найти базу отдыха",), ("Настроить принтер",),
             ("Полка над вешалкой",), ("Сетка для окна",)],
            [("Смазать ступицу",), ("Пройти ТО",), ("Оцифровать кассету",),
             ("Заняться вытяжкой",), ("Продлить страховку",), ("Оплатить интернет",),
             ("Выставить вещи на продажу", None, "Сделать фотографии при дневном свете"),
             ("Заменить аккумулятор телефона",), ("Перебрать одежду",),
             ("Купить домой", None, "Батарейки, лампочки, салфетки"),
             ("Переустановить Windows",), ("Переклеить ванну",)],
            [("Заменить антифриз перед зимой",), ("Выбрать мини-пылесос",),
             ("Пройти онлайн-курс",), ("Купить спецовку",), ("Собрать документы",),
             ("Настроить резервное копирование фотографий",),
             ("Записаться к врачу", -2), ("Почистить фильтр в стиральной машине",)],
            [("Ботинки зимние",), ("Кепки",), ("Рубашка под водолазку",),
             ("Шапка",), ("Солнечные очки",)]
        ]
        for lane, items in zip(self.lanes(board), content):
            for name, *extra in items:
                days = extra[0] if extra else None
                due = (date.today() + timedelta(days=days)).isoformat() if days is not None else ""
                self._task(lane["id"], name, extra[1] if len(extra)>1 else "", due, 1)
        for i, (name, names) in enumerate([
            ("Авто", ["Проверить давление в шинах", "Поменять дворники", "Записаться на мойку"]),
            ("Здоровье", ["Подобрать упражнения", "Купить абонемент"]),
            ("Дом", ["Заказать полки", "Заменить лампочки", "Пересадить цветы", "Купить краску"]),
            ("Личные проекты", ["Разобрать архив", "Собрать фотоальбом"]),
            ("Работа", ["План на неделю", "Подготовить отчёт", "Встреча с командой"]),
            ("Поездки", ["Выбрать маршрут", "Сравнить билеты"])
        ], 1):
            board = self._board(name, COLORS[i], COLUMNS[1:4], 1)
            lane = self.lanes(board)[0]["id"]
            for item in names:
                self._task(lane, item, sample=1)
