"""Persistent audit trail for meaningful application operations."""
from datetime import datetime, timezone


def record(db, action, entity, entity_id=None, result="success", user="local", before=None, after=None, details=""):
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "action": str(action),
        "entity": str(entity),
        "entity_id": str(entity_id) if entity_id is not None else "",
        "result": str(result),
        "user": user or "local",
        "before": before or {},
        "after": after or {},
        "details": str(details or ""),
    }
    db.audit_log.append(event)
    return event


def list_events(db, action=None, entity=None, result=None, query=None, limit=500):
    events = list(reversed(db.audit_log))
    if action:
        events = [e for e in events if e.get("action") == action]
    if entity:
        events = [e for e in events if e.get("entity") == entity]
    if result:
        events = [e for e in events if e.get("result") == result]
    if query:
        needle = query.casefold()
        events = [e for e in events if needle in " ".join(
            str(e.get(k, "")) for k in ("action", "entity", "entity_id", "user", "details", "before", "after")
        ).casefold()]
    return events[:max(1, min(int(limit), 2000))]
