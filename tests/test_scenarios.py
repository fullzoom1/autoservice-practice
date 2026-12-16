# два законченных сценария, где работают несколько модулей
import pytest

from modules import directories, orders, estimate, dispatcher
from modules.errors import OperationError


# сценарий 1: нашли клиента, выбрали машину, оформили заявку, посчитали смету, назначили мастера
def test_scenario_accept_car(db):
    client = directories.find_clients(db, "000-02")[0]
    car = directories.get_cars_of_client(db, client.id)[0]
    order = orders.create_order(db, client.id, car.id, "Ходовая", "стучат колодки")
    orders.add_service(db, order.id, 5)
    orders.add_part(db, order.id, 4, 1)
    assert estimate.get_estimate(db, order.id)["total"] == 4300
    assert estimate.find_shortage(db, order.id) == []
    master = orders.send_to_approval(db, order.id)
    assert master.full_name == "Громов Е. Р."
    assert db.orders[order.id].status == "Ожидает согласования"
    db.orders[order.id].check()

# сценарий 2: отказ из-за нехватки, правка состава, запуск, отмена; после ошибки данные целые
def test_scenario_approval_and_cancel(db):
    order = orders.create_order(db, 2, 2, "Двигатель", "замена ГРМ")
    orders.add_service(db, order.id, 3)
    orders.add_part(db, order.id, 3, 5)
    orders.send_to_approval(db, order.id)

    with pytest.raises(OperationError):
        orders.start_work(db, order.id)
    assert db.parts[3].stock == 3 and db.orders[order.id].status == "Ожидает согласования"

    orders.return_to_new(db, order.id)
    orders.set_part_qty(db, order.id, 3, 2)
    orders.send_to_approval(db, order.id)
    orders.start_work(db, order.id)
    assert db.parts[3].stock == 1

    orders.cancel_order(db, order.id)
    assert db.parts[3].stock == 1  # списанные при старте детали не возвращаются автоматически
    for item in db.orders.values():
        item.check()
