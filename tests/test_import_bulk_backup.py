import json
import pytest
from modules.db import Storage
from modules.import_export import preview_import, apply_import
from modules.backups import create_backup, list_backups, validate_backup, restore_backup
from modules.errors import AppError

def clients_payload(rows):
    return json.dumps({"entity":"clients","records":rows}).encode()

def test_import_valid_json():
    db=Storage(); p=preview_import(db,"clients.json",clients_payload([{"full_name":"Иванов Иван","phone":"+79991234567"}]))
    assert len(p["accepted"])==1 and not p["errors"]

def test_import_wrong_format():
    with pytest.raises(AppError): preview_import(Storage(),"clients.exe",b"bad")

def test_missing_required_fields():
    p=preview_import(Storage(),"clients.json",clients_payload([{"full_name":"Иванов"}]))
    assert len(p["errors"])==1 and "phone" in p["errors"][0]["reason"]

def test_repeat_import_detected():
    db=Storage(); raw=clients_payload([{"full_name":"Иванов Иван","phone":"+79991234567"}])
    p=preview_import(db,"clients.json",raw); apply_import(db,p)
    again=preview_import(db,"clients.json",raw)
    assert not again["accepted"] and "Дубликат" in again["errors"][0]["reason"]

def test_business_rule_invalid_phone_rejected():
    p=preview_import(Storage(),"clients.json",clients_payload([{"full_name":"Иванов Иван","phone":"123"}]))
    assert not p["accepted"] and p["errors"]

def test_apply_valid_import():
    db=Storage(); p=preview_import(db,"clients.json",clients_payload([{"full_name":"Петров Пётр","phone":"+79991234568"}]))
    assert apply_import(db,p)==1 and len(db.clients)==1

def test_bulk_invalid_status_rejected_by_domain():
    from demo_data import make_demo_data
    from modules import orders
    db=make_demo_data()
    item=next(iter(db.orders.values()))
    with pytest.raises(Exception): orders.change_status(db,item.id,"Секретный статус")

def test_non_admin_bulk_route_forbidden(tmp_path, monkeypatch):
    from app import create_app
    from modules import accounts
    auth_path = str(tmp_path / "accounts.sqlite3")
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", auth_path)
    app = create_app(Storage())
    app.config.update(TESTING=True)
    user = accounts.create_user(auth_path, "client_test", "StrongPass123",
                                "Тестовый клиент", "client", linked_id=1)
    before = dict(app.config["STORAGE"].orders)
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = user["id"]
    response = client.post("/orders/bulk", data={
        "order_ids": ["1"], "operation": "status", "value": "Готова"
    })
    assert response.status_code == 403
    assert app.config["STORAGE"].orders == before

def test_create_backup_and_list(tmp_path):
    db=Storage(); name=create_backup(db,str(tmp_path))
    assert name in list_backups(str(tmp_path))

def test_validate_and_restore_backup(tmp_path):
    db=Storage(); name=create_backup(db,str(tmp_path))
    assert validate_backup(str(tmp_path/name))
    restored=restore_backup(str(tmp_path/name),str(tmp_path),db)
    assert isinstance(restored,Storage)


def test_bulk_assignment_uses_specialization_and_load_rules():
    from demo_data import make_demo_data
    from modules.dispatcher import assign_specific_master
    db = make_demo_data()
    order = next(o for o in db.orders.values() if o.status == "Новая" and o.services and o.hours() > 0)
    required = {db.services[line.service_id].category for line in order.services}
    unsuitable = next((m for m in db.masters.values() if not required.issubset(set(m.skills))), None)
    if unsuitable is None:
        pytest.skip("В демонстрационных данных нет мастера без нужной специализации")
    before = (order.master_id, order.status)
    with pytest.raises(Exception):
        assign_specific_master(db, order.id, unsuitable.id)
    assert (order.master_id, order.status) == before


def test_backup_restore_rejects_broken_sqlite_user_link(tmp_path):
    from modules import accounts
    from modules.backups import validate_user_links
    auth_path = str(tmp_path / "accounts.sqlite3")
    accounts.ensure_admin(auth_path)
    accounts.create_user(auth_path, "linked_client", "StrongPass123",
                         "Связанный клиент", "client", linked_id=999)
    with pytest.raises(ValueError, match="Восстановление отменено"):
        validate_user_links(Storage(), auth_path)
