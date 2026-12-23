# модуль 3: мастера и распределение заявок
from modules.errors import OperationError
from modules.models import need_category

BUSY_STATUSES = ["Ожидает согласования", "В работе"]


def get_master_load(db, master_id):
    db.get("masters", master_id)
    load = sum(order.hours() for order in db.orders.values()
               if order.master_id == master_id and order.status in BUSY_STATUSES)
    return round(load, 2)


def find_candidates(db, category):
    need_category(category)
    return [m for m in db.masters.values() if m.has_skill(category)]


def master_report(db):
    return [{"id": m.id, "name": m.full_name, "skills": list(m.skills),
             "load": get_master_load(db, m.id), "max_load": m.max_load}
            for m in db.masters.values()]


def _assignment_requirements(db, order):
    if getattr(order, "is_archived", False):
        raise OperationError("нельзя назначать мастера для архивной заявки")
    if order.status != "Новая":
        raise OperationError(f"мастера можно назначить только новой заявке, а тут '{order.status}'")
    hours = order.hours()
    if hours <= 0:
        raise OperationError("в заявке нет услуг, мастера назначать рано")
    required = {db.get("services", line.service_id).category for line in order.services}
    return hours, required


def assign_specific_master(db, order_id, master_id):
    """Назначает указанного мастера с теми же проверками, что и автоподбор."""
    order = db.get("orders", order_id)
    hours, required = _assignment_requirements(db, order)
    master = db.get("masters", int(master_id))
    if not required.issubset(set(master.skills)):
        missing = ", ".join(sorted(required - set(master.skills)))
        raise OperationError(f"у мастера нет всех требуемых специализаций: {missing}")
    load = get_master_load(db, master.id)
    if round(load + hours, 2) > master.max_load:
        raise OperationError("превышена допустимая загрузка мастера")
    order.master_id = master.id
    order.status = "Ожидает согласования"
    order.note = ""
    return master


def assign_master(db, order_id):
    order = db.get("orders", order_id)
    hours, required = _assignment_requirements(db, order)
    candidates = [m for m in db.masters.values() if required.issubset(set(m.skills))]
    if not candidates:
        raise OperationError("нет мастера со всеми специализациями: " + ", ".join(sorted(required)))
    free = [(get_master_load(db, m.id), m.id, m) for m in candidates
            if round(get_master_load(db, m.id) + hours, 2) <= m.max_load]
    if not free:
        raise OperationError("все подходящие мастера загружены")
    free.sort(key=lambda item: (item[0], item[1]))
    return assign_specific_master(db, order_id, free[0][2].id)
