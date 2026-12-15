"""Synthetic measurements on pre-traced surfaces only."""

import unittest

from runway_core import surfaces as s


class MaterialTests(unittest.TestCase):
    def setUp(self):
        self.shell = dict(component_id="shell", layer="outer", denominator="shell mass", basis="mass",
                          source_id="notes", date="2026-01-01", evidence="declared", complete=True,
                          exclusions=[], percentages={"wool": 80, "cotton": 20}, mass_g=300)
        self.lining = dict(self.shell, component_id="lining", layer="inner", denominator="lining mass",
                           percentages={"cotton": 100}, mass_g=100)

    def blend(self, *rows, disjoint=True):
        return s.composition(list(rows), components=["shell", "lining"], disjoint=disjoint, exhaustive=True)

    def test_mass_and_coverage(self):
        result = self.blend(self.shell, self.lining)
        self.assertEqual(result["mass_percent"], {"wool": 60, "cotton": 40})
        self.assertIsNone(self.blend(self.shell)["mass_percent"])
        self.assertIsNone(self.blend(self.shell, self.lining, disjoint=False)["mass_percent"])
        for update in [dict(mass_g=None), dict(evidence="specimen_test"), dict(exclusions=["trim"]),
                       dict(complete=False, percentages={"cotton": 60}), dict(basis="volume")]:
            result = self.blend(self.shell, {**self.lining, **update})
            self.assertIsNone(result["mass_percent"])
            self.assertTrue(result["limitations"])

    def test_reject_invalid_percentages_visual_and_duplicate(self):
        for update in [dict(percentages={"x": 101}), dict(percentages={"x": -1, "y": 101}),
                       dict(percentages={"x": 80}), dict(mass_g=0), dict(evidence="photograph"),
                       dict(component_id="shell"), dict(mass_g=True), dict(mass_g=float("nan"))]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.blend(self.shell, {**self.lining, **update})

    def test_one_operation_many_effects_and_unsupported_gloss(self):
        row = dict(application_id="panel", effect_id="flower", operation_id="op1",
                   substrate_id="base", operation="emboss", stage="finishing", evidence="matched_record",
                   reference="synthetic line 2")
        relief = dict(row, effect_id="relief")
        same = dict(row, application_id="band", effect_id="bud")
        gloss = dict(application_id="band", effect_id="gloss", operation_id=None)
        result = s.operations([row, relief, row, same, gloss])
        self.assertEqual([result[k] for k in ("operation_count", "applications", "effects")], [1, 2, 4])
        self.assertEqual(len(result["operations"]["op1"]["links"]), 3)
        for invalid in [dict(row, operation="print"), dict(row, evidence="gloss")]:
            with self.assertRaises(ValueError):
                s.operations([row, invalid])

    def test_movement_and_tracking_break(self):
        before = dict(time=0, visible=True, edge=12, anchor=10, reference=10, length=8, scale=4, field_share=.4)
        after = dict(time=2, visible=True, edge=24, anchor=14, reference=20, length=10, scale=6, field_share=.2)
        opts = dict(continuous=True, comparable=True, same_landmarks=True, unfolding_excluded=True)
        out = s.motion([before, after], **opts)
        self.assertAlmostEqual(out["excursion"], .3)
        self.assertEqual((out["apparent_extension"], out["scale_ratio"], out["exposure_range"]), (.25, 1.5, .2))
        self.assertIsNone(s.motion([before, dict(visible=False, time=1), after], **opts)["excursion"])
        for key in opts:
            out = s.motion([before, after], **{**opts, key: False})
            self.assertIsNone(out["apparent_extension"])
        for bad in [dict(after, reference=0), dict(after, time=0), dict(after, visible=False)]:
            with self.assertRaises(ValueError):
                s.motion([before, bad], **opts)


class ProjectionTests(unittest.TestCase):
    def test_union_clipping_bounds_and_zero_domain(self):
        v = [[1, 1], [1, 0]]
        a, b = [[1, 0], [0, 1]], [[1, 1], [0, 0]]
        result = s.coverage(v, [a, b, a], possible=[[[0, 1], [1, 0]]])
        self.assertEqual(result, dict(confirmed=2, unresolved=1, total=3, lower=2/3, upper=1))
        self.assertIsNone(s.coverage([[0]], [], possible=[])["lower"])
        for mask in [[], [[]], [[2]], [[.5]], [[1], [1, 1]], [[None]]]:
            with self.assertRaises(ValueError):
                s.coverage(mask, [], possible=[])
        with self.assertRaises(ValueError):
            s.coverage(v, [a[0:1]], possible=[])

    def test_lattice_continuous_overlay_and_underlying_contributors(self):
        full = [[1]*4]
        empty = [[0]*4]
        data = dict(footprint=full, occupied=[[1, 0, 1, 0]], openings=[[0, 1, 0, 0]],
                    nearest=[[1, 0, 1, 0]], underlying=[[0, 1, 0, 0]],
                    nearest_unknown=[[0, 0, 0, 1]], underlying_unknown=[[0, 0, 0, 1]])
        area = s.material_coverage(full, **data)
        self.assertEqual(area["footprint"]["lower"], 1)
        self.assertEqual(area["open_fraction"]["lower"], .25)
        self.assertEqual(area["open_fraction"]["upper"], .5)
        self.assertEqual(area["strand_fraction"]["upper"], .75)
        self.assertEqual(area["overlapping_contributions"], 0)
        transparent = s.material_coverage(full, footprint=full, occupied=full, nearest=full, openings=empty,
                                          underlying=full, nearest_unknown=empty, underlying_unknown=empty)
        self.assertEqual(transparent["overlapping_contributions"], 4)
        self.assertEqual(transparent["nearest"]["lower"]+transparent["underlying"]["lower"], 2)
        for changes in [dict(openings=full), dict(nearest=full), dict(footprint=empty)]:
            with self.assertRaises(ValueError):
                s.material_coverage(full, **{**data, **changes})

    def test_field_marks_and_ground(self):
        v, f = [[1]*6], [[1, 1, 1, 1, 0, 0]]
        a, b = [[1, 1, 0, 0, 0, 0]], [[0, 1, 0, 0, 0, 1]]
        g, u = [[0, 0, 1, 0, 0, 0]], [[0, 0, 0, 1, 0, 0]]
        result = s.pattern_coverage(v, fields=[f], marks=[a, b], ground=g, unresolved=u, regions={"top": a})
        self.assertEqual(result["field"]["lower"], 4/6)
        self.assertEqual(result["marks"]["lower"], 3/6)
        self.assertEqual(result["marks"]["upper"], 4/6)
        self.assertEqual(result["occupancy"]["lower"], .5)
        self.assertEqual(result["ground"]["lower"], .25)
        self.assertEqual(result["regions"]["top"]["share_of_confirmed_marks"], 2/3)
        self.assertEqual(result["regions"]["top"]["field"]["lower"], 1)
        with self.assertRaises(ValueError):
            s.pattern_coverage(v, fields=[f], marks=[a], ground=a, unresolved=u)

    def test_symmetric_field_no_resolved_ground(self):
        v, z = [[1, 1]], [[0, 0]]
        result = s.pattern_coverage(v, fields=[v], marks=[], ground=z, unresolved=z)
        self.assertEqual(result["field"]["lower"], 1)
        self.assertEqual(result["occupancy"]["upper"], 1)
        self.assertEqual(result["unresolved_share"], 1)
        blank = s.pattern_coverage(v, fields=[], marks=[], ground=z, unresolved=z)
        self.assertIsNone(blank["ground"]["lower"])
        ambiguous = s.pattern_coverage(v, fields=[], marks=[], ground=z, unresolved=v, possible_fields=[v])
        self.assertEqual(ambiguous["field"]["upper"], 1)
        self.assertIsNone(ambiguous["occupancy"]["upper"])

    def test_changing_owner_recomputes_both_counts(self):
        small = dict(domain=[[1, 0, 0, 0]], confirmed=[[[1, 0, 0, 0]]], possible=[])
        large = dict(domain=[[1, 1, 1, 1]], confirmed=[[[1, 0, 0, 1]]], possible=[])
        zero = dict(domain=[[0, 0, 0, 0]], confirmed=[], possible=[])
        scenarios = s.coverage_scenarios(dict(small=small, large=large, hidden=zero))
        self.assertEqual(scenarios["undefined"], ["hidden"])
        self.assertEqual((scenarios["lower"], scenarios["upper"]), (.5, 1))

    def test_equal_look_is_not_pooled_area(self):
        def entry(key, n, p):
            return dict(event_id="E", appearance_id=key, protocol="full front", state_id="walk",
                        view_id=key+"-1", comparable=True,
                        coverage=s.coverage([[1]*n], [[[1]*p+[0]*(n-p)]], possible=[]))
        a, b, c = entry("a", 10, 10), entry("b", 90, 0), entry("c", 2, 1)

        def aggregate(rows):
            return s.aggregate_coverage(["a", "b", "c", "d"], rows, event_id="E", protocol="full front")
        result = aggregate([a, b, dict(c, protocol="detail")])
        self.assertEqual(result["equal_look"], [.5, .5])
        self.assertEqual(result["pooled"]["lower"], .1)
        self.assertEqual(result["eligible_sensitivity"], [.25, .75])
        self.assertEqual(result["skipped"], {"c": "incomparable", "d": "missing"})
        self.assertEqual(aggregate([])["equal_look"], [None, None])
        for rows in [[a, dict(a, view_id="duplicate")], [dict(a, event_id="other")]]:
            with self.assertRaises(ValueError):
                aggregate(rows)

    def test_boundary_bias_and_missed_small_feature(self):
        all_pixels = [[1]*50]
        detail = [[1]+[0]*49]
        garment = s.mask_audit(all_pixels, all_pixels, [[0]+[1]*49])
        narrow = s.mask_audit(all_pixels, detail, [[0]*50])
        self.assertEqual(garment["iou"], .98)
        self.assertEqual(narrow["recall"], 0)
        self.assertIsNone(narrow["precision"])
        self.assertEqual(narrow["signed_error_pp"], -2)
