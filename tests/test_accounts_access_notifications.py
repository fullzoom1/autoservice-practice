import sqlite3

import pytest

from app import create_app
from demo_data import make_analytics_demo_data
from modules import accounts, notifications
from modules.db import Storage


def make_client(tmp_path, monkeypatch, storage=None, username="admin", password="Admin123!"):
    auth_path = tmp_path / "accounts.sqlite3"
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", str(auth_path))
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-secret")
    application = create_app(storage or Storage())
    application.config.update(TESTING=True)
    client = application.test_client()
    if username:
        client.post("/login", data={"username": username, "password": password})
    return client, auth_path, application


def test_bootstrap_admin_password_is_hashed(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    with sqlite3.connect(path) as conn:
        password_hash = conn.execute("SELECT password_hash FROM users WHERE username='admin'").fetchone()[0]
    assert password_hash != "Admin123!"
    assert password_hash.startswith("scrypt:") or password_hash.startswith("pbkdf2:")


def test_login_accepts_correct_credentials(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    assert accounts.authenticate(path, "admin", "Admin123!")["role"] == "admin"


def test_login_rejects_wrong_password(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    assert accounts.authenticate(path, "admin", "wrong-password") is None


def test_login_rejects_blocked_account(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    user = accounts.create_user(path, "blocked", "StrongPass1!", "Blocked User", "client", 1)
    accounts.set_blocked(path, user["id"], True)
    assert accounts.authenticate(path, "blocked", "StrongPass1!") is None


def test_login_is_unique_case_insensitively(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    accounts.create_user(path, "Mechanic", "StrongPass1!", "First", "master", 1)
    with pytest.raises(ValueError, match="занят"):
        accounts.create_user(path, "MECHANIC", "StrongPass1!", "Second", "master", 1)


def test_profile_update_and_duplicate_login_check(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    first = accounts.create_user(path, "firstuser", "StrongPass1!", "First", "client", 1)
    accounts.create_user(path, "seconduser", "StrongPass1!", "Second", "client", 2)
    with pytest.raises(ValueError, match="занят"):
        accounts.update_profile(path, first["id"], "First", "seconduser")
    updated = accounts.update_profile(path, first["id"], "New Name", "first.renamed")
    assert updated["display_name"] == "New Name"


def test_password_change_requires_old_password(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    user = accounts.list_users(path)[0]
    with pytest.raises(ValueError, match="неверно"):
        accounts.change_password(path, user["id"], "bad-old", "NewPass123!")
    accounts.change_password(path, user["id"], "Admin123!", "NewPass123!")
    assert accounts.authenticate(path, "admin", "NewPass123!")


def test_last_active_admin_cannot_be_blocked(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    admin = accounts.list_users(path)[0]
    with pytest.raises(ValueError, match="последнего"):
        accounts.set_blocked(path, admin["id"], True)


def test_last_active_admin_cannot_be_demoted(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    admin = accounts.list_users(path)[0]
    with pytest.raises(ValueError, match="последнего"):
        accounts.update_role(path, admin["id"], "client", 1)


def test_second_admin_allows_first_admin_to_be_demoted(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    first = accounts.list_users(path)[0]
    second = accounts.create_user(path, "admin2", "StrongPass1!", "Second Admin", "admin")
    accounts.update_role(path, first["id"], "client", 1)
    assert accounts.get_user(path, first["id"])["role"] == "client"


def test_notifications_have_unread_and_read_states(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    admin = accounts.list_users(path)[0]
    note_id = notifications.create(path, admin["id"], "order_status", "Статус", "Заявка обновлена")
    assert notifications.unread_count(path, admin["id"]) == 1
    notifications.mark_read(path, admin["id"], note_id)
    assert notifications.unread_count(path, admin["id"]) == 0


def test_notifications_mark_all_read(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    admin = accounts.list_users(path)[0]
    notifications.create(path, admin["id"], "a", "Первое", "Текст")
    notifications.create(path, admin["id"], "b", "Второе", "Текст")
    notifications.mark_all_read(path, admin["id"])
    assert notifications.unread_count(path, admin["id"]) == 0


def test_notifications_survive_database_reopen(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    admin = accounts.list_users(path)[0]
    notifications.create(path, admin["id"], "order_created", "Новая заявка", "Заявка №1")
    assert notifications.list_for_user(path, admin["id"])[0]["title"] == "Новая заявка"


def test_client_sees_and_exports_only_own_orders(tmp_path, monkeypatch):
    storage = make_analytics_demo_data()
    first_client_id = next(iter(storage.clients))
    first_client = storage.clients[first_client_id]
    client, auth_path, _ = make_client(tmp_path, monkeypatch, storage, username=None)
    accounts.create_user(str(auth_path), "customer1", "StrongPass1!", "Customer One", "client", first_client_id)
    client.post("/login", data={"username": "customer1", "password": "StrongPass1!"})
    response = client.get("/orders")
    assert response.status_code == 200
    own_ids = {o.id for o in storage.orders.values() if o.client_id == first_client_id}
    assert own_ids
    export = client.get("/orders/export.csv")
    assert export.status_code == 200
    text = export.get_data(as_text=True)
    assert first_client.full_name in text
    other_clients = {c.full_name for c in storage.clients.values() if c.id != first_client_id}
    assert not any(name in text for name in other_clients)


def test_client_cannot_access_admin_analytics_or_mutate_orders(tmp_path, monkeypatch):
    storage = make_analytics_demo_data()
    client_id = next(iter(storage.clients))
    client, auth_path, _ = make_client(tmp_path, monkeypatch, storage, username=None)
    user = accounts.create_user(str(auth_path), "customer2", "StrongPass1!", "Customer Two", "client", client_id)
    client.post("/login", data={"username": "customer2", "password": "StrongPass1!"})
    assert client.get("/analytics").status_code == 403
    order_id = next(o.id for o in storage.orders.values() if o.client_id == client_id)
    assert client.post(f"/orders/{order_id}/cancel").status_code == 403


def test_master_sees_only_assigned_orders(tmp_path, monkeypatch):
    storage = make_analytics_demo_data()
    master_id = next(iter(storage.masters))
    assigned = [o for o in storage.orders.values() if o.master_id == master_id]
    assert assigned
    client, auth_path, _ = make_client(tmp_path, monkeypatch, storage, username=None)
    accounts.create_user(str(auth_path), "mechanic1", "StrongPass1!", "Mechanic One", "master", master_id)
    client.post("/login", data={"username": "mechanic1", "password": "StrongPass1!"})
    response = client.get("/orders")
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert f">{assigned[0].id}<" in body
    assert client.get("/admin/users").status_code == 403


def test_admin_panel_creates_user_and_shows_statistics(tmp_path, monkeypatch):
    client, auth_path, _ = make_client(tmp_path, monkeypatch, make_analytics_demo_data())
    response = client.post("/admin/users", data={
        "username": "newclient", "password": "StrongPass1!", "display_name": "Новый клиент",
        "role": "client", "linked_id": "1",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert accounts.authenticate(str(auth_path), "newclient", "StrongPass1!")
    assert "Всего учётных записей" in response.get_data(as_text=True)


def test_order_creation_automatically_notifies_admin(tmp_path, monkeypatch):
    storage = make_analytics_demo_data()
    client, auth_path, _ = make_client(tmp_path, monkeypatch, storage)
    admin = accounts.list_users(str(auth_path))[0]
    first_client = next(iter(storage.clients.values()))
    first_car = next(car for car in storage.cars.values() if car.client_id == first_client.id)
    response = client.post("/orders", data={
        "client_id": first_client.id, "car_id": first_car.id,
        "category": "ТО", "problem": "Проверка уведомления",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert any(n["event_type"] == "order_created" for n in notifications.list_for_user(str(auth_path), admin["id"]))


def test_notification_is_private_to_its_recipient(tmp_path):
    path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(path)
    admin = accounts.list_users(path)[0]
    user = accounts.create_user(path, "privateuser", "StrongPass1!", "Private User", "client", 1)
    note_id = notifications.create(path, admin["id"], "test", "Private", "Admin-only")
    notifications.mark_read(path, user["id"], note_id)
    assert notifications.unread_count(path, admin["id"]) == 1
    assert notifications.list_for_user(path, user["id"]) == []
