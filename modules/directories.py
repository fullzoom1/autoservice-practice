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
def find_clients(db, text, include_archived=False):
    if not isinstance(text, str) or not text.strip():
        raise ValidationError("поиск: нужен непустой текст")
    text = text.strip().lower()
    digits = "".join(ch for ch in text if ch.isdigit())
    found = []
    for client in db.clients.values():
        if client.is_archived and not include_archived:
            continue
        by_name = text in client.full_name.lower()
        by_phone = digits != "" and digits in client.phone
        if by_name or by_phone:
            found.append(client)
    return found

def add_car(db, client_id, brand, model, plate):
    client = db.get("clients", client_id)
    if client.is_archived:
        raise OperationError("нельзя добавить автомобиль архивному клиенту")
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
    return [car for car in db.cars.values() if car.client_id == client_id and not car.is_archived]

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


# CRUD и мягкое архивирование клиентов и автомобилей.
def list_clients(db, include_archived=False):
    return sorted((c for c in db.clients.values() if include_archived or not c.is_archived), key=lambda c: c.id)


def update_client(db, client_id, full_name=None, phone=None):
    current = db.get("clients", client_id)
    updated = Client(current.id, full_name if full_name is not None else current.full_name,
                     phone if phone is not None else current.phone, current.is_archived)
    for other in db.clients.values():
        if other.id != client_id and not other.is_archived and other.phone == updated.phone:
            raise OperationError(f"клиент с телефоном {updated.phone} уже есть")
    current.full_name, current.phone = updated.full_name, updated.phone
    return current


def archive_client(db, client_id):
    client = db.get("clients", client_id)
    if any(car.client_id == client_id and not car.is_archived for car in db.cars.values()):
        raise OperationError("нельзя архивировать клиента: у него есть активные автомобили")
    if any(order.client_id == client_id for order in db.orders.values()):
        raise OperationError("нельзя архивировать клиента: есть история заявок")
    client.is_archived = True
    return client


def list_cars(db, client_id=None, include_archived=False):
    if client_id is not None:
        db.get("clients", client_id)
    return sorted((car for car in db.cars.values()
                   if (client_id is None or car.client_id == client_id)
                   and (include_archived or not car.is_archived)), key=lambda car: car.id)


def update_car(db, car_id, brand=None, model=None, plate=None):
    current = db.get("cars", car_id)
    updated = Car(current.id, current.client_id, brand if brand is not None else current.brand,
                  model if model is not None else current.model, plate if plate is not None else current.plate,
                  current.is_archived)
    for other in db.cars.values():
        if other.id != car_id and not other.is_archived and other.plate == updated.plate:
            raise OperationError(f"машина с номером {updated.plate} уже есть")
    current.brand, current.model, current.plate = updated.brand, updated.model, updated.plate
    return current


def archive_car(db, car_id):
    car = db.get("cars", car_id)
    if any(order.car_id == car_id for order in db.orders.values()):
        raise OperationError("нельзя архивировать автомобиль: есть история заявок")
    car.is_archived = True
    return car
