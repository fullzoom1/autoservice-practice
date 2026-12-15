# демонстрация работы (запуск: python demo.py или python main.py --demo)
from modules.errors import AppError
from modules import directories, orders, estimate
from demo_data import make_catalog


# выполнить действие и показать результат или ошибку
def run(title, func, *args, **kwargs):
    try:
        result = func(*args, **kwargs)
        print(f"{title}: ок")
        return result
    except AppError as e:
        print(f"{title}: ошибка - {e}")
        return None


def main():
    #1 демонстрационные данные
    print("\n№1")
    db = make_catalog()
    print(f"клиентов: {len(db.clients)}, машин: {len(db.cars)}, мастеров: {len(db.masters)}")
    print(f"услуг: {len(db.services)}, запчастей: {len(db.parts)}")
    for m in db.masters.values():
        print(f"мастер {m.id}: {m.full_name}, специализации: {', '.join(m.skills)}, лимит {m.max_load} ч")

    #2 алгоритм 1: пересчет сметы, примеры
    print("\n№2")
    print("пример 1: обычная заявка")
    order = orders.create_order(db, 1, 1, "ТО", "замена масла")
    orders.add_service(db, order.id, 1)
    orders.add_part(db, order.id, 1, 1)
    orders.add_part(db, order.id, 2, 4)
    print(f"смета: {estimate.get_estimate(db, order.id)}")

    print("пример 2: убрали масло из заявки")
    orders.remove_part(db, order.id, 2)
    print(f"смета: {estimate.get_estimate(db, order.id)}")

    print("пример 3: пустая заявка")
    empty = orders.create_order(db, 2, 2, "Электрика", "не работает свет")
    print(f"смета: {estimate.recalc_estimate(db, empty.id)}")

    print("пример 4: некорректные данные")
    run("минус в количестве", orders.add_part, db, order.id, 3, -2)
    run("запчасти нет в справочнике", orders.add_part, db, order.id, 99, 1)
    run("заявки нет", estimate.recalc_estimate, db, 777)
    run("чужая машина", orders.create_order, db, 1, 2, "ТО", "чужая машина")
    print(f"смета после ошибок не изменилась: {estimate.get_estimate(db, order.id)}")


if __name__ == "__main__":
    main()
