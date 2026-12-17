# точка входа: python main.py (меню) или python main.py --demo (демонстрация)
import sys

import config
from modules.errors import AppError
from modules import orders, estimate, dispatcher
from demo_data import make_demo_data, make_analytics_demo_data
from modules.db import Storage


def ask_id(text):
    try:
        return int(input(text))
    except ValueError:
        print("нужно целое число")
        return None

def show_orders(db):
    items = orders.list_orders(db)
    if not items:
        print("заявок нет")
    for o in items:
        client = db.clients[o.client_id].full_name
        car = db.cars[o.car_id].plate
        master = db.masters[o.master_id].full_name if o.master_id else "-"
        print(f"№{o.id} | {client} | {car} | {o.category} | {o.status} | мастер: {master} | итого {o.total} руб.")

def show_masters(db):
    for r in dispatcher.master_report(db):
        print(f"{r['name']} ({', '.join(r['skills'])}): загрузка {r['load']} из {r['max_load']} ч")

def show_estimate(db, order_id):
    print(estimate.get_estimate(db, order_id))

def assign(db, order_id):
    master = orders.send_to_approval(db, order_id)
    print(f"назначен мастер {master.full_name}, заявка ждет согласования")

def start(db, order_id):
    orders.start_work(db, order_id)
    print("заявка в работе, запчасти списаны")

def cancel(db, order_id):
    orders.cancel_order(db, order_id)
    print("заявка отменена")


# пункты меню, которым нужен номер заявки
ORDER_ACTIONS = {"3": show_estimate, "4": assign, "5": start, "6": cancel}

def main():
    if "--demo" in sys.argv:
        import demo
        demo.main()
        return

    if "--seed-analytics-demo" in sys.argv:
        db = make_analytics_demo_data()
        db.save(config.DATA_FILE)
        print(f"создано демонстрационных заявок: {len(db.orders)}")
        return
    elif "--seed-demo" in sys.argv:
        db = make_demo_data()
        db.save(config.DATA_FILE)
    elif __import__("os").path.exists(config.DATA_FILE):
        db = Storage.load(config.DATA_FILE)
    else:
        db = Storage()
    print(f"автосервис: данные загружены из {config.DATA_FILE}")
    while True:
        print("\n1 - список заявок\n2 - мастера и загрузка\n3 - смета заявки")
        print("4 - назначить мастера\n5 - запустить заявку в работу\n6 - отменить заявку")
        print("7 - сохранить данные\n0 - выход")
        try:
            choice = input("выбор: ").strip()
        except EOFError:
            break
        if choice == "0":
            break
        try:
            if choice == "1":
                show_orders(db)
            elif choice == "2":
                show_masters(db)
            elif choice in ORDER_ACTIONS:
                order_id = ask_id("номер заявки: ")
                if order_id is not None:
                    ORDER_ACTIONS[choice](db, order_id)
                    db.save(config.DATA_FILE)
            elif choice == "7":
                db.save(config.DATA_FILE)
                print(f"сохранено в {config.DATA_FILE}")
            else:
                print("нет такого пункта")
        except AppError as e:
            print(f"ошибка: {e}")
    db.save(config.DATA_FILE)


if __name__ == "__main__":
    main()
