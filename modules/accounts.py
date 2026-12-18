"""SQLite-backed user accounts, roles and password management."""
import os
import re
import sqlite3
from pathlib import Path
from werkzeug.security import check_password_hash, generate_password_hash

ROLES = {"admin": "Администратор", "master": "Мастер", "client": "Клиент"}


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(path):
    with connect(path) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          username TEXT NOT NULL COLLATE NOCASE UNIQUE,
          password_hash TEXT NOT NULL,
          display_name TEXT NOT NULL,
          role TEXT NOT NULL CHECK(role IN ('admin','master','client')),
          linked_id INTEGER,
          is_blocked INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS notifications (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          event_type TEXT NOT NULL,
          title TEXT NOT NULL,
          message TEXT NOT NULL,
          entity_type TEXT,
          entity_id TEXT,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          is_read INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_notifications_user_date ON notifications(user_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);
        """)


def ensure_admin(path):
    init_db(path)
    username = os.environ.get("AUTOSERVICE_ADMIN_LOGIN", "admin")
    password = os.environ.get("AUTOSERVICE_ADMIN_PASSWORD", "Admin123!")
    with connect(path) as conn:
        admin_count = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
        if admin_count == 0:
            # INSERT OR IGNORE makes simultaneous app/screenshot startup safe.
            conn.execute(
                "INSERT OR IGNORE INTO users(username,password_hash,display_name,role) VALUES(?,?,?,'admin')",
                (username.casefold(), generate_password_hash(password), "Главный администратор"),
            )
            admin_count = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
            if admin_count == 0:
                conn.execute(
                    "INSERT OR IGNORE INTO users(username,password_hash,display_name,role) VALUES(?,?,?,'admin')",
                    ((username + "_admin").casefold(), generate_password_hash(password), "Главный администратор"),
                )


def _valid_username(username):
    username = (username or "").strip()
    if not re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9_.-]{3,32}", username):
        raise ValueError("Логин: от 3 до 32 символов, допустимы буквы, цифры, точка, дефис и _.")
    return username.casefold()


def _valid_password(password):
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Пароль должен содержать не менее 8 символов.")
    return password


def create_user(path, username, password, display_name, role, linked_id=None):
    username = _valid_username(username)
    _valid_password(password)
    display_name = (display_name or "").strip()
    if not display_name:
        raise ValueError("Укажите имя пользователя.")
    if role not in ROLES:
        raise ValueError("Выбрана неизвестная роль.")
    if role == "admin":
        linked_id = None
    try:
        with connect(path) as conn:
            cur = conn.execute(
                "INSERT INTO users(username,password_hash,display_name,role,linked_id) VALUES(?,?,?,?,?)",
                (username, generate_password_hash(password), display_name, role, linked_id),
            )
            row = conn.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
            return dict(row)
    except sqlite3.IntegrityError as exc:
        if "username" in str(exc).lower():
            raise ValueError("Такой логин уже занят.") from exc
        raise


def authenticate(path, username, password):
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", ((username or "").strip().casefold(),)).fetchone()
    if not row or row["is_blocked"] or not check_password_hash(row["password_hash"], password or ""):
        return None
    return public_user(row)


def get_user(path, user_id):
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return public_user(row) if row else None


def public_user(row):
    if not row:
        return None
    data = dict(row)
    data.pop("password_hash", None)
    data["is_blocked"] = bool(data["is_blocked"])
    data["role_title"] = ROLES.get(data["role"], data["role"])
    return data


def list_users(path, query=""):
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT * FROM users WHERE username LIKE ? OR display_name LIKE ? ORDER BY created_at DESC,id DESC",
            (f"%{query}%", f"%{query}%"),
        ).fetchall()
    return [public_user(row) for row in rows]


def update_profile(path, user_id, display_name, username):
    display_name = (display_name or "").strip()
    username = _valid_username(username)
    if not display_name:
        raise ValueError("Имя не может быть пустым.")
    try:
        with connect(path) as conn:
            conn.execute(
                "UPDATE users SET display_name=?,username=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (display_name, username, user_id),
            )
            row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("Пользователь не найден.")
            return public_user(row)
    except sqlite3.IntegrityError as exc:
        raise ValueError("Такой логин уже занят.") from exc


def change_password(path, user_id, old_password, new_password):
    _valid_password(new_password)
    with connect(path) as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
        if not row or not check_password_hash(row["password_hash"], old_password or ""):
            raise ValueError("Текущий пароль указан неверно.")
        conn.execute(
            "UPDATE users SET password_hash=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (generate_password_hash(new_password), user_id),
        )


def update_role(path, user_id, role, linked_id=None):
    if role not in ROLES:
        raise ValueError("Выбрана неизвестная роль.")
    with connect(path) as conn:
        target = conn.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
        if not target:
            raise ValueError("Пользователь не найден.")
        if target["role"] == "admin" and role != "admin":
            admins = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_blocked=0").fetchone()[0]
            if admins <= 1:
                raise ValueError("Нельзя изменить роль последнего активного администратора.")
        conn.execute(
            "UPDATE users SET role=?,linked_id=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (role, None if role == "admin" else linked_id, user_id),
        )


def set_blocked(path, user_id, blocked, actor_id=None):
    with connect(path) as conn:
        target = conn.execute("SELECT role,is_blocked FROM users WHERE id=?", (user_id,)).fetchone()
        if not target:
            raise ValueError("Пользователь не найден.")
        if actor_id == user_id and blocked:
            raise ValueError("Нельзя заблокировать собственную учётную запись.")
        if target["role"] == "admin" and blocked and not target["is_blocked"]:
            admins = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_blocked=0").fetchone()[0]
            if admins <= 1:
                raise ValueError("Нельзя заблокировать последнего активного администратора.")
        conn.execute(
            "UPDATE users SET is_blocked=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (1 if blocked else 0, user_id),
        )


def user_stats(path):
    with connect(path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        active = conn.execute("SELECT COUNT(*) FROM users WHERE is_blocked=0").fetchone()[0]
        blocked = total - active
        by_role = {row["role"]: row["n"] for row in conn.execute(
            "SELECT role,COUNT(*) n FROM users GROUP BY role"
        ).fetchall()}
    return {"total": total, "active": active, "blocked": blocked, "by_role": by_role}
