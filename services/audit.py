"""Append-only record of administrative actions."""
from database import now


def record(db, user, action, entity, entity_id="", detail=""):
    """Write inside the caller's transaction so the log matches what happened."""
    db.execute(
        "INSERT INTO audit_logs (user_id, action, entity, entity_id, detail, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (user["user_id"] if user else None, action, entity, str(entity_id), detail, now()))
