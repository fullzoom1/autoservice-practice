# хранилище данных: пока в памяти, с сохранением в json-файл
# (подключение к postgresql по sql/schema.sql будет на следующем этапе)
from contextlib import contextmanager
import copy
import json
import os
from dataclasses import asdict

from modules.errors import NotFoundError
from modules.models import Client, Car, Master, Service, Part, Order, OrderService, OrderPart

# названия таблиц и как они зовутся в сообщениях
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
        backup = copy.deepcopy(self.__dict__)
        try:
            yield
        except Exception:
            self.__dict__.clear()
            self.__dict__.update(backup)
            raise

    def save(self, path):
        data = {"counters": self.counters}
        for table in TABLES:
            data[table] = [asdict(item) for item in getattr(self, table).values()]
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @staticmethod
    def load(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        db = Storage()
        db.counters = data["counters"]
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
