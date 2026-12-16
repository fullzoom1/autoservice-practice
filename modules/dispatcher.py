# модуль 3: мастера и распределение заявок
# алгоритм 2: выбор мастера для новой заявки
from modules.errors import OperationError
from modules.models import need_category

# в этих статусах заявка занимает время мастера
BUSY_STATUSES = ["Ожидает согласования", "В работе"]


# загрузка мастера: сумма нормо-часов его активных заявок
def get_master_load(db, master_id):
    db.get("masters", master_id)
    load = 0.0
    for order in db.orders.values():
        if order.master_id == master_id and order.status in BUSY_STATUSES:
            load += order.hours()
    return round(load, 2)

# мастера, у которых есть нужная специализация
def find_candidates(db, category):
    need_category(category)
    return [m for m in db.masters.values() if m.has_skill(category)]

# таблица "мастер - загрузка - лимит" для экрана мастеров
def master_report(db):
    report = []
    for master in db.masters.values():
        report.append({
            "id": master.id,
            "name": master.full_name,
            "skills": list(master.skills),
            "load": get_master_load(db, master.id),
            "max_load": master.max_load,
        })
    return report

def assign_master(db, order_id):
    # 1) заявка должна быть новой
    order = db.get("orders", order_id)
    if order.status != "Новая":
        raise OperationError(f"мастера можно назначить только новой заявке, а тут '{order.status}'")
    # 2) в заявке должны быть услуги, иначе непонятно сколько часов
    hours = order.hours()
    if hours <= 0:
        raise OperationError("в заявке нет услуг, мастера назначать рано")
    # 3) мастера с нужной специализацией
    required_categories = {db.get("services", line.service_id).category for line in order.services}
    candidates = [m for m in db.masters.values() if required_categories.issubset(set(m.skills))]
    if not candidates:
        order.note = "нет подходящего мастера"
        required = ", ".join(sorted(required_categories))
        raise OperationError(f"нет мастера со всеми специализациями: {required}")
    # 4) оставляем тех, у кого загрузка плюс часы заявки не больше лимита
    free = []
    for master in candidates:
        load = get_master_load(db, master.id)
        if round(load + hours, 2) <= master.max_load:
            free.append((load, master.id, master))
    if not free:
        order.note = "нет свободного мастера"
        raise OperationError("все подходящие мастера загружены")
    # 5) берем с минимальной загрузкой, при равенстве - с меньшим id
    free.sort(key=lambda item: (item[0], item[1]))
    master = free[0][2]
    order.master_id = master.id
    order.status = "Ожидает согласования"
    order.note = ""
    return master
