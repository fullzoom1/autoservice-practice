# модели данных: клиент, машина, мастер, услуга, запчасть, заявка
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
import math
import re

from modules.errors import ValidationError

# типы работ
CATEGORIES = ["ТО", "Двигатель", "Электрика", "Ходовая", "Кузов", "Шиномонтаж"]

STATUSES = ["Новая", "Ожидает согласования", "В работе", "Готова", "Выдана", "Отменена"]

# разумные верхние границы, чтобы не вводили миллиарды
MAX_QTY = 1000
MAX_HOURS = 100

# разрешенные переходы статусов
NEXT_STATUS = {
    "Новая": ["Ожидает согласования", "Отменена"],
    "Ожидает согласования": ["В работе", "Новая", "Отменена"],
    "В работе": ["Готова", "Отменена"],
    "Готова": ["Выдана"],
    "Выдана": [],
    "Отменена": [],
}

# в этих статусах запчасти уже списаны со склада
WRITTEN_OFF = ["В работе", "Готова", "Выдана"]

# в этих статусах у заявки обязательно есть мастер
WITH_MASTER = ["Ожидает согласования", "В работе", "Готова", "Выдана"]


# ---------- проверки значений ----------

def need_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name}: нужен непустой текст")
    return value.strip()

def need_number(value, name, min_value=0, strict=False, max_value=None):
    # bool тоже int в python, поэтому его отдельно отсекаем
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{name}: нужно число")
    if not math.isfinite(value):
        raise ValidationError(f"{name}: число некорректное")
    if strict and value <= min_value:
        raise ValidationError(f"{name}: должно быть больше {min_value}")
    if not strict and value < min_value:
        raise ValidationError(f"{name}: не может быть меньше {min_value}")
    if max_value is not None and value > max_value:
        raise ValidationError(f"{name}: не может быть больше {max_value}")
    return float(value)

def need_money(value, name):
    """Преобразует денежное значение в Decimal с точностью до копеек."""
    if isinstance(value, bool):
        raise ValidationError(f"{name}: нужно денежное число")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError(f"{name}: нужно денежное число")
    if not amount.is_finite() or amount < 0:
        raise ValidationError(f"{name}: сумма должна быть конечной и неотрицательной")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValidationError(f"{name}: допускается не более двух знаков после запятой")
    return amount.quantize(Decimal("0.01"))


def need_int(value, name, min_value=1, max_value=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{name}: нужно целое число")
    if value < min_value:
        raise ValidationError(f"{name}: не может быть меньше {min_value}")
    if max_value is not None and value > max_value:
        raise ValidationError(f"{name}: не может быть больше {max_value}")
    return value

def need_category(value, name="тип работ"):
    if value not in CATEGORIES:
        raise ValidationError(f"{name}: неизвестный тип '{value}'")
    return value

def clean_phone(phone):
    if not isinstance(phone, str):
        raise ValidationError("телефон: нужна строка")
    text = re.sub(r"[\s\-()]", "", phone)
    # плюс и от 10 до 15 цифр
    if not re.fullmatch(r"\+?\d{10,15}", text):
        raise ValidationError(f"телефон '{phone}' некорректный")
    return text

def clean_plate(plate):
    if not isinstance(plate, str):
        raise ValidationError("гос. номер: нужна строка")
    text = plate.replace(" ", "").upper()
    if not re.fullmatch(r"[0-9A-ZА-Я]{6,9}", text):
        raise ValidationError(f"гос. номер '{plate}' некорректный")
    return text


# ---------- сущности ----------

@dataclass
class Client:
    id: int
    full_name: str
    phone: str
    is_archived: bool = False

    def __post_init__(self):
        self.full_name = need_text(self.full_name, "фио")
        self.phone = clean_phone(self.phone)


@dataclass
class Car:
    id: int
    client_id: int
    brand: str
    model: str
    plate: str
    is_archived: bool = False

    def __post_init__(self):
        self.brand = need_text(self.brand, "марка")
        self.model = need_text(self.model, "модель")
        self.plate = clean_plate(self.plate)


@dataclass
class Master:
    id: int
    full_name: str
    skills: list = field(default_factory=list)
    max_load: float = 16.0

    def __post_init__(self):
        self.full_name = need_text(self.full_name, "фио мастера")
        self.max_load = need_number(self.max_load, "лимит загрузки", 0, strict=True)
        if self.skills is None:
            self.skills = []
        if not isinstance(self.skills, (list, tuple)):
            raise ValidationError("специализации: нужен список")
        skills = list(self.skills)
        self.skills = []
        for category in skills:
            self.add_skill(category)

    def add_skill(self, category):
        need_category(category, "специализация")
        if category not in self.skills:
            self.skills.append(category)

    def has_skill(self, category):
        return category in self.skills


@dataclass
class Service:
    id: int
    name: str
    category: str
    norm_hours: float
    hour_rate: Decimal = Decimal("1500.00")

    def __post_init__(self):
        self.name = need_text(self.name, "название услуги")
        need_category(self.category)
        self.norm_hours = need_number(self.norm_hours, "нормо-часы", 0, strict=True)
        self.hour_rate = need_money(self.hour_rate, "ставка")


@dataclass
class Part:
    id: int
    name: str
    price: Decimal
    stock: int = 0

    def __post_init__(self):
        self.name = need_text(self.name, "название запчасти")
        self.price = need_money(self.price, "цена")
        self.stock = need_int(self.stock, "остаток", 0)

    # списать со склада
    def take(self, qty):
        need_int(qty, "количество", 1)
        if qty > self.stock:
            raise ValidationError(f"{self.name}: на складе {self.stock}, нужно {qty}")
        self.stock -= qty

    # вернуть на склад
    def put_back(self, qty):
        need_int(qty, "количество", 1)
        self.stock += qty


# строка заявки с услугой (часы и ставка запоминаются на момент добавления)
@dataclass
class OrderService:
    service_id: int
    name: str
    hours: float
    rate: Decimal

    def __post_init__(self):
        self.hours = need_number(self.hours, "часы", 0, strict=True, max_value=MAX_HOURS)
        self.rate = need_money(self.rate, "ставка")

    def cost(self):
        return (Decimal(str(self.hours)) * self.rate).quantize(Decimal("0.01"))


# строка заявки с запчастью (цена запоминается на момент добавления)
@dataclass
class OrderPart:
    part_id: int
    name: str
    qty: int
    price: Decimal

    def __post_init__(self):
        self.qty = need_int(self.qty, "количество", 1, MAX_QTY)
        self.price = need_money(self.price, "цена")

    def cost(self):
        return (self.qty * self.price).quantize(Decimal("0.01"))


@dataclass
class Order:
    id: int
    client_id: int
    car_id: int
    category: str
    problem: str
    status: str = "Новая"
    master_id: int = None
    services: list = field(default_factory=list)
    parts: list = field(default_factory=list)
    work_total: Decimal = Decimal("0.00")
    parts_total: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    parts_written_off: bool = False
    note: str = ""
    created_at: str = ""
    is_archived: bool = False
    archived_at: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        need_category(self.category)
        self.problem = need_text(self.problem, "описание проблемы")
        if self.status not in STATUSES:
            raise ValidationError(f"статус '{self.status}' неизвестен")
        self.work_total = need_money(self.work_total, "работы")
        self.parts_total = need_money(self.parts_total, "запчасти")
        self.total = need_money(self.total, "итого")

    # сумма нормо-часов по услугам заявки
    def hours(self):
        return round(sum(s.hours for s in self.services), 2)

    # состав можно менять только у новой заявки
    def is_editable(self):
        return self.status == "Новая"

    def can_move_to(self, new_status):
        return new_status in NEXT_STATUS[self.status]

    # проверка, что данные заявки согласованы (как ограничения в schema.sql)
    def check(self):
        if self.total != self.work_total + self.parts_total:
            raise ValidationError("итого не равно работам плюс запчасти")
        if self.parts_written_off != (self.status in WRITTEN_OFF):
            raise ValidationError("флаг списания не совпадает со статусом")
        if self.status == "Новая" and self.master_id is not None:
            raise ValidationError("у новой заявки не должно быть мастера")
        if self.status in WITH_MASTER and self.master_id is None:
            raise ValidationError("в этом статусе нужен мастер")
