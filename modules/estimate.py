# смета хранится в заявке (work_total, parts_total, total)
# алгоритм 1: пересчет сметы после изменения состава заявки
from modules.errors import OperationError


def recalc_estimate(db, order_id):
    # 1) находим заявку (если нет - NotFoundError)
    order = db.get("orders", order_id)
    # 2) состав и смету можно менять только у новой заявки
    if not order.is_editable():
        raise OperationError(f"смету можно пересчитать только у новой заявки, а тут '{order.status}'")
    # 3) работы = сумма (часы * ставка), запчасти = сумма (количество * цена)
    work = sum([line.cost() for line in order.services], 0.0)
    parts = sum([line.cost() for line in order.parts], 0.0)
    # 4) записываем в заявку, у пустой заявки все суммы будут 0
    order.work_total = round(work, 2)
    order.parts_total = round(parts, 2)
    order.total = round(order.work_total + order.parts_total, 2)
    return get_estimate(db, order_id)

def get_estimate(db, order_id):
    order = db.get("orders", order_id)
    return {"work": order.work_total, "parts": order.parts_total, "total": order.total}

# каких запчастей не хватает на складе (пустой список, если все есть)
def find_shortage(db, order_id):
    order = db.get("orders", order_id)
    shortage = []
    for line in order.parts:
        part = db.get("parts", line.part_id)
        if part.stock < line.qty:
            shortage.append({"name": part.name, "need": line.qty, "have": part.stock})
    return shortage
