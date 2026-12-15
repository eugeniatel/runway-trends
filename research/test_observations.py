"""Synthetic examples only. These check the observation contract, not visual accuracy."""

import sqlite3
import unittest
from dataclasses import replace

import observations as obs


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.db = obs.connect()
        self.addCleanup(self.db.close)
        self.unit = obs.Unit("A", "A", "look", region="feet", side="both", state="walk")
        obs.add_view(self.db, "front", "A", "gallery", "#1")
        obs.add_view(self.db, "crop", "A", "detail", "#19", capture="front")
        obs.add_view(self.db, "profile", "A", "film", "00:10")
        self.clue = obs.Evidence("front", "Toes visible through opening", "clear")

    def record(self, status="present", unit=None, proposition="open", **kwargs):
        params = dict(author="pilot", method="D20-v1", evidence=[self.clue])
        params.update(kwargs)
        return obs.record(self.db, unit or self.unit, proposition, status, **params)

    def test_one_unit_many_clues_and_views(self):
        crop = obs.Evidence("crop", "Toe boundary")
        hidden = obs.Evidence("profile", "Hem covers shoe", "occluded")
        rev = self.record(evidence=[self.clue, self.clue, crop, hidden])
        links = obs.evidence_for(self.db, rev)
        self.assertEqual(len(links), 3)
        self.assertEqual({v["capture"] for v in links}, {"front", "profile"})
        self.assertEqual({v["visibility"] for v in links}, {"clear", None, "occluded"})
        self.assertEqual(len(obs.current(self.db, "open")), 1)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.db.execute("PRAGMA database_list").fetchone()[2], "")

    def test_d38_and_negative_evidence(self):
        statuses = {
            "present": {},
            "absent": dict(negative_supported=True,
                           evidence=[obs.Evidence("profile", "Both toe boxes fully closed")]),
            "indeterminate": dict(evidence=[obs.Evidence("front", "Opening or dark trim?")]),
            "not_observable": dict(evidence=[], reason="Feet outside frame"),
            "not_examined": dict(evidence=[]),
            "not_applicable": dict(evidence=[], reason="Barefoot"),
            "conflicting": dict(evidence=[self.clue, obs.Evidence("profile", "Closed toe")]),
        }
        for status, kwargs in statuses.items():
            with self.subTest(status=status):
                self.record(status, proposition=status, **kwargs)
                row, = obs.current(self.db, status)
                self.assertEqual(row["status"], status)
                self.assertEqual(row["negative_supported"], status == "absent")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM units").fetchone()[0], 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.record("unknown")
        for status, kwargs in [
            ("absent", {}),
            ("absent", dict(negative_supported=True, evidence=[])),
            ("absent", dict(negative_supported=True,
                            evidence=[obs.Evidence("profile", "Not in frame", "out_of_frame")])),
            ("present", dict(negative_supported=True)),
            ("present", dict(evidence=[])),
            ("not_examined", {}),
            ("not_observable", dict(evidence=[])),
            ("conflicting", dict(evidence=[self.clue, obs.Evidence("crop", "Same capture")])),
        ]:
            with self.subTest(status=status, kwargs=kwargs), self.assertRaises(ValueError):
                self.record(status, **kwargs)
        self.assertEqual(obs.current(self.db, "open"), [])

    def test_source_scope_and_separate_attribution(self):
        obs.add_view(self.db, "other", "B", "gallery", "#2")
        obs.add_view(self.db, "statement", None, "artist", "show notes",
                     basis="claim", scope="collection")
        obs.add_view(self.db, "outfit", "A", "artist", "look sheet", basis="claim")
        obs.add_view(self.db, "nail", "A", "artist", "detail sheet",
                     basis="claim", scope="subject", subject_id="nail1")
        nail = obs.Unit("A", "nail1", "digit", region="foot", side="left")
        for view, basis in [("unknown", "visual"), ("other", "visual"), ("nail", "visual"),
                            ("statement", "claim"), ("outfit", "claim")]:
            with self.subTest(view=view), self.assertRaises(ValueError):
                self.record(unit=nail, basis=basis, evidence=[obs.Evidence(view, "Red")])
        with self.assertRaises(ValueError):
            self.record(unit=replace(nail, subject_id="nail2"), basis="claim",
                        evidence=[obs.Evidence("nail", "Red")])
        self.record(unit=nail, proposition="red", basis="claim",
                    evidence=[obs.Evidence("nail", "Artist described red")])
        self.record("indeterminate", nail, "red", evidence=[obs.Evidence("crop", "Red or shadow")])
        self.assertEqual(obs.current(self.db, "red")[0]["status"], "indeterminate")
        self.assertEqual(obs.current(self.db, "red", basis="claim")[0]["status"], "present")

    def test_relationship_has_scoped_participants_and_states(self):
        unit = obs.Unit("A", "hair", "visible_form", region="nape", side="left",
                        state="first", relation="overlaps", target_id="collar")
        for subject in [unit, replace(unit, side="right"), replace(unit, state="later"),
                        replace(unit, target_id="scarf"), replace(unit, region="shoulder")]:
            self.record(unit=subject, proposition="projected_overlap", method="relation-v1",
                        evidence=[obs.Evidence("profile", "Lengths cross outer edge")])
        rows = obs.current(self.db, "projected_overlap")
        self.assertEqual(len({r["unit_id"] for r in rows}), 5)
        self.assertEqual({r["look_id"] for r in rows}, {"A"})
        with self.assertRaises(ValueError):
            self.record(unit=replace(unit, target_id=""))

    def test_review_pins_both_revisions_and_preserves_history(self):
        draft = self.record()
        updated = self.record(previous=draft, reason="Profile added", method="D20-v2",
                              evidence=[self.clue, obs.Evidence("profile", "Gap visible")])
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.record(stage="reviewed", author="R", draft_revision=draft)
        review = self.record(stage="reviewed", author="R", draft_revision=updated)
        for args in [dict(), dict(previous=draft), dict(previous=review, proposition="split"),
                     dict(previous=draft, stage="reviewed", draft_revision=updated)]:
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, "Stale"):
                self.record(reason="Old checkout", **args)
        latest = self.record(stage="reviewed", author="R2", draft_revision=updated,
                             previous=review, reason="Another angle")
        row, = obs.current(self.db, "open", stage="reviewed")
        self.assertEqual((row["revision_id"], row["previous"], row["draft_revision"]),
                         (latest, review, updated))
        self.assertEqual(row["author"], "R2")
        self.assertEqual(obs.current(self.db, "open")[0]["method"], "D20-v2")
        self.assertEqual(len(obs.evidence_for(self.db, draft)), 1)
        self.assertEqual(len(obs.evidence_for(self.db, updated)), 2)

    def test_blind_streams_have_no_draft_or_reviewer_hints(self):
        packet = obs.blind_packet(self.db, "A")
        draft = self.record()
        obs.add_view(self.db, "statement", "A", "artist", "answer", basis="claim")
        for name in ["r1", "r2"]:
            self.record(stage="blind", author=name)
            row, = obs.current(self.db, "open", stage="blind", reviewer=name)
            self.assertEqual(row["author"], name)
            self.assertIsNone(row["draft_revision"])
        self.assertEqual(obs.blind_packet(self.db, "A"), packet)
        self.assertTrue(all(set(v) == {"view_id", "locator"} for v in packet))
        self.assertEqual(obs.current(self.db, "open", stage="reviewed"), [])
        with self.assertRaises(ValueError):
            obs.current(self.db, "open", stage="blind")
        for args in [dict(author="pilot"), dict(author="r3", draft_revision=draft),
                     dict(author="r3", basis="claim")]:
            with self.assertRaises(ValueError):
                self.record(stage="blind", **args)

    def test_bad_link_rolls_back_whole_revision(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.record(evidence=[self.clue, obs.Evidence("crop", "Unreadable", "bad_code")])
        for table in ("evidence", "revisions", "units"):
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], 0)
