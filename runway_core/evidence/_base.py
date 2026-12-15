"""Small SQLite helpers. Never commit an outer caller's transaction."""
from contextlib import contextmanager
from datetime import date


def text(value, name="value"):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(f"Expected nonempty text for {name}")
    return value


def day(value):
    parsed = date.fromisoformat(text(value, "date"))
    if parsed.isoformat() != value:
        raise ValueError("Use YYYY-MM-DD dates")
    return parsed


def checked(db):
    if not db.execute("PRAGMA foreign_keys").fetchone()[0]:
        raise ValueError("Enable SQLite foreign keys before using evidence")


@contextmanager
def atomic(db):
    checked(db)
    db.execute("SAVEPOINT evidence_write")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK TO evidence_write")
        raise
    finally:
        db.execute("RELEASE evidence_write")


def rows(db, sql, *params):
    cursor = db.execute(sql, params)
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def one(db, sql, *params):
    result = rows(db, sql, *params)
    if len(result) != 1:
        raise ValueError("Expected exactly one existing record")
    return result[0]


def revision(previous, expected):
    if type(expected) is not int or expected != previous:
        raise ValueError(f"Stale revision, expected_revision must be {previous}")
    return previous + 1
