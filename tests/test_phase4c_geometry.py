"""Synthetic D47–D58 and D72 measurements, no assets or learned cutoffs."""

import json
import math
import unittest

from runway_core import geometry as g


def scope(**changes):
    s = dict(event_id="E", appearance_id="a", subject_id="A", entity_id="coat", layer="shell",
             scale="garment", region="torso", side="central", state_id="approach",
             source_id="gallery", view_id="front", match_revision=1, frame="still",
             camera_id="c1", phase="stance", orientation="front", mirrored=False,
             camera_checked=True, pose_checked=True, depth_compatible=True,
             axes="x_right_y_down", unit="original_px", resolution=[800, 1200],
             crop=[0, 0, 800, 1200], resize="none", uncertainty="Synthetic locations only")
    return {**s, **changes}


def mark(name, points, **changes):
    m = dict(entity_id="coat", layer="shell", edge_id=name, points=points, visibility="clear")
    return {**m, **changes}


def interval(start, end, owner="coat", kind="clothing", layer="shell"):
    return dict(entity_id=owner, layer=layer, kind=kind, x=[start, end])


def scan(name, y, intervals, **changes):
    return dict(dict(name=name, y=y, axis=None, left="clear", right="clear",
                     intervals=intervals, gaps=[]), **changes)


class Geometry(unittest.TestCase):
    def setUp(self):
        self.span = mark("band", [[100, 44], [160, 47]])
        self.lower = mark("lower seam", [[82, 90], [182, 88]])
        self.upper = mark("shoulder", [[112, 10], [152, 9]])

    def test_lower_and_upper_have_distinct_signed_narrowing(self):
        packet = dict(waist=dict(self.span, selection="preselected"), reference=self.lower)
        lower = g.measure("narrowing", scope(), packet)
        upper = g.measure("narrowing", scope(), dict(packet, reference=self.upper))
        self.assertEqual(lower["payload"]["value"], 40)
        self.assertEqual(upper["payload"]["value"], -50)
        self.assertIn("lower seam", lower["payload"]["denominator"])
        packet["waist"]["points"][0][1] = 0
        self.assertEqual(lower["payload"]["marks"]["waist"]["points"][0][1], 44)

    def test_staggered_edges_need_both_origins_for_total_length_comparisons(self):
        marks = dict(path=mark("overlay", [[10, 30], [10, 130]], comparable_path=True),
                     reference_path=mark("underlayer", [[20, 10], [20, 135]],
                                         entity_id="inner", layer="lining", comparable_path=True))
        self.assertEqual(g.measure("length_ratio", scope(), marks)["payload"]["value"], .8)
        self.assertEqual(g.measure("length_difference", scope(), marks)["payload"]["value"], -25)
        marks["reference_path"]["comparable_path"] = False
        self.assertFalse(g.measure("length_difference", scope(), marks)["valid"])
        self.assertFalse(g.measure("narrowing", scope(), dict(waist=self.span, reference=self.lower))["valid"])

    def test_joint_boundary_scenarios_preserve_dependence(self):
        alternatives = dict(a=dict(span=[[100, 44], [170, 47]], reference=[[80, 90], [220, 88]]),
                            b=dict(reference=[[80, 90], [160, 88]]))
        result = g.measure("ratio", scope(), dict(span=self.span, reference=self.lower),
                           alternatives=alternatives)
        self.assertEqual(result["payload"]["placement_range"], [.5, .75])
        self.assertEqual(result["payload"]["values"]["nominal"], .6)
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        alternatives["b"]["reference"][1][0] = 80
        invalid = g.measure("ratio", scope(), dict(span=self.span, reference=self.lower),
                            alternatives=alternatives)
        self.assertFalse(invalid["valid"])
        self.assertIn("nonpositive", invalid["reasons"][0])

    def test_reject_incompatible_views_and_incomplete_boundaries(self):
        for changes in [dict(orientation="left_profile"), dict(depth_compatible=False),
                        dict(pose_checked=False), dict(camera_checked=False), dict(crop=[90, 0, 800, 800])]:
            r = g.measure("ratio", scope(**changes), dict(span=self.span, reference=self.lower))
            self.assertFalse(r["valid"])
            self.assertTrue(r["reasons"])
            self.assertNotIn("payload", r)
        for marks in [{}, dict(span=dict(self.span, layer="lining")), dict(span=dict(self.span, points=[])),
                      dict(span=dict(self.span, visibility="occluded")), dict(span=dict(self.span, visibility="inferred"))]:
            self.assertFalse(g.measure("width", scope(), marks)["valid"])
        profile = scope(orientation="right_profile")
        self.assertEqual(g.measure("depth_projection", profile, dict(span=self.span))["payload"]["value"], 60)
        self.assertFalse(g.measure("depth_projection", scope(), dict(span=self.span))["valid"])

    def test_signed_offsets_different_owners_common_frame(self):
        pair = dict(first=mark("tie end", [[90, 180]]),
                    second=mark("skirt hem", [[100, 144]], entity_id="skirt", layer="inner"))
        self.assertEqual(g.measure("offset_y", scope(), pair)["payload"]["value"], 36)
        self.assertEqual(g.measure("offset_x", scope(), pair)["payload"]["value"], -10)
        pair["second"]["visibility"] = "out_of_frame"
        self.assertFalse(g.measure("offset_y", scope(), pair)["valid"])

    def test_drop_length_division_suspension_and_clearance(self):
        path = dict(path=mark("cuff path", [[1, 1], [4, 5], [7, 9]]))
        for k, expected in [("drop", 8), ("path_length", 10), ("division", .5)]:
            self.assertEqual(g.measure(k, scope(), path)["payload"]["value"], expected)
        self.assertEqual(g.measure("hem_clearance", scope(), dict(
            hem=mark("main hem", [[12, 85]]), floor=mark("floor", [[12, 90]])))["payload"]["value"], 5)
        drape = dict(path=mark("U", [[20, 5], [30, 20], [40, 9]]))
        self.assertEqual(g.measure("suspension", scope(), drape)["payload"]["value"], 13)
        drape["path"]["points"].pop()
        self.assertFalse(g.measure("suspension", scope(), drape)["valid"])

    def test_axis_balance_is_in_image_coordinates(self):
        marks = dict(span=mark("hem", [[10, 18], [90, 18]]), axis=mark("center", [[45, 18]]))
        self.assertEqual(g.measure("asymmetry", scope(mirrored=True), marks)["payload"]["value"], 10)
        marks["axis"]["points"][0][1] = 19
        self.assertFalse(g.measure("asymmetry", scope(), marks)["valid"])

    def test_ease_requires_matched_circumferences(self):
        args = dict(unit="cm", level="waist", size="synthetic", closure="closed", tension="relaxed",
                    method="tape along waist", posture="standing", comparator="wearer",
                    matched_paths=True, uncertainty="supplied tape readings")
        self.assertEqual(g.ease(76, 80, **args)["payload"]["value"], -4)
        self.assertFalse(g.ease(None, 80, **args)["valid"])
        self.assertFalse(g.ease(76, 80, **dict(args, matched_paths=False))["valid"])
        with self.assertRaises(ValueError):
            g.ease(76, 80, **dict(args, unit="px"))

    def test_malformed_measurements_raise(self):
        for bad in [dict(unit="cm"), dict(axes="wearer"), dict(match_revision=True),
                    dict(pose_checked=1), dict(side="image_left"), dict(resolution=[10, 0])]:
            with self.assertRaises(ValueError):
                g.measure("width", scope(**bad), dict(span=self.span))
        for x in [None, True, "10", math.inf, math.nan]:
            with self.assertRaises(ValueError):
                g.measure("width", scope(), dict(span=mark("hem", [[x, 0], [30, 1]])))
        with self.assertRaises(ValueError):
            g.measure("invented", scope(), {})


class Profiles(unittest.TestCase):
    def test_bag_extends_look_but_cannot_supply_missing_coat_boundary(self):
        row = scan("thigh", 25, [interval(15, 50), interval(50, 90, "bag", "accessory", "strap")])
        styled = g.profile(scope(scale="styled", entity_id="look"), [row])["levels"][0]
        self.assertEqual(styled["span_px"], 75)
        self.assertEqual(styled["contributors"][1][0]["entity_id"], "bag")
        row["right"] = "occluded"
        for level in ["clothing", "garment", "component", "region"]:
            part = g.profile(scope(scale=level), [row])["levels"][0]
            self.assertIsNone(part["span_px"])
            self.assertEqual(part["visible_occupied_px"], 35)
            self.assertIn("right boundary occluded", part["reasons"])

    def test_regional_outline_preserves_contributors_and_excludes_unrelated_parts(self):
        row = scan("hip", 35, [interval(0, 45), interval(45, 80, "inner", layer="dress"),
                               interval(80, 90, "bag", "accessory", "strap")])
        members = [dict(entity_id="coat", layer="shell"), dict(entity_id="inner", layer="dress")]
        result = g.profile(scope(scale="region"), [row], members=members)
        self.assertEqual(result["levels"][0]["span_px"], 80)
        self.assertEqual(result["levels"][0]["contributors"], [[members[0]], [members[1]]])
        with self.assertRaises(ValueError):
            g.profile(scope(scale="garment"), [row], members=members)

    def test_opening_stride_union_and_occlusion(self):
        intervals = [interval(10, 40), interval(30, 50, "trim", "integrated"), interval(70, 110)]
        rows = [scan("a", 20, intervals, gaps=["opening"], axis=50),
                scan("b", 21, [interval(5, 45), interval(75, 115)], gaps=["stride"], axis=60)]
        result = g.profile(scope(scale="clothing"), rows)
        self.assertEqual([l["span_px"] for l in result["levels"]], [100, 110])
        self.assertEqual([l["visible_occupied_px"] for l in result["levels"]], [80, 80])
        self.assertEqual(result["levels"][0]["image_right_minus_left_px"], 20)
        self.assertEqual(result["visible_area_px2"], 160)
        self.assertEqual(result["span_change_per_y"], [10])
        rows[0]["gaps"] = ["occluded"]
        self.assertEqual(g.profile(scope(scale="clothing"), rows)["levels"][0]["gaps"][0]["width"], 20)
        rows[0]["gaps"] = []
        with self.assertRaises(ValueError):
            g.profile(scope(scale="clothing"), rows)

    def test_tied_minima_multiple_zones_and_unknowns_block_interpolation(self):
        widths = [50, 20, 20, 40, 10, 50]
        rows = [scan(str(i), 10*i, [interval(0, w)]) for i, w in enumerate(widths)]
        p = g.profile(scope(), rows)
        self.assertEqual(p["sampled_local_minima"], [["1", "2"], ["4"]])
        self.assertEqual(p["widest_measured"], ["0", "5"])
        self.assertEqual(p["slope_changes"], [3, 2, -5, 7])
        self.assertIsNone(p["visible_area_px2"])
        rows[3]["left"] = "occluded"
        interrupted = g.profile(scope(), rows)
        self.assertFalse(interrupted["sampled_local_minima"])
        self.assertEqual(interrupted["span_change_per_y"][2:4], [None, None])
        self.assertEqual(interrupted["measured_levels"], 5)

    def test_coexisting_inner_and_outer_without_assumed_attachment(self):
        rows = [scan(str(i), i, [interval(50-b, 50+b, "outer", layer="cape"),
                                interval(50-a, 50+a, "inner", layer="bodice")])
                for i, (a, b) in enumerate([(20, 25), (12, 30), (18, 40)])]
        inner = g.profile(scope(entity_id="inner", layer="bodice"), rows)
        outer = g.profile(scope(entity_id="outer", layer="cape"), rows)
        self.assertEqual(inner["span_change_per_y"], [-16, 12])
        self.assertEqual(outer["span_change_per_y"], [10, 20])
        relation = g.assess("geometry_proportion", dict(visibility="clear", signs=[
            "matched_pair", "fitted_first", "flaring_second", "underneath"]))
        self.assertEqual(relation["value"], "fitted beneath flaring")
        self.assertEqual(g.assess("attachment", dict(visibility="clear", signs=["overlap"]))["status"],
                         "indeterminate")

    def test_folds_keep_changing_crest_counts_and_separate_mechanism(self):
        def section(name, y, xs):
            return dict(name=name, marks=dict(transect=mark("width", [[0, y], [100, y]]),
                                              crests=mark("ridges", [[x, y] for x in xs])))
        rows = [section("attachment", 5, [0, 25, 50]), section("middle", 10, [10, 20, 30, 40]),
                section("release", 15, [20, 50])]
        args = dict(effect="organized ridges", orientation="vertical", distribution="above seam",
                    regularity="variable", extent="to hem")
        data = g.fold_progression(scope(), rows, **args)
        self.assertEqual([r["count"] for r in data["sections"].values()], [3, 4, 2])
        self.assertEqual(data["sections"]["middle"]["density"]["payload"]["value"], .04)
        self.assertEqual(data["sections"]["middle"]["spacing_px"], [10, 10, 10])
        self.assertIsNone(data["mechanism_revision"])
        self.assertIsNone(data["behavior_revision"])
        for xs in [[5, 5], [3, 100], []]:
            result = g.fold_progression(scope(), [section("edge", 10, xs)], **args)
            self.assertFalse(result["sections"]["edge"]["density"]["valid"])
