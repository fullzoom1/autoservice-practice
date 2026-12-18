"""Persistent per-user in-app notifications backed by SQLite."""
from .accounts import connect


def create(path, user_id, event_type, title, message, entity_type=None, entity_id=None):
    with connect(path) as conn:
        cur = conn.execute(
            """INSERT INTO notifications(user_id,event_type,title,message,entity_type,entity_id)
               VALUES(?,?,?,?,?,?)""",
            (user_id, event_type, title, message, entity_type, str(entity_id) if entity_id is not None else None),
        )
        return cur.lastrowid


def notify_role(path, role, event_type, title, message, entity_type=None, entity_id=None, linked_id=None):
    with connect(path) as conn:
        sql = "SELECT id FROM users WHERE role=? AND is_blocked=0"
        params = [role]
        if linked_id is not None:
            sql += " AND linked_id=?"
            params.append(linked_id)
        ids = [row["id"] for row in conn.execute(sql, params).fetchall()]
    for user_id in ids:
        create(path, user_id, event_type, title, message, entity_type, entity_id)


def list_for_user(path, user_id, unread_only=False, limit=200):
    sql = "SELECT * FROM notifications WHERE user_id=?"
    params = [user_id]
    if unread_only:
        sql += " AND is_read=0"
    sql += " ORDER BY created_at DESC,id DESC LIMIT ?"
    params.append(max(1, min(int(limit), 500)))
    with connect(path) as conn:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


def unread_count(path, user_id):
    with connect(path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (user_id,)
        ).fetchone()[0]


def mark_read(path, user_id, notification_id):
    with connect(path) as conn:
        conn.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (notification_id, user_id))


def mark_all_read(path, user_id):
    with connect(path) as conn:
        conn.execute("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0", (user_id,))
