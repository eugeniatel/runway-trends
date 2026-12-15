"""Verified SQLite snapshots. Roll back into a new path, never over an open store."""

from contextlib import closing
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import db as storage


def _digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _snapshot(source, destination):
    # A second reader sees exactly the last commit under the writer's reserved
    # lock, including WAL pages. Backing up the write connection itself hangs.
    def progress(code, remaining, total):
        if code in (5, 6):  # SQLITE_BUSY, SQLITE_LOCKED (not named on Python 3.9)
            raise sqlite3.OperationalError("Unable to read locked source for backup")

    with closing(storage.connect(source, readonly=True)) as reader, \
            closing(storage.connect(destination, create=True)) as copy:
        reader.backup(copy, progress=progress)
        copy.execute("PRAGMA journal_mode=DELETE")


def backup_locked(db, source, scripts, before, destination=None):
    """Caller holds BEGIN IMMEDIATE from before the snapshot until after upgrade."""
    if destination is None:
        destination = source.with_name(f"{source.name}.v{db.execute('PRAGMA user_version').fetchone()[0]}"
                                       f"-{uuid4().hex}.backup.sqlite")
    path = Path(destination).absolute()
    checksum = Path(str(path) + ".sha256")
    storage.check_file(path, new=True)
    if checksum.exists():
        raise FileExistsError(f"Checksum already exists at {checksum}")
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "backup.sqlite"
        _snapshot(source, staged)
        staged.chmod(0o600)
        with closing(storage.connect(staged, readonly=True)) as copy:
            report = storage._describe(copy, scripts)
        if report["tables"] != before or report["version"] != db.execute("PRAGMA user_version").fetchone()[0]:
            raise ValueError("Backup differs from locked database")
        digest = _digest(staged)
        receipt = Path(tmp) / "checksum"
        receipt.write_text(digest + "\n", encoding="ascii")
        # Atomic, no-clobber publication on the same filesystem.
        os.link(receipt, checksum)
        try:
            os.link(staged, path)
        except BaseException:
            checksum.unlink()
            raise
    return str(path)


def backup(db, destination):
    with storage._transaction(db, write=True):
        scripts = storage._scripts()
        report = storage._describe(db, scripts)
        source = db.execute("PRAGMA database_list").fetchone()[2]
        if not source:
            raise ValueError("Backup requires a file database")
        report["backup"] = backup_locked(db, Path(source), scripts, report["tables"], destination)
        return report


def restore(source, destination):
    """Verify the stored byte checksum and schema before publishing a fresh copy."""
    source = Path(source).absolute()
    target = Path(destination).absolute()
    storage.check_file(target, new=True)
    storage.check_file(source, standalone=True)
    expected = Path(str(source) + ".sha256").read_text(encoding="ascii").strip()
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "restored.sqlite"
        shutil.copyfile(source, staged)
        staged.chmod(0o600)
        if _digest(staged) != expected:
            raise ValueError("Backup checksum mismatch")
        with closing(storage.connect(staged, readonly=True)) as copy:
            report = storage.status(copy)
        storage.check_file(target, new=True)
        os.link(staged, target)
    return dict(report, restored=str(target))
