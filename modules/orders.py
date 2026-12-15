# модуль 2: заявки (создание, состав, статусы)
from modules.errors import OperationError, ValidationError
from modules.models import Order, OrderService, OrderPart, STATUSES
from modules import estimate


def create_order(db, client_id, car_id, category, problem):
    db.get("clients", client_id)
    car = db.get("cars", car_id)
    # машина должна принадлежать этому клиенту
    if car.client_id != client_id:
        raise OperationError("автомобиль не принадлежит клиенту")
    new = Order(0, client_id, car_id, category, problem)
    new.id = db.next_id("orders")
    db.orders[new.id] = new
    return new

def get_order(db, order_id):
    return db.get("orders", order_id)

# список заявок, можно отфильтровать по статусу и по клиенту
def list_orders(db, status=None, client_id=None):
    if status is not None and status not in STATUSES:
        raise ValidationError(f"статус '{status}' неизвестен")
    result = []
    for order in db.orders.values():
        if status is not None and order.status != status:
            continue
        if client_id is not None and order.client_id != client_id:
            continue
        result.append(order)
    return sorted(result, key=lambda o: o.id)

# состав можно менять только у новой заявки
def _need_editable(order):
    if not order.is_editable():
        raise OperationError(f"состав можно менять только у новой заявки, а тут '{order.status}'")

# добавить услугу, часы можно задать свои (по умолчанию нормо-часы услуги)
def add_service(db, order_id, service_id, hours=None):
    order = db.get("orders", order_id)
    _need_editable(order)
    service = db.get("services", service_id)
    for line in order.services:
        if line.service_id == service_id:
            raise OperationError(f"услуга '{service.name}' уже есть в заявке")
    if hours is None:
        hours = service.norm_hours
    with db.transaction():
        order.services.append(OrderService(service.id, service.name, hours, service.hour_rate))
        estimate.recalc_estimate(db, order_id)
    return db.get("orders", order_id)

def add_part(db, order_id, part_id, qty):
    order = db.get("orders", order_id)
    _need_editable(order)
    part = db.get("parts", part_id)
    for line in order.parts:
        if line.part_id == part_id:
            raise OperationError(f"запчасть '{part.name}' уже есть в заявке, поменяйте количество")
    with db.transaction():
        order.parts.append(OrderPart(part.id, part.name, qty, part.price))
        estimate.recalc_estimate(db, order_id)
    return db.get("orders", order_id)

def set_part_qty(db, order_id, part_id, qty):
    order = db.get("orders", order_id)
    _need_editable(order)
    for line in order.parts:
        if line.part_id == part_id:
            with db.transaction():
                line.qty = qty
                # проверяем новое количество тем же конструктором
                OrderPart(line.part_id, line.name, line.qty, line.price)
                estimate.recalc_estimate(db, order_id)
            return db.get("orders", order_id)
    raise OperationError("такой запчасти нет в заявке")

def remove_service(db, order_id, service_id):
    order = db.get("orders", order_id)
    _need_editable(order)
    for line in order.services:
        if line.service_id == service_id:
            with db.transaction():
                order.services.remove(line)
                estimate.recalc_estimate(db, order_id)
            return db.get("orders", order_id)
    raise OperationError("такой услуги нет в заявке")

def remove_part(db, order_id, part_id):
    order = db.get("orders", order_id)
    _need_editable(order)
    for line in order.parts:
        if line.part_id == part_id:
            with db.transaction():
                order.parts.remove(line)
                estimate.recalc_estimate(db, order_id)
            return db.get("orders", order_id)
    raise OperationError("такой запчасти нет в заявке")
