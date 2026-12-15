# демонстрация работы (запуск: python demo.py или python main.py --demo)
from modules.errors import AppError
import config
from modules import directories, orders, estimate, dispatcher
from modules.db import Storage
from demo_data import make_catalog, make_demo_data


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

    #3 алгоритм 2: выбор мастера, примеры
    print("\n№3")
    db = make_demo_data()
    print("загрузка сейчас: Иванов 6, Петров 4, Сидоров 4, Громов 0")

    print("пример 1: заявка на двигатель 3 ч, у Петрова и Сидорова поровну")
    o = orders.create_order(db, 1, 1, "Двигатель", "диагностика")
    orders.add_service(db, o.id, 2, 3)
    master = dispatcher.assign_master(db, o.id)
    print(f"назначен {master.full_name}, статус: {o.status}")

    print("пример 2: заявка на двигатель 12 ч, граница лимита")
    o = orders.create_order(db, 1, 1, "Двигатель", "большой ремонт")
    orders.add_service(db, o.id, 3, 12)
    master = dispatcher.assign_master(db, o.id)
    print(f"назначен {master.full_name}: у него 4 + 12 = 16, ровно лимит")

    print("пример 3: еще одна заявка на 12 ч, никто не успевает")
    o = orders.create_order(db, 1, 1, "Двигатель", "еще один ремонт")
    orders.add_service(db, o.id, 3, 12)
    run("назначение", dispatcher.assign_master, db, o.id)
    print(f"статус остался '{o.status}', пометка: {o.note}")

    print("пример 4: нет мастера с такой специализацией")
    directories.add_service(db, "Сезонная замена колес", "Шиномонтаж", 1)
    o = orders.create_order(db, 2, 2, "Шиномонтаж", "переобуть")
    orders.add_service(db, o.id, 6)
    run("назначение", dispatcher.assign_master, db, o.id)
    print(f"пометка: {o.note}")

    print("пример 5: пустая заявка и повторное назначение")
    empty = orders.create_order(db, 2, 2, "Ходовая", "стук в подвеске")
    run("пустая заявка", dispatcher.assign_master, db, empty.id)
    run("повторно", dispatcher.assign_master, db, 2)

    print("пример 6: пустая коллекция мастеров")
    clean = make_catalog()
    clean.masters.clear()
    o = orders.create_order(clean, 1, 1, "ТО", "масло")
    orders.add_service(clean, o.id, 1)
    run("назначение", dispatcher.assign_master, clean, o.id)

    #4 сценарий 1: принять машину и оформить заявку
    print("\n№4")
    db = make_demo_data()
    print("клиентка звонит, помним только часть телефона")
    found = directories.find_clients(db, "000-02")
    client = found[0]
    print(f"нашли: {client.full_name}")
    cars = directories.get_cars_of_client(db, client.id)
    print(f"ее машины: {[c.plate for c in cars]}")
    order = orders.create_order(db, client.id, cars[0].id, "Ходовая", "стучат колодки")
    orders.add_service(db, order.id, 5)
    orders.add_part(db, order.id, 4, 1)
    print(f"смета: {estimate.get_estimate(db, order.id)}")
    print(f"не хватает на складе: {estimate.find_shortage(db, order.id)}")
    master = orders.send_to_approval(db, order.id)
    print(f"мастер: {master.full_name}, статус: {order.status}")

    #5 сценарий 2: согласование, запуск в работу, нехватка запчастей, отмена
    print("\n№5")
    order = orders.create_order(db, 2, 2, "Двигатель", "замена ремня ГРМ")
    orders.add_service(db, order.id, 3)
    orders.add_part(db, order.id, 3, 5)
    orders.send_to_approval(db, order.id)
    print(f"запчастей ГРМ на складе: {db.parts[3].stock}, в заявке: 5")
    run("запуск в работу", orders.start_work, db, order.id)
    order = db.orders[order.id]
    print(f"после отказа: статус '{order.status}', на складе {db.parts[3].stock}, списано: {order.parts_written_off}")

    print("клиент согласен взять 2 комплекта, возвращаем заявку в новые и меняем состав")
    orders.return_to_new(db, order.id)
    orders.set_part_qty(db, order.id, 3, 2)
    orders.send_to_approval(db, order.id)
    orders.start_work(db, order.id)
    order = db.orders[order.id]
    print(f"статус '{order.status}', на складе {db.parts[3].stock}, списано: {order.parts_written_off}")

    print("клиент передумал, отменяем заявку")
    orders.cancel_order(db, order.id)
    order = db.orders[order.id]
    print(f"статус '{order.status}', на складе {db.parts[3].stock}, списано: {order.parts_written_off}")
    run("менять состав отмененной", orders.add_part, db, order.id, 1, 1)

    print("сохраняем результат в файл и читаем обратно")
    db.save(config.DATA_FILE)
    loaded = Storage.load(config.DATA_FILE)
    print(f"заявок в файле: {len(loaded.orders)}, склад ГРМ: {loaded.parts[3].stock}")


if __name__ == "__main__":
    main()
