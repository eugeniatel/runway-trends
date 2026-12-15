"""Synthetic cue boundaries. No media, external services, or performance claims."""

import json
import unittest

from runway_core import garments as g
from runway_core.observations.definitions import DEFINITIONS
from runway_core.observations.registry import _validate


def clear(feature, **kwargs):
    return g.assess(feature, dict(visibility="clear", **kwargs))


class InterfaceTests(unittest.TestCase):
    def test_definitions_are_complete_and_disjoint(self):
        keys = {"toe_exposure", "toe_division", "bag_support", "form_presence"}
        self.assertEqual(keys, set(g.FEATURES) & set(DEFINITIONS))
        decisions = set()
        for key, definition in g.FEATURES.items():
            with self.subTest(feature=key):
                _validate(definition)
                if key in keys:
                    self.assertIs(definition, DEFINITIONS[key])
                else:
                    self.assertTrue(key.startswith("garments_"))
                decisions.update(definition["decisions"])
                self.assertEqual(g.assess(key, {})["status"], "not_examined")
                guide = json.loads(json.dumps(g.question(key), allow_nan=False))
                self.assertEqual(guide["definition"], definition)
        self.assertLessEqual({f"D{i:02}" for i in range(1, 35)}, decisions)

    def test_examples_are_pure_and_recordable(self):
        examples = g.examples()
        self.assertEqual(json.loads(json.dumps(examples)), examples)
        for row in examples:
            self.assertEqual(set(row), {"feature_id", "cues", "expected_status"})
            key, cues = row["feature_id"], row["cues"]
            result = g.assess(key, cues)
            self.assertEqual(result["status"], row["expected_status"])
            self.assertEqual(result, g.assess(key, cues))
            self.assertEqual(json.loads(json.dumps(result)), result)
            self.assertLessEqual(set(result), {"status", "reason", "value", "alternatives",
                                               "negative_coverage", "missing", "uncertainty"})
            self.assertTrue(result["reason"].strip())
            self.assertEqual("negative_coverage" in result, result["status"] == "absent")
            self.assertEqual("value" in result, result["status"] == "present")
        self.assertEqual(examples, g.examples())

    def test_invalid_or_mixed_cues(self):
        for bad in (None, [], "clear", {"unknown": True}, {"front": "open"},
                    {"visibility": "good"}, {"visibility": "unexamined", "front": "closed"},
                    {"visibility": "clear", "front": "split"}, {"visibility": "clear", "stage": "blind"},
                    {"visibility": "clear", "edge_traced": 1}, {"visibility": "partial", "mark": []},
                    {"visibility": "occluded", "front": "open"}, {"visibility": "out_of_frame", "limitation": ""},
                    {"inapplicable": " ", "front": "closed"}, {"basis": "claim"},
                    {"visibility": "conflicting", "readings": ["open", "closed"]},
                    {"visibility": "conflicting", "alignment_checked": True, "readings": ["open", "open"]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                g.assess("toe_exposure", bad)
        for unknown in ("attachment", [], None):
            with self.assertRaises(ValueError):
                g.assess(unknown, {})
        for invalid in (["grip", "grip"], ["unknown"], [1], "grip", {}):
            with self.assertRaises(ValueError):
                clear("form_presence", form="clutch", observed=invalid)

    def test_all_visibility_gaps(self):
        for visibility in ("occluded", "out_of_frame", "insufficient_resolution",
                           "motion_obscured", "lighting_obscured", "unavailable"):
            result = g.assess("toe_exposure", dict(visibility=visibility))
            self.assertEqual(result["status"], "not_observable")
            self.assertTrue(result["missing"])
        self.assertEqual(g.assess("toe_exposure", dict(visibility="unexamined"))["status"], "not_examined")
        self.assertEqual(g.assess("garments_shaft_fit",
                         dict(inapplicable="Confirmed low-cut pump."))["status"], "not_applicable")
        partial = g.assess("toe_exposure", dict(visibility="partial", front="closed",
                           edge_traced=True, enclosure_inspected=True))
        self.assertEqual(partial["status"], "indeterminate")
        self.assertNotIn("negative_coverage", partial)


class ShoeTests(unittest.TestCase):
    def test_openings_require_edge_and_exposed_surface(self):
        for front, value in (("peep", "Peep aperture"), ("open", "Fully open front"),
                             ("partial", "Partial opening"), ("opening", "Toe opening")):
            for surface in ("skin", "hosiery"):
                with self.subTest(front=front, surface=surface):
                    data = dict(front=front, edge_traced=True, at_edge=surface)
                    self.assertEqual(clear("toe_exposure", **data)["value"], value)
                    for key in data:
                        subset = {k: v for k, v in data.items() if k != key}
                        result = clear("toe_exposure", **subset)
                        self.assertEqual(result["status"], "indeterminate")
                        self.assertTrue(result["missing"] and result["alternatives"])

    def test_transparency_darkness_and_closure(self):
        for surface in ("transparent_upper", "opaque_upper", "unknown", "dark_interior"):
            for front in ("unknown", "open"):
                self.assertEqual(clear("toe_exposure", front=front, at_edge=surface,
                                       edge_traced=True)["status"], "indeterminate")
        for surface in ("transparent_upper", "opaque_upper"):
            data = dict(front="closed", edge_traced=True, at_edge=surface)
            self.assertEqual(clear("toe_exposure", **data)["status"], "indeterminate")
            result = clear("toe_exposure", **data, enclosure_inspected=True)
            self.assertEqual(result["status"], "absent")
            self.assertTrue(result["negative_coverage"])
            self.assertNotIn("value", result)
        for ambiguous in ("skin", "hosiery", "dark_interior", "unknown"):
            self.assertEqual(clear("toe_exposure", front="closed", edge_traced=True,
                                   enclosure_inspected=True, at_edge=ambiguous)["status"], "indeterminate")

    def test_compartments_do_not_decide_exposure(self):
        for mark in ("seam", "groove", "paint", "post", "notch", "split_label"):
            for key in ("toe_exposure", "toe_division"):
                self.assertEqual(clear(key, mark=mark)["status"], "indeterminate")
        for kind in ("big_toe", "individual"):
            data = dict(compartments=kind, boundaries_traced=True)
            self.assertEqual(clear("toe_exposure", **data)["status"], "indeterminate")
            self.assertEqual(clear("toe_division", **data)["status"], "present")
            self.assertEqual(clear("toe_exposure", **data, front="open", edge_traced=True,
                                   at_edge="skin")["status"], "present")
        inspected = dict(compartments="undivided", boundaries_traced=True)
        self.assertEqual(clear("toe_division", **inspected)["status"], "indeterminate")
        self.assertEqual(clear("toe_division", **inspected, all_boundaries_checked=True)["status"], "absent")

    def test_geometry_independent_of_enclosure(self):
        data = dict(contour="sharp_tip", perspective_checked=True)
        self.assertEqual(clear("garments_toe_outline", **data)["status"], "indeterminate")
        data["complete_outline"] = True
        self.assertEqual(clear("garments_toe_outline", **data)["value"], "Pointed")
        self.assertEqual(clear("toe_division", **data)["status"], "indeterminate")
        self.assertEqual(clear("toe_exposure", **data)["status"], "indeterminate")
        self.assertEqual(clear("garments_elevation", target="level",
                               observed=["short_visible_heel", "frontal_view"])["status"], "indeterminate")
        result = clear("garments_elevation", target="raised",
                       observed=["profile", "forefoot", "rear", "ground", "raised_foot_angle"])
        self.assertEqual(result["value"], "raised")

    def test_shaft_height_and_continuity(self):
        for join in ("separate", "hidden"):
            self.assertEqual(clear("garments_shaft_extent", join=join, landmark="midcalf",
                                   edge="visible")["status"], "indeterminate")
        for edge, value in (("hidden", "at least midcalf"), ("visible", "midcalf")):
            result = clear("garments_shaft_extent", join="continuous", landmark="midcalf", edge=edge)
            self.assertEqual(result["value"], value)
            self.assertEqual("uncertainty" in result, edge == "hidden")
        self.assertEqual(clear("garments_shaft_treatment", target="ruched",
                               observed=["foot_continuity", "wrinkles"])["status"], "indeterminate")


class BagTests(unittest.TestCase):
    def test_shared_support_and_contact(self):
        common = dict(placement="underarm", body_located=True, mechanism="long strap",
                      anchors_traced=True, route="to_shoulder", other_supports=["direct grip"])
        for load in ("slack", "contact_only"):
            data = dict(common, load=load)
            self.assertEqual(clear("bag_support", **data)["status"], "indeterminate")
            self.assertEqual(clear("garments_bag_placement", **data)["value"], "underarm")
            self.assertEqual(clear("garments_bag_mechanism", **data)["value"], "long strap")
            self.assertEqual(clear("garments_bag_other_load", **data)["status"], "indeterminate")
        common.update(load="taut_suspension")
        self.assertEqual(clear("bag_support", **common)["value"], "Shoulder support")
        common.update(other_load_traced=True)
        self.assertEqual(clear("bag_support", **common)["value"], "Shared support")
        self.assertEqual(clear("garments_bag_other_load", **common)["value"], "direct grip")

    def test_hanging_strap_and_negative_coverage(self):
        negative = dict(route="hanging", other_supports=["handle in hand"], other_load_traced=True,
                        both_shoulders_checked=True, all_routes_checked=True)
        self.assertEqual(clear("bag_support", **negative)["status"], "absent")
        for key in negative:
            partial = {k: v for k, v in negative.items() if k != key}
            result = clear("bag_support", **partial)
            self.assertEqual(result["status"], "indeterminate")
            self.assertNotIn("negative_coverage", result)

    def test_bag_archetype_volume_and_deformation(self):
        self.assertEqual(clear("form_presence", form="clutch", observed=["grip"])["status"], "indeterminate")
        self.assertEqual(clear("garments_bag_geometry", target="cylinder",
                               observed=["wide_front"])["status"], "indeterminate")
        self.assertEqual(clear("garments_bag_behavior", target="soft appearance",
                               observed=["squeeze"])["status"], "indeterminate")
        self.assertEqual(clear("garments_bag_behavior", target="compressed",
                               observed=["grip", "local_distortion"])["value"], "compressed")
