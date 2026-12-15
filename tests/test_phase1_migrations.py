"""All work takes place in new, isolated stores populated with synthetic records."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runway_core import db, recovery


def populate_legacy(conn):
    """Match the revision shape of an old inventory, plus a separate reviewed event."""
    conn.executescript(db.LEGACY)
    with conn:
        for event, size in (("one", 62), ("two", 1)):
            conn.execute("INSERT INTO shows VALUES (?, 'House', 'Line', 'S', '2025', ?, 'url', 'credit')",
                         (event, size))
            conn.executemany("INSERT INTO looks VALUES (?,?,?,?)",
                             ((event, i, f"url-{i}", f"image-{i}") for i in range(1, size+1)))
            conn.execute("INSERT INTO claims VALUES (?, 'speaker', 'scope', 'claim', 'url')", (event,))
            conn.execute("INSERT INTO metadata_tags VALUES (?, 1, 'hint')", (event,))
        for index in range(-4, 65):
            event, stage = ("two", "reviewed") if index > 62 else ("one", "draft")
            number = index if 1 <= index <= 62 else 1
            revision = conn.execute("""INSERT INTO inventories(show_id, number, stage, author, note)
                                       VALUES (?, ?, ?, 'fixture', ?)""",
                                    (event, number, stage, f"revision {index}")).lastrowid
            count = 4 + int(index <= 12)
            conn.executemany("""INSERT INTO items(inventory_id,family,category,subtype,evidence,attributes)
                                VALUES (?, 'garment','coat','',?,'{}')""",
                             ((revision, f"visible cue {index}.{i}") for i in range(count)))


def legacy_rows(conn):
    return {table: conn.execute(f"SELECT * FROM {table} ORDER BY 1,2,3").fetchall()
            for table in ("shows", "looks", "metadata_tags", "claims",
                          "inventories", "items", "current_inventory")}


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "A new #store?.sqlite"
        self.conn = db.connect(self.path, create=True)
        self.addCleanup(self.conn.close)

    def version(self):
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def test_fresh_idempotent_and_foreign_keys(self):
        with closing(sqlite3.connect(":memory:")) as fresh:
            receipt = db.migrate(fresh)
            self.assertIsNone(receipt["backup"])
            self.assertEqual(receipt["applied"], [f.name for f in sorted(db.MIGRATIONS.glob("*.sql"))])
            self.assertGreaterEqual(receipt["version"], 3)
            self.assertEqual(fresh.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            db.require_current(fresh)
            with self.assertRaises(sqlite3.IntegrityError):
                fresh.execute("INSERT INTO looks VALUES ('x',1,'x','x')")
            fresh.rollback()
            self.assertEqual(db.migrate(fresh)["applied"], [])
            self.assertEqual(db.status(fresh)["tables"]["shows"]["rows"], 0)

    def test_wal_upgrade_restore_rollback_and_full_history(self):
        c = self.conn
        self.assertEqual(c.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        populate_legacy(c)
        original = legacy_rows(c)
        self.assertEqual(len(original["inventories"]) - len(original["current_inventory"]), 6)
        receipt = db.migrate(c)
        self.assertEqual(legacy_rows(c), original)
        self.assertEqual(c.execute("""SELECT count(*) FROM items i JOIN current_inventory v
            ON v.id=i.inventory_id WHERE v.stage='draft'""").fetchone()[0], 260)
        self.assertEqual(c.execute("SELECT count(*) FROM inventories WHERE show_id='one' AND stage='reviewed'")
                         .fetchone()[0], 0)
        self.assertIsNone(db.migrate(c)["backup"])
        self.assertEqual(len(list(self.root.glob("*.backup.sqlite"))), 1)
        target = self.root / "rollback.sqlite"
        self.assertEqual(recovery.restore(receipt["backup"], target)["version"], 0)
        with closing(db.connect(target)) as old:
            self.assertEqual(legacy_rows(old), original)
            self.assertEqual(old.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            with self.assertRaises(ValueError):
                db.require_current(old)
            db.migrate(old)
            self.assertEqual(legacy_rows(old), original)

    def test_incremental_upgrade_preserves_checkpoint_tables(self):
        scripts = self.root / "migrations"
        scripts.mkdir()
        shutil.copy(db.MIGRATIONS / "001_foundation.sql", scripts)
        with patch.object(db, "MIGRATIONS", scripts):
            db.migrate(self.conn)
        self.assertEqual(self.version(), 1)
        with self.conn:
            self.conn.execute("INSERT INTO analysis_runs VALUES (?, '{}', 'now')", ("a"*64,))
        previous = db.status(self.conn)
        receipt = db.migrate(self.conn)
        self.assertTrue(receipt["applied"][0].startswith("002_"))
        self.assertEqual(db.status(self.conn)["tables"]["analysis_runs"], previous["tables"]["analysis_runs"])
        with closing(db.connect(receipt["backup"], readonly=True)) as image:
            self.assertEqual(db.status(image), previous)

    def test_new_writer_cannot_slip_between_backup_and_migration(self):
        populate_legacy(self.conn)
        original_snapshot = recovery._snapshot

        def attempt_write(source, destination):
            with closing(sqlite3.connect(source, timeout=0)) as competing:
                with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                    competing.execute("DELETE FROM items")
            original_snapshot(source, destination)

        with patch.object(recovery, "_snapshot", side_effect=attempt_write) as snapshot:
            db.migrate(self.conn)
            snapshot.assert_called_once()
        self.assertEqual(db.status(self.conn)["tables"]["items"]["rows"], 293)

    def test_backup_failure_and_injected_interruption_roll_back_all_ddl(self):
        populate_legacy(self.conn)
        initial = db.status(self.conn)
        with patch.object(recovery, "_snapshot", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                db.migrate(self.conn)
        self.assertEqual(db.status(self.conn), initial)
        apply = db._apply

        def interrupted(conn, sql):
            apply(conn, sql)
            if conn is self.conn and self.version() == 1:
                raise KeyboardInterrupt

        with patch.object(db, "_apply", side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                db.migrate(self.conn)
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(db.status(self.conn), initial)
        with closing(db.connect(self.path)) as reopened:
            self.assertEqual(db.status(reopened), initial)
            self.assertEqual(db.migrate(reopened)["applied"][0], "001_foundation.sql")

    def test_incompatible_unversioned_schema_or_pending_work(self):
        self.conn.execute("CREATE TABLE shows(id TEXT)")
        with self.assertRaisesRegex(ValueError, "schema"):
            db.migrate(self.conn)
        self.conn.execute("INSERT INTO shows VALUES ('pending')")
        with self.assertRaisesRegex(ValueError, "pending work"):
            db.migrate(self.conn)
        self.assertTrue(self.conn.in_transaction)
        self.conn.rollback()
        self.assertEqual(self.version(), 0)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM shows").fetchone()[0], 0)

    def test_reject_history_drift_future_version_and_dropped_object(self):
        db.migrate(self.conn)
        version = self.version()
        with self.conn:
            self.conn.execute("UPDATE schema_migrations SET sha256='wrong' WHERE version=1")
        with self.assertRaisesRegex(ValueError, "checksum"):
            db.migrate(self.conn)
        self.conn.execute("PRAGMA user_version=999")
        with self.assertRaisesRegex(ValueError, "version"):
            db.migrate(self.conn)
        self.conn.execute(f"PRAGMA user_version={version}")
        self.conn.execute("DROP VIEW current_inventory")
        with self.assertRaisesRegex(ValueError, "schema"):
            db.migrate(self.conn)

    def test_invalid_foreign_key_and_bad_migration_fail_closed(self):
        populate_legacy(self.conn)
        self.conn.execute("PRAGMA foreign_keys=OFF")
        with self.conn:
            self.conn.execute("INSERT INTO metadata_tags VALUES ('other',1,'x')")
        with self.assertRaisesRegex(ValueError, "Foreign key"):
            db.migrate(self.conn)
        with self.conn:
            self.conn.execute("DELETE FROM metadata_tags WHERE show_id='other'")
        folder = self.root / "bad"
        folder.mkdir()
        with patch.object(db, "MIGRATIONS", folder):
            (folder / "002_wrong.sql").write_text("CREATE TABLE t(x);")
            with self.assertRaisesRegex(ValueError, "order"):
                db.migrate(self.conn)
            for command in ("COMMIT;", "PRAGMA user_version=99;", "DELETE FROM inventories;"):
                (folder / "001_bad.sql").write_text(command)
                with self.assertRaises(sqlite3.DatabaseError):
                    db.migrate(self.conn)
        self.assertEqual(self.version(), 0)
        self.assertEqual(db.status(self.conn)["tables"]["inventories"]["rows"], 69)

    def test_restore_rejects_overwrite_sidecars_and_modified_backup(self):
        populate_legacy(self.conn)
        backup = self.root / "backup.sqlite"
        expected = db.status(self.conn)
        recovery.backup(self.conn, backup)
        with self.assertRaises(FileExistsError):
            recovery.backup(self.conn, backup)
        with self.assertRaises(FileExistsError):
            recovery.restore(backup, self.path)
        target = self.root / "restore.sqlite"
        Path(str(target) + "-wal").touch()
        with self.assertRaisesRegex(ValueError, "sidecar"):
            recovery.restore(backup, target)
        with closing(db.connect(backup)) as changed:
            with changed:
                changed.execute("UPDATE inventories SET note='tampered'")
        with self.assertRaisesRegex(ValueError, "checksum"):
            recovery.restore(backup, self.root / "other.sqlite")
        self.assertFalse((self.root / "other.sqlite").exists())
        self.assertEqual(db.status(self.conn), expected)

    def test_reject_sidecar_names_or_orphaned_recovery_data(self):
        populate_legacy(self.conn)
        backup = self.root / "backup.sqlite"
        recovery.backup(self.conn, backup)
        for suffix in db.SIDECARS:
            reserved = Path(str(self.path) + suffix)
            with self.assertRaisesRegex(ValueError, "sidecar"):
                recovery.backup(self.conn, reserved)
            with self.assertRaisesRegex(ValueError, "sidecar"):
                recovery.restore(backup, reserved)
            missing = self.root / ("new" + suffix + ".sqlite")
            orphan = Path(str(missing) + suffix)
            orphan.write_bytes(b"unrecovered")
            with self.assertRaisesRegex(ValueError, "sidecar"):
                db.connect(missing, create=True)
            self.assertEqual(orphan.read_bytes(), b"unrecovered")
            self.assertFalse(missing.exists())


class OfflineSetup(unittest.TestCase):
    def test_cli_without_checkout_data_dependencies_or_implicit_database(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("runway.py", "label_search.py", "collect_vogue.py", "schema.sql"):
                shutil.copy(db.ROOT / name, root)
            shutil.copytree(db.ROOT / "migrations", root / "migrations")
            (root / "runway_core").mkdir()
            for file in (db.ROOT / "runway_core").glob("*.py"):
                shutil.copy(file, root / "runway_core")

            def cli(*args, fail=False):
                result = subprocess.run([sys.executable, "-E", "-S", "-B",
                                         "runway.py", *args], cwd=root, capture_output=True, text=True)
                if fail:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("Traceback", result.stderr)
                    return result.stderr
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)

            for args in (["migrate"], ["db-status"], ["backup", "old"], ["restore", "snap"],
                         ["run", "status", "unknown"]):
                self.assertIn("--db", cli(*args, fail=True))
            self.assertFalse((root / "runway.sqlite").exists())
            self.assertIn("separate work database", cli("--db", "runway.sqlite", "migrate", fail=True))
            flags = ["--db", "work.sqlite"]
            cli(*flags, "db-status", fail=True)
            self.assertFalse((root / "work.sqlite").exists())
            self.assertIsNone(cli(*flags, "migrate")["backup"])
            plan = dict(collection="offline", scope="demo", input_version="v1", software_version="auto",
                        method_version="Edition 5", sources={"fixture": "v1"}, models={}, settings={},
                        steps=["load"])
            (root / "run.json").write_text(json.dumps(plan), encoding="utf-8")
            run = cli(*flags, "run", "start", "run.json")
            self.assertTrue(run["manifest"]["software_version"].startswith("runway-sha256:"))
            cli(*flags, "run", "checkpoint", run["run_id"], "load", "1")
            status = cli(*flags, "db-status")
            self.assertEqual(status["latest"], status["version"])
            self.assertEqual(cli(*flags, "migrate")["applied"], [])
            cli(*flags, "backup", "point.sqlite")
            cli("--db", "other.sqlite", "restore", "point.sqlite")
            self.assertEqual(status, cli("--db", "other.sqlite", "db-status"))
            self.assertFalse((root / "runway.sqlite").exists())
