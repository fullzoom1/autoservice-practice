# точка входа: python main.py (меню) или python main.py --demo (демонстрация)
import sys

from modules.errors import AppError
from modules import orders, estimate
from demo_data import make_demo_data


def show_orders(db):
    items = orders.list_orders(db)
    if not items:
        print("заявок нет")
    for o in items:
        client = db.clients[o.client_id].full_name
        car = db.cars[o.car_id].plate
        print(f"№{o.id} | {client} | {car} | {o.category} | {o.status} | итого {o.total} руб.")

def show_estimate(db):
    try:
        order_id = int(input("номер заявки: "))
    except ValueError:
        print("нужно число")
        return
    try:
        print(estimate.get_estimate(db, order_id))
    except AppError as e:
        print(f"ошибка: {e}")


def main():
    if "--demo" in sys.argv:
        import demo
        demo.main()
        return

    db = make_demo_data()
    print("автосервис: учебный проект (демо-данные загружены)")
    while True:
        print("\n1 - список заявок\n2 - смета заявки\n0 - выход")
        try:
            choice = input("выбор: ").strip()
        except EOFError:
            break
        if choice == "1":
            show_orders(db)
        elif choice == "2":
            show_estimate(db)
        elif choice == "0":
            break
        else:
            print("нет такого пункта")


if __name__ == "__main__":
    main()
