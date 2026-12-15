"""Synthetic relationship drafts, repeated views, order and constrained allocation checks."""

import sqlite3
import unittest

from runway_core import beauty as b, evidence, observations as obs
from runway_core.db import migrate
from tests.test_phase2_evidence import film, VIDEO
from tests.test_phase3_observations import fixture, link
from tests.test_phase4f_beauty import excluded, positive


class WalkTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate(self.db)
        fixture(self.db)
        self.key = "beauty_overlap"
        self.rule = obs.define_rule(self.db, self.key, b.FEATURES[self.key],
                                    author="fixture", reason="Synthetic overlap")
        for key, kind in [("ends", "region"), ("collar", "component"), ("lapel", "component")]:
            obs.add_entity(self.db, "E", "a", key, kind, key, subject_id="A",
                           parent_id="coat" if kind == "component" else None)
        for target in ("collar", "lapel"):
            obs.add_relationship(self.db, "E", "over_" + target, self.key, ["ends", target])
        clips = []
        for name, start, stop, edit, speed, role in [
            ("cross", 0, 150, "continuous", 1, "walk"),
            ("another", 100, 250, "continuous", 1, "walk"),
            ("clear", 300, 400, "continuous", 1, "walk"),
            ("slow", 400, 500, "continuous", .5, "walk"),
            ("cut", 500, 700, "cut", 1, "walk"),
            ("repeat", 950, 1100, "replay", 1, "replay"),
            ("final", 1200, 1400, "continuous", 1, "finale"),
        ]:
            clip = film(name, start=start, kind="clip", end_ms=stop, edit=edit,
                        group="track" if stop <= 400 else name,
                        playback=speed, timebase_verified=True)
            if name == "final":
                clip["views"].append(dict(view_id="passer", subject_id="other", usable=True))
            clips.append((clip, role))
        evidence.intake(self.db, dict(event=dict(event_id="E"), slots=[c for c, _ in clips],
                                      sources=[VIDEO]))
        for clip, role in clips:
            evidence.review(self.db, "E", clip["slot_id"], "matched", "a", role=role,
                            expected_revision=0, reviewer="fixture", basis="Notch and braid",
                            state_id="turn" if role == "finale" else "approach")
        evidence.review(self.db, "E", "passer", "matched", "b", expected_revision=0,
                        reviewer="fixture", basis="Different coat")

    def record(self, view, hit=True, entity="over_collar"):
        answer = b.assess(self.key, positive(self.key) if hit else excluded(self.key))
        return obs.record(self.db, "E", entity, self.key, rule_revision=self.rule,
                          qualifier=view, method=b.METHOD, region="point", side="left",
                          state_id="turn" if view == "final" else "approach",
                          author="test", origin="software", evidence=[link(view, answer["reason"])],
                          **answer)

    def test_walk_replay_finale_one_appearance_no_timing_across_edits(self):
        views = ("cross", "another", "clear", "slow", "cut", "repeat", "final")
        pins = [self.record(view, view != "clear") for view in views]
        result = b.walk_overlap(self.db, "E", pins, full_intervals=pins)
        self.assertTrue(result["ever"])
        self.assertEqual(result["appearance_count"], 1)
        self.assertEqual(result["participants"], ["ends", "collar"])
        self.assertEqual(len(result["projections"]), 7)
        track, = result["tracks"]
        self.assertEqual(track["intervals"], [[0, 250], [300, 400]])
        self.assertEqual(track["overlap_ms"], 250)
        self.assertEqual(track["observed_ms"], 350)
        self.assertEqual(b.walk_overlap(self.db, "E", pins)["tracks"], [])
        self.assertIsNone(b.walk_overlap(self.db, "E", [pins[2]])["ever"])
        self.assertEqual({draft["feature_id"] for draft in obs.current(self.db, "E")}, {self.key})
        self.assertFalse(obs.current(self.db, "E", stage="adjudication"))
        self.assertEqual(obs.detail(self.db, "E", pins[-1])["evidence"][0]["match_role"], "finale")
        evidence.review(self.db, "E", "final", "disputed", "a", reviewer="test",
                        basis="Possible different wearer", expected_revision=1)
        with self.assertRaises(ValueError):
            b.walk_overlap(self.db, "E", pins)

    def test_wearer_target_and_interval_conflicts(self):
        a, b1 = self.record("cross"), self.record("another", False)
        other = self.record("clear", entity="over_lapel")
        with self.assertRaises(ValueError):
            b.walk_overlap(self.db, "E", [a, b1], full_intervals=[a, b1])
        for pins in [[a, a], [a, other], []]:
            with self.assertRaises(ValueError):
                b.walk_overlap(self.db, "E", pins)
        with self.assertRaises(ValueError):
            self.record("passer")
        with self.assertRaises(ValueError):
            obs.add_relationship(self.db, "E", "wrong", self.key, ["ends", "second-coat"])
        with self.assertRaises(ValueError):
            b.sweep(self.db, "E", "a", "A", "approach", view_id="front", match_revision=1,
                    roster=[b.Unit(self.key, "lengths", "left", subregion="tip",
                                   participants=("ends", "second-coat"))], inspections={})

    def test_projection_and_motion_are_different_questions(self):
        key = b.Unit("beauty_overlap", "lengths", "left", subregion="collar point",
                     participants=("ends", "collar"))
        packet = b.sweep(self.db, "E", "a", "A", "approach", view_id="cross", match_revision=1,
                         inspections={key: positive(self.key)}, roster=[key])
        self.assertEqual(packet["rows"][0]["answer"]["status"], "present")
        for feature in ("beauty_contact", "beauty_support", "beauty_restraint", "beauty_reconfiguration"):
            with self.assertRaises(ValueError):
                b.assess(feature, positive(self.key))
        for feature in ("beauty_hair_motion", "beauty_ornament_motion", "beauty_reconfiguration"):
            cues = positive(feature)
            cues["observed"].remove("continuous_sequence")
            self.assertEqual(b.assess(feature, cues)["status"], "indeterminate")

    def test_motion_uses_local_axis_and_separates_tracking_gaps(self):
        motion = b.Unit("beauty_hair_motion", "lengths", "central")
        with self.assertRaises(ValueError):
            b.sweep(self.db, "E", "a", "A", "approach", view_id="front", match_revision=1,
                    inspections={motion: positive(motion.feature_id)}, roster=[motion])
        frames = [film(f"t{i}", start=100*i, group="swing",
                       edit="continuous" if i != 5 else "cut", playback=1 if i < 4 else .5,
                       timebase_verified=True) for i in range(7)]
        evidence.intake(self.db, dict(event=dict(event_id="E"), slots=frames))
        track = []
        for i, frame in enumerate(frames):
            view = frame["slot_id"]
            evidence.review(self.db, "E", view, "matched", "a", state_id="approach",
                            expected_revision=0, reviewer="test", basis="Notch and braid")
            packet = b.sweep(self.db, "E", "a", "A", "approach", view_id=view, match_revision=1,
                             roster=[motion], inspections={})
            if i == 0:
                track.append((packet, [0, 0], [10, 0], [5, 20]))
            else:
                # Rotating and scaling all points leaves the first two local positions equal.
                tip = None if i == 2 else [10, 15] if i == 1 else [10, 5*i]
                track.append((packet, [50, 5], [50, 25], tip))
        result = b.relative_motion(track, landmark="head axis", section="free ends")
        self.assertEqual(result["steps"], [
            dict(start="t0", end="t1", elapsed_ms=100, displacement=[0, 0]),
            dict(start="t3", end="t4", elapsed_ms=None, displacement=[.25, 0])])
        self.assertIn("missing", result["positions"][2])
        self.assertIn("missing", result["positions"][5])
        with self.assertRaises(ValueError):
            b.relative_motion(track[:2][::-1], landmark="head axis", section="free ends")


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.kwargs = dict(basis="Synthetic order", section_basis="Separate clothing sections",
                           exchange_basis="Distinct synthetic executions in comparable conditions")
        self.order = list("abcdefghijkl")
        self.rows = {k: dict(beauty="warm" if i < 6 else "cool", section="A" if i < 6 else "B",
                             clothing="warm" if i < 5 or i == 6 else "cool", execution=k,
                             stratum="compatible") for i, k in enumerate(self.order)}

    def test_d220_declared_alternatives(self):
        frame = b.pairing_frame(self.order, self.rows, **self.kwargs)
        self.assertEqual((frame["matches"], frame["joint"]), (10, 12))
        self.assertEqual(frame["within_strata"]["allocations"], 924)
        self.assertAlmostEqual(frame["within_strata"]["mean_matches"], 6)
        self.assertEqual(frame["within_sections"]["allocations"], 1)
        self.assertFalse(frame["within_sections"]["match_count_varies"])
        self.assertEqual(frame["within_sections"]["mean_matches"], 10)
        self.assertEqual(frame["beauty"]["changes"], [7])
        self.assertEqual(frame["clothing"]["changes"], [6, 7, 8])
        self.assertEqual(frame["aligned_changes"], [7])
        for row in self.rows.values():
            row["clothing"] = "cool"
        fixed = b.pairing_frame(self.order, self.rows, **self.kwargs)
        self.assertFalse(fixed["within_strata"]["match_count_varies"])
        self.assertEqual(fixed["within_strata"]["allocations"], 924)

    def test_missing_position_is_not_a_gap_or_change(self):
        del self.rows["f"]
        del self.rows["g"]
        self.rows["b"]["beauty"] = None
        frame = b.pairing_frame(self.order, self.rows, **self.kwargs)
        self.assertEqual(frame["beauty"]["unknown"], [2, 6, 7])
        self.assertEqual(frame["beauty"]["changes"], [])
        self.assertEqual(frame["beauty"]["returns"], [])
        self.assertEqual(frame["joint"], 9)
        self.assertIn("withheld", frame)
        self.rows["d"]["beauty"] = "cool"
        frame = b.pairing_frame(self.order, self.rows, **self.kwargs)
        self.assertEqual(frame["beauty"]["returns"][0]["observed"], 5)

    def test_dependence_and_alternative_order(self):
        self.rows["c"]["execution"] = "b"
        frame = b.pairing_frame(self.order, self.rows, **self.kwargs)
        self.assertIn("block", frame["withheld"])
        swapped = self.order.copy()
        swapped[5], swapped[6] = swapped[6], swapped[5]
        alternative = b.pairing_frame(swapped, self.rows, **self.kwargs)
        self.assertNotEqual(frame["beauty"]["changes"], alternative["beauty"]["changes"])
        with self.assertRaises(ValueError):
            b.pairing_frame(self.order + ["a"], self.rows, **self.kwargs)
