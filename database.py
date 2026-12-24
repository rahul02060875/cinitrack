"""SQLite access: connections, transactions and migrations.

Usage:
    query("SELECT ...", params)        -> list of dict
    one("SELECT ...", params)          -> dict or None
    with transaction() as db: ...      -> atomic write (BEGIN IMMEDIATE)
"""
import sqlite3
import time
from contextlib import contextmanager

import config


def connect() -> sqlite3.Connection:
    """Open a connection. Each call gets its own, so threads never share one."""
    config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: we start and end transactions explicitly.
    db = sqlite3.connect(config.DATABASE_PATH, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 15000")
    db.execute("PRAGMA synchronous = NORMAL")
    return db


@contextmanager
def transaction():
    """All-or-nothing write.

    BEGIN IMMEDIATE takes SQLite's single write lock up front, so two customers
    buying the same seat are processed strictly one after the other.
    """
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()


def query(sql, params=()):
    db = connect()
    try:
        return [dict(row) for row in db.execute(sql, params)]
    finally:
        db.close()


def one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql, params=()):
    """Run a single write and return the new row id."""
    with transaction() as db:
        return db.execute(sql, params).lastrowid


def now() -> int:
    return int(time.time())


def marks(values) -> str:
    """Placeholders for an IN (...) list, e.g. '?,?,?'."""
    return ",".join("?" * len(values))


def _statements(script):
    """Split a migration into statements (handles triggers with inner ';')."""
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            yield buffer
            buffer = ""


def migrate():
    """Apply every database/migrations/*.sql file that has not run yet."""
    db = connect()
    try:
        db.execute("PRAGMA journal_mode = WAL")   # readers never block the writer
    finally:
        db.close()
    with transaction() as db:
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                   "(name TEXT PRIMARY KEY, applied_at INTEGER NOT NULL)")
        done = {row["name"] for row in db.execute("SELECT name FROM schema_migrations")}
        for path in sorted(config.SCHEMA_DIR.glob("*.sql")):
            if path.name in done:
                continue
            for statement in _statements(path.read_text(encoding="utf-8")):
                db.execute(statement)
            db.execute("INSERT INTO schema_migrations VALUES (?, ?)", (path.name, now()))
