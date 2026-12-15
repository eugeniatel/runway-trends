"""Offline additive upgrade, recovery, and procedure reproducibility checks."""

from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runway_core import db, dependencies as dep, evidence, measurement as m, observations as obs, recovery
from runway_core.measurement import storage
from tests.test_phase5a_measurement import META
from tests.test_phase5g_dependencies import FIELDS


class Setup(unittest.TestCase):
    def test_fresh_and_repeat(self):
        with closing(sqlite3.connect(":memory:")) as c:
            receipt = db.migrate(c)
            self.assertIn("005_dependencies.sql", receipt["applied"])
            self.assertIsNone(receipt["backup"])
            self.assertEqual(db.migrate(c)["applied"], [])
            self.assertEqual(db.status(c)["tables"]["result_dependencies"]["rows"], 0)

    def test_four_to_five_preserves_history_and_backup(self):
        with TemporaryDirectory() as tmp, closing(db.connect(Path(tmp) / "work.sqlite", create=True)) as c:
            scripts = Path(tmp) / "v4"
            scripts.mkdir()
            for path in db.MIGRATIONS.glob("00[1234]_*.sql"):
                shutil.copy(path, scripts)
            with patch.object(db, "MIGRATIONS", scripts):
                self.assertEqual(db.migrate(c)["version"], 4)
                evidence.intake(c, evidence.synthetic_case("E"))
                rule = obs.install_rules(c)["toe_exposure"]
                obs.add_entity(c, "E", "a", "who", "subject", "wearer")
                obs.add_entity(c, "E", "a", "footwear", "physical_item", "shoe", subject_id="who")
                reading = obs.record(c, "E", "footwear", "toe_exposure", "not_examined", region="toe",
                                     rule_revision=rule, method="test", origin="software", side="left", **META)
                legacy = obs.derive(c, "E", "finding", "legacy", inputs=[reading], **FIELDS)
                with patch.dict(storage.METHODS, roster="measurement-v1", measurement="measurement-v1/old"):
                    roster = m.freeze_roster(c, "E", "toes", feature_id="toe_exposure", unit="appearance",
                                             rule_revision=rule, level="attribute", scope="test", **META)
                    count = m.measure(c, "E", "prevalence", roster_revision=roster, **META)
                    saved = m.detail(c, "E", count)["payload"]
                before = db.status(c)["tables"]
            receipt = db.migrate(c)
            self.assertEqual(receipt["applied"][0], "005_dependencies.sql")
            after = db.status(c)["tables"]
            for table in before.keys() - {"schema_migrations"}:
                self.assertEqual(before[table], after[table])
            self.assertEqual(obs.detail(c, "E", legacy)["pins"], [dep.observation("E", reading)])
            self.assertTrue(obs.detail(c, "E", legacy)["current"])
            self.assertEqual(m.detail(c, "E", count)["payload"], saved)
            self.assertIn("method", m.detail(c, "E", count)["invalid"])
            with self.assertRaises(ValueError):
                dep.derive(c, "E", "finding", "invalid", inputs=[dep.measurement("E", count)], **FIELDS)
            frame = m.freeze_roster(c, "E", "toes", previous=roster, feature_id="toe_exposure",
                                    unit="appearance", rule_revision=rule, level="attribute", scope="test", **META)
            new = dep.recalculate(c, "E", previous=dep.measurement("E", count),
                                  roster=dep.population("E", frame), **META)
            pin = dep.derive(c, "E", "finding", "linked", inputs=[new], **FIELDS)
            self.assertTrue(obs.detail(c, "E", pin["revision"])["current"])
            backup = recovery.restore(receipt["backup"], Path(tmp) / "rollback.sqlite")
            self.assertEqual(backup["version"], 4)
            self.assertEqual(backup["tables"], before)
            self.assertEqual(db.migrate(c)["applied"], [])

    def test_local_procedure_fingerprints_are_scoped(self):
        original = Path.read_bytes
        baseline = storage.method_versions()
        for filename, affected in (
                ("roster.py", {"roster"}), ("units.py", {"roster"}), ("catalog.py", {"roster"}),
                ("counts.py", {"measurement", "predictions", "audit"}),
                ("validation.py", {"measurement", "predictions", "audit"}),
                ("formats.py", {"measurement", "predictions", "audit"}),
                ("procedures.py", {"split", "predictions"}), ("review.py", {"split", "predictions"}),
                ("interpretation.py", {"predictions", "audit"}), ("rights.py", {"predictions"}),
                ("comparison.py", {"audit"}), ("audit.py", {"audit"}), ("scoring.py", {"audit"}),
                ("__main__.py", set())):
            def read(path):
                return original(path) + (b"# changed" if path.name == filename else b"")
            with self.subTest(filename=filename), patch.object(Path, "read_bytes", read):
                changed = storage.method_versions()
                self.assertEqual({k for k in changed if changed[k] != baseline[k]}, affected)
