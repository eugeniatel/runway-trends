"""Read-only collection commands and a concurrent writer on synthetic work files."""

from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from runway_core import collection, db, dependencies, evidence, measurement, observations
from tests.test_phase5a_measurement import META


class WorkFile(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test #1.sqlite"
        self.flags = ["--db", str(self.path)]
        self.db = db.connect(self.path, create=True)
        self.addCleanup(self.db.close)
        db.migrate(self.db)
        packet = evidence.synthetic_case("E")
        packet["event"].update(sequence_gaps=1, gap_basis="Synthetic omission")
        evidence.intake(self.db, packet)
        versions = observations.install_rules(self.db)
        self.pins = {}
        for feature in ("toe_exposure", "toe_division"):
            roster = measurement.freeze_roster(self.db, "E", feature, feature_id=feature,
                rule_revision=versions[feature], unit="appearance", level="attribute",
                scope="Registered appearances", **META)
            rev = measurement.measure(self.db, "E", feature, roster_revision=roster, **META)
            self.pins[feature] = dependencies.measurement("E", rev)
        self.request = dict(event_id="E", measurements=self.pins)

    def cli(self, *args, data=None, bad=False):
        result = subprocess.run([sys.executable, "-B", "-E", "-S", "-m", "runway_core.collection", *args],
                                cwd=db.ROOT, input=data if isinstance(data, str) else json.dumps(data),
                                text=True, capture_output=True, timeout=15)
        if bad:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_build_file_and_recheck_stdin_no_writes(self):
        path = self.path.with_suffix(".json")
        path.write_text(json.dumps(self.request), encoding="utf-8")
        before = self.path.read_bytes()
        actual = self.cli(*self.flags, "build", str(path))
        self.assertEqual(actual, collection.build(self.db, **self.request))
        self.assertEqual(actual["event"]["sequence_gaps"], 1)
        self.assertEqual(actual["event"]["gap_basis"], "Synthetic omission")
        self.assertEqual(self.cli(*self.flags, "recheck", "-", data=actual), actual)
        self.assertEqual(self.path.read_bytes(), before)
        evidence.intake(self.db, dict(event=dict(event_id="E"), appearances=[
            dict(appearance_id="later", walk_id="later", basis="Additional synthetic record")]))
        self.assertIn("population", self.cli(*self.flags, "recheck", "-", data=actual, bad=True))

    def test_no_default_creation_or_implicit_upgrade(self):
        self.assertIn("--db", self.cli("build", "-", bad=True))
        self.assertIn("separate work", self.cli("--db", "runway.sqlite", "build", "-", bad=True))
        self.assertIn("database file", self.cli("--db", ":memory:", "build", "-", bad=True))
        missing = self.path.with_name("typo.sqlite")
        self.cli("--db", str(missing), "build", "-", data=self.request, bad=True)
        self.assertFalse(missing.exists())
        missing.touch()
        self.assertIn("migrate", self.cli("--db", str(missing), "build", "-", data=self.request, bad=True))
        self.assertEqual(missing.stat().st_size, 0)

    def test_strict_request_no_duplicate_alias_or_nonfinite_revision(self):
        for raw in ('{"event_id":"E","measurements":{"a":1,"a":2}}',
                    '{"event_id":"E","measurements":{"a":1e999}}', [],
                    dict(self.request, event="E"), dict(self.request, measurements={})):
            with self.subTest(raw=raw):
                self.cli(*self.flags, "build", "-", data=raw, bad=True)

    def test_database_rejects_invalid_migration_ledger_and_dirty_reads(self):
        self.db.execute("PRAGMA read_uncommitted=ON")
        with self.assertRaisesRegex(ValueError, "isolated"):
            collection.build(self.db, **self.request)
        self.db.execute("PRAGMA read_uncommitted=OFF")
        self.db.execute("UPDATE schema_migrations SET sha256='wrong' WHERE version=1")
        with self.assertRaisesRegex(ValueError, "checksum"):
            collection.build(self.db, **self.request)

    def test_wal_replacement_between_questions_cannot_tear_snapshot(self):
        self.assertEqual(self.db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        original = collection.build(self.db, **self.request)
        first, second = sorted(self.pins)
        detail = measurement.detail
        changed = []

        def interleave(reader, event, revision):
            result = detail(reader, event, revision)
            if revision == self.pins[first]["revision"] and not changed:
                prior = self.pins[second]["revision"]
                roster = original["questions"][second]["parent"]
                changed.append(measurement.measure(self.db, event, second, roster_revision=roster,
                                                   previous=prior, **META))
                self.assertFalse(self.db.in_transaction)
            return result

        with closing(db.connect(self.path, readonly=True)) as reader:
            with patch.object(measurement, "detail", side_effect=interleave):
                actual = collection.build(reader, **self.request)
            self.assertEqual(len(changed), 1)
            self.assertEqual(actual, original)
            self.assertFalse(reader.in_transaction)
            with self.assertRaisesRegex(ValueError, "superseded"):
                collection.recheck(reader, actual)
