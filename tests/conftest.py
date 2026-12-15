# общие данные для тестов
import pytest

from demo_data import make_catalog, make_demo_data


# только справочники, заявок нет
@pytest.fixture
def catalog():
    return make_catalog()

# справочники + 4 заявки (загрузка: Иванов 6, Петров 4, Сидоров 4)
@pytest.fixture
def db():
    return make_demo_data()
