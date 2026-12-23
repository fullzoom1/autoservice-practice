import pytest
from modules.db import Storage
from modules.models import Client, Car, Order, OrderService
from modules.order_archive import archive_order, restore_order, list_archived_orders
from modules.errors import OperationError


def sample_storage(status="Выдана"):
    db = Storage()
    db.clients[1] = Client(1, "Иванов Иван", "+79991234567")
    db.cars[1] = Car(1, 1, "Lada", "Vesta", "А123ВС777")
    db.services[1] = __import__("modules.models", fromlist=["Service"]).Service(1, "ТО", "ТО", 1.0)
    order = Order(1, 1, 1, "ТО", "Плановое обслуживание", status=status)
    if status != "Новая":
        order.master_id = 1
        db.masters[1] = __import__("modules.models", fromlist=["Master"]).Master(1, "Петров Пётр", ["ТО"])
        order.services.append(OrderService(1, "ТО", 1.0, db.services[1].hour_rate))
    db.orders[1] = order
    db.counters["orders"] = 1
    return db


def test_archive_completed_order_and_store_timestamp():
    db = sample_storage()
    order = archive_order(db, 1)
    assert order.is_archived is True
    assert order.archived_at
    assert [x.id for x in list_archived_orders(db)] == [1]


def test_restore_archived_order():
    db = sample_storage()
    archive_order(db, 1)
    order = restore_order(db, 1)
    assert not order.is_archived
    assert order.archived_at == ""


def test_cannot_archive_active_order():
    db = sample_storage("В работе")
    with pytest.raises(OperationError, match="только выданные или отменённые"):
        archive_order(db, 1)
    assert not db.orders[1].is_archived


def test_repeated_archive_is_rejected():
    db = sample_storage()
    archive_order(db, 1)
    with pytest.raises(OperationError, match="уже находится"):
        archive_order(db, 1)


def test_restore_rejects_missing_related_car():
    db = sample_storage()
    archive_order(db, 1)
    del db.cars[1]
    with pytest.raises(OperationError, match="автомобиль заявки отсутствует"):
        restore_order(db, 1)
    assert db.orders[1].is_archived


def test_archive_state_persists_after_restart(tmp_path):
    db = sample_storage()
    archive_order(db, 1)
    path = tmp_path / "storage.json"
    db.save(str(path))
    loaded = Storage.load(str(path))
    assert loaded.orders[1].is_archived
    assert loaded.orders[1].archived_at == db.orders[1].archived_at


def test_archive_keeps_order_service_history():
    db = sample_storage()
    before = [(x.service_id, x.name, x.hours, str(x.rate)) for x in db.orders[1].services]
    archive_order(db, 1)
    after = [(x.service_id, x.name, x.hours, str(x.rate)) for x in db.orders[1].services]
    assert after == before


def test_non_admin_cannot_archive_order(tmp_path, monkeypatch):
    from app import create_app
    from modules import accounts
    auth_path = str(tmp_path / "accounts.sqlite3")
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", auth_path)
    db = sample_storage()
    app = create_app(db)
    app.config.update(TESTING=True)
    user = accounts.create_user(auth_path, "archive_client", "StrongPass123",
                                "Клиент", "client", linked_id=1)
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = user["id"]
    response = client.post("/orders/1/archive")
    assert response.status_code == 403
    assert not db.orders[1].is_archived


def test_archived_order_cannot_be_changed():
    from modules import orders
    db = sample_storage()
    archive_order(db, 1)
    with pytest.raises(OperationError, match="архивную заявку"):
        orders.change_status(db, 1, "Готова")
    assert db.orders[1].status == "Выдана"
