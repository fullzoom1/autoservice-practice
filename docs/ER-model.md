# ER-модель автосервиса

Текущая рабочая реализация хранит заявки и справочники в JSON Storage, а учётные записи и уведомления — в SQLite (`data/accounts.sqlite3`). Ниже описана полная логическая реляционная модель, отражённая в `sql/schema.sql`.

```mermaid
erDiagram
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ AUDIT_LOG : performs
    CLIENTS ||--o{ CARS : owns
    CLIENTS ||--o{ ORDERS : creates
    CARS ||--o{ ORDERS : serviced_by
    MASTERS ||--o{ ORDERS : assigned
    MASTERS ||--o{ MASTER_SKILLS : has
    CATEGORIES ||--o{ MASTER_SKILLS : describes
    CATEGORIES ||--o{ SERVICES : classifies
    ORDERS ||--o{ ORDER_SERVICES : contains
    SERVICES ||--o{ ORDER_SERVICES : selected
    ORDERS ||--o{ ORDER_PARTS : contains
    PARTS ||--o{ ORDER_PARTS : selected

    USERS {
        bigint id PK
        varchar username UK
        text password_hash
        varchar display_name
        varchar role
        bigint linked_id
        boolean is_blocked
        timestamptz created_at
    }
    NOTIFICATIONS {
        bigint id PK
        bigint user_id FK
        varchar event_type
        varchar title
        text message
        varchar entity_type
        varchar entity_id
        timestamptz created_at
        boolean is_read
    }
    CLIENTS {
        int id PK
        varchar full_name
        varchar phone UK
        boolean is_archived
    }
    CARS {
        int id PK
        int client_id FK
        varchar brand
        varchar model
        varchar plate UK
        boolean is_archived
    }
    MASTERS {
        int id PK
        varchar full_name
        numeric max_load
    }
    CATEGORIES {
        varchar name PK
    }
    MASTER_SKILLS {
        int master_id PK,FK
        varchar category PK,FK
    }
    SERVICES {
        int id PK
        varchar name UK
        varchar category FK
        numeric norm_hours
        numeric hour_rate
    }
    PARTS {
        int id PK
        varchar name UK
        numeric price
        int stock
    }
    ORDERS {
        int id PK
        int client_id FK
        int car_id FK
        int master_id FK
        varchar category
        varchar status
        numeric total
        boolean parts_written_off
    }
    ORDER_SERVICES {
        int id PK
        int order_id FK
        int service_id FK
        numeric hours
        numeric rate
    }
    ORDER_PARTS {
        int id PK
        int order_id FK
        int part_id FK
        int qty
        numeric price
    }
    AUDIT_LOG {
        bigint id PK
        timestamptz occurred_at
        varchar action
        varchar entity
        varchar entity_id
        varchar result
        varchar username
        bigint user_id FK
        jsonb before_data
        jsonb after_data
        text details
    }

```

## Ограничения целостности

- Автомобиль принадлежит одному клиенту; составной внешний ключ в SQL гарантирует, что заявка не ссылается на автомобиль другого клиента.
- Уникальны телефон клиента, госномер автомобиля и название услуги/запчасти.
- Строки заявки хранят снимок ставки/цены на момент добавления.
- Денежные поля используют `NUMERIC(...,2)`; нормо-часы — `NUMERIC(5,2)`.
- Категории услуг связаны с категориями специализаций мастеров; алгоритм назначения проверяет все категории услуг заявки.
- Удаление связанных записей заменено архивированием в справочниках приложения.


## Журнал действий

В JSON Storage события аудита хранятся в массиве `audit_log` и сохраняются вместе с остальными данными. Для реляционного варианта добавлена таблица `audit_log` в `sql/schema.sql`: timestamp, action, entity, entity_id, result, username, before_data, after_data и details. Журнал не удаляется при изменении или архивировании сущностей.


## Учётные записи и уведомления

Реляционная схема дополнена таблицами USERS и NOTIFICATIONS. Текущая рабочая реализация хранит эти две сущности в SQLite (data/accounts.sqlite3), а доменные заявки и справочники — в JSON Storage. Пароли не сохраняются открытым текстом.
