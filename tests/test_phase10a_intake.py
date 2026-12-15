"""Check the synthetic source ledger before any visual readings are made."""

from hashlib import sha256
from pathlib import Path
import sqlite3
import tempfile
import unittest

from runway_core import db, evidence, observations, visual
from runway_core.visual import media
from .rehearsal.intake import register


class Intake(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        db.migrate(self.db)
        visual.install_rules(self.db)

    def test_panel_uses_distinct_local_originals(self):
        paths, digests = set(), set()
        for house in "AB":
            for year in (2023, 2024, 2025):
                event = register(self.db, self.root, house, year)
                self.assertEqual(event, f"{house}-{year}")
                self.assertFalse(self.db.in_transaction)
                registry = evidence.registry(self.db, event)
                show = registry["event"]
                self.assertEqual((show["house"], show["year"], show["season"], show["line"],
                                  show["positioning"], show["scope"]),
                                 (house, year, "PF", "RTW", "women", "Synthetic walk"))
                source, = registry["sources"]
                self.assertTrue(source["provenance"] and source["version"])
                views = {"v-" + look: look for look in "abcde"}
                if event == "A-2025":
                    views["detail-b"] = "b"
                self.assertEqual(source["stated_count"], len(views))
                rows = evidence.records(self.db, event)
                self.assertEqual({r["view_id"]: r["appearance_id"] for r in rows}, views)
                for row in rows:
                    self.assertEqual((row["status"], row["match_revision"]), ("matched", 1))
                    binding = media.view_binding(self.db, event, row["appearance_id"], None,
                                                 row["view_id"], 1)
                    self.assertEqual(binding["mode"], "local")
                    self.assertEqual(len(binding["lineage"]), 1)
                    self.assertIsNone(row["asset_url"])
                    path = Path(row["local_path"])
                    self.assertEqual(path.parent, self.root)
                    pixels = media.read_media(binding, None, db=self.db)
                    self.assertEqual(pixels[:-3], b"P6\n1 1\n255\n")
                    self.assertEqual(sha256(pixels).hexdigest(), row["sha256"])
                    paths.add(path)
                    digests.add(row["sha256"])
        self.assertEqual((len(paths), len(digests)), (31, 31))

    def test_only_permitted_uses_and_recheck_before_read(self):
        event = register(self.db, self.root, "A", 2025)
        rights = evidence.permissions(self.db, event, "studio")
        allowed = {k for k, entry in rights.items() if entry["decision"] == "allowed"}
        self.assertEqual(allowed, {"storage", "automated_analysis"})
        for action in rights.keys() - allowed:
            with self.assertRaises(PermissionError):
                evidence.require_use(self.db, event, "studio", action)
        binding = media.view_binding(self.db, event, "b", None, "detail-b", 1)
        evidence.set_permission(self.db, event, "studio", "automated_analysis", "denied",
                                reviewer="simulation", basis="Withdraw use", expected_revision=1)
        with self.assertRaises(PermissionError):
            media.read_media(binding, None, db=self.db)

    def test_detail_matches_context_without_changing_census_or_order(self):
        event = register(self.db, self.root, "A", 2025)
        proposals = evidence.proposals(self.db, event)
        detail, = [p for p in proposals["matches"] if p["view_id"] == "detail-b"]
        self.assertEqual(detail["appearance_id"], "b")
        review, = evidence.history(self.db, event, "detail-b")
        self.assertEqual(len(detail["shared_anchors"]), 2)
        for cue in detail["shared_anchors"]:
            self.assertIn(cue, review["basis"])
        report = evidence.coverage(self.db, event)
        census = report["collection"]
        self.assertEqual((census["verified_total"], census["matched_appearances"],
                          census["linked_views"], census["missing"]), (5, 5, 6, 0))
        self.assertEqual(report["views"]["usable_groups_by_appearance"]["b"],
                         dict(front=1, three_quarter=1, detail=1))
        self.assertEqual(report["independence"]["capture_groups"], 6)
        self.assertEqual(report["independence"]["independent_sequences"], 1)
        order = report["sequence"]
        self.assertEqual((order["reconciled_pairs"], order["gaps"]), (4, 0))
        self.assertEqual([(o["before_view"], o["after_view"]) for o in order["orders"]],
                         [("v-" + a, "v-" + b) for a, b in zip("abcd", "bcde")])

    def test_eligible_sides_and_limited_evidence_are_separate_from_answers(self):
        event = register(self.db, self.root, "A", 2025)
        self.assertEqual(observations.current(self.db, event), [])
        for look in "abcde":
            shoe = observations.entity(self.db, event, "shoe-" + look)
            self.assertEqual((shoe["appearance_id"], shoe["kind"], shoe["label"], shoe["subject_id"]),
                             (look, "physical_item", "shoe", "wearer-" + look))
        rows = self.db.execute("""SELECT target_id, appearance_id, feature, side FROM evidence_targets
            WHERE event_id=? AND region='toe' AND unit='footwear side' AND eligibility='eligible'""", (event,))
        self.assertCountEqual([tuple(r) for r in rows], [
            (f"{name}-{look}-{side}", look, feature, side)
            for name, feature in (("open", "toe_exposure"), ("split", "toe_division"))
            for look in "abcde" for side in ("left", "right")])
        report = evidence.coverage(self.db, event)
        self.assertEqual(sum(r["examined"] for r in report["detail"]), 20)
        self.assertEqual([(r["feature"], r["side"], r["unresolved"]) for r in report["detail"]
                          if r["unresolved"]], [("toe_division", "left", 1)])
        angle = evidence.coverage(self.db, event, angles=["three_quarter"])
        self.assertCountEqual([(r["feature"], r["side"]) for r in angle["detail"] if r["adequate"]],
                              [("toe_exposure", "left"), ("toe_division", "left")])

    def test_collision_preserves_file_and_rolls_back_partial_show(self):
        path = self.root / "A-2025-detail-b.ppm"
        path.write_bytes(b"reserved")
        with self.assertRaises(FileExistsError):
            register(self.db, self.root, "A", 2025)
        self.assertEqual(path.read_bytes(), b"reserved")
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertFalse(self.db.in_transaction)
        self.assertIsNone(self.db.execute("SELECT 1 FROM evidence_events").fetchone())

    def test_existing_event_cannot_acquire_fixture_rights(self):
        evidence.intake(self.db, dict(event=dict(event_id="A-2025"), sources=[
            dict(source_id="studio", medium="photo", locator="urn:synthetic:studio:A-2025")]))
        before = evidence.registry(self.db, "A-2025")
        with self.assertRaises(ValueError):
            register(self.db, self.root, "A", 2025)
        self.assertEqual(evidence.registry(self.db, "A-2025"), before)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_out_of_panel_and_preserves_caller_transaction(self):
        for house, year in (("../A", 2025), ("B", 2026), ("A", 2025.0)):
            with self.assertRaises(ValueError):
                register(self.db, self.root, house, year)
        self.db.execute("BEGIN")
        with self.assertRaises(ValueError):
            register(self.db, self.root, "A", 2025)
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(list(self.root.iterdir()), [])
