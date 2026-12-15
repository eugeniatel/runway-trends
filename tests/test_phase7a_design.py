"""Synthetic allocation on the Phase 5 work fixture. No real evidence or reviewers."""

from collections import Counter
import json

from runway_core import dependencies as dep, evidence, measurement, observations
from runway_core.evaluation import design
from tests.test_phase5a_measurement import META, target
from tests.test_phase5f_scoring import ReviewCase


def ledger(looks="ab"):
    return {k: dict(exposure="unseen", captures={"c-" + k: "unseen"}, basis="Synthetic ledger")
            for k in looks}


class Allocation(ReviewCase):
    def allocate(self, exposure=None, seed="trial-1", **options):
        protocol = dict(dict(selection="representative", blind=1, calibration=0), **options)
        return design.allocate(self.c, "E", protocol, ledger() if exposure is None else exposure, seed)

    def save(self, plan, roster):
        keys = ("assignments", "selection", "unseen_designs", "whole_sequences")
        pin = measurement.freeze_split(self.c, "E", "plan", roster_revision=roster,
                                       method="cue-test", **META, **{k: plan[k] for k in keys})
        current = self.detail(pin)
        self.assertTrue(current["current"])
        for k in keys:
            self.assertEqual(current["payload"][k], plan[k])
        return pin

    def test_shared_example_read_only_and_freeze(self):
        roster = self.roster(self.targets(target("a"), target("b")))
        self.read("a", "absent")  # Current proposed prediction, not a previous lock.
        exposure = ledger()
        protocol = {"selection": "representative", "blind": 2, "calibration": 0}
        before = self.c.total_changes
        self.c.execute("PRAGMA query_only=ON")
        plan = design.allocate(self.c, "E", protocol, exposure, "trial-1")
        self.assertEqual(plan, json.loads(json.dumps(plan, allow_nan=False)))
        self.assertEqual(self.allocate(ledger("ba"), blind=2), plan)
        self.assertEqual(plan["event_id"], "E")
        self.assertEqual(plan["status"], "rehearsal")
        self.assertTrue(plan["limitations"])
        self.assertEqual(plan["inclusion_probabilities"], {"a": 1, "b": 1})
        self.assertEqual(plan["excluded"], {})
        self.assertEqual(ledger(), exposure)
        exposure["a"]["captures"].clear()
        self.assertEqual(plan["assignments"]["a"], dict(ledger()["a"], split="blind"))
        self.assertEqual(self.c.total_changes, before)
        self.assertFalse(self.c.in_transaction)
        self.c.execute("PRAGMA query_only=OFF")
        self.save(plan, roster)

    def test_draw_replay_and_marginals_on_groups(self):
        self.register("cdef")
        exposure = ledger("abcdef")
        exposure["e"]["exposure"] = "exposed"
        for k in "ab":
            exposure[k].update(family_id="same", family_exposure="unseen")
        first = self.allocate(exposure, blind=2, calibration=1)
        self.c.execute("PRAGMA reverse_unordered_selects=ON")
        self.assertEqual(first, self.allocate(exposure, calibration=1, blind=2))
        self.assertEqual(first["eligible_groups"], 4)
        self.assertEqual(first["eligible_appearances"], 5)
        self.assertEqual(Counter(g["split"] for g in first["groups"]),
                         dict(blind=2, calibration=1, development=2))
        self.assertEqual(first["inclusion_probabilities"],
                         {k: 0 if k == "e" else 0.5 for k in exposure})
        self.assertEqual(first["assignments"]["a"]["split"], first["assignments"]["b"]["split"])
        changed = self.allocate(exposure, seed="another", calibration=1, blind=2)
        self.assertEqual(first["frame_hash"], changed["frame_hash"])
        self.assertNotEqual(first["assignments"], changed["assignments"])
        self.assertEqual(len(first["frame_hash"]), 64)
        exposure["c"]["basis"] = "Amended declaration"
        self.assertNotEqual(self.allocate(exposure)["frame_hash"], first["frame_hash"])

    def test_exposure_at_every_scope_and_missing_labels(self):
        self.register("cdefg")
        exposure = ledger("abcdefg")
        for row in exposure.values():
            row["features"] = {"toe_exposure": "unseen"}
        del exposure["a"]["exposure"]
        del exposure["b"]["captures"]
        exposure["c"].update(family_id="c-type")
        exposure["d"]["features"]["toe_exposure"] = "exposed"
        del exposure["e"]["features"]
        exposure["f"]["captures"]["c-f"] = "unknown"
        plan = self.allocate(exposure, features=["toe_exposure"])
        self.assertEqual(set(plan["excluded"]), set("abcdef"))
        self.assertEqual(plan["assignments"]["b"]["captures"], {"c-b": "unknown"})
        self.assertEqual(plan["assignments"]["a"]["exposure"], "unknown")
        self.assertEqual(plan["assignments"]["g"]["split"], "blind")
        self.assertIn("toe_exposure", str(plan["excluded"]["d"]))
        self.assertIn("unknown", str(plan["excluded"]["e"]))
        with self.assertRaisesRegex(ValueError, "eligible groups"):
            self.allocate(exposure, features=["toe_exposure"], calibration=1)

    def test_corrected_match_changes_frame_and_carries_exposure(self):
        self.register("c")
        exposure = ledger("abc")
        initial = self.allocate(exposure)
        self.match("a", "matched", 1)
        current = self.allocate(exposure)
        self.assertNotEqual(initial["frame_hash"], current["frame_hash"])
        self.assertEqual(current["frame"]["views"][0]["match_revision"], 2)
        evidence.review(self.c, "E", "v-a", "matched", "b", reviewer="align",
                        basis="Synthetic correction", expected_revision=2)
        with self.assertRaisesRegex(ValueError, "captures"):
            self.allocate(exposure)
        exposure["a"].update(captures={}, exposure="exposed")
        exposure["b"]["captures"]["c-a"] = "unseen"
        plan = self.allocate(exposure)
        self.assertEqual(plan["groups"][0]["appearances"], ["a", "b"])
        self.assertIn("a appearance exposed", plan["excluded"]["b"])
        self.assertEqual([m["appearance_id"] for m in plan["frame"]["match_history"]
                          if m["view_id"] == "v-a"], ["a", "a", "b"])
        self.assertEqual(plan["assignments"]["a"]["captures"], {})
        self.assertEqual(plan["assignments"]["c"]["split"], "blind")

    def test_shared_frame_derivative_sequence_and_family_overlap(self):
        self.register("cdefg")
        exposure = ledger("abcdefg")
        self.intake(slots=[
            dict(slot_id="frame", source_id="studio", kind="photo", capture_id="pair",
                 locator="urn:group", views=[dict(view_id="left", subject_id="one"),
                                              dict(view_id="right", subject_id="two")]),
            dict(slot_id="detail", parent_id="frame", source_id="studio", kind="crop",
                 locator="urn:crop", views=[dict(view_id="part", subject_id="two")])],
            captures=[dict(capture_id="c-" + k, sequence_id="seq", basis="fixture") for k in "bc"])
        for view, look in [("left", "a"), ("part", "b")]:
            evidence.review(self.c, "E", view, "matched", look, reviewer="align",
                            basis="Synthetic pair", expected_revision=0)
            exposure[look]["captures"]["pair"] = "unseen"
        for k, names in zip("abcdefg", ("A", "B", "C", "CD", "D", "F", "G")):
            exposure[k]["families"] = {name: "unseen" for name in names}
        exposure["d"].update(family_id="D", family_exposure="unseen")
        plan = self.allocate(exposure, unseen_designs=True, calibration=1)
        linked = plan["groups"][0]
        self.assertEqual(linked["appearances"], list("abcde"))
        self.assertEqual(linked["families"], list("ABCD"))
        self.assertEqual(linked["capture_sequences"], ["seq"])
        self.assertIn("pair", linked["captures"])
        self.assertEqual(plan["assignments"]["d"]["family_id"], "D")
        self.assertEqual(plan["frame"]["exposure"], exposure)
        crop = next(v for v in plan["frame"]["views"] if v["view_id"] == "part")
        self.assertEqual(crop["parent_id"], "frame")
        self.assertEqual(set(plan["inclusion_probabilities"].values()), {1/3})
        exposure["d"]["families"]["C"] = "unknown"
        blocked = self.allocate(exposure, unseen_designs=True, calibration=1)
        self.assertEqual(set(blocked["excluded"]), set("abcde"))
        self.assertIn("d family C unknown", blocked["excluded"]["a"])
        self.save(blocked, self.roster(unit="appearance"))

    def test_whole_sequences_targeted_and_hierarchical_families(self):
        self.register("cde")
        exposure = ledger("abcde")
        observations.add_family(self.c, "E", "outer", scope="collar", principle="synthetic")
        for k in "bc":
            observations.add_family(self.c, "E", k, scope="collar", principle="synthetic",
                                    level="base_design", parent_id="outer")
            exposure[k].update(family_id=k, family_exposure="unseen")
        sequences = {"show1": ["b", "a"], "show2": ["c", "d"], "show3": ["e"]}
        plan = self.allocate(exposure, selection="targeted", targets=["a", "c"],
                             whole_sequences=sequences, calibration=1)
        self.assertEqual(plan["groups"][0]["appearances"], list("abcd"))
        self.assertEqual(plan["groups"][0]["whole_sequences"], ["show1", "show2"])
        self.assertEqual(plan["whole_sequences"], sequences)
        self.assertEqual(plan["assignments"]["d"]["split"], "blind")
        self.assertEqual(plan["assignments"]["e"]["split"], "calibration")
        self.assertEqual(plan["inclusion_probabilities"], dict.fromkeys(exposure))
        self.save(plan, self.roster(unit="appearance"))

    def test_withdrawn_locks_and_development_survive_new_population(self):
        roster = self.roster(self.targets(target("a"), target("b")))
        exposure = ledger()
        exposure["a"].update(family_id="used", family_exposure="unseen")
        plan = self.allocate(exposure, selection="targeted", targets=["b"])
        split = self.save(plan, roster)
        frozen = self.freeze(split)
        self.register("cd")
        current = ledger("abcd")
        current["c"].update(family_id="used", family_exposure="unseen")
        amended = self.allocate(current)
        self.assertEqual(set(amended["excluded"]), set("abc"))
        self.assertIn("prior predictions", str(amended["excluded"]["b"]))
        self.assertIn("prior split", str(amended["excluded"]["c"]))
        history = amended["frame"]["history"]
        self.assertEqual(history[-1]["pin"], dep.measurement("E", frozen, kind="predictions"))
        self.assertFalse(any(h["current"] for h in history))

    def test_prior_packet_review_superseded_draft_and_sequence(self):
        self.register("cde")
        self.intake(captures=[dict(capture_id="c-" + k, independence_group="related",
                                  independence_basis="fixture") for k in "ab"])
        token = observations.blind_packet(self.c, "E", "a", reviewer="early")[0]["token"]
        self.read("c", stage="assisted", unproposed=True)
        self.read("d", previous=self.read("d"))
        plan = self.allocate(ledger("abcde"))
        self.assertEqual(set(plan["excluded"]), set("abcd"))
        self.assertIn("prior review packet", str(plan["excluded"]["b"]))
        self.assertIn("prior assisted", str(plan["excluded"]["c"]))
        self.assertIn("prior draft", str(plan["excluded"]["d"]))
        self.assertNotIn(token, json.dumps(plan))

    def test_unmatched_disputed_and_unledgered_sequence_frame(self):
        self.register("c")
        self.match("a", "disputed", 1)
        self.intake(captures=[dict(capture_id="c-" + k, sequence_id="series", basis="fixture")
                              for k in "ab"])
        exposure = ledger("abc")
        exposure["a"]["captures"] = {}
        plan = self.allocate(exposure)
        self.assertIn("no reviewable", str(plan["excluded"]["a"]))
        self.assertIn("capture c-a exposure unknown", plan["excluded"]["b"])
        with self.assertRaises(ValueError):
            self.allocate(exposure, whole_sequences={"full": list("abc")})

    def test_same_asset_at_different_times_under_different_capture_ids(self):
        self.register("c")
        exposure = ledger("abc")
        self.intake(sources=[dict(source_id="video", medium="video", locator="urn:video")],
                    slots=[dict(slot_id="time-" + k, source_id="video", kind="frame", start_ms=i,
                                capture_id="film-" + k, locator="urn:time:" + k, sha256="b" * 64,
                                views=[dict(view_id="frame-" + k, subject_id="one", usable=True)])
                           for i, k in enumerate("ab")])
        for k in "ab":
            evidence.review(self.c, "E", "frame-" + k, "matched", k, reviewer="align",
                            basis="Synthetic frame", expected_revision=0)
            exposure[k]["captures"]["film-" + k] = "unseen"
        exposure["a"]["captures"]["film-a"] = "exposed"
        plan = self.allocate(exposure)
        asset, = plan["groups"][0]["shared_assets"]
        self.assertEqual(plan["frame"]["shared_assets"][asset], ["film-a", "film-b"])
        self.assertEqual(set(plan["excluded"]), set("ab"))
        self.assertEqual(plan["assignments"]["c"]["split"], "blind")

    def test_calibration_only_excludes_prior_draft_outside_pinned_feature(self):
        roster = self.roster(unit="appearance")
        self.read("b", feature_id="toe_division")
        plan = self.allocate(roster=dep.population("E", roster), blind=0, calibration=1)
        self.assertEqual(plan["assignments"]["a"]["split"], "calibration")
        self.assertIn("toe_division", str(plan["excluded"]["b"]))
        self.assertEqual(plan["inclusion_probabilities"], dict(a=0, b=0))
        self.assertIn("Calibration only", plan["inference"])
        self.save(plan, roster)

    def test_strict_roster_and_disputed_eligibility(self):
        roster = self.roster(unit="appearance")
        pin = dep.population("E", roster)
        self.assertEqual(self.allocate(roster=pin)["frame"]["roster"], pin)
        for bad in (roster, dep.observation("E", roster), dict(pin, revision=True),
                    dep.population("F", roster), dep.measurement("E", roster), dict(pin, extra=True)):
            with self.subTest(pin=bad), self.assertRaises(ValueError):
                self.allocate(roster=bad)
        disputed = self.roster(self.targets(target("a", eligibility="unknown")), previous=roster)
        with self.assertRaisesRegex(ValueError, "current visual"):
            self.allocate(roster=pin)
        with self.assertRaisesRegex(ValueError, "eligibility"):
            self.allocate(roster=dep.population("E", disputed))

    def test_reject_impossible_or_ambiguous_designs(self):
        for bad in (dict(blind=0), dict(blind=True), dict(blind=1.0), dict(calibration=-1),
                    dict(blind=2, calibration=1), dict(selection="convenience"),
                    dict(selection="targeted"), dict(selection="targeted", targets=["a", "b"]),
                    dict(selection="targeted", targets=["x"]), dict(targets=["a"]),
                    dict(unseen_designs=1), dict(unseen_designs=True), dict(seed=""),
                    dict(whole_sequences={"s": ["a"]}), dict(whole_sequences={"s": ["a", "a"]}),
                    dict(whole_sequences={"one": ["a", "b"]}, calibration=1), dict(override=True)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.allocate(**bad)
        with self.assertRaises(ValueError):
            self.allocate(ledger("a"))
        for change in (dict(split="blind"), dict(exposure="probably"), dict(basis=""),
                       dict(families={"x": "unseen"}, family_id="x", family_exposure="exposed"),
                       dict(captures={"other": "unseen"}), dict(features={"f": None})):
            exposure = ledger()
            exposure["a"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.allocate(exposure)
        self.assertEqual(measurement.history(self.c, "E"), [])
