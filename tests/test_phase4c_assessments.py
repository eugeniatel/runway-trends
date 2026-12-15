"""Scoped, synthetic judgments. No benchmark claims or automatic adjudication."""

from copy import deepcopy
import json
import unittest

from runway_core import geometry as g, observations as obs
from runway_core.observations.definitions import DEFINITIONS
from runway_core.observations.registry import _validate


def assess(name, *signs, **more):
    return g.assess("geometry_" + name, dict(visibility="clear", signs=list(signs), **more))


class Rules(unittest.TestCase):
    def test_registry_and_shared_wire_format(self):
        self.assertIs(g.FEATURES["attachment"], DEFINITIONS["attachment"])
        cited = set()
        for key, rule in g.FEATURES.items():
            _validate(rule)
            self.assertTrue(key == "attachment" or key.startswith("geometry_"))
            cited.update(rule["decisions"])
            self.assertEqual(g.assess(key, {})["status"], "not_observable")
        self.assertFalse({f"D{i}" for i in [*range(47, 63), *range(69, 79)]} - cited)
        fixtures = g.examples()
        original = deepcopy(fixtures)
        for f in fixtures:
            result = g.assess(f["feature_id"], f["cues"])
            self.assertEqual(f["expected_status"], result["status"])
            self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(fixtures, original)
        fixtures[0]["cues"].clear()
        self.assertEqual(g.examples(), original)

    def test_every_path_requires_its_signs_and_clear_evidence(self):
        for key in g.FEATURES:
            tests = g.criteria(key)
            for tag, signs in tests["positive"].items():
                with self.subTest(key=key, tag=tag):
                    cues = dict(signs=signs, visibility="clear")
                    positive = g.assess(key, cues)
                    self.assertIn(tag, positive["value"].split(", "))
                    for missing in signs:
                        less = g.assess(key, dict(cues, signs=[s for s in signs if s != missing]))
                        self.assertNotIn(tag, less.get("value", "").split(", "))
                    for limit in ["partial", "motion_obscured", "occluded", "out_of_frame"]:
                        result = g.assess(key, dict(cues, visibility=limit))
                        self.assertNotIn(result["status"], ("present", "absent"))
                        self.assertTrue(result["missing"])
            for sign in tests["insufficient"]:
                self.assertEqual(g.assess(key, dict(signs=[sign], visibility="clear"))["status"],
                                 "indeterminate")
            if tests["negative"]:
                cues = dict(signs=tests["negative"], visibility="clear")
                self.assertEqual(g.assess(key, cues)["status"], "indeterminate")
                cues.update(coverage="Entire defined junction in fixture")
                self.assertEqual(g.assess(key, cues)["status"], "absent")
                self.assertEqual(g.assess(key, dict(cues, visibility="partial"))["status"], "indeterminate")

    def test_d38_and_malformed_inputs(self):
        cases = [({}, "not_observable"), (dict(visibility="unexamined"), "not_examined"),
                 (dict(inapplicable="No proposed host for this target"), "not_applicable"),
                 (dict(visibility="conflicting"), "conflicting"),
                 (dict(visibility="clear", signs=["contact"]), "indeterminate"),
                 (dict(visibility="clear", signs=["junction_traced", "material_continuous"]), "present"),
                 (dict(visibility="clear", signs=["junction_traced", "whole_junction", "separated"],
                       coverage="Both proposed edges traced over the full junction"), "absent")]
        self.assertEqual(set(obs.STATUSES), {expected for _, expected in cases})
        for cues, expected in cases:
            self.assertEqual(g.assess("attachment", cues)["status"], expected)
        for cues in [None, [], dict(signs="contact"), dict(signs=["contact"]),
                     dict(signs=["overlap", "overlap"], visibility="clear"),
                     dict(visibility="unexamined", signs=["contact"]),
                     dict(visibility="clear", signs=["unknown"]), dict(coverage=1),
                     dict(visibility="clear", status="present"), dict(visibility="bright"),
                     dict(visibility="clear", signs=["junction_traced", "whole_junction",
                                                    "separated", "material_continuous"])]:
            with self.assertRaises(ValueError):
                g.assess("attachment", cues)
        with self.assertRaises(ValueError):
            g.assess("toe_exposure", {})

    def test_visual_marker_and_constructed_waist_do_not_establish_fit_or_compression(self):
        self.assertEqual(assess("waist", "waist_context", "marker_traced", "bow")["value"], "visual")
        self.assertEqual(assess("waist", "piece_traced", "waist_join")["value"], "constructed")
        self.assertEqual(assess("fit", "shaped_seam")["status"], "indeterminate")
        self.assertEqual(assess("fit", "reference_visible", "local_room")["value"], "visible room")
        self.assertEqual(assess("shape", "sides_traced", "widens_downward")["value"], "A-line")
        self.assertEqual(assess("scale", "broad_shoulder", "open_front")["status"], "indeterminate")
        self.assertEqual(assess("length", "visible_start", "visible_end", "tuck")["value"], "visible extent")

    def test_fullness_without_direction_structure_without_support(self):
        self.assertEqual(assess("fullness", "departure_traced", "peak_located", "reference_visible")["status"],
                         "present")
        self.assertEqual(assess("projection", "full_front")["status"], "indeterminate")
        self.assertEqual(assess("projection", "profile", "reference_visible", "projects_forward")["value"], "forward")
        self.assertEqual(assess("structure", "plane_traced")["status"], "present")
        self.assertEqual(assess("fluidity", "cascading_paths")["status"], "present")
        self.assertEqual(assess("support", "held_shape", "channel")["status"], "indeterminate")
        self.assertEqual(assess("movement", "still")["status"], "indeterminate")

    def test_visible_line_thread_join_and_technique(self):
        self.assertEqual(assess("line", "path_traced", "neighboring_surface")["value"], "visible line")
        self.assertEqual(assess("stitching", "parallel_lines")["status"], "indeterminate")
        self.assertEqual(assess("stitching", "thread_segments", "spacing_resolved")["value"], "stitching")
        self.assertEqual(assess("join", "thread_segments", "line")["status"], "indeterminate")
        self.assertEqual(assess("join", "meeting_edges", "allowance_visible")["value"], "seam")
        self.assertEqual(assess("shaping", "curved_line")["status"], "indeterminate")
        self.assertEqual(assess("shaping", "intake", "sewn_taper", "tip_traced")["value"], "dart")
        self.assertEqual(assess("shaping", "intake", "stitching_stops", "remaining_width",
                                "opens_beyond")["value"], "released intake")

    def test_fold_appearance_construction_progression_and_echo(self):
        self.assertEqual(assess("presentation", "compressed_folds", "bunching_located")["value"], "scrunched")
        self.assertEqual(assess("folds", "organized_ridges")["value"], "pleated appearance")
        self.assertEqual(assess("fold_construction", "even_spacing", "waves")["status"], "indeterminate")
        self.assertEqual(assess("fold_construction", "opposed_returns", "face_known", "away_from_center")["value"],
                         "box pleat")
        self.assertEqual(assess("fold_construction", "strip", "gathered_or_pleated", "shorter_attachment",
                                "longer_outer_curve", "cut_exposed")["value"], "ruffle, flounce")
        self.assertEqual(assess("echo", "same_state", "distinct_parts", "first_paths", "second_paths",
                                "direction_matches")["status"], "present")

    def test_apparent_v_and_substitution_keep_actual_neckline_open(self):
        self.assertEqual(assess("component", "converging_paths", "base_visible")["value"], "apparent V")
        self.assertEqual(assess("simulation", "apparent_v")["status"], "indeterminate")
        self.assertEqual(assess("substitution", "cap_like", "coverage")["status"], "indeterminate")
        self.assertEqual(assess("component", "sleeve_traced", "body_continuity")["value"], "cut-on sleeve")
        self.assertEqual(assess("component", "turned_front", "roll_line")["value"], "lapel")

    def test_hardware_access_finish_and_operation_are_separate(self):
        self.assertEqual(assess("hardware", "disc_located")["value"], "button-like")
        self.assertEqual(assess("fastening", "disc")["status"], "indeterminate")
        self.assertEqual(assess("fastening", "receiver_traced", "mating_part", "engaged")["value"], "mated")
        self.assertEqual(assess("use", "hand_enters", "opening_traced")["value"], "access")
        self.assertEqual(assess("pocket", "hand_enters", "welt")["status"], "indeterminate")
        self.assertEqual(assess("finish", "wavy_outline", "loose_ends")["status"], "indeterminate")
        self.assertEqual(assess("finish", "exposed_cut_edge", "loose_yarns", "body_origin",
                                "securing_stitches")["value"], "raw, frayed, secured")


class Review(unittest.TestCase):
    def test_multiple_views_hidden_rows_and_connected_assemblies(self):
        row = dict(event_id="E", state_id="open", appearance_id="a", component_id="placket",
                   side="left", arrangement_id="row", function="indeterminate", visible=True)
        positions = [dict(row, position_id=str(i), location=f"hole {i}") for i in range(4)]
        first = g.count_positions(positions * 2, event_id="E", state_id="open")
        self.assertEqual(first["looks_with_visible_positions"], 1)
        self.assertEqual(first["visible_arrangements"], 1)
        self.assertEqual(first["visible_positions"], 4)
        self.assertEqual(first["established_assemblies"], 0)
        self.assertEqual(first["unresolved"], 4)
        positions[0].update(function="present", connected=True, assembly_id="one")
        positions[1].update(function="absent", negative_coverage="Fixed decorative disc")
        positions.append(dict(row, position_id="5", location="hidden", visible=False, function="not_observable"))
        second = g.count_positions(positions, event_id="E", state_id="open")
        self.assertEqual(second["conditional_bounds"], [.25, .75])
        self.assertEqual(second["established_assemblies"], 1)
        self.assertEqual(second["hidden"], 1)
        conflict = dict(positions[0], function="absent", negative_coverage="Separate unused fastening")
        disputed = g.count_positions(positions + [conflict], event_id="E", state_id="open")
        self.assertEqual(disputed["by_status"]["conflicting"], 1)
        self.assertIsNone(g.count_positions([], event_id="E", state_id="open")["conditional_bounds"])
        for bad in [dict(positions[0], visible=False), dict(positions[0], connected=False),
                    dict(positions[0], event_id="F"), dict(positions[0], side="right"),
                    dict(positions[0], position_id="duplicate")]:
            with self.assertRaises(ValueError):
                g.count_positions(positions + [bad], event_id="E", state_id="open")

    def test_identification_checks_keep_gaps_and_unresolved_references(self):
        roster = [dict(id="detail", level="detection", status="present"),
                  dict(id="owner", level="attribution", status="present", value="coat"),
                  dict(id="hem", level="geometry", status="present", value="rounded"),
                  dict(id="swing", level="movement", status="not_observable"),
                  dict(id="join", level="construction", status="absent"),
                  dict(id="access", level="function", status="present")]
        proposals = [dict(roster[1], value="sleeve"), roster[2], roster[2],
                     dict(roster[3], status="present"), dict(roster[4], status="present"),
                     dict(roster[5], status="absent"), dict(roster[0], id="unmatched")]
        audit = g.check_identifications(roster, proposals)
        self.assertEqual(audit["detection"]["discrepancies"],
                         {"detail": ["omission"], "unmatched": ["unmatched proposal"]})
        self.assertEqual(audit["attribution"]["discrepancies"]["owner"], ["different identification"])
        self.assertEqual(audit["geometry"]["discrepancies"]["hem"], ["duplicate"])
        self.assertEqual(audit["movement"]["discrepancies"]["swing"], ["reference unresolved"])
        self.assertEqual(audit["construction"]["discrepancies"]["join"], ["false presence"])
        self.assertEqual(audit["function"]["discrepancies"]["access"], ["false absence"])
        self.assertEqual(g.check_identifications(roster, [])["movement"]["resolved_reference"], 0)
        with self.assertRaises(ValueError):
            g.check_identifications(roster, [dict(roster[1], level="geometry")])

    def test_conditional_paired_measurement_audit(self):
        base = dict(unit="px", examined=True, visible=True, condition="front", matched_endpoints=True,
                    estimate=100, reference=99, reason="synthetic")
        rows = [dict(base, id="a"), dict(base, id="b", estimate=96),
                dict(base, id="c", condition="back", matched_endpoints=False, reason="wrong edge"),
                dict(base, id="d", estimate=None, visible=False, examined=False, reason="not inspected")]
        result = g.compare_readings(rows, unit="px", tolerance=2, rationale="fixture only")
        audit = result["overall"]
        self.assertEqual(audit["invalid_estimates"], ["c"])
        self.assertEqual(audit["coverage"], .5)
        self.assertEqual(audit["within_tolerance"], 1)
        self.assertEqual(audit["bias"], -1)
        self.assertEqual(audit["mean_absolute_error"], 2)
        self.assertIsNone(result["by_condition"]["back"]["bias"])
        with self.assertRaises(ValueError):
            g.compare_readings(rows * 2, unit="px", tolerance=2, rationale="fixture only")
