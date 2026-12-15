"""Synthetic run history, atomicity, interleaving and offline recovery."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from runway_core import db, runs


ROOT = Path(__file__).resolve().parents[1]
PLAN = dict(collection="synthetic", scope="fixture", input_version="input-v1",
            method_version="Edition 5", software_version="build-1",
            sources={"catalog": "v1"}, models={}, settings={}, steps=["load", "write"])
INSERT = "INSERT INTO shows VALUES (?, 'fixture', 'line', 'season', 'date', 1, 'src', 'credit')"


class RunTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite"
        self.conn = db.connect(self.path, create=True)
        self.addCleanup(self.conn.close)
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)
        self.run_id = runs.start(self.conn, PLAN)

    def state(self):
        return runs.status(self.conn, self.run_id)

    def test_identity_and_roundtrip(self):
        initial = self.state()
        self.assertEqual(initial["manifest"], PLAN)
        self.assertEqual(initial["pending"], PLAN["steps"])
        self.assertIsNone(initial["completed_at"])
        self.assertEqual(runs.start(self.conn, dict(reversed(list(PLAN.items())))), self.run_id)
        self.assertEqual(initial, self.state())
        changes = dict(collection="another", scope="coverage", input_version="input-v2",
                       method_version="revision", software_version="build-2",
                       sources={"catalog": "v2"}, models={"fixture": "v1"},
                       settings={"seed": 42}, steps=["write", "load"])
        ids = {runs.start(self.conn, {**PLAN, key: value}) for key, value in changes.items()}
        self.assertNotIn(self.run_id, ids)
        self.assertEqual(len(ids), len(changes))

    def test_auto_version_pins_uncommitted_code_and_runtime(self):
        manifest = dict(PLAN, software_version="auto")
        key = runs.start(self.conn, manifest)
        version = runs.status(self.conn, key)["manifest"]["software_version"]
        self.assertEqual(version, runs.software_version())
        self.assertIn(sqlite3.sqlite_version, version)
        self.assertEqual(key, runs.start(self.conn, manifest))
        self.assertEqual(manifest["software_version"], "auto")
        with patch.object(runs, "software_version", return_value="runway-sha256:new"):
            with self.assertRaisesRegex(ValueError, "Software changed"):
                runs.checkpoint(self.conn, key, "load", 1)
            self.assertNotEqual(key, runs.start(self.conn, manifest))
        self.assertEqual(runs.status(self.conn, key)["pending"], manifest["steps"])

    def test_auto_version_tracks_runtime_research_only(self):
        original = Path.read_bytes
        previous = runs.software_version()
        for name in ("metrics.py", "benchmark.py", "test_metrics.py", "pilot.py"):
            def read(path):
                raw = original(path)
                return raw + b"\n# changed" if path == ROOT / "research" / name else raw
            with self.subTest(name=name), patch.object(Path, "read_bytes", read):
                self.assertEqual(previous != runs.software_version(),
                                 name in ("metrics.py", "benchmark.py"))

    def test_invalid_inputs_and_unsafe_start(self):
        for changes in ({"extra": 1}, {"scope": " "}, {"models": {"m": 1}}, {"sources": {}},
                        {"settings": {"x": float("nan")}}, {"steps": ["a", "a"]}, {"steps": []}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                runs.start(self.conn, {**PLAN, **changes})
        self.conn.execute(INSERT, ("uncommitted",))
        with self.assertRaises(ValueError):
            runs.start(self.conn, PLAN)
        self.assertTrue(self.conn.in_transaction)
        self.conn.rollback()
        self.conn.execute("PRAGMA foreign_keys=OFF")
        with self.assertRaises(ValueError):
            runs.start(self.conn, PLAN)

    def test_attempts_rollback_retry_and_resume(self):
        def fail(work):
            with work:
                work.execute(INSERT, ("rolled-back",))
            raise RuntimeError("interrupted")

        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            runs.resume(self.conn, self.run_id, {"load": lambda work: 0, "write": fail})
        self.assertEqual(self.conn.execute("SELECT count(*) FROM shows").fetchone()[0], 0)
        self.assertEqual(self.state()["failed"], {"write": "RuntimeError: interrupted"})
        self.assertEqual(self.state()["completed"], {"load": 0})
        self.assertEqual(self.state()["status"], "failed")
        with self.assertRaises(ValueError):
            runs.resume(self.conn, self.run_id, {})
        with self.assertRaises(ValueError):
            runs.retry(self.conn, self.run_id, "load")
        runs.retry(self.conn, self.run_id, "write")
        self.assertEqual(self.state()["pending"], ["write"])
        with closing(db.connect(self.path)) as reopened:
            state = runs.resume(reopened, self.run_id, {"write": lambda work: {"count": 1}})
            self.assertEqual([event["kind"] for event in state["history"]],
                             ["completed", "failed", "retry", "completed"])
            self.assertIsNotNone(state["completed_at"])
            self.assertEqual(state["status"], "completed")
            self.assertEqual(state["review_status"], "unreviewed")
            self.assertEqual(state, runs.resume(reopened, self.run_id, {}))
        self.assertEqual(state, self.state())

    def test_process_death_does_not_commit_half_a_step(self):
        runs.checkpoint(self.conn, self.run_id, "load", True)
        before = self.state()
        script = """
import os, sys
from runway_core import db, runs
def interrupted(work):
    with work:
        work.execute(sys.argv[3], ('once',))
    os._exit(73)
runs.perform(db.connect(sys.argv[1]), sys.argv[2], 'write', interrupted)
"""
        child = subprocess.run([sys.executable, "-B", "-c", script, str(self.path), self.run_id, INSERT],
                               cwd=ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(child.returncode, 73, child.stderr)
        self.assertEqual(before, self.state())
        self.assertIsNone(self.conn.execute("SELECT id FROM shows").fetchone())

        def finish(work):
            with work:
                work.execute(INSERT, ("once",))
            return "once"
        runs.resume(self.conn, self.run_id, {"write": finish})
        self.assertEqual(runs.perform(self.conn, self.run_id, "write", finish), "once")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM shows").fetchone()[0], 1)
        self.assertEqual(len(self.state()["history"]), 2)

    def test_concurrent_workers_share_one_committed_result(self):
        barrier = Barrier(2)

        def worker(name):
            def write(work):
                work.execute(INSERT, (name,))
                return name
            with closing(db.connect(self.path)) as conn:
                barrier.wait(timeout=5)
                return runs.perform(conn, self.run_id, "load", write)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(worker, ["a", "b"])
        self.assertEqual(first, second)
        self.assertEqual([r[0] for r in self.conn.execute("SELECT id FROM shows")], [first])
        self.assertEqual(len(self.state()["history"]), 1)

    def test_callback_failure_on_unsafe_commit_or_invalid_result(self):
        for result in ("commit", "unserializable"):
            def write(work):
                work.execute(INSERT, ("partial",))
                if result == "commit":
                    work.execute("COMMIT")
                return object()
            with self.subTest(result=result), self.assertRaises((TypeError, ValueError)):
                runs.perform(self.conn, self.run_id, "load", write)
            self.assertIsNone(self.conn.execute("SELECT id FROM shows").fetchone())
            runs.retry(self.conn, self.run_id, "load")

    def test_damaged_savepoint_aborts_outer_transaction(self):
        def bad_callback(work):
            work.execute(INSERT, ("partial",))
            work.execute("RELEASE run_checkpoint")
            raise RuntimeError("broken savepoint")
        with self.assertRaises(sqlite3.OperationalError):
            runs.perform(self.conn, self.run_id, "load", bad_callback)
        self.assertIsNone(self.conn.execute("SELECT id FROM shows").fetchone())
        self.assertEqual(self.state()["pending"], PLAN["steps"])

    def test_cursor_cannot_implicitly_commit_work(self):
        def broken(work):
            cursor = work.execute(INSERT, ("partial",))
            cursor.executescript("SELECT 1;")

        with self.assertRaises(AttributeError):
            runs.perform(self.conn, self.run_id, "load", broken)
        self.assertIsNone(self.conn.execute("SELECT id FROM shows").fetchone())
        runs.retry(self.conn, self.run_id, "load")

        def complete(work):
            rows = work.executemany(INSERT, [("a",), ("b",), ("c",)])
            self.assertEqual(rows.rowcount, 3)
            self.assertFalse(hasattr(rows, "connection"))
            self.assertFalse(hasattr(rows, "executescript"))
            for sql in ("/*test*/ COMMIT", "; END;", "-- early\nCOMMIT;", "ROLLBACK"):
                with self.assertRaises(ValueError):
                    work.execute(sql)
            cursor = work.execute("SELECT id FROM shows ORDER BY id")
            self.assertEqual(cursor.description[0][0], "id")
            self.assertEqual(cursor.fetchone()[0], "a")
            self.assertEqual(cursor.fetchmany(1)[0][0], "b")
            self.assertEqual([r[0] for r in cursor], ["c"])
            return rows.rowcount
        self.assertEqual(runs.perform(self.conn, self.run_id, "load", complete), 3)

    def test_conflicting_replay_stale_review_and_preserved_history(self):
        def review(based_on, decision):
            runs.review(self.conn, self.run_id, decision, "fixture", "testing", based_on)
        with self.assertRaises(ValueError):
            review(0, "reviewed")
        with self.assertRaises(ValueError):
            runs.checkpoint(self.conn, self.run_id, "write", "early")
        runs.checkpoint(self.conn, self.run_id, "load", None)
        runs.checkpoint(self.conn, self.run_id, "load", None)
        with self.assertRaises(ValueError):
            runs.checkpoint(self.conn, self.run_id, "load", "conflict")
        runs.checkpoint(self.conn, self.run_id, "write", "ok")
        review(0, "changes_requested")
        with self.assertRaises(ValueError):
            review(0, "reviewed")
        review(1, "reviewed")
        self.assertEqual([r["revision"] for r in self.state()["reviews"]], [1, 2])
        self.assertEqual(self.state()["review_status"], "reviewed")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM inventories").fetchone()[0], 0)
        self.assertEqual(len(self.state()["history"]), 2)
        for table in ("analysis_runs", "analysis_events", "analysis_reviews"):
            for sql in (f"UPDATE {table} SET run_id=run_id", f"DELETE FROM {table}",
                        f"REPLACE INTO {table} SELECT * FROM {table}"):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError), self.conn:
                    self.conn.execute(sql)

    def test_cli_recovery_and_status(self):
        def cli(*args, success=True):
            process = subprocess.run([sys.executable, "-B", "runway.py", "--db", str(self.path),
                                      "run", *args], cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(process.returncode == 0, success, process.stderr or process.stdout)
            self.assertNotIn("Traceback", process.stderr)
            return json.loads(process.stdout) if success else process.stderr

        packet = self.path.with_suffix(".json")
        packet.write_text(json.dumps(PLAN), encoding="utf-8")
        self.assertEqual(cli("start", str(packet))["run_id"], self.run_id)
        cli("checkpoint", self.run_id, "load", '{"count":3}')
        cli("fail", self.run_id, "write", "unavailable")
        packet.write_text('{"write":"ok"}', encoding="utf-8")
        cli("resume", self.run_id, str(packet), success=False)
        cli("retry", self.run_id, "write")
        packet.write_text('{"write":"ok","write":"bad"}', encoding="utf-8")
        cli("resume", self.run_id, str(packet), success=False)
        packet.write_text('{"write":"ok"}', encoding="utf-8")
        final = cli("resume", self.run_id, str(packet))
        self.assertEqual(final["completed"], {"load": {"count": 3}, "write": "ok"})
        self.assertEqual(final, cli("resume", self.run_id, str(packet)))
        self.assertEqual(final, cli("status", self.run_id))
        cli("review", self.run_id, "--decision", "reviewed", "--by", "fixture",
            "--based-on", "0", "--note", "test review")
        self.assertEqual(self.state()["review_status"], "reviewed")
