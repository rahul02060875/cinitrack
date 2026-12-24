"""Small sliding-window rate limiter stored in SQLite."""
from database import now, transaction
from services.errors import AppError


def check(key, limit, window_seconds):
    """Count this attempt; raise if `limit` was already reached in the window."""
    cutoff = now() - window_seconds
    with transaction() as db:
        db.execute("DELETE FROM rate_events WHERE created_at < ?", (now() - 86400,))
        used = db.execute("SELECT COUNT(*) FROM rate_events WHERE rate_key=? AND created_at>?",
                          (key, cutoff)).fetchone()[0]
        if used < limit:
            db.execute("INSERT INTO rate_events VALUES (?,?)", (key, now()))
    if used >= limit:
        raise AppError(f"Too many attempts. Try again in {max(1, window_seconds // 60)} minutes.")


def clear(key):
    with transaction() as db:
        db.execute("DELETE FROM rate_events WHERE rate_key=?", (key,))
