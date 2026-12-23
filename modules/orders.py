# модуль 2: заявки (создание, состав, статусы)
from modules.errors import OperationError, ValidationError
from modules.models import Order, OrderService, OrderPart, STATUSES
from modules import estimate, dispatcher


def create_order(db, client_id, car_id, category, problem):
    client = db.get("clients", client_id)
    if client.is_archived:
        raise OperationError("нельзя создать заявку для архивного клиента")
    car = db.get("cars", car_id)
    if car.is_archived:
        raise OperationError("нельзя создать заявку для архивного автомобиля")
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
    if getattr(order, "is_archived", False):
        raise OperationError("архивную заявку нельзя изменять")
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


# ---------- статусы ----------

# проверка, что переход разрешен схемой статусов
def _check_move(order, new_status):
    if getattr(order, "is_archived", False):
        raise OperationError("для архивной заявки нельзя менять статус")
    if not order.can_move_to(new_status):
        raise OperationError(f"из статуса '{order.status}' нельзя перейти в '{new_status}'")

# новая -> ожидает согласования (мастер подбирается автоматически)
def send_to_approval(db, order_id):
    return dispatcher.assign_master(db, order_id)

# ожидает согласования -> новая (чтобы поменять состав), мастер снимается
def return_to_new(db, order_id):
    order = db.get("orders", order_id)
    _check_move(order, "Новая")
    order.master_id = None
    order.status = "Новая"
    order.note = ""
    return order

# ожидает согласования -> в работе, запчасти списываются со склада
def start_work(db, order_id):
    order = db.get("orders", order_id)
    _check_move(order, "В работе")
    # сначала проверяем все остатки, чтобы ничего не списать наполовину
    shortage = estimate.find_shortage(db, order_id)
    if shortage:
        text = ", ".join(f"{s['name']} (нужно {s['need']}, есть {s['have']})" for s in shortage)
        raise OperationError(f"не хватает: {text}")
    with db.transaction():
        for line in order.parts:
            db.get("parts", line.part_id).take(line.qty)
        order.status = "В работе"
        order.parts_written_off = True
    return db.get("orders", order_id)

# отмена: списанные в работу запчасти автоматически не возвращаем — они могли быть установлены или израсходованы
def cancel_order(db, order_id):
    order = db.get("orders", order_id)
    _check_move(order, "Отменена")
    with db.transaction():
        # Если заявка уже была в работе, склад не пополняем автоматически:
        # факт установки/расхода деталей нельзя достоверно определить по заявке.
        # Неиспользованные детали оформляются отдельным приходом через restock_part.
        if order.parts_written_off:
            order.note = "Отменена после начала работ; списанные запчасти не возвращены автоматически"
            order.parts_written_off = False
        order.status = "Отменена"
    return db.get("orders", order_id)

# только "готова" и "выдана", остальные переходы делают свои функции
def change_status(db, order_id, new_status):
    if new_status not in ("Готова", "Выдана"):
        raise OperationError("этим способом можно поставить только 'Готова' или 'Выдана'")
    order = db.get("orders", order_id)
    _check_move(order, new_status)
    order.status = new_status
    return order
