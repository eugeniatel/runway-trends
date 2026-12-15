"""Run the actual offline domain CLI against a disposable migrated work file."""

from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from runway_core import db, evidence


class ObservationCliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "observations.sqlite"
        with closing(db.connect(self.file, create=True)) as conn:
            db.migrate(conn)
            evidence.intake(conn, evidence.synthetic_case())
            evidence.review(conn, "example", "front", "matched", "a", reviewer="operator",
                            basis="Cuff braid and notched collar", expected_revision=0)

    def cli(self, *args, data=None, fail=False):
        run = subprocess.run([sys.executable, "-B", "-E", "-S", "-m", "runway_core.observations",
                              "--db", str(self.file), *args], input=json.dumps(data),
                             cwd=db.ROOT, capture_output=True, text=True, timeout=15)
        if fail:
            self.assertNotEqual(run.returncode, 0)
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_atomic_batch_revision_and_result_replay(self):
        self.cli("install-rules")
        self.assertEqual(self.cli("coverage")["registered"], 222)
        batch = self.cli("example")
        bad = [*batch[:-1], dict(batch[-1], rule_revision=999)]
        self.assertIn("Stale", self.cli("apply", "-", data=bad, fail=True))
        self.assertEqual(self.cli("history", "example"), [])
        draft = self.cli("apply", "-", data=batch)[-1]
        result = dict(event_id="example", kind="measurement", result_id="coverage", scope="one side",
                      inputs=[draft], author="tester", reason="synthetic fixture", method="test-v1",
                      payload=dict(value=1, unit="footwear side", denominator="one inspected side",
                                   calculation="count inspected", uncertainty="other side not examined"))
        measurement = self.cli("derive", "-", data=result)["revision_id"]
        reading, value = self.cli("trace", "example", str(measurement))
        self.assertEqual(reading["evidence"][0]["match_revision"], 1)
        self.assertEqual(value["payload"], result["payload"])
        new = dict(batch[-1], previous=draft, reason="Synthetic change")
        del new["action"]
        revision = self.cli("record", "-", data=new)["revision_id"]
        self.assertEqual(self.cli("stale", "example")[0]["revision_id"], measurement)
        self.assertFalse(self.cli("detail", "example", str(draft))["current"])
        self.assertEqual(self.cli("history", "example", "--object-id", "shoe")[-1]["revision_id"], revision)

    def test_blind_tokens_only_and_no_implicit_initialization(self):
        packet, = self.cli("blind-packet", "example", "a", "--reviewer", "independent")
        self.assertEqual(set(packet), {"token"})
        self.assertIn("permission", self.cli("packet-key", "example", "a", "--reviewer",
                                             "independent", fail=True))
        self.file = self.file.with_name("typo.sqlite")
        self.cli("install-rules", fail=True)
        self.assertFalse(self.file.exists())
