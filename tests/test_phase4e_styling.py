"""Scoped cue tests only. No independent visual performance is measured."""

import copy
import json
import unittest

from runway_core import styling as s
from runway_core.observations.definitions import DEFINITIONS
from runway_core.observations.registry import _validate
from runway_core.styling.operations import TESTS


def read(feature, **kwargs):
    return s.assess(feature, {"visibility": "clear", **kwargs})


def sample(ms, first, second, **kwargs):
    return dict(ms=ms, first=first, second=second, error=1, **kwargs)


class StylingTests(unittest.TestCase):
    def test_catalog_and_pure_examples(self):
        for key, rule in s.FEATURES.items():
            _validate(rule)
            self.assertEqual(json.loads(json.dumps(s.question(key)))["definition"], rule)
            if key in DEFINITIONS:
                self.assertIs(rule, DEFINITIONS[key])
            else:
                self.assertTrue(key.startswith("styling_"))
            self.assertEqual(s.assess(key, {})["status"], "not_examined")
            self.assertEqual(read(key, coverage="inspected")["status"], "not_observable")
        self.assertEqual(set(DEFINITIONS) & s.FEATURES.keys(), {"family_membership", "layering", "interaction"})
        self.assertTrue(set(range(133, 151)) <=
                        {int(d[1:]) for f in s.FEATURES.values() for d in f["decisions"]})
        examples = s.examples()
        saved = copy.deepcopy(examples)
        for row in examples:
            answer = s.assess(row["feature_id"], row["cues"])
            self.assertEqual(answer["status"], row["expected_status"])
            self.assertEqual(json.loads(json.dumps(answer, allow_nan=False)), answer)
            self.assertEqual(answer, s.assess(row["feature_id"], row["cues"]))
        self.assertEqual(saved, examples)
        examples[0]["cues"].clear()
        self.assertEqual(saved, s.examples())

    def test_all_positive_routes(self):
        cases = {
            "layering": dict(boundaries_traced=True, order_cue="oblique", order="first_outside"),
            "interaction": dict(same_projection=True, targets_matched=True, edge="first_interrupts"),
            "family_membership": dict(defining=["front"], landmarks={"front": "match"},
                                      variation="allow trims", competitor="shared styling",
                                      aligned=True, distinguished=True),
            "styling_strata": dict(two_surfaces=True, cue="reveal"),
            "styling_opening": dict(edges_traced=True, shape="v"),
            "styling_direct_skin": dict(substrate="skin", anatomical_continuity=True, covering="uncovered"),
            "styling_scrunching": dict(stacked_folds=True, axial_compression=True, bend_controlled=True),
            "styling_cuff_turn": dict(continuous=True, edge="return", successive_turns=True),
            "styling_tuck": dict(receiver_traced=True, continuous=True, enters=True),
            "styling_tuck_like": dict(receiver_traced=True, convergence=True, disappears=True),
            "styling_partial_tuck": dict(receiver_traced=True, continuous=True, enters=True, exterior_edge=True),
            "styling_asymmetry": dict(sides_matched=True, pose_controlled=True, both_resolved=True, attribute="collar",
                                      left="over", right="under"),
            "styling_edges": dict(both_traced=True, arrangement="separated"),
            "styling_framing": dict(center_traced=True, boundaries_matched=True, position="between"),
            "styling_fastening": dict(mechanism="button", functional=True, positions={"top": "engaged"}),
            "styling_extension": dict(aligned=True, endpoints_traced=True, unit="px", first=9, second=5, error=2),
            "styling_color_match": dict(depth="family", first="blue", second="blue", comparable=True, resolved=True),
            "styling_contrast": dict(attribute="surface", scale="gloss", first="matte", second="glossy",
                                    comparable=True, resolved=True),
            "styling_bag_projection": dict(aligned=True, endpoints_traced=True, unit="px",
                                           first=9, second=4, error=2),
            "styling_contact": dict(depth_resolved=True, interface="touch"),
            "styling_wrapped": dict(path_traced=True, path="around"),
            "styling_tied": dict(path_traced=True, path="interlaced"),
            "styling_threaded": dict(path_traced=True, path="entry_and_exit"),
            "styling_role": dict(reference="sleeve", identity=True, conventional_role="arm covering",
                                 continuous=True, observed_role="belt", use_cue="tied around waist"),
            "styling_orientation": dict(reference="coat", markers=["inside label"],
                                        landmarks_matched=True, direction="inside_out"),
            "styling_motion": dict(tracked=True, continuous=True, camera_controlled=True, pose_controlled=True,
                                   unit="px", axis="side", samples=[sample(1, 2, 3), sample(2, 8, 2)]),
            "styling_action": dict(continuous=True, tracked=True, actor="wearer", action="lifting"),
            "styling_operation": dict(reference="coat", aligned=True, retained="front edge", change="insert",
                                      operation="integration", observed=["constituents", "fixed_join"]),
            "styling_capability": dict(configuration="reverse", statement="explicitly_allows", entity_matched=True),
        }
        self.assertEqual(set(s.FEATURES), set(cases))
        for feature, cues in cases.items():
            with self.subTest(feature=feature):
                self.assertEqual(read(feature, **cues)["status"], "present")
                self.assertEqual(read(feature, visibility="partial", **cues)["status"], "indeterminate")
                self.assertEqual(read(feature, visibility="occluded")["status"], "not_observable")
                self.assertEqual(s.assess(feature, dict(eligibility="ineligible",
                                                       eligibility_reason="No interface"))["status"],
                                 "not_applicable")

    def test_malformed_or_unsupported_inputs(self):
        for key, data in [
                ("unregistered", {}), ("layering", None), ("layering", []),
                ("layering", {"intent": "deliberate"}), ("layering", {"order": "outward"}),
                ("interaction", {"same_projection": 1}), ("styling_tied", {"path": " around"}),
                ("styling_motion", {"samples": [sample(20, 5, 6), sample(19, 6, 5)]}),
                ("styling_motion", {"samples": [sample(19, 0, float("nan"))]}),
                ("styling_extension", {"first": True}), ("styling_extension", {"error": -1}),
                ("styling_fastening", {"joined_length": 9, "usable_length": 3}),
                ("styling_fastening", {"positions": {"A": "engaged"}, "joined_length": 5}),
                ("styling_operation", {"observed": ["assume_intent"]}),
                ("styling_operation", {"operation": "material_substitution"}),
                ("styling_asymmetry", {"right": "hidden"}),
                ("styling_color_match", {"first": "unknown"}),
                ("styling_capability", {"basis": "visual"}),
                ("family_membership", {"defining": ["pocket", "pocket"]}),
                ("styling_tuck", {"enters": True, "extent": "all_outside"}),
                ("styling_role", {"visibility": "unexamined", "identity": True}),
                ("styling_role", {"visibility": "conflicting", "readings": ["a", "b"]}),
                ("styling_role", {"eligibility": "disputed"})]:
            with self.subTest(key=key, data=data), self.assertRaises(ValueError):
                if isinstance(data, dict):
                    read(key, **data)
                else:
                    s.assess(key, data)

    def test_opposite_order_requires_coverage(self):
        hints = dict(boundaries_traced=True, order="second_outside", order_cue="reveal")
        self.assertEqual(read("layering", **hints)["status"], "indeterminate")
        negative = read("layering", **hints, coverage="entire local edge")
        self.assertEqual(negative["status"], "absent")
        self.assertEqual(negative["negative_coverage"], "entire local edge")
        self.assertNotIn("value", negative)
        self.assertEqual(read("layering", visibility="partial", **hints, coverage="fragment")["status"],
                         "indeterminate")
        disputed = read("layering", eligibility="disputed", eligibility_reason="uncertain second surface",
                        boundaries_traced=True)
        self.assertIn("disputed", disputed["uncertainty"])

    def test_optical_and_physical_are_independent(self):
        for feature, cues in [
                ("layering", dict(projection_only=True, boundaries_traced=True)),
                ("interaction", dict(same_projection=False, targets_matched=True, edge="first_interrupts")),
                ("styling_strata", dict(two_surfaces=True, cue="color")),
                ("styling_direct_skin", dict(substrate="skin_like")),
                ("styling_contact", dict(interface="projected")),
                ("styling_wrapped", dict(path_traced=True, path="crossing")),
                ("styling_tied", dict(path_traced=True, path="crossing")),
                ("styling_threaded", dict(path_traced=True, path="adjacent"))]:
            answer = read(feature, **cues)
            self.assertEqual(answer["status"], "indeterminate")
            self.assertTrue(answer["alternatives"] and answer["missing"])
        for cover in ("openwork", "sheer", "textile"):
            self.assertEqual(read("styling_direct_skin", substrate="skin", covering=cover,
                                  coverage="whole patch")["status"], "absent")

    def test_continuity_and_contralateral_side(self):
        partial = dict(receiver_traced=True, enters=True, exterior_edge=True, convergence=True)
        self.assertEqual(read("styling_partial_tuck", **partial)["status"], "indeterminate")
        self.assertEqual(read("styling_partial_tuck", **partial, continuous=True)["status"], "present")
        self.assertEqual(read("styling_partial_tuck", receiver_traced=True, continuous=True, enters=True,
                              extent="all_inside", coverage="complete hem")["status"], "absent")
        self.assertEqual(read("styling_asymmetry", left="raised", attribute="collar", pose_controlled=True,
                              sides_matched=True)["status"], "indeterminate")
        self.assertEqual(read("styling_cuff_turn", continuous=True, edge="return")["value"], "turned edge")
        self.assertEqual(read("styling_scrunching", stacked_folds=True, axial_compression=True)["status"],
                         "indeterminate")

    def test_mechanism_and_extent(self):
        self.assertEqual(read("styling_fastening", mechanism="button")["status"], "indeterminate")
        def buttons(**positions):
            return read("styling_fastening", functional=True, mechanism="button", positions=positions,
                        complete_route=True, coverage="all positions")
        self.assertEqual(buttons(a="engaged", b="hidden")["value"], "engaged, extent unresolved")
        self.assertEqual(buttons(a="engaged", b="disengaged")["value"], "partly engaged")
        self.assertEqual(buttons(a="engaged", b="engaged")["value"], "fully engaged")
        self.assertEqual(buttons(a="disengaged", b="hidden")["status"], "indeterminate")
        self.assertEqual(buttons(a="disengaged", b="disengaged")["status"], "absent")
        self.assertEqual(read("styling_fastening", functional=True, mechanism="zip", joined_length=2,
                              usable_length=6, complete_route=True)["value"], "partly engaged")

    def test_comparable_levels_and_supplied_error(self):
        cues = dict(first=180, second=160, reference_span=100, endpoints_traced=True, aligned=True, unit="px")
        self.assertEqual(read("styling_extension", **cues, error=3)["value"], "20 px below (0.2 reference spans)")
        self.assertEqual(read("styling_extension", **cues, error=21)["status"], "indeterminate")
        self.assertEqual(read("styling_extension", **cues)["status"], "indeterminate")
        self.assertEqual(read("styling_color_match", first="blue", second="blue",
                              resolved=True, comparable=True)["status"], "indeterminate")
        self.assertEqual(read("styling_color_match", first="blue", second="blue", depth="family",
                              resolved=True, comparable=False)["status"], "indeterminate")

    def test_motion_recurs_only_at_comparable_phases(self):
        cues = dict(tracked=True, continuous=True, camera_controlled=True, pose_controlled=True,
                    unit="px", axis="outward", comparable_cycles=True)
        run = [sample(1, 10, 0, cycle="a", phase="start"), sample(2, 20, 1, cycle="a", phase="later")]
        first = read("styling_motion", **cues, samples=run)
        self.assertNotIn("recurring", first["value"])
        run.extend([sample(3, 12, 1, cycle="b", phase="start"), sample(4, 22, 0, cycle="b", phase="later")])
        self.assertIn("recurring", read("styling_motion", **cues, samples=run)["value"])
        returned = [sample(1, 40, 20), sample(2, 60, 21), sample(3, 40, 20)]
        self.assertEqual(read("styling_motion", **cues, samples=returned, returned=True)["value"],
                         "temporary displacement with return")
        with self.assertRaises(ValueError):
            read("styling_motion", **cues, samples=run, returned=True)
        for key in ("pose_controlled", "camera_controlled", "continuous", "tracked"):
            self.assertEqual(read("styling_motion", samples=run, **dict(cues, **{key: False}))["status"],
                             "indeterminate")
        self.assertEqual(read("styling_motion", **cues, samples=[sample(1, 10, 0), sample(2, 19, 9)],
                              coverage="full stride")["status"], "indeterminate")

    def test_all_operations_require_specific_evidence(self):
        cues = dict(reference="reference form", retained="outline", change="local difference", aligned=True)
        for name, tests in TESTS.items():
            with self.subTest(name=name):
                answer = read("styling_operation", **cues, operation=name, observed=list(tests))
                self.assertEqual(answer["value"], name)
                for missing in tests:
                    incomplete = read("styling_operation", **cues, operation=name,
                                      observed=[x for x in tests if x != missing])
                    self.assertEqual(incomplete["status"], "indeterminate")
                    self.assertIn(missing, incomplete["missing"])

    def test_depth_inventory_and_projected_coverage(self):
        zones = [dict(id="A", area=20, stack=["one", "two"], complete=True),
                 dict(id="B", area=30, stack=["two"], complete=True),
                 dict(id="C", area=40, stack=["one", "two", "three"], complete=False)]
        report = s.layer_coverage(zones, region_area=100, depth=2, kind="apparent")
        self.assertEqual(report["distinct_supported"], 3)
        self.assertEqual(report["assessable_share"], 0.5)
        self.assertEqual(report["mean_on_assessable"], 1.4)
        self.assertEqual(report["coverage_on_assessable"], 0.4)
        self.assertEqual(report["maximum_on_assessable"], 2)
        self.assertEqual(report["maximum_lower_bound"], 3)
        self.assertEqual(report["minimum_share"], 0.6)
        self.assertIsNone(s.layer_coverage([], region_area=100, depth=1, kind="owners")["mean_on_assessable"])
        self.assertEqual(s.exposure(10, 50), dict(visible_contribution=0.2, visible_fraction=None))
        self.assertEqual(s.exposure(10, 50, established_footprint=20)["visible_fraction"], 0.5)
        for bad in (zones * 2, [dict(zones[0], stack=["one", "one"])], [dict(zones[0], area=110)]):
            with self.assertRaises(ValueError):
                s.layer_coverage(bad, region_area=100, depth=2, kind="passages")
        with self.assertRaises(ValueError):
            s.exposure(10, 50, established_footprint=5)
