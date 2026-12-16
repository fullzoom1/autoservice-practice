# тесты заявок: создание, состав, статусы, списание запчастей
import pytest

from modules import orders, dispatcher
from modules.errors import OperationError, NotFoundError, ValidationError


def order_with_grm(db, qty):
    order = orders.create_order(db, 2, 2, "Двигатель", "замена ремня ГРМ")
    orders.add_service(db, order.id, 3)
    orders.add_part(db, order.id, 3, qty)
    orders.send_to_approval(db, order.id)
    return order.id


def test_create_order_ok(catalog):
    order = orders.create_order(catalog, 1, 1, "ТО", "масло")
    assert order.status == "Новая" and order.master_id is None and order.total == 0

# Н1: машина другого клиента - отказ, заявка не создается
def test_n1_car_of_other_client(catalog):
    with pytest.raises(OperationError):
        orders.create_order(catalog, 1, 2, "ТО", "чужая машина")
    assert len(catalog.orders) == 0

def test_create_order_bad_data(catalog):
    with pytest.raises(NotFoundError):
        orders.create_order(catalog, 99, 1, "ТО", "x")
    with pytest.raises(NotFoundError):
        orders.create_order(catalog, 1, 99, "ТО", "x")
    with pytest.raises(ValidationError):
        orders.create_order(catalog, 1, 1, "Покраска", "x")
    with pytest.raises(ValidationError):
        orders.create_order(catalog, 1, 1, "ТО", "   ")

# Н2: состав после назначения мастера менять нельзя, суммы те же
def test_n2_cannot_change_after_assign(db):
    before = db.orders[2].total
    with pytest.raises(OperationError):
        orders.add_part(db, 2, 1, 1)
    with pytest.raises(OperationError):
        orders.remove_service(db, 2, 4)
    assert db.orders[2].total == before and len(db.orders[2].parts) == 0

# Н3: не хватает запчастей - отказ, ничего не списано, статус тот же
def test_n3_not_enough_parts_nothing_changes(db):
    order_id = order_with_grm(db, 5)
    with pytest.raises(OperationError) as error:
        orders.start_work(db, order_id)
    assert "не хватает" in str(error.value)
    order = db.orders[order_id]
    assert db.parts[3].stock == 3
    assert order.status == "Ожидает согласования" and order.parts_written_off is False
    order.check()

# К3: списание при переходе в работу и возврат при отмене
def test_k3_cancel_does_not_restore_used_parts(db):
    order_id = order_with_grm(db, 2)
    orders.start_work(db, order_id)
    assert db.parts[3].stock == 1
    assert db.orders[order_id].status == "В работе" and db.orders[order_id].parts_written_off
    orders.cancel_order(db, order_id)
    assert db.parts[3].stock == 1  # списанные детали не возвращаются автоматически
    assert db.orders[order_id].status == "Отменена" and not db.orders[order_id].parts_written_off

# Г3: запчастей ровно столько, сколько на складе
def test_g3_exact_stock(db):
    order_id = order_with_grm(db, 3)
    orders.start_work(db, order_id)
    assert db.parts[3].stock == 0

def test_cancel_before_work_does_not_touch_stock(db):
    order_id = order_with_grm(db, 2)
    orders.cancel_order(db, order_id)
    assert db.parts[3].stock == 3

def test_return_to_new_and_change(db):
    order_id = order_with_grm(db, 5)
    orders.return_to_new(db, order_id)
    order = db.orders[order_id]
    assert order.status == "Новая" and order.master_id is None
    orders.set_part_qty(db, order_id, 3, 2)
    # работы 2.5 ч * 1500 = 3750, запчасти 2 * 8900 = 17800
    assert db.orders[order_id].total == 3750 + 17800

def test_status_chain_to_issued(db):
    order_id = order_with_grm(db, 1)
    orders.start_work(db, order_id)
    orders.change_status(db, order_id, "Готова")
    orders.change_status(db, order_id, "Выдана")
    assert db.orders[order_id].status == "Выдана"
    db.orders[order_id].check()
    with pytest.raises(OperationError):
        orders.cancel_order(db, order_id)

def test_forbidden_status_moves(db):
    with pytest.raises(OperationError):
        orders.change_status(db, 1, "Выдана")
    with pytest.raises(OperationError):
        orders.change_status(db, 1, "Отменена")
    with pytest.raises(OperationError):
        orders.start_work(db, 1)
    with pytest.raises(OperationError):
        orders.return_to_new(db, 1)

def test_duplicate_lines(db):
    with pytest.raises(OperationError):
        orders.add_service(db, 1, 1)
    with pytest.raises(OperationError):
        orders.add_part(db, 1, 1, 2)

def test_remove_missing_lines(db):
    with pytest.raises(OperationError):
        orders.remove_service(db, 1, 5)
    with pytest.raises(OperationError):
        orders.remove_part(db, 1, 4)
    with pytest.raises(OperationError):
        orders.set_part_qty(db, 1, 4, 1)

def test_order_not_found(db):
    with pytest.raises(NotFoundError):
        orders.get_order(db, 999)
    with pytest.raises(NotFoundError):
        orders.start_work(db, 999)

def test_list_orders_filters(db):
    assert [o.id for o in orders.list_orders(db)] == [1, 2, 3, 4]
    assert [o.id for o in orders.list_orders(db, status="Новая")] == [1]
    assert [o.id for o in orders.list_orders(db, client_id=2)] == [2, 4]
    assert orders.list_orders(db, status="Выдана") == []
    with pytest.raises(ValidationError):
        orders.list_orders(db, status="Неизвестный")

# при ошибке внутри транзакции данные возвращаются как были
def test_transaction_rollback(db):
    stock = db.parts[1].stock
    part_ref = db.parts[1]
    order_ref = db.orders[1]
    with pytest.raises(RuntimeError):
        with db.transaction():
            db.parts[1].stock = 0
            db.orders[1].problem = "испорчено"
            raise RuntimeError("сбой")
    assert db.parts[1] is part_ref  # rollback не инвалидирует внешние ссылки
    assert db.orders[1] is order_ref
    assert part_ref.stock == stock
    assert order_ref.problem == "плановая замена масла"

def test_all_demo_orders_consistent(db):
    for order in db.orders.values():
        order.check()


# Г6: границы количества и часов в строке заявки
def test_g6_limits_of_lines(catalog):
    order = orders.create_order(catalog, 1, 1, "ТО", "масло")
    orders.add_part(catalog, order.id, 2, 1000)
    orders.add_service(catalog, order.id, 1, 100)
    with pytest.raises(ValidationError):
        orders.set_part_qty(catalog, order.id, 2, 1001)
    assert catalog.orders[order.id].parts[0].qty == 1000
    other = orders.create_order(catalog, 1, 1, "ТО", "еще")
    with pytest.raises(ValidationError):
        orders.add_part(catalog, other.id, 2, 10**9)
    with pytest.raises(ValidationError):
        orders.add_service(catalog, other.id, 1, 100.1)

# неправильный тип вместо id или списка не роняет программу
def test_wrong_types_give_app_errors(db):
    with pytest.raises(NotFoundError):
        db.get("orders", [1])
    with pytest.raises(NotFoundError):
        orders.add_service(db, 1, [1])
    with pytest.raises(NotFoundError):
        orders.get_order(db, None)


def test_assignment_requires_every_service_specialization(db):
    from modules import directories
    order = orders.create_order(db, 1, 1, "Двигатель", "комплексный ремонт")
    orders.add_service(db, order.id, 2)
    extra = directories.add_service(db, "Ремонт подвески", "Ходовая", 1)
    orders.add_service(db, order.id, extra.id)
    with pytest.raises(OperationError, match="всеми специализациями"):
        dispatcher.assign_master(db, order.id)
    assert order.status == "Новая" and order.master_id is None
