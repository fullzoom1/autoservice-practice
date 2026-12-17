"""Multi-field search, composable filters and safe sorting for repair orders."""
from datetime import date
from decimal import Decimal
from modules.models import STATUSES, CATEGORIES
from modules.errors import ValidationError


SORT_FIELDS = {"id", "status", "category", "total", "hours", "created_at"}


def search_orders(db, q="", status="", category="", master_id="", client_id="",
                  date_from="", date_to="", min_total="", max_total="",
                  sort_by="id", direction="asc"):
    if status and status not in STATUSES:
        raise ValidationError("неизвестный статус")
    if category and category not in CATEGORIES:
        raise ValidationError("неизвестная категория")
    if sort_by not in SORT_FIELDS:
        raise ValidationError("недопустимое поле сортировки")
    if direction not in ("asc", "desc"):
        raise ValidationError("недопустимое направление сортировки")
    try:
        master_id = int(master_id) if master_id else None
        client_id = int(client_id) if client_id else None
        low = Decimal(str(min_total)) if min_total else None
        high = Decimal(str(max_total)) if max_total else None
        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None
    except (ValueError, ArithmeticError):
        raise ValidationError("проверьте числовые значения и даты фильтра")
    if (low is not None and not low.is_finite()) or (high is not None and not high.is_finite()):
        raise ValidationError("сумма должна быть конечным числом")
    if low is not None and low < 0 or high is not None and high < 0:
        raise ValidationError("сумма не может быть отрицательной")
    if low is not None and high is not None and low > high:
        raise ValidationError("минимальная сумма больше максимальной")
    if start and end and start > end:
        raise ValidationError("начальная дата позже конечной")

    needle = (q or "").strip().casefold()
    result = []
    for order in db.orders.values():
        client = db.clients.get(order.client_id)
        car = db.cars.get(order.car_id)
        master = db.masters.get(order.master_id) if order.master_id else None
        haystack = " ".join([
            str(order.id), order.problem, order.category, order.status,
            client.full_name if client else "", client.phone if client else "",
            car.plate if car else "", car.brand if car else "", car.model if car else "",
            master.full_name if master else "",
            " ".join(line.name for line in order.services),
            " ".join(line.name for line in order.parts),
        ]).casefold()
        if needle and needle not in haystack:
            continue
        if status and order.status != status:
            continue
        if category and order.category != category:
            continue
        if master_id is not None and order.master_id != master_id:
            continue
        if client_id is not None and order.client_id != client_id:
            continue
        if low is not None and order.total < low:
            continue
        if high is not None and order.total > high:
            continue
        created = (getattr(order, "created_at", "") or "")[:10]
        if start and (not created or created < start.isoformat()):
            continue
        if end and (not created or created > end.isoformat()):
            continue
        result.append(order)

    def sort_key(order):
        if sort_by == "hours":
            return order.hours()
        if sort_by == "total":
            return order.total
        if sort_by == "created_at":
            return getattr(order, "created_at", "")
        if sort_by == "status":
            return order.status.casefold()
        if sort_by == "category":
            return order.category.casefold()
        return order.id

    return sorted(result, key=sort_key, reverse=(direction == "desc"))
