"""Архивирование заявок без физического удаления."""
from datetime import datetime, timezone
from modules.errors import OperationError


def archive_order(db, order_id):
    order = db.get("orders", int(order_id))
    if order.is_archived:
        raise OperationError("заявка уже находится в архиве")
    if order.status not in ("Выдана", "Отменена"):
        raise OperationError("можно архивировать только выданные или отменённые заявки")
    # Исторические строки услуг/запчастей и связи сохраняются без изменений.
    order.is_archived = True
    order.archived_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return order


def restore_order(db, order_id):
    order = db.get("orders", int(order_id))
    if not order.is_archived:
        raise OperationError("заявка не находится в архиве")
    if order.client_id not in db.clients:
        raise OperationError("нельзя восстановить: клиент заявки отсутствует")
    if order.car_id not in db.cars:
        raise OperationError("нельзя восстановить: автомобиль заявки отсутствует")
    if db.cars[order.car_id].client_id != order.client_id:
        raise OperationError("нельзя восстановить: автомобиль связан с другим клиентом")
    if order.master_id is not None and order.master_id not in db.masters:
        raise OperationError("нельзя восстановить: мастер заявки отсутствует")
    order.is_archived = False
    order.archived_at = ""
    return order


def list_archived_orders(db, status=None, query=None):
    items = [o for o in db.orders.values() if o.is_archived]
    if status:
        items = [o for o in items if o.status == status]
    if query:
        needle = str(query).casefold()
        items = [o for o in items if needle in f"{o.id} {o.problem} {o.category}".casefold()]
    return sorted(items, key=lambda o: o.archived_at, reverse=True)
