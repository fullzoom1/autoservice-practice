from modules import analytics, audit, search
from modules.db import Storage
from demo_data import make_analytics_demo_data


def test_search_supports_multi_field_query_and_combined_filters():
    db = make_analytics_demo_data()
    all_orders = search.search_orders(db)
    assert len(all_orders) == 36

    first = all_orders[0]
    client = db.clients[first.client_id]
    matches = search.search_orders(db, q=client.full_name, client_id=str(client.id),
                                   category=first.category, sort_by="id", direction="asc")
    assert matches
    assert all(o.client_id == client.id and o.category == first.category for o in matches)

    by_phone = search.search_orders(db, q=client.phone)
    assert by_phone
    by_problem = search.search_orders(db, q="демонстрационная запись")
    assert len(by_problem) == 36


def test_search_sorting_empty_results_and_invalid_filters():
    db = make_analytics_demo_data()
    asc = search.search_orders(db, sort_by="total", direction="asc")
    desc = search.search_orders(db, sort_by="total", direction="desc")
    assert len(asc) == len(desc) == 36
    assert asc[0].total <= asc[-1].total
    assert desc[0].total >= desc[-1].total
    assert search.search_orders(db, q="строка которой нет") == []
    assert search.search_orders(db, status="Отменена", category="Шиномонтаж") == []
    import pytest
    from modules.errors import ValidationError
    with pytest.raises(ValidationError):
        search.search_orders(db, min_total="NaN")


def test_analytics_calculates_metrics_and_groupings_from_storage():
    db = make_analytics_demo_data()
    report = analytics.build_report(db)
    assert report["total_orders"] == 36
    assert report["issued_orders"] > 0
    assert report["work_hours"] > 0
    assert report["stock_value"] > 0
    assert sum(row["orders"] for row in report["categories"]) == 36
    assert sum(row["count"] for row in report["statuses"]) == 36
    assert report["popular_services"]
    assert report["masters"]


def test_analytics_rejects_reversed_and_invalid_date_ranges():
    import pytest
    from modules.errors import ValidationError
    db = make_analytics_demo_data()
    with pytest.raises(ValueError, match="Начальная дата"):
        analytics.build_report(db, "2026-12-31", "2026-01-01")
    with pytest.raises(ValueError, match="Некорректная дата"):
        analytics.build_report(db, "not-a-date", "2026-12-31")


def test_audit_log_survives_storage_restart(tmp_path):
    db = Storage()
    audit.record(db, "update", "order", 42, before={"status": "Новая"},
                 after={"status": "В работе"}, user="operator")
    path = tmp_path / "autoservice.json"
    db.save(str(path))
    loaded = Storage.load(str(path))
    events = audit.list_events(loaded, action="update", entity="order", query="operator")
    assert len(events) == 1
    assert events[0]["entity_id"] == "42"
    assert events[0]["before"]["status"] == "Новая"
    assert events[0]["after"]["status"] == "В работе"


def test_flask_analytics_audit_and_csv_exports(tmp_path, monkeypatch):
    import app as app_module
    from app import create_app

    monkeypatch.setattr(app_module.config, "DATA_FILE", str(tmp_path / "autoservice.json"))
    monkeypatch.setenv("AUTOSERVICE_AUTH_DB", str(tmp_path / "accounts.sqlite3"))
    db = make_analytics_demo_data()
    audit.record(db, "create", "order", 999)
    application = create_app(db)
    application.config.update(TESTING=True)
    client = application.test_client()
    client.post("/login", data={"username": "admin", "password": "Admin123!"})

    assert client.get("/analytics").status_code == 200
    assert client.get("/audit").status_code == 200
    orders_csv = client.get("/orders/export.csv")
    assert orders_csv.status_code == 200
    assert "Номер заявки".encode("utf-8") in orders_csv.data
    analytics_csv = client.get("/analytics/export.csv")
    assert analytics_csv.status_code == 200
    assert "Выручка".encode("utf-8") in analytics_csv.data
    filtered = client.get("/orders/export.csv?category=Двигатель&status=Новая")
    assert filtered.status_code == 200
