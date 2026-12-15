# тесты алгоритма 2: выбор мастера
import pytest

from modules import orders, dispatcher
from modules.errors import OperationError, NotFoundError, ValidationError


# заявка на двигатель с одной услугой на заданное число часов
def engine_order(db, hours):
    order = orders.create_order(db, 1, 1, "Двигатель", "ремонт")
    orders.add_service(db, order.id, 2, hours)
    return order

# К4: загрузка Петрова и Сидорова поровну (4 и 4) - берем Петрова (меньший id)
def test_k4_equal_load_takes_smaller_id(db):
    order = engine_order(db, 3)
    master = dispatcher.assign_master(db, order.id)
    assert master.id == 2
    assert order.master_id == 2 and order.status == "Ожидает согласования"
    assert dispatcher.get_master_load(db, 2) == 7

def test_takes_less_loaded_master(db):
    first = engine_order(db, 3)
    dispatcher.assign_master(db, first.id)
    second = engine_order(db, 2)
    assert dispatcher.assign_master(db, second.id).id == 3

# Г4: 4 + 12 = 16, ровно лимит - можно
def test_g4_exactly_limit_is_allowed(db):
    order = engine_order(db, 12)
    master = dispatcher.assign_master(db, order.id)
    assert master.id == 2
    assert dispatcher.get_master_load(db, 2) == 16

# Г5: 4 + 12.1 = 16.1, чуть больше лимита - нельзя
def test_g5_over_limit_by_a_bit(db):
    order = engine_order(db, 12.1)
    with pytest.raises(OperationError):
        dispatcher.assign_master(db, order.id)
    assert order.status == "Новая" and order.master_id is None
    assert order.note == "нет свободного мастера"

def test_all_masters_busy(db):
    dispatcher.assign_master(db, engine_order(db, 12).id)
    dispatcher.assign_master(db, engine_order(db, 12).id)
    last = engine_order(db, 1)
    # у обоих уже ровно 16
    with pytest.raises(OperationError):
        dispatcher.assign_master(db, last.id)
    assert last.status == "Новая"

# Н: нет мастера с такой специализацией
def test_no_master_with_skill(db):
    from modules import directories
    directories.add_service(db, "Замена колес", "Шиномонтаж", 1)
    order = orders.create_order(db, 2, 2, "Шиномонтаж", "переобуть")
    orders.add_service(db, order.id, 6)
    with pytest.raises(OperationError):
        dispatcher.assign_master(db, order.id)
    assert order.note == "нет подходящего мастера" and order.status == "Новая"

# Н: в заявке нет услуг
def test_empty_order_cannot_be_assigned(db):
    order = orders.create_order(db, 1, 1, "Двигатель", "пустая")
    with pytest.raises(OperationError):
        dispatcher.assign_master(db, order.id)
    assert order.master_id is None

def test_assign_twice(db):
    with pytest.raises(OperationError):
        dispatcher.assign_master(db, 3)

def test_assign_order_not_found(db):
    with pytest.raises(NotFoundError):
        dispatcher.assign_master(db, 999)

# пустая коллекция мастеров
def test_no_masters_at_all(catalog):
    catalog.masters.clear()
    order = orders.create_order(catalog, 1, 1, "ТО", "масло")
    orders.add_service(catalog, order.id, 1)
    with pytest.raises(OperationError):
        dispatcher.assign_master(catalog, order.id)
    assert dispatcher.master_report(catalog) == []

def test_master_report(db):
    report = {r["name"]: r["load"] for r in dispatcher.master_report(db)}
    assert report == {"Иванов А. С.": 6.0, "Петров В. Н.": 4.0, "Сидоров К. Л.": 4.0, "Громов Е. Р.": 0.0}

def test_cancelled_order_frees_master(db):
    orders.cancel_order(db, 3)
    assert dispatcher.get_master_load(db, 2) == 0

def test_load_of_missing_master(db):
    with pytest.raises(NotFoundError):
        dispatcher.get_master_load(db, 99)

def test_find_candidates(db):
    assert [m.id for m in dispatcher.find_candidates(db, "Двигатель")] == [2, 3]
    assert dispatcher.find_candidates(db, "Шиномонтаж") == []
    with pytest.raises(ValidationError):
        dispatcher.find_candidates(db, "Покраска")
