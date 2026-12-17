# демонстрационные данные (те же, что в sql/seed.sql)
from modules.db import Storage
from modules import directories, orders, dispatcher


# только справочники, без заявок
def make_catalog():
    db = Storage()
    directories.add_client(db, "Смирнов А. И.", "+7 912 000-00-01")
    directories.add_client(db, "Кузнецова О. П.", "+7 912 000-00-02")
    directories.add_car(db, 1, "Lada", "Vesta", "А123ВС43")
    directories.add_car(db, 2, "Kia", "Rio", "К456ОР43")

    directories.add_master(db, "Иванов А. С.", ["Электрика"])
    directories.add_master(db, "Петров В. Н.", ["ТО", "Двигатель"])
    directories.add_master(db, "Сидоров К. Л.", ["Двигатель"])
    directories.add_master(db, "Громов Е. Р.", ["Ходовая", "Кузов"])

    directories.add_service(db, "Замена масла и фильтра", "ТО", 0.5)
    directories.add_service(db, "Диагностика двигателя", "Двигатель", 1.0)
    directories.add_service(db, "Замена ремня ГРМ", "Двигатель", 2.5)
    directories.add_service(db, "Диагностика электрики", "Электрика", 1.0)
    directories.add_service(db, "Замена тормозных колодок", "Ходовая", 1.0)

    directories.add_part(db, "Масляный фильтр", 450, 10)
    directories.add_part(db, "Масло 5W-40, 1 л", 600, 40)
    directories.add_part(db, "Комплект ГРМ", 8900, 3)
    directories.add_part(db, "Колодки передние", 2800, 4)
    return db


# заявка с одной услугой на заданное число часов, сразу отдаем мастеру
def add_loaded_order(db, client_id, car_id, category, problem, service_id, hours):
    order = orders.create_order(db, client_id, car_id, category, problem)
    orders.add_service(db, order.id, service_id, hours)
    dispatcher.assign_master(db, order.id)
    return order


# справочники, одна новая заявка с составом и три заявки у мастеров
def make_demo_data():
    db = make_catalog()
    order = orders.create_order(db, 1, 1, "ТО", "плановая замена масла")
    orders.add_service(db, order.id, 1)
    orders.add_part(db, order.id, 1, 1)
    orders.add_part(db, order.id, 2, 4)
    # загрузка: Иванов 6 ч, Петров 4 ч, Сидоров 4 ч
    add_loaded_order(db, 2, 2, "Электрика", "не работает свет", 4, 6)
    add_loaded_order(db, 1, 1, "Двигатель", "троит двигатель", 2, 4)
    add_loaded_order(db, 2, 2, "Двигатель", "стук в двигателе", 3, 4)
    return db


def make_analytics_demo_data():
    """Create a deterministic, synthetic dataset with 36 repair orders."""
    db = make_catalog()
    problems = [
        "Плановое обслуживание", "Посторонний шум", "Не запускается двигатель",
        "Проверка электрики", "Вибрация при торможении", "Замена расходников",
    ]
    service_ids = [1, 2, 4, 5, 3]
    for index in range(36):
        service_id = service_ids[index % len(service_ids)]
        service = db.services[service_id]
        client_id = 1 + (index % 2)
        car_id = client_id
        order = orders.create_order(
            db, client_id, car_id, service.category,
            f"{problems[index % len(problems)]} — демонстрационная запись {index + 1:02d}"
        )
        hours = [0.5, 1.0, 1.25, 1.5, 2.0, 2.5][index % 6]
        orders.add_service(db, order.id, service_id, hours)
        if index % 4 == 0:
            part_id = 1 + (index % 4)
            if db.parts[part_id].stock > 0:
                orders.add_part(db, order.id, part_id, 1)
        try:
            dispatcher.assign_master(db, order.id)
            if index % 9 == 0:
                orders.start_work(db, order.id)
                orders.change_status(db, order.id, "Готова")
                orders.change_status(db, order.id, "Выдана")
            elif index % 7 == 0:
                orders.start_work(db, order.id)
        except Exception:
            # Records that cannot be assigned remain valid new requests.
            pass
    return db
