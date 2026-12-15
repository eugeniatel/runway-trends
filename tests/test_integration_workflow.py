"""Phase 1-3 contract. Run real APIs on invented references, with no media."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import runway
from runway_core import db, evidence, observations as obs, recovery, runs


def register(work, event):
    return evidence.intake(work, evidence.synthetic_case(event))


def match(work, event, previous=0, status="matched", appearance="a"):
    return evidence.review(work, event, "front", status, appearance,
                           reviewer="fixture", basis="Collar shape and cuff braid",
                           expected_revision=previous)


def observe(work, event, run_id, match_revision=1):
    rule = obs.install_rules(work)["toe_exposure"]
    obs.add_entity(work, event, "a", "wearer", "subject", "wearer")
    obs.add_entity(work, event, "a", "shoe", "physical_item", "left shoe", subject_id="wearer")
    return obs.record(work, event, "shoe", "toe_exposure", "present", rule_revision=rule,
                      author="fixture", method="test", reason="Aperture in the toe upper",
                      region="toe", side="left", run_id=run_id,
                      evidence=[dict(view_id="front", match_revision=match_revision,
                                     visibility="clear", clue="Hosiery visible through opening")])


def plan(event):
    packet = json.dumps(evidence.synthetic_case(event), sort_keys=True).encode()
    return dict(collection=event, scope="left toe exposure", method_version="Edition 5",
                software_version="integration-fixture-v1", input_version=sha256(packet).hexdigest(),
                models={}, settings={}, sources={"gallery": "fixture-v1"},
                steps=["intake", "match", "observe"])


class IntegratedWorkflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "synthetic.sqlite"
        self.conn = db.connect(self.path, create=True)
        self.addCleanup(self.conn.close)
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)

    def test_interrupted_observation_resume_restore_and_invalidation(self):
        event = "test-event"
        run_id = runs.start(self.conn, plan(event))
        runs.perform(self.conn, run_id, "intake", lambda work: register(work, event))
        self.assertIsNone(self.conn.execute("SELECT * FROM evidence_current_matches").fetchone())
        revision = runs.perform(self.conn, run_id, "match", lambda work: match(work, event))
        self.assertEqual(revision, 1)

        def stop_after_insert(work):
            observe(work, event, run_id)
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            runs.perform(self.conn, run_id, "observe", stop_after_insert)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM obs_entities").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM obs_revisions").fetchone()[0], 0)
        with closing(db.connect(self.path)) as reopened:
            self.assertEqual(runs.start(reopened, plan(event)), run_id)
            self.assertEqual(runs.status(reopened, run_id)["pending"], ["observe"])
            callbacks = {"observe": lambda work: observe(work, event, run_id)}
            result = runs.resume(reopened, run_id, callbacks)
            self.assertEqual(result, runs.resume(reopened, run_id, callbacks))
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["review_status"], "unreviewed")
            self.assertEqual(len(evidence.history(reopened, event, "front")), 1)
            self.assertEqual(reopened.execute("SELECT count(*) FROM obs_revisions").fetchone()[0], 1)
            self.assertEqual(reopened.execute("SELECT count(*) FROM inventories").fetchone()[0], 0)
            reading, = obs.current(reopened, event)
            self.assertEqual(reading["run_id"], run_id)
            self.assertEqual(reading["revision_id"], result["completed"]["observe"])
            self.assertEqual(reading["appearance_id"], "a")
            finding = obs.derive(reopened, event, "finding", "feature-test",
                                 scope="single synthetic shoe", author="fixture", method="test",
                                 reason="Verify pinned inputs", inputs=[reading["revision_id"]],
                                 payload={"statement": "Toe visible", "limitations": "One shoe",
                                          "uncertainty": "Other side unexamined"})
            image = self.root / "matched.sqlite"
            snapshot = db.status(reopened)
            recovery.backup(reopened, image)

        match(self.conn, event, revision, "disputed")
        self.assertEqual(obs.current(self.conn, event), [])
        self.assertFalse(obs.detail(self.conn, event, finding)["current"])
        self.assertEqual({r["kind"] for r in obs.stale(self.conn, event)}, {"observation", "finding"})
        match(self.conn, event, revision + 1, "matched", "b")
        self.assertEqual(obs.current(self.conn, event), [])
        self.assertEqual(len(evidence.history(self.conn, event, "front")), 3)
        self.assertEqual(runs.status(self.conn, run_id), result)  # historical checkpoint
        detail = obs.detail(self.conn, event, reading["revision_id"])
        self.assertFalse(detail["current"])
        stored = self.conn.execute("SELECT match_revision FROM obs_evidence").fetchone()[0]
        self.assertEqual(stored, revision)

        target = self.root / "restored.sqlite"
        recovery.restore(image, target)
        with closing(db.connect(target)) as restored:
            self.assertEqual(db.status(restored), snapshot)
            self.assertEqual(obs.current(restored, event), [reading])
            self.assertTrue(obs.detail(restored, event, finding)["current"])
            self.assertEqual(runs.resume(restored, run_id, {}), result)

    def test_domain_clis_share_the_same_store(self):
        def cli(domain, *args, data=None):
            command = [sys.executable, "-B", "-E", "-S", "-m", "runway_core." + domain,
                       "--db", str(self.path), *args]
            result = subprocess.run(command, cwd=db.ROOT, input=json.dumps(data), text=True,
                                    capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        cli("evidence", "intake", "-", data=cli("evidence", "example"))
        review = ["--reviewer", "fixture", "--basis", "Cuff and collar", "--expected-revision"]
        cli("evidence", "review", "example", "front", "matched", "a", *review, "0")
        cli("observations", "install-rules")
        cli("observations", "apply", "-", data=cli("observations", "example"))
        reading, = cli("observations", "current", "example")
        self.assertEqual(reading["stage"], "draft")
        cli("evidence", "review", "example", "front", "disputed", "a", *review, "1")
        self.assertEqual(cli("observations", "current", "example"), [])
        stale, = cli("observations", "stale", "example")
        self.assertEqual(stale["revision_id"], reading["revision_id"])
        self.assertEqual(stale["cause"], "match")

    def test_independent_events_and_stale_pins_during_retry(self):
        for event in ("left", "right"):
            run_id = runs.start(self.conn, plan(event))
            runs.perform(self.conn, run_id, "intake", lambda work: register(work, event))
            runs.perform(self.conn, run_id, "match", lambda work: match(work, event))
            if event == "left":
                runs.perform(self.conn, run_id, "observe", lambda work: observe(work, event, run_id))
        with closing(db.connect(self.path)) as writer:
            match(writer, "right", 1, "disputed")
        with self.assertRaises(ValueError):
            runs.perform(self.conn, run_id, "observe", lambda work: observe(work, "right", run_id))
        self.assertEqual(runs.status(self.conn, run_id)["status"], "failed")
        self.assertEqual(obs.current(self.conn, "right"), [])
        self.assertEqual(len(obs.current(self.conn, "left")), 1)
        fresh = match(self.conn, "right", 2)
        # A changed evidence pin is a new analysis input. The original stays failed.
        revised = plan("right")
        revised["settings"] = {"match_revision": fresh}
        new_run = runs.start(self.conn, revised)
        self.assertNotEqual(run_id, new_run)
        runs.resume(self.conn, new_run, {
            "intake": lambda work: register(work, "right"),
            "match": lambda work: evidence.history(work, "right", "front")[-1]["match_revision"],
            "observe": lambda work: observe(work, "right", new_run, fresh)})
        self.assertEqual(runs.status(self.conn, run_id)["status"], "failed")
        self.assertEqual(obs.current(self.conn, "right")[0]["run_id"], new_run)
        self.assertEqual(len(obs.current(self.conn, "left")), 1)
        self.assertFalse(self.conn.execute("PRAGMA foreign_key_check").fetchall())

    def test_inventory_and_partial_event_identity_in_either_order(self):
        def show(event):
            return dict(id=event, house="Another House", line="line", season="season",
                        shown="2025-01-01", expected=1, source="source", credit="credit",
                        looks=[dict(number=1, url="https://example.invalid/one",
                                    image="https://example.invalid/one.jpg")])

        def inventory(event):
            file = self.root / "inventory.json"
            file.write_text(json.dumps(show(event)), encoding="utf-8")
            runway.initialise(self.conn, file)

        register(self.conn, "first")
        with self.assertRaisesRegex(ValueError, "conflict"):
            inventory("first")
        inventory("second")
        with self.assertRaises(evidence.Quarantined):
            register(self.conn, "second")
        evidence.intake(self.conn, {"event": {"event_id": "second"}})
        self.assertIsNone(self.conn.execute("SELECT * FROM evidence_current_matches").fetchone())
        self.assertEqual(self.conn.execute("SELECT count(*) FROM shows").fetchone()[0], 1)
