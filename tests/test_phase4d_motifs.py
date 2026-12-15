"""Fabricated surface identities, projected fragments, variants and order."""

import unittest

from runway_core import surfaces as s


class MotifTests(unittest.TestCase):
    def test_half_open_tiles_duplicate_fragments_and_predictions(self):
        left = dict(instance_id="a", anchor=[2, 0], pixels=[[1, 0]], complete=True)
        right = dict(left, pixels=[[2, 0]])
        fragment = dict(instance_id="b", anchor=None, pixels=[[0, 0]], complete=False)
        inferred = dict(instance_id="unseen", predicted=[.5, 0])
        data = [left, right, right, fragment, inferred, dict(instance_id="b", predicted=[0, 0])]
        a = s.instances([0, 0, 2, 1], data)
        b = s.instances([2, 0, 4, 1], data)
        all_marks = s.instances([0, 0, 4, 1], data)
        self.assertEqual(a["counts"], dict(complete=0, centered=0, intersecting=2,
                                           partial=2, unresolved_center=1, inferred=1))
        self.assertEqual(a["center_bounds"], [0, 1])
        self.assertEqual(b["counts"]["centered"], 1)
        self.assertEqual(b["counts"]["partial"], 1)
        self.assertEqual(all_marks["counts"]["complete"], 1)
        self.assertEqual(all_marks["center_density"], [.25, .5])
        self.assertEqual(all_marks["visible_mark_pixels"], 3)
        self.assertEqual(all_marks["ids"]["inferred"], ["unseen"])
        with self.assertRaises(ValueError):
            s.instances([0, 0, 2, 2], data+[dict(left, anchor=[0, 1])])

    def test_projected_width_and_reference(self):
        kwargs = dict(owner_span=[0, 8, 1], motif_span=[1, 3, 1], comparable=True, complete=True)
        pixels = [[1, 1], [2, 1]]
        result = s.geometry(pixels, **kwargs)
        self.assertEqual(result["relative_width"], .25)
        self.assertEqual(result["visible_pixels"], 2)
        self.assertEqual(result["bounds"], [1, 1, 3, 2])
        for update in (dict(complete=False), dict(comparable=False), dict(owner_span=[0, 8, 2])):
            self.assertIsNone(s.geometry(pixels, **{**kwargs, **update})["relative_width"])
        with self.assertRaises(ValueError):
            s.geometry(pixels, **dict(kwargs, owner_span=[0, 0, 1]))

    def test_independent_repeat_prediction(self):
        returns = [dict(index=[2, 0], point=[10.2, 0])]
        one = s.repeat([0, 0], [5, 0], withheld=returns, comparable=True)
        self.assertIsNone(one["second"])
        self.assertFalse(one["combined_check"])
        self.assertAlmostEqual(one["checks"][0]["relative_to_first"], .04)
        returns.append(dict(index=[1, 1], point=[7.5, 3]))
        two = s.repeat([0, 0], [5, 0], second=[2.5, 3], withheld=returns, comparable=True)
        self.assertTrue(two["combined_check"])
        self.assertEqual(two["checks"][1]["residual"], 0)
        self.assertNotIn("accepted", two)
        lost = s.repeat([0, 0], [5, 0], second=[2.5, 3], withheld=returns, comparable=False)
        self.assertIsNone(lost["checks"][0]["residual"])
        for idx in [[1, 0], [0, 1]]:
            with self.assertRaises(ValueError):
                s.repeat([0, 0], [5, 0], withheld=[dict(index=idx, point=[7, 3])], comparable=True)
        with self.assertRaises(ValueError):
            s.repeat([0, 0], [5, 0], second=[10, 0], withheld=[], comparable=True)

    def test_recoloring_needs_verified_artwork_and_mapping(self):
        cues = dict(distinctive_contours=True, internal_details=True, group_geometry=True,
                    supported_transform=True, withheld_matches=True, compatible_details=True)
        opts = dict(before={"petal": "red", "leaf": "olive"}, after={"petal": "blue", "leaf": "olive"},
                    layout="same", execution="unresolved", comparable_colors=True)
        result = s.compare_design(cues, **opts)
        self.assertEqual(result["colorway"], "recolored")
        self.assertEqual(result["layout"], "same")
        self.assertEqual(result["execution"], "unresolved")
        self.assertEqual(result["changed_elements"], ["petal"])
        for changes in [dict(comparable_colors=False), dict(after={"petal": "blue"})]:
            self.assertEqual(s.compare_design(cues, **{**opts, **changes})["colorway"], "unresolved")
        for key in ("withheld_matches", "compatible_details", "internal_details"):
            result = s.compare_design({**cues, key: False}, **opts)
            self.assertEqual(result["colorway"], "unresolved")
            self.assertEqual(result["artwork"]["status"], "indeterminate")

    def test_scale_rotation_and_withheld_landmarks(self):
        before = dict(center=[0, 0], tip=[1, 0], leaf=[0, 1], cropped=[3, 2])
        after = dict(center=[5, 5], tip=[5, 7], leaf=[3, 5])
        opts = dict(anchors=["center", "tip"], comparable=True, reflect=False)
        direct = s.landmark_residuals(before, after, **opts)
        self.assertEqual(direct["unmatched_before"], ["cropped"])
        self.assertEqual(direct["transform"]["scale"], 2)
        self.assertEqual(direct["transform"]["rotation_degrees"], 90)
        self.assertEqual(direct["withheld"]["leaf"]["residual"], 0)
        reversed_fit = s.landmark_residuals(before, after, **dict(opts, reflect=True))
        self.assertEqual(reversed_fit["withheld"]["leaf"]["residual"], 4)
        unknown = s.landmark_residuals(before, after, **dict(opts, comparable=False))
        self.assertIsNone(unknown["transform"])
        with self.assertRaises(ValueError):
            s.landmark_residuals(before, after, **dict(opts, anchors=["center", "center"]))

    def test_hard_identity_constraints_and_unresolved_alternatives(self):
        ids = list("abcdef")
        diffs = [list(pair) for pair in ("ab", "bc", "cd", "de", "ea")]
        result = s.design_bounds(ids, same=[["a", "f"]], different=diffs)
        self.assertEqual((result["minimum"], result["maximum"]), (3, 5))
        for example in (result["minimum_example"], result["maximum_example"]):
            self.assertTrue(any({"a", "f"} <= set(group) for group in example))
            for pair in diffs:
                self.assertFalse(any(set(pair) <= set(group) for group in example))
        unknown = s.design_bounds(ids, same=[], different=[])
        self.assertEqual((unknown["minimum"], unknown["maximum"]), (1, 6))
        with self.assertRaises(ValueError):
            s.design_bounds(ids, same=[list("ab"), list("bc")], different=[list("ac")])


class CollectionTests(unittest.TestCase):
    def test_duplicate_design_appears_in_two_categories_and_three_looks(self):
        population = list("abcdef")
        base = dict(application_id="coat", event_id="E", appearance_id="a", artwork_id="dots",
                    category="garment", colorway="black", layout="staggered")
        rows = [base, base, dict(base, application_id="shoe", category="footwear"),
                dict(base, appearance_id="b", application_id="b1", colorway="gold"),
                dict(base, appearance_id="c", application_id="c1"),
                dict(base, appearance_id="d", application_id="d1", artwork_id="bird"),
                dict(base, appearance_id="e", application_id="e1", artwork_id="leaf"),
                dict(base, appearance_id="f", application_id="f1", artwork_id=None)]
        result = s.design_inventory("E", population, rows)
        self.assertEqual(result["applications"], 7)
        self.assertEqual(result["unresolved_applications"], ["f1"])
        self.assertEqual(result["design_look_pairs"], 5)
        self.assertAlmostEqual(result["resolved_diversity"]["concentration"], .44)
        self.assertEqual(result["resolved_diversity"]["richness"], 3)
        dots = result["designs"]["dots"]
        self.assertEqual((dots["applications"], dots["recurrence"]), (4, 3))
        self.assertEqual(dots["variants"]["category"], ["footwear", "garment"])
        self.assertEqual(dots["variants"]["colorway"], ["black", "gold"])
        repeat = s.design_inventory("E", population, rows[:-1]+[dict(rows[-1], artwork_id="bird")])
        self.assertAlmostEqual(repeat["resolved_diversity"]["concentration"], 14/36)
        other = s.design_inventory("E", population, rows[:-1]+[dict(rows[-1], artwork_id="new")])
        self.assertAlmostEqual(other["resolved_diversity"]["concentration"], 12/36)
        for bad in [dict(base, event_id="other"), dict(base, artwork_id="other")]:
            with self.assertRaises(ValueError):
                s.design_inventory("E", population, rows+[bad])

    def test_pattern_union_and_unknowns(self):
        population = list("abcdef")
        motifs = dict(a="present", b="absent", c="present", d="absent", e="not_applicable")
        grids = dict(a="present", b="present", c="absent", d="absent", e="not_applicable")
        result = s.pattern_prevalence(population, motifs, grids)
        self.assertEqual(result["structural"]["confirmed"], 2)
        self.assertEqual(result["motif"]["confirmed"], 2)
        union = result["inclusive"]
        self.assertEqual(union["confirmed"], 3)
        self.assertEqual((union["lower"], union["resolved"], union["upper"]), (.6, .75, .8))
        self.assertEqual(union["counts"]["not_examined"], 1)
        self.assertEqual(union["counts"]["not_applicable"], 1)

    def test_boundary_populations_and_evidence_basis(self):
        report = s.prevalence(["a", "b"], {"a": "conflicting"}, unit="component", basis="source")
        self.assertIsNone(report["resolved"])
        self.assertEqual(report["upper"], 1)
        self.assertEqual(report["counts"]["conflicting"], 1)
        empty = s.prevalence([], {}, unit="component", basis="specimen")
        self.assertIsNone(empty["resolution"])
        with self.assertRaises(ValueError):
            s.prevalence(["a"], {"b": "absent"}, unit="component", basis="source")
        self.assertEqual(s.change_bounds([.2, .3], [.45, .55])["direction"], "increase")
        self.assertEqual(s.change_bounds([.2, .3], [.25, .4])["direction"], "unresolved")

    def test_reconciled_order_and_gap(self):
        ordered = [dict(appearance_id=k, source_positions={"a": i+1, "b": 4-i})
                   for i, k in enumerate("abcd")]
        states = dict(a="present", c="present", d="absent")
        result = s.sequence(ordered, states, reconciled=True)
        self.assertEqual(result["supported_runs"], [["a"], ["c"]])
        self.assertEqual(len(result["observed_transitions"]), 1)
        self.assertEqual(result["unresolved_adjacencies"], 2)
        self.assertEqual(result["rows"][-1]["normalized"], 1)
        self.assertEqual(result["rows"][1]["source_positions"], {"a": 2, "b": 3})
        self.assertIsNone(s.sequence(ordered[:1], {}, reconciled=True)["rows"][0]["normalized"])
        with self.assertRaises(ValueError):
            s.sequence(ordered, states, reconciled=False)
        with self.assertRaises(ValueError):
            s.sequence(ordered+[ordered[0]], states, reconciled=True)

    def test_audit_abstentions_misses_and_unresolved_references(self):
        ref = dict(a="present", b="present", c="absent", d="indeterminate")
        proposed = dict(a="present", c="present", d="absent")
        out = s.audit(list("abcd"), ref, proposed, task="recognizable motif")
        self.assertEqual(out["recall"], .5)
        self.assertEqual(out["precision"], .5)
        self.assertEqual(out["resolution"], 2/3)
        self.assertEqual(out["conditional_error"], .5)
        self.assertEqual(out["abstained_on_resolved"], 1)
        self.assertEqual(out["answered_without_resolved_reference"], 1)
        self.assertIsNone(out["signed_prevalence_error"])
        complete = s.audit(list("abcd"), ref, dict(proposed, b="present"), task="motif")
        self.assertEqual(complete["signed_prevalence_error"], 1/3)
