# тесты справочников и моделей
import pytest

from modules import directories
from modules.db import Storage
from modules.errors import OperationError, NotFoundError, ValidationError
from modules.models import Client, Car, Master, Service, Part


def test_add_client_and_find(catalog):
    client = directories.add_client(catalog, "Орлов Д. С.", "8 (912) 555-11-22")
    assert client.id == 3 and client.phone == "89125551122"
    assert [c.id for c in directories.find_clients(catalog, "орлов")] == [3]
    assert [c.id for c in directories.find_clients(catalog, "000-01")] == [1]
    assert directories.find_clients(catalog, "никого нет") == []

def test_client_duplicate_phone_does_not_burn_id(catalog):
    with pytest.raises(OperationError):
        directories.add_client(catalog, "Двойник", "+79120000001")
    assert directories.add_client(catalog, "Новый", "+79120000009").id == 3

def test_bad_client_data(catalog):
    for name, phone in [("", "+79120000003"), ("   ", "+79120000003"), ("Имя", "123"), ("Имя", "abc"), ("Имя", None), (None, "+79120000003")]:
        with pytest.raises(ValidationError):
            directories.add_client(catalog, name, phone)
    with pytest.raises(ValidationError):
        directories.find_clients(catalog, "  ")

def test_cars(catalog):
    car = directories.add_car(catalog, 1, "Ford", "Focus", "м 654 ав 43")
    assert car.plate == "М654АВ43"
    assert [c.id for c in directories.get_cars_of_client(catalog, 1)] == [1, 3]
    with pytest.raises(NotFoundError):
        directories.add_car(catalog, 99, "Ford", "Focus", "М111АА43")
    with pytest.raises(OperationError):
        directories.add_car(catalog, 1, "Ford", "Focus", "А123ВС43")
    with pytest.raises(ValidationError):
        directories.add_car(catalog, 1, "Ford", "Focus", "!!")
    with pytest.raises(NotFoundError):
        directories.get_cars_of_client(catalog, 99)

def test_masters_and_skills(catalog):
    master = directories.add_master(catalog, "Новиков", ["ТО", "ТО"], 10)
    assert master.skills == ["ТО"] and master.max_load == 10
    directories.add_master_skill(catalog, master.id, "Кузов")
    assert master.has_skill("Кузов")
    with pytest.raises(OperationError):
        directories.add_master_skill(catalog, master.id, "Кузов")
    with pytest.raises(ValidationError):
        directories.add_master_skill(catalog, master.id, "Покраска")
    with pytest.raises(NotFoundError):
        directories.add_master_skill(catalog, 99, "ТО")

def test_bad_master(catalog):
    with pytest.raises(ValidationError):
        directories.add_master(catalog, "Х", ["ТО"], 0)
    with pytest.raises(ValidationError):
        directories.add_master(catalog, "Х", ["Покраска"])
    with pytest.raises(ValidationError):
        directories.add_master(catalog, "", [])

def test_services_and_parts(catalog):
    service = directories.add_service(catalog, "Развал-схождение", "Ходовая", 1.5, 2000)
    assert service.hour_rate == 2000
    with pytest.raises(OperationError):
        directories.add_service(catalog, "развал-схождение", "Ходовая", 1)
    for args in [("Х", "Ходовая", 0), ("Х", "Ходовая", -1), ("Х", "Ходовая", "1"), ("Х", "Покраска", 1), ("Х", "Ходовая", 1, -5)]:
        with pytest.raises(ValidationError):
            directories.add_service(catalog, *args)
    part = directories.add_part(catalog, "Свеча", 300)
    assert part.stock == 0
    with pytest.raises(OperationError):
        directories.add_part(catalog, "свеча", 300)
    for args in [("Х", -1), ("Х", 10, -1), ("Х", 10, 1.5), ("Х", True)]:
        with pytest.raises(ValidationError):
            directories.add_part(catalog, *args)

def test_find_and_restock_parts(catalog):
    assert [p.id for p in directories.find_parts(catalog, "масл")] == [1, 2]
    assert directories.find_parts(catalog, "нет такой") == []
    directories.restock_part(catalog, 3, 2)
    assert catalog.parts[3].stock == 5
    with pytest.raises(ValidationError):
        directories.restock_part(catalog, 3, 0)
    with pytest.raises(NotFoundError):
        directories.restock_part(catalog, 99, 1)

def test_part_take_limits(catalog):
    part = catalog.parts[3]
    part.take(3)
    assert part.stock == 0
    with pytest.raises(ValidationError):
        part.take(1)

def test_save_and_load(db, tmp_path):
    path = str(tmp_path / "data" / "test.json")
    db.save(path)
    loaded = Storage.load(path)
    assert len(loaded.orders) == len(db.orders)
    assert loaded.orders[2].services[0].hours == 6
    assert loaded.masters[2].skills == ["ТО", "Двигатель"]
    assert loaded.next_id("orders") == 5
    for order in loaded.orders.values():
        order.check()


def test_master_skills_wrong_types(catalog):
    assert directories.add_master(catalog, "Без навыков", None).skills == []
    with pytest.raises(ValidationError):
        directories.add_master(catalog, "Х", "ТО")
    with pytest.raises(ValidationError):
        directories.add_master(catalog, "Х", 5)


def test_client_and_car_update_archive_and_integrity(catalog):
    client = directories.add_client(catalog, "Тестовый клиент", "+79990001122")
    car = directories.add_car(catalog, client.id, "Kia", "Rio", "А777АА777")
    assert directories.find_clients(catalog, "Тестовый") == [client]
    directories.update_client(catalog, client.id, full_name="Иванов Иван")
    directories.update_car(catalog, car.id, model="Rio X")
    assert directories.get_client(catalog, client.id).full_name == "Иванов Иван"
    assert directories.list_cars(catalog, client.id)[0].model == "Rio X"
    directories.archive_car(catalog, car.id)
    assert directories.list_cars(catalog, client.id) == []
    directories.archive_client(catalog, client.id)
    assert client not in directories.list_clients(catalog)
    assert directories.list_clients(catalog, include_archived=True)[-1].is_archived


def test_archive_rejects_referenced_entities(db):
    from modules.errors import OperationError
    with pytest.raises(OperationError, match="активные автомобили"):
        directories.archive_client(db, 1)
    with pytest.raises(OperationError, match="история заявок"):
        directories.archive_car(db, 1)
