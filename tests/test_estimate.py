# тесты алгоритма 1: смета
import pytest

from modules import orders, estimate
from modules.errors import OperationError, NotFoundError, ValidationError


def new_order(catalog):
    return orders.create_order(catalog, 1, 1, "ТО", "замена масла")


# К1: обычная заявка: работы 750, запчасти 2850, итого 3600
def test_k1_estimate_basic(catalog):
    order = new_order(catalog)
    orders.add_service(catalog, order.id, 1)
    orders.add_part(catalog, order.id, 1, 1)
    orders.add_part(catalog, order.id, 2, 4)
    assert estimate.get_estimate(catalog, order.id) == {"work": 750.0, "parts": 2850.0, "total": 3600.0}

# К2: убрали масло - смета обновилась сама
def test_k2_estimate_after_remove(catalog):
    order = new_order(catalog)
    orders.add_service(catalog, order.id, 1)
    orders.add_part(catalog, order.id, 1, 1)
    orders.add_part(catalog, order.id, 2, 4)
    orders.remove_part(catalog, order.id, 2)
    assert estimate.get_estimate(catalog, order.id) == {"work": 750.0, "parts": 450.0, "total": 1200.0}

# Г1: пустая заявка - все суммы 0
def test_g1_empty_order_estimate(catalog):
    order = new_order(catalog)
    result = estimate.recalc_estimate(catalog, order.id)
    assert result == {"work": 0.0, "parts": 0.0, "total": 0.0}
    assert order.hours() == 0

# Г2: минимальные часы 0.1 и количество 1
def test_g2_minimal_values(catalog):
    order = new_order(catalog)
    orders.add_service(catalog, order.id, 1, 0.1)
    orders.add_part(catalog, order.id, 1, 1)
    assert estimate.get_estimate(catalog, order.id)["total"] == 600.0

def test_set_part_qty_recalculates(catalog):
    order = new_order(catalog)
    orders.add_part(catalog, order.id, 2, 4)
    orders.set_part_qty(catalog, order.id, 2, 10)
    assert estimate.get_estimate(catalog, order.id)["parts"] == 6000.0

# смену цены в справочнике старая заявка не замечает (цена запомнена в строке)
def test_price_snapshot(catalog):
    order = new_order(catalog)
    orders.add_part(catalog, order.id, 2, 4)
    catalog.parts[2].price = 1000
    assert estimate.get_estimate(catalog, order.id)["parts"] == 2400.0

# Н: у заявки не в статусе "Новая" смету пересчитывать нельзя
def test_n_recalc_not_new(db):
    with pytest.raises(OperationError):
        estimate.recalc_estimate(db, 2)

def test_recalc_order_not_found(db):
    with pytest.raises(NotFoundError):
        estimate.recalc_estimate(db, 999)

def test_find_shortage(db):
    order = orders.create_order(db, 1, 1, "Двигатель", "грм")
    orders.add_part(db, order.id, 3, 5)
    assert estimate.find_shortage(db, order.id) == [{"name": "Комплект ГРМ", "need": 5, "have": 3}]

def test_find_shortage_empty(db):
    assert estimate.find_shortage(db, 1) == []

# Н: плохие данные не меняют смету
def test_bad_values_do_not_change_estimate(catalog):
    order = new_order(catalog)
    orders.add_part(catalog, order.id, 2, 4)
    for bad_qty in (0, -1, 1.5, "2", None):
        with pytest.raises(ValidationError):
            orders.add_part(catalog, order.id, 1, bad_qty)
    assert estimate.get_estimate(catalog, order.id)["total"] == 2400.0
    assert len(catalog.orders[order.id].parts) == 1
