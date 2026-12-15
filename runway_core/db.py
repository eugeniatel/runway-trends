"""Explicit, additive migrations for the original inventory and new work databases."""

from contextlib import closing, contextmanager
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"
LEGACY = (ROOT / "schema.sql").read_text(encoding="utf-8")
LEDGER = """CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY, name TEXT NOT NULL, sha256 TEXT NOT NULL,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)"""
SIDECARS = ("-wal", "-shm", "-journal")


def is_default_inventory(path):
    """Recognize the default path even before creation, plus links to its file."""
    path = Path(path).resolve()
    default = ROOT / "runway.sqlite"
    if path == default.resolve():
        return True
    try:
        # Different directory entries can refer to the same SQLite file.
        return default.samefile(path)
    except FileNotFoundError:
        return False


def check_file(path, *, new=False, standalone=False):
    if not str(path).strip() or str(path) == ":memory:":
        raise ValueError("Specify a database file")
    if str(path).lower().endswith(SIDECARS):
        raise ValueError(f"Refusing SQLite sidecar name {path}")
    if new and os.path.lexists(path):
        raise FileExistsError(f"Choose a new database path. {path} already exists.")
    if new or standalone:
        if any(os.path.lexists(str(path) + suffix) for suffix in SIDECARS):
            raise ValueError(f"Refusing to use {path} with a SQLite sidecar")


def connect(path, *, create=False, readonly=False):
    """Open exactly the specified file. Typos on non-setup commands must not create databases."""
    check_file(path, new=create and not Path(path).exists())
    path = Path(path).resolve()
    check_file(path)
    mode = "ro" if readonly else "rwc" if create else "rw"
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)
    db.execute("PRAGMA foreign_keys=ON")
    return db


@contextmanager
def _transaction(db, *, write):
    if db.in_transaction:
        raise ValueError("Commit or roll back pending work before inspecting or upgrading")
    db.execute("PRAGMA foreign_keys=ON")
    if not db.execute("PRAGMA foreign_keys").fetchone()[0]:
        raise ValueError("SQLite foreign key support is required")
    if write and db.execute("PRAGMA journal_mode").fetchone()[0] == "off":
        raise ValueError("Enable SQLite journaling before writing")
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def _scripts():
    scripts = []
    for version, path in enumerate(sorted(MIGRATIONS.glob("*.sql")), 1):
        if not re.fullmatch(f"{version:03d}_[a-z0-9_]+[.]sql", path.name):
            raise ValueError(f"Missing or out-of-order migration {version:03d} near {path.name}")
        data = path.read_bytes()
        scripts.append((version, path.name, hashlib.sha256(data).hexdigest(), data.decode("utf-8")))
    if not scripts:
        raise ValueError("Missing foundation migration")
    return tuple(scripts)


def _apply(db, sql):
    # executescript implicitly commits an open transaction. Use SQLite's parser
    # to handle quoted semicolons, comments and complete trigger bodies instead.
    start = 0
    for end, char in enumerate(sql, 1):
        if char != ";" or not sqlite3.complete_statement(sql[start:end]):
            continue
        db.execute(sql[start:end])
        start = end
    if sql[start:].strip():
        db.execute(sql[start:])


def _schema(db):
    return tuple(tuple(row) for row in db.execute(
        """SELECT type,name,sql FROM main.sqlite_master
           WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name"""))


@lru_cache(maxsize=8)
def _expected(scripts):
    """Rebuild an empty reference, admitting only additive schema scripts."""
    with closing(sqlite3.connect(":memory:")) as ref:
        _apply(ref, LEGACY)
        if scripts:
            ref.execute(LEDGER)

        # Check trusted project SQL once before running it on a work database.
        forbidden = {sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SAVEPOINT, sqlite3.SQLITE_PRAGMA,
                     sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_ALTER_TABLE,
                     sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_DROP_VIEW, sqlite3.SQLITE_DROP_INDEX,
                     sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_CREATE_VTABLE}

        def authorize(action, table, column, database, source):
            if action in forbidden or database == "temp":
                return sqlite3.SQLITE_DENY
            if action in (sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_INSERT, sqlite3.SQLITE_DELETE):
                if table != "sqlite_master":
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        ref.set_authorizer(authorize)
        for _, _, _, sql in scripts:
            _apply(ref, sql)
        return _schema(ref)


def _version(db, scripts):
    """None is empty, zero is the complete unversioned legacy inventory."""
    if db.execute("SELECT 1 FROM sqlite_temp_master LIMIT 1").fetchone():
        raise ValueError("Use a clean connection without temporary schema objects")
    schema = _schema(db)
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version < 0 or version > len(scripts):
        raise ValueError(f"Unsupported database version {version}")
    if not schema and version == 0:
        return None
    if schema != _expected(scripts[:version]):
        raise ValueError("Unrecognized or incomplete database schema. No changes applied.")
    if version:
        applied = [tuple(row) for row in db.execute(
            "SELECT version,name,sha256 FROM schema_migrations ORDER BY version")]
        if applied != [s[:3] for s in scripts[:version]]:
            raise ValueError("Migration history or script checksum changed")
    return version


def _check(db):
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("SQLite integrity check failed")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Foreign key check failed")


def _fingerprints(db, names=None):
    """Hash all stored columns, including superseded rows, in primary key order."""
    if names is None:
        names = [name for kind, name, sql in _schema(db) if kind == "table"]
    result = {}
    for name in names:
        quoted = '"' + name.replace('"', '""') + '"'
        keys = sorted((r[5], r[0]+1) for r in db.execute(f"PRAGMA table_info({quoted})") if r[5])
        order = ",".join(str(column) for _, column in keys) or "rowid"
        digest = hashlib.sha256()
        count = 0
        for row in db.execute(f"SELECT * FROM {quoted} ORDER BY {order}"):
            record = json.dumps(tuple(row), default=lambda b: {"blob": b.hex()})
            digest.update(record.encode() + b"\n")
            count += 1
        result[name] = {"rows": count, "sha256": digest.hexdigest()}
    return result


def _describe(db, scripts):
    version = _version(db, scripts)
    if version is None:
        raise ValueError("Database is empty. Run migrate to set it up.")
    _check(db)
    return {"version": version, "latest": len(scripts), "tables": _fingerprints(db)}


def status(db):
    """Inspect the current schema and all revisions in one read snapshot."""
    with _transaction(db, write=False):
        return _describe(db, _scripts())


@contextmanager
def inventory_writer(db):
    """Legacy init and import are atomic and never implicitly upgrade an existing store."""
    with _transaction(db, write=True):
        if _version(db, _scripts()) is None:
            _apply(db, LEGACY)
        yield


def require_current(db):
    scripts = _scripts()
    with _transaction(db, write=False):
        if _version(db, scripts) != len(scripts):
            raise ValueError("Database needs explicit setup or upgrade with migrate")


def migrate(connection):
    """Back up recognized disk stores and apply all pending changes atomically."""
    from .recovery import backup_locked

    db = connection
    scripts = _scripts()
    with _transaction(db, write=True):
        version = _version(db, scripts)
        _check(db)
        pending = scripts[version or 0:]
        receipt = {"version": len(scripts), "applied": [s[1] for s in pending], "backup": None}
        if not pending:
            return receipt
        # Preflight migration SQL on an empty reference before any real DDL.
        expected = _expected(scripts)
        before = _fingerprints(db)
        if version is not None:
            path = db.execute("PRAGMA database_list").fetchone()[2]
            if path:
                receipt["backup"] = backup_locked(db, Path(path), scripts, before)
        else:
            _apply(db, LEGACY)
        if not version:
            db.execute(LEDGER)
        for number, name, checksum, sql in pending:
            _apply(db, sql)
            db.execute("INSERT INTO schema_migrations(version,name,sha256) VALUES (?,?,?)",
                       (number, name, checksum))
            db.execute(f"PRAGMA user_version={number}")
        if _schema(db) != expected or _version(db, scripts) != len(scripts):
            raise ValueError("Migration did not produce the expected schema")
        _check(db)
        before.pop("schema_migrations", None)
        if _fingerprints(db, before) != before:
            raise ValueError("Migration changed existing rows")
        return receipt
