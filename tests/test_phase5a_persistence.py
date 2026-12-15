"""Revision invalidation, actual CLI and additive upgrade on synthetic work files."""

from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from runway_core import db, evidence, measurement as m, observations as obs
from runway_core.measurement import storage
from tests.test_phase5a_measurement import Fixture, META, target


class History(Fixture):
    def measure(self, roster, previous=None):
        return m.measure(self.c, "E", "count", roster_revision=roster, previous=previous, **META)

    def test_calculator_change_invalidates_results_without_changing_population(self):
        roster = self.roster()
        revision = self.measure(roster)
        self.assertIn("metrics-sha256:", self.detail(revision)["method"])
        self.assertIn("benchmark-sha256:", storage.METHODS["audit"])
        with patch.dict(storage.METHODS, measurement="different-version"):
            self.assertEqual(self.detail(revision)["invalid"], ["method"])
            self.assertTrue(self.detail(roster)["current"])

    def test_new_and_revised_readings_missing_cell_and_stale_evidence(self):
        r = self.roster(self.targets(target("a")))
        before = self.measure(r)
        self.read()
        self.assertTrue(self.detail(before)["current"])
        first = self.judge()
        self.assertEqual(self.detail(before)["invalid"], ["readings_or_coverage"])
        measured = self.measure(r, before)
        self.assertEqual(self.detail(measured)["payload"]["inputs"][0]["revision_id"], first)
        self.assertEqual(self.detail(before)["superseded_by"], measured)
        self.read(stage="adjudication", status="absent", previous=first,
                  inputs=obs.detail(self.c, "E", first)["inputs"])
        self.assertFalse(self.detail(measured)["current"])
        updated = self.measure(r, measured)
        self.assertEqual(self.result(r)["counts"]["absent"], 1)
        self.match("a", "disputed", 1)
        self.assertFalse(self.detail(updated)["current"])
        self.assertEqual(self.result(r)["gaps"], {"stale": 1})
        self.match("a", "matched", 2)
        self.assertEqual(self.result(r)["counts"]["not_examined"], 1)
        self.assertFalse(self.detail(updated)["current"])
        self.assertEqual(self.detail(updated)["payload"]["reports"]["fixed"]["counts"]["absent"], 1)

    def test_target_or_appearance_changes_and_unrelated_features(self):
        r = self.roster(self.targets(target("a")))
        result = self.measure(r)
        self.targets(target("b", target_id="division", feature="toe_division"))
        self.assertTrue(self.detail(result)["current"])
        self.targets(target("b"))
        self.assertEqual(self.detail(r)["invalid"], ["population"])
        self.assertEqual(self.detail(result)["invalid"], ["parent.population"])
        with self.assertRaisesRegex(ValueError, "population"):
            self.result(r)
        new = self.roster(previous=r)
        self.assertEqual(self.result(new)["counts"]["eligible"], 2)
        latest = self.measure(new, result)
        self.register(["c"])
        self.assertEqual(self.detail(latest)["invalid"], ["parent.population"])
        history = m.history(self.c, "E", kind="measurement", name="count")
        self.assertEqual([row["revision"] for row in history], [result, latest])
        self.assertFalse(any(row["current"] for row in history))
        self.assertTrue(all("payload" not in row for row in history))

    def test_roster_and_rule_supersession_requires_explicit_repin(self):
        r = self.roster(unit="appearance")
        first = self.measure(r)
        with self.assertRaises(ValueError):
            self.roster(unit="appearance")
        new = self.roster(self.sides("a"), unit="appearance", previous=r)
        self.assertIn("parent.superseded", self.detail(first)["invalid"])
        with self.assertRaises(ValueError):
            self.roster(previous=r)
        feature = "toe_exposure"
        rule = obs.rule(self.c, feature)
        v = obs.define_rule(self.c, feature, dict(rule["definition"], question="Changed?"),
                            previous=rule["rule_revision"], **META)
        self.assertEqual(self.detail(new)["invalid"], ["rule"])
        with self.assertRaisesRegex(ValueError, "revision"):
            self.roster(previous=new)
        with self.assertRaisesRegex(ValueError, "revised footwear"):
            self.roster(unit="appearance", rule_revision=v, previous=new)

    def test_assessment_change_invalidation_and_event_boundaries(self):
        r = self.roster(self.targets(target("a")))
        before = self.measure(r)
        evidence.assess(self.c, "E", "a-left", "v-a", visibility="clear", adequate=True,
                        reviewer="test", cue="Edge")
        self.assertFalse(self.detail(before)["current"])
        self.assertEqual(self.result(r)["counts"]["evidence_coverage"], 1)
        self.assertEqual(self.result(r)["counts"]["coverage"], 0)
        current = self.measure(r, before)
        self.match("a", "disputed", 1)
        self.assertFalse(self.detail(current)["current"])
        self.assertEqual(self.result(r)["counts"]["evidence_coverage"], 0)
        evidence.intake(self.c, evidence.synthetic_case("elsewhere"))
        with self.assertRaises(ValueError):
            m.calculate(self.c, "elsewhere", r)
        with self.assertRaises(ValueError):
            m.detail(self.c, "E", True)

    def test_savepoints_and_immutable_snapshots(self):
        self.c.execute("BEGIN")
        r = self.roster()
        self.measure(r)
        self.c.rollback()
        self.assertEqual(m.history(self.c, "E"), [])
        self.roster()
        for sql in ["UPDATE measurement_snapshots SET payload='{}'", "DELETE FROM measurement_snapshots",
                    "INSERT OR REPLACE INTO measurement_snapshots SELECT * FROM measurement_snapshots"]:
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.c.execute(sql)
        self.assertTrue(self.detail(r)["current"])
        self.assertEqual(self.c.execute("SELECT count(*) FROM inventories").fetchone()[0], 0)


class Command(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "work file.sqlite"

    def cli(self, *args, data=None, bad=False):
        result = subprocess.run([sys.executable, "-B", "-E", "-S", "-m", "runway_core.measurement", *args],
                                input=data if isinstance(data, str) else json.dumps(data),
                                text=True, capture_output=True, cwd=db.ROOT, timeout=15)
        if bad:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_cli_explicit_only_no_implicit_creation_or_upgrade(self):
        self.assertIn("--db", self.cli("history", "E", bad=True))
        self.assertIn("separate work database", self.cli("--db", "runway.sqlite", "history", "E", bad=True))
        self.cli("--db", str(self.path), "history", "E", bad=True)
        self.assertFalse(self.path.exists())
        with closing(db.connect(self.path, create=True)):
            pass
        self.assertIn("migrate", self.cli("--db", str(self.path), "history", "E", bad=True))

    def test_cli_offline_review_and_empty_reference(self):
        with closing(db.connect(self.path, create=True)) as work:
            db.migrate(work)
            packet = evidence.synthetic_case("E")
            packet["appearances"] = packet["appearances"][:1]
            evidence.intake(work, packet)
            evidence.review(work, "E", "front", "matched", "a", basis="Synthetic", reviewer="align",
                            expected_revision=0)
            evidence.set_permission(work, "E", "gallery", "evaluation", "allowed",
                                    reviewer="test", basis="Synthetic", expected_revision=0)
            capture = work.execute("SELECT capture_id FROM evidence_current_matches").fetchone()[0]
            token = obs.install_rules(work)["toe_exposure"]
        flags = ["--db", str(self.path)]

        def submit(command, **fields):
            return self.cli(*flags, command, "-", data=dict(META, event_id="E", **fields))["revision"]

        roster = submit("freeze-roster", roster_id="toes", scope="one look", level="attribute",
                        feature_id="toe_exposure", unit="appearance", rule_revision=token)
        assignment = dict(split="blind", exposure="unseen", basis="Synthetic", captures={capture: "unseen"})
        split = submit("freeze-split", split_id="test", roster_revision=roster, assignments={"a": assignment},
                       selection="targeted", method="test")
        frozen = submit("freeze-predictions", split_revision=split, partition="blind")
        packet = self.cli(*flags, "review-packet", "-", data=dict(
            event_id="E", predictions_revision=frozen, appearance_id="a", reviewer="reader"))
        self.assertEqual([set(item) for item in packet], [{"token"}])
        work = {"a": dict(adequate_evidence=False, owner_minutes=0, audit_minutes=0)}
        args = dict(predictions_revision=frozen, workload=work)
        preview = self.cli(*flags, "audit", "-", data=dict(args, event_id="E"))
        saved = submit("save-audit", audit_id="empty", **args)
        self.assertEqual(self.cli(*flags, "detail", "E", str(saved))["payload"], preview)
        self.assertEqual(preview["silent_omissions"], ["a"])
        self.assertIsNone(preview["scores"]["accuracy"])

    def test_phase_three_upgrade_preserves_inputs_and_cli_round_trip(self):
        scripts = self.root / "through3"
        scripts.mkdir()
        for path in db.MIGRATIONS.glob("00[123]_*.sql"):
            shutil.copy(path, scripts)
        flags = ["--db", str(self.path)]
        with closing(db.connect(self.path, create=True)) as work:
            with patch.object(db, "MIGRATIONS", scripts):
                db.migrate(work)
                evidence.intake(work, evidence.synthetic_case("E"))
                version = obs.install_rules(work)["toe_exposure"]
                before = db.status(work)["tables"]
            receipt = db.migrate(work)
            self.assertTrue(receipt["backup"])
            self.assertEqual(receipt["applied"][0], "004_measurement.sql")
            after = db.status(work)["tables"]
            for key in before.keys() - {"schema_migrations"}:
                self.assertEqual(before[key], after[key])
            self.assertEqual(db.migrate(work)["applied"], [])
        roster = dict(META, event_id="E", roster_id="s", feature_id="toe_exposure", rule_revision=version,
                      scope="synthetic", level="attribute", unit="appearance")
        r = self.cli(*flags, "freeze-roster", "-", data=roster)["revision"]
        args = dict(event_id="E", roster_revision=r)
        preview = self.cli(*flags, "calculate", "-", data=args)
        self.assertEqual(preview["reports"]["fixed"]["counts"]["missing_ids"], ["a", "b"])
        saved = self.cli(*flags, "measure", "-", data=dict(META, result_id="c", **args))["revision"]
        self.assertEqual(self.cli(*flags, "detail", "E", str(saved))["payload"], preview)
        self.assertEqual(len(self.cli(*flags, "history", "E")), 2)
        self.assertIn("Duplicate", self.cli(*flags, "calculate", "-",
                                            data='{"event_id":"A","event_id":"B"}', bad=True))
        self.assertEqual(self.cli(*flags, "objectives"), m.objectives())
