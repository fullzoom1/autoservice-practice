"""Safe JSON snapshots for the current autoservice storage."""
import os, json, hashlib
from datetime import datetime, timezone
from modules.db import Storage

def create_backup(storage, folder):
    os.makedirs(folder,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    path=os.path.join(folder,f"autoservice-{stamp}.json")
    storage.save(path)
    with open(path,"rb") as f: digest=hashlib.sha256(f.read()).hexdigest()
    with open(path+".sha256","w",encoding="ascii") as f: f.write(digest)
    return os.path.basename(path)

def list_backups(folder):
    if not os.path.isdir(folder): return []
    return sorted([n for n in os.listdir(folder) if n.endswith(".json") and os.path.isfile(os.path.join(folder,n))],reverse=True)

def validate_backup(path):
    with open(path,"rb") as f: raw=f.read()
    with open(path+".sha256",encoding="ascii") as f: expected=f.read().strip()
    if hashlib.sha256(raw).hexdigest()!=expected: raise ValueError("Контрольная сумма резервной копии не совпадает.")
    Storage.load(path)
    return True

def restore_backup(path, folder, current):
    validate_backup(path)
    create_backup(current,folder)
    return Storage.load(path)


def validate_user_links(storage, auth_db_path):
    """JSON backup is intentionally limited to domain data; keep existing SQLite users safe."""
    import sqlite3
    from modules.accounts import connect
    with connect(auth_db_path) as conn:
        users = conn.execute(
            "SELECT id, role, linked_id FROM users WHERE role IN ('client', 'master') AND linked_id IS NOT NULL"
        ).fetchall()
    for user in users:
        table = "clients" if user["role"] == "client" else "masters"
        if user["linked_id"] not in getattr(storage, table):
            raise ValueError(
                f"Восстановление отменено: пользователь #{user['id']} с ролью {user['role']} "
                f"ссылается на отсутствующую запись #{user['linked_id']}."
            )
    return True
