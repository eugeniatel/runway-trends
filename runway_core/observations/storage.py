"""Shared transaction boundaries, identifiers and revision tokens."""

import json
import sqlite3
from functools import wraps


def atomic(operation):
    """Nest inside a caller's run step without ever committing its other work."""
    @wraps(operation)
    def call(db, *args, **kwargs):
        if not db.execute("PRAGMA foreign_keys").fetchone()[0]:
            raise ValueError("Enable SQLite foreign keys before writing observations")
        db.execute("SAVEPOINT observation_write")
        try:
            result = operation(db, *args, **kwargs)
            db.execute("RELEASE observation_write")
            return result
        except BaseException as exc:
            db.execute("ROLLBACK TO observation_write")
            db.execute("RELEASE observation_write")
            if isinstance(exc, sqlite3.IntegrityError):
                raise ValueError(str(exc)) from exc
            raise
    return call


def text(*values):
    if any(not isinstance(v, str) or not v or v != v.strip() or "\0" in v for v in values):
        raise ValueError("Expected nonempty trimmed text")


def token(value):
    if type(value) is not int or not 0 < value < 2 ** 63:
        raise ValueError("Expected a positive integer revision")


def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def rows(db, sql, args=()):
    cursor = db.execute(sql, args)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def one(db, sql, args, error):
    found = rows(db, sql, args)
    if len(found) != 1:
        raise ValueError(error)
    return found[0]


def head(db, event_id, kind, stream):
    row = db.execute("""SELECT revision_id FROM obs_revisions
        WHERE event_id=? AND kind=? AND stream=? ORDER BY revision_id DESC LIMIT 1""",
                     (event_id, kind, stream)).fetchone()
    return row[0] if row else None


def append(db, event_id, kind, stream, object_id, previous, author, origin,
           method, methodology, reason, run_id):
    text(event_id, object_id, author, origin, method, methodology, reason)
    if previous is not None:
        token(previous)
    if previous != head(db, event_id, kind, stream):
        raise ValueError("Stale or mismatched previous revision")
    if run_id is not None:
        text(run_id)
        run = one(db, "SELECT manifest FROM analysis_runs WHERE run_id=?", (run_id,), "Unknown run")
        manifest = json.loads(run["manifest"])
        if manifest["collection"] != event_id or manifest["method_version"] != methodology:
            raise ValueError("Run collection or methodology mismatch")
    return db.execute("""INSERT INTO obs_revisions
        (event_id,kind,stream,object_id,previous,author,origin,method,methodology,reason,run_id)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                      (event_id, kind, stream, object_id, previous, author, origin, method,
                       methodology, reason, run_id)).lastrowid


def dependencies(db, event_id, revision_id, inputs, role):
    db.executemany("INSERT INTO obs_dependencies VALUES (?,?,?,?,?)",
                   [(event_id, revision_id, item, role, n) for n, item in enumerate(inputs)])


def require_current(db, event_id, revision_id):
    from ..visual.evidence import temporal_changes

    token(revision_id)
    if temporal_changes(db, event_id, revision_id):
        raise ValueError("Invalid or stale temporal support for input revision")
    return one(db, "SELECT * FROM obs_current WHERE event_id=? AND revision_id=?",
               (event_id, revision_id), "Invalid, foreign or stale input revision")
