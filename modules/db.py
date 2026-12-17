# хранилище данных: пока в памяти, с сохранением в json-файл
# (подключение к postgresql по sql/schema.sql будет на следующем этапе)
from contextlib import contextmanager
import copy
import json
import os
from dataclasses import asdict
from copy import deepcopy

from modules.errors import NotFoundError
from modules.models import Client, Car, Master, Service, Part, Order, OrderService, OrderPart

# названия таблиц и как они зовутся в сообщениях
def _restore_object(current, saved):
    """Восстанавливает dataclass и вложенные списки, не меняя существующие ссылки."""
    for name, saved_value in saved.__dict__.items():
        current_value = getattr(current, name, None)
        if hasattr(saved_value, "__dict__") and type(current_value) is type(saved_value):
            _restore_object(current_value, saved_value)
        elif isinstance(saved_value, list) and isinstance(current_value, list):
            for index in range(min(len(current_value), len(saved_value))):
                if hasattr(saved_value[index], "__dict__") and type(current_value[index]) is type(saved_value[index]):
                    _restore_object(current_value[index], saved_value[index])
                else:
                    current_value[index] = deepcopy(saved_value[index])
            del current_value[len(saved_value):]
            current_value.extend(deepcopy(saved_value[len(current_value):]))
        else:
            setattr(current, name, deepcopy(saved_value))


TABLES = {
    "clients": "клиент",
    "cars": "автомобиль",
    "masters": "мастер",
    "services": "услуга",
    "parts": "запчасть",
    "orders": "заявка",
}


class Storage:
    def __init__(self):
        self.clients = {}
        self.cars = {}
        self.masters = {}
        self.services = {}
        self.parts = {}
        self.orders = {}
        self.audit_log = []
        self.counters = {name: 0 for name in TABLES}

    # новый id для таблицы
    def next_id(self, table):
        self.counters[table] += 1
        return self.counters[table]

    # найти объект по id, если нет - ошибка
    def get(self, table, item_id):
        items = getattr(self, table)
        try:
            found = item_id in items
        except TypeError:
            # например список вместо числа
            found = False
        if not found:
            raise NotFoundError(f"{TABLES[table]} с id {item_id} не найден(а)")
        return items[item_id]

    # если внутри блока будет ошибка, все данные вернутся как были
    @contextmanager
    def transaction(self):
        backup = deepcopy(self.__dict__)
        try:
            yield
        except Exception:
            # Восстанавливаем сущности на месте: внешние ссылки на них остаются валидными.
            for table in TABLES:
                current = getattr(self, table)
                saved = backup[table]
                for item_id in list(current):
                    if item_id not in saved:
                        del current[item_id]
                for item_id, saved_item in saved.items():
                    if item_id in current:
                        _restore_object(current[item_id], saved_item)
                    else:
                        current[item_id] = deepcopy(saved_item)
            self.counters.clear()
            self.counters.update(backup["counters"])
            raise

    def save(self, path):
        data = {"counters": self.counters, "audit_log": self.audit_log}
        for table in TABLES:
            data[table] = [asdict(item) for item in getattr(self, table).values()]
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    @staticmethod
    def load(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        db = Storage()
        db.counters = data["counters"]
        db.audit_log = data.get("audit_log", [])
        for d in data["clients"]:
            db.clients[d["id"]] = Client(**d)
        for d in data["cars"]:
            db.cars[d["id"]] = Car(**d)
        for d in data["masters"]:
            db.masters[d["id"]] = Master(**d)
        for d in data["services"]:
            db.services[d["id"]] = Service(**d)
        for d in data["parts"]:
            db.parts[d["id"]] = Part(**d)
        for d in data["orders"]:
            d["services"] = [OrderService(**s) for s in d["services"]]
            d["parts"] = [OrderPart(**p) for p in d["parts"]]
            db.orders[d["id"]] = Order(**d)
        return db
