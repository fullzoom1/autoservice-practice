import pytest

from app import create_app
from modules.db import Storage
from modules import directories


def test_flask_empty_state_and_navigation(tmp_path, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module.config, "DATA_FILE", str(tmp_path / "autoservice.json"))
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", str(tmp_path / "accounts.sqlite3"))
    application = create_app(Storage())
    application.config.update(TESTING=True)
    client = application.test_client()
    client.post("/login", data={"username": "admin", "password": "Admin123!"})

    response = client.get("/orders")
    assert response.status_code == 200
    assert "По заданным условиям ничего не найдено" in response.get_data(as_text=True)
    assert client.get("/masters").status_code == 200


def test_flask_end_to_end_create_assign_start_and_persist(tmp_path, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module.config, "DATA_FILE", str(tmp_path / "autoservice.json"))
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", str(tmp_path / "accounts.sqlite3"))
    db = Storage()
    customer = directories.add_client(db, "Иванов Иван", "+79991234567")
    car = directories.add_car(db, customer.id, "Lada", "Vesta", "А123ВС777")
    directories.add_master(db, "Мастер Петров", ["Двигатель"])
    service = directories.add_service(db, "Диагностика двигателя", "Двигатель", 1.25, 1500)

    application = create_app(db)
    application.config.update(TESTING=True)
    client = application.test_client()
    client.post("/login", data={"username": "admin", "password": "Admin123!"})

    response = client.post("/orders", data={
        "client_id": customer.id, "car_id": car.id, "category": "Двигатель",
        "problem": "Не запускается", "service_id": service.id,
    }, follow_redirects=True)
    assert response.status_code == 200
    assert "создана" in response.get_data(as_text=True)

    client.post("/orders/1/assign", follow_redirects=True)
    client.post("/orders/1/start", follow_redirects=True)
    assert db.orders[1].status == "В работе"

    from modules.db import Storage as StorageClass
    loaded = StorageClass.load(str(tmp_path / "autoservice.json"))
    assert loaded.orders[1].status == "В работе"
    assert loaded.orders[1].services[0].hours == 1.25


def test_invalid_service_rolls_back_order_creation(tmp_path, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module.config, "DATA_FILE", str(tmp_path / "autoservice.json"))
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", str(tmp_path / "accounts.sqlite3"))
    db = Storage()
    customer = directories.add_client(db, "Иванов Иван", "+79991234567")
    car = directories.add_car(db, customer.id, "Lada", "Vesta", "А123ВС777")
    application = create_app(db)
    application.config.update(TESTING=True)
    client = application.test_client()
    client.post("/login", data={"username": "admin", "password": "Admin123!"})

    response = client.post("/orders", data={
        "client_id": customer.id, "car_id": car.id, "category": "ТО",
        "problem": "Проверка отката", "service_id": "99999",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert "не найден" in response.get_data(as_text=True)
    assert db.orders == {}
    assert db.counters["orders"] == 0


def test_admin_can_complete_order_lifecycle_from_ui(tmp_path, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module.config, "DATA_FILE", str(tmp_path / "autoservice.json"))
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", str(tmp_path / "accounts.sqlite3"))
    db = Storage()
    customer = directories.add_client(db, "Иванов Иван", "+79991234567")
    car = directories.add_car(db, customer.id, "Lada", "Vesta", "А123ВС777")
    directories.add_master(db, "Мастер Петров", ["ТО"])
    directories.add_service(db, "Диагностика", "ТО", 1, 1500)
    application = create_app(db)
    application.config.update(TESTING=True)
    client = application.test_client()
    client.post("/login", data={"username": "admin", "password": "Admin123!"})
    client.post("/orders", data={"client_id": customer.id, "car_id": car.id,
                                 "category": "ТО", "problem": "Проверка цикла", "service_id": "1"})
    client.post("/orders/1/assign")
    client.post("/orders/1/start")
    ready = client.post("/orders/1/status", data={"status": "Готова"}, follow_redirects=True)
    assert ready.status_code == 200
    assert db.orders[1].status == "Готова"
    issued = client.post("/orders/1/status", data={"status": "Выдана"}, follow_redirects=True)
    assert issued.status_code == 200
    assert db.orders[1].status == "Выдана"


def test_flask_duplicate_client_shows_validation_message(tmp_path, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module.config, "DATA_FILE", str(tmp_path / "autoservice.json"))
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", str(tmp_path / "accounts.sqlite3"))
    db = Storage()
    directories.add_client(db, "Иванов Иван", "+79991234567")
    application = create_app(db)
    application.config.update(TESTING=True)
    client = application.test_client()
    client.post("/login", data={"username": "admin", "password": "Admin123!"})

    response = client.post("/clients", data={
        "full_name": "Другой Иван", "phone": "+79991234567",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert "уже есть" in response.get_data(as_text=True)
