# модуль 1: справочники (клиенты, машины, мастера, услуги, запчасти)
from modules.errors import OperationError, ValidationError
from modules.models import Client, Car, Master, Service, Part, need_category


def add_client(db, full_name, phone):
    new = Client(0, full_name, phone)
    # телефон не должен повторяться
    for client in db.clients.values():
        if client.phone == new.phone:
            raise OperationError(f"клиент с телефоном {new.phone} уже есть")
    # id выдаем только когда все проверки прошли
    new.id = db.next_id("clients")
    db.clients[new.id] = new
    return new

def get_client(db, client_id):
    return db.get("clients", client_id)

# поиск по части фио или по телефону
def find_clients(db, text):
    if not isinstance(text, str) or not text.strip():
        raise ValidationError("поиск: нужен непустой текст")
    text = text.strip().lower()
    digits = "".join(ch for ch in text if ch.isdigit())
    found = []
    for client in db.clients.values():
        by_name = text in client.full_name.lower()
        by_phone = digits != "" and digits in client.phone
        if by_name or by_phone:
            found.append(client)
    return found

def add_car(db, client_id, brand, model, plate):
    db.get("clients", client_id)
    new = Car(0, client_id, brand, model, plate)
    for car in db.cars.values():
        if car.plate == new.plate:
            raise OperationError(f"машина с номером {new.plate} уже есть")
    # id выдаем только когда все проверки прошли
    new.id = db.next_id("cars")
    db.cars[new.id] = new
    return new

def get_cars_of_client(db, client_id):
    db.get("clients", client_id)
    return [car for car in db.cars.values() if car.client_id == client_id]

def add_master(db, full_name, skills, max_load=16):
    new = Master(0, full_name, skills, max_load)
    # id выдаем только когда все проверки прошли
    new.id = db.next_id("masters")
    db.masters[new.id] = new
    return new

def add_master_skill(db, master_id, category):
    master = db.get("masters", master_id)
    need_category(category, "специализация")
    if master.has_skill(category):
        raise OperationError(f"у мастера {master.full_name} уже есть специализация {category}")
    master.add_skill(category)
    return master

def add_service(db, name, category, norm_hours, hour_rate=1500):
    new = Service(0, name, category, norm_hours, hour_rate)
    for service in db.services.values():
        if service.name.lower() == new.name.lower():
            raise OperationError(f"услуга '{new.name}' уже есть")
    # id выдаем только когда все проверки прошли
    new.id = db.next_id("services")
    db.services[new.id] = new
    return new

def add_part(db, name, price, stock=0):
    new = Part(0, name, price, stock)
    for part in db.parts.values():
        if part.name.lower() == new.name.lower():
            raise OperationError(f"запчасть '{new.name}' уже есть")
    # id выдаем только когда все проверки прошли
    new.id = db.next_id("parts")
    db.parts[new.id] = new
    return new

def find_parts(db, text):
    if not isinstance(text, str) or not text.strip():
        raise ValidationError("поиск: нужен непустой текст")
    text = text.strip().lower()
    return [p for p in db.parts.values() if text in p.name.lower()]

# пополнить склад
def restock_part(db, part_id, qty):
    part = db.get("parts", part_id)
    part.put_back(qty)
    return part
