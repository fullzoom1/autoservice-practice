-- схема бд "автосервис" (postgresql)
-- запуск: psql -U postgres -d autoservice -f sql/schema.sql

-- типы работ: ТО, Двигатель, Электрика и т.д.
CREATE TABLE categories (
    name VARCHAR(40) PRIMARY KEY
);

CREATE TABLE clients (
    id        SERIAL PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    phone     VARCHAR(20)  NOT NULL UNIQUE,
    is_archived BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE cars (
    id        SERIAL PRIMARY KEY,
    client_id INT         NOT NULL REFERENCES clients(id),
    brand     VARCHAR(40) NOT NULL,
    model     VARCHAR(40) NOT NULL,
    plate     VARCHAR(12) NOT NULL UNIQUE,
    is_archived BOOLEAN NOT NULL DEFAULT FALSE,
    -- нужен для составного внешнего ключа в orders (машина должна быть этого клиента)
    UNIQUE (id, client_id)
);

CREATE TABLE masters (
    id        SERIAL PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    -- лимит загрузки в нормо-часах
    max_load  NUMERIC(5,1) NOT NULL DEFAULT 16 CHECK (max_load > 0)
);

-- у мастера может быть несколько специализаций
CREATE TABLE master_skills (
    master_id INT         NOT NULL REFERENCES masters(id) ON DELETE CASCADE,
    category  VARCHAR(40) NOT NULL REFERENCES categories(name),
    PRIMARY KEY (master_id, category)
);

CREATE TABLE services (
    id         SERIAL PRIMARY KEY,
    name       VARCHAR(120) NOT NULL UNIQUE,
    category   VARCHAR(40)  NOT NULL REFERENCES categories(name),
    norm_hours NUMERIC(5,2)  NOT NULL CHECK (norm_hours > 0),
    hour_rate  NUMERIC(10,2) NOT NULL DEFAULT 1500 CHECK (hour_rate >= 0)
);

CREATE TABLE parts (
    id    SERIAL PRIMARY KEY,
    name  VARCHAR(120) NOT NULL UNIQUE,
    price NUMERIC(10,2) NOT NULL CHECK (price >= 0),
    stock INT NOT NULL DEFAULT 0 CHECK (stock >= 0)
);

CREATE TABLE orders (
    id          SERIAL PRIMARY KEY,
    client_id   INT NOT NULL,
    car_id      INT NOT NULL,
    master_id   INT REFERENCES masters(id),
    category    VARCHAR(40) NOT NULL REFERENCES categories(name),
    problem     TEXT NOT NULL,
    status      VARCHAR(30) NOT NULL DEFAULT 'Новая'
        CHECK (status IN ('Новая','Ожидает согласования','В работе','Готова','Выдана','Отменена')),
    -- смета хранится в заявке и пересчитывается при изменении состава
    work_total  NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (work_total >= 0),
    parts_total NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (parts_total >= 0),
    total       NUMERIC(12,2) NOT NULL DEFAULT 0,
    -- true, если запчасти уже списаны со склада
    parts_written_off BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMP NOT NULL DEFAULT now(),
    -- машина должна принадлежать клиенту заявки
    FOREIGN KEY (car_id, client_id) REFERENCES cars(id, client_id),
    CHECK (total = work_total + parts_total),
    -- запчасти списаны ровно тогда, когда заявка в работе, готова или выдана
    CHECK (parts_written_off = (status IN ('В работе','Готова','Выдана'))),
    -- мастер есть у заявок после назначения; у "Новой" его нет
    CHECK (status <> 'Новая' OR master_id IS NULL),
    CHECK (status NOT IN ('Ожидает согласования','В работе','Готова','Выдана') OR master_id IS NOT NULL)
);

-- в строках хранятся часы, ставка и цена на момент добавления
CREATE TABLE order_services (
    id         SERIAL PRIMARY KEY,
    order_id   INT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    service_id INT NOT NULL REFERENCES services(id),
    hours      NUMERIC(5,2)  NOT NULL CHECK (hours > 0),
    rate       NUMERIC(10,2) NOT NULL CHECK (rate >= 0),
    UNIQUE (order_id, service_id)
);

CREATE TABLE order_parts (
    id       SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    part_id  INT NOT NULL REFERENCES parts(id),
    qty      INT NOT NULL CHECK (qty > 0),
    price    NUMERIC(10,2) NOT NULL CHECK (price >= 0),
    UNIQUE (order_id, part_id)
);

CREATE INDEX idx_orders_status ON orders(status);
CREATE INDEX idx_orders_master ON orders(master_id);
CREATE INDEX idx_cars_client   ON cars(client_id);


-- Журнал действий (в приложении JSON Storage; таблица описывает реляционный вариант).
CREATE TABLE audit_log (
    id          BIGSERIAL PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    action      VARCHAR(40) NOT NULL,
    entity      VARCHAR(40) NOT NULL,
    entity_id   VARCHAR(80),
    result      VARCHAR(20) NOT NULL CHECK (result IN ('success', 'error')),
    username    VARCHAR(120),
    before_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    after_data  JSONB NOT NULL DEFAULT '{}'::jsonb,
    details     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_audit_occurred_at ON audit_log(occurred_at);
CREATE INDEX idx_audit_entity ON audit_log(entity, entity_id);


-- Учётные записи приложения. Пароли хранятся только в виде хеша.
CREATE TABLE users (
    id            BIGSERIAL PRIMARY KEY,
    username      VARCHAR(32) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name  VARCHAR(120) NOT NULL,
    role          VARCHAR(20) NOT NULL CHECK (role IN ('admin','master','client')),
    linked_id     BIGINT,
    is_blocked    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((role = 'admin' AND linked_id IS NULL) OR role <> 'admin')
);
CREATE INDEX idx_users_role ON users(role);

-- Персональные уведомления с хранением статуса прочтения.
CREATE TABLE notifications (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type  VARCHAR(50) NOT NULL,
    title       VARCHAR(160) NOT NULL,
    message     TEXT NOT NULL,
    entity_type VARCHAR(40),
    entity_id   VARCHAR(80),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_read     BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX idx_notifications_user_date ON notifications(user_id, created_at DESC);
\n\n## Учётные записи и уведомления\n\nРеляционная схема дополнена таблицами USERS и NOTIFICATIONS. Текущая рабочая реализация хранит эти две сущности в SQLite (data/accounts.sqlite3), а доменные заявки и справочники — в JSON Storage. Пароли не сохраняются открытым текстом.\n