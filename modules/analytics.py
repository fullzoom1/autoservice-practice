"""Live analytics calculated from current Storage data."""
from collections import defaultdict
from datetime import date
from decimal import Decimal


def build_report(db, date_from="", date_to=""):
    try:
        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None
    except (TypeError, ValueError) as exc:
        raise ValueError("Некорректная дата периода отчёта.") from exc
    if start and end and start > end:
        raise ValueError("Начальная дата не может быть позже конечной.")
    selected = []
    for order in db.orders.values():
        created = (getattr(order, "created_at", "") or "")[:10]
        if start and (not created or created < start.isoformat()):
            continue
        if end and (not created or created > end.isoformat()):
            continue
        selected.append(order)

    issued = [o for o in selected if o.status == "Выдана"]
    total_revenue = sum((o.total for o in issued), Decimal("0.00"))
    average = (total_revenue / len(issued)).quantize(Decimal("0.01")) if issued else Decimal("0.00")
    total_hours = round(sum(o.hours() for o in selected), 2)
    stock_value = sum((p.price * p.stock for p in db.parts.values()), Decimal("0.00"))

    by_category = defaultdict(lambda: {"orders": 0, "revenue": Decimal("0.00"), "hours": 0.0})
    for order in selected:
        row = by_category[order.category]
        row["orders"] += 1
        row["hours"] += order.hours()
        if order.status == "Выдана":
            row["revenue"] += order.total
    categories = [
        {"name": name, "orders": row["orders"], "revenue": row["revenue"],
         "hours": round(row["hours"], 2)}
        for name, row in sorted(by_category.items())
    ]

    by_status = defaultdict(int)
    for order in selected:
        by_status[order.status] += 1
    statuses = [{"name": name, "count": count} for name, count in sorted(by_status.items())]

    by_service = defaultdict(lambda: {"count": 0, "hours": 0.0, "revenue": Decimal("0.00")})
    for order in selected:
        for line in order.services:
            row = by_service[line.name]
            row["count"] += 1
            row["hours"] += line.hours
            if order.status == "Выдана":
                row["revenue"] += line.cost()
    popular_services = [
        {"name": name, "count": row["count"], "hours": round(row["hours"], 2),
         "revenue": row["revenue"]}
        for name, row in sorted(by_service.items(), key=lambda item: (-item[1]["count"], item[0]))
    ]

    masters = []
    for master in db.masters.values():
        active = [o for o in selected if o.master_id == master.id and o.status in ("Ожидает согласования", "В работе")]
        masters.append({"name": master.full_name, "hours": round(sum(o.hours() for o in active), 2),
                        "orders": len(active), "limit": master.max_load})
    masters.sort(key=lambda item: (-item["hours"], item["name"]))

    return {
        "period_from": date_from, "period_to": date_to,
        "total_orders": len(selected), "issued_orders": len(issued),
        "cancelled_orders": sum(o.status == "Отменена" for o in selected),
        "active_orders": sum(o.status in ("Ожидает согласования", "В работе") for o in selected),
        "revenue": total_revenue, "average_check": average, "work_hours": total_hours,
        "stock_value": stock_value, "categories": categories, "statuses": statuses,
        "popular_services": popular_services, "masters": masters,
    }
