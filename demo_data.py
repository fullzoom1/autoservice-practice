# демонстрационные данные (те же, что в sql/seed.sql)
from modules.db import Storage
from modules import directories, orders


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


# справочники и одна новая заявка со составом
def make_demo_data():
    db = make_catalog()
    order = orders.create_order(db, 1, 1, "ТО", "плановая замена масла")
    orders.add_service(db, order.id, 1)
    orders.add_part(db, order.id, 1, 1)
    orders.add_part(db, order.id, 2, 4)
    return db
