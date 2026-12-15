"""Cross-module safeguards for private, unreviewed gallery drafts."""

from copy import deepcopy
from itertools import product
import unittest
from unittest.mock import patch

from runway_core.gallery import analyze, evaluation, inputs, recheck
from runway_core.gallery.overview import _omit_third
from tests.test_integration_gallery_inputs import example


class Integration(unittest.TestCase):
    def test_generic_locations_never_count_as_shared_evidence(self):
        raw = example()
        rows = raw["galleries"][0]["rows"]
        for row in rows:
            row.update(tests={"edge": "1", "band": "1"}, conflicts=[],
                       regions={"edge": ["whole"], "band": ["whole", "unspecified"]})
        rows[1]["regions"]["edge"] = ["hem"]
        plan = dict(pairs=[["edge", "band"]], families={"close": {"first": [[1, 2]]}})
        draft = analyze(raw, plan)
        result = draft["results"]
        group = result["families"]["galleries"][0]["supplied_scenarios"]["close"]["groups"][0]
        self.assertTrue(group["common_core_screen"])
        self.assertEqual(group["shared_regions"], {})
        pair = result["relationships"]["galleries"][0]["pairs"][0]
        self.assertEqual(pair["regional"]["missing_locations"], [1, 2])
        self.assertEqual(draft["overview"]["galleries"]["first"]["coverage"]["with_regions"], 1)

    def test_single_position_and_empty_plan(self):
        packet = example()
        gallery = packet["galleries"][0]
        gallery["rows"] = [dict(gallery["rows"][1], number=1)]
        draft = analyze(packet, {})
        summary = draft["overview"]["galleries"]["first"]
        self.assertEqual(summary["pairs"], [])
        self.assertEqual(summary["coverage"]["positions"], 1)
        for item in summary["features"]:
            self.assertEqual(item["all"]["bounds"], [0, 1])
            self.assertEqual(item["subset"]["n"], 0)
            self.assertIsNone(item["omit_any_third"])
        self.assertEqual(draft["overview"]["ranked"]["differences"], [])
        self.assertEqual(draft["overview"]["trials"], 1)

    def test_both_directions_one_search_per_gallery(self):
        raw = example()
        raw["galleries"].append(dict(id="second", rows=[
            dict(number=1, lower="other", tests={"edge": "1", "band": "1"},
                 source="cap3", sha256="c" * 64)]))
        plan = dict(pairs=[["edge", "band"], ["band", "edge"]])
        original = deepcopy([raw, plan])
        draft = analyze(raw, plan)
        self.assertEqual(original, [raw, plan])
        summary = draft["overview"]
        self.assertEqual(summary["trials"], 2)
        self.assertEqual([x["features"] for x in summary["galleries"]["first"]["pairs"]], plan["pairs"])
        self.assertEqual(summary["galleries"]["second"]["pairs"][0]["all"]["bounds"], [1, 1])
        self.assertEqual(recheck(raw, plan, draft)["status"], "reproduced")

    def test_stale_reference_after_identity_or_definition_change(self):
        raw = dict(example(), definitions={"edge": "Visible edge", "band": "Visible band"})
        data, _ = inputs.normalize(raw)
        plan = inputs.normalize_plan({}, data)
        freeze = evaluation.analyze(data, plan)
        reference = dict(synthetic=True, freeze_sha256=freeze["sha256"],
                         rows=[dict(gallery="first", number=1, tests={"edge": "1", "band": "0"})])
        evaluation.compare(data, plan, reference)
        for field, replacement in (("source", "different"), ("sha256", "f" * 64), ("edge", "Hem edge")):
            changed = deepcopy(raw)
            section = changed["definitions"] if field == "edge" else changed["galleries"][0]["rows"][0]
            section[field] = replacement
            updated, _ = inputs.normalize(changed)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "freeze"):
                evaluation.compare(updated, plan, reference)

    def test_changed_plan_or_numeric_type_rejected(self):
        raw = example()
        draft = analyze(raw, {})
        with self.assertRaisesRegex(ValueError, "differs"):
            recheck(raw, {"limit": 1}, draft)
        draft["evidence"]["first"][0]["number"] = True
        with self.assertRaisesRegex(ValueError, "differs"):
            recheck(raw, {}, draft)

    def test_same_totals_wrong_positions_rejected(self):
        raw = example()
        corrupted = analyze(raw, {})["results"]["structure"]
        feature = corrupted["galleries"][0]["series"]["edge"]
        feature.update(supported_positions=[2], unresolved_positions=[1])
        with patch("runway_core.gallery.structure.analyze", return_value=corrupted):
            with self.assertRaisesRegex(ValueError, "Inconsistent positions in structure"):
                analyze(raw, {})

    def test_producer_mutation_rejected(self):
        def mutate(data, plan):
            data["galleries"][0]["rows"][0]["lower"] = "changed"
            return {"ok": True}

        with patch("runway_core.gallery.families.analyze", side_effect=mutate):
            with self.assertRaisesRegex(ValueError, "mutated"):
                analyze(example(), {})

    def test_all_contiguous_third_omissions(self):
        for n in range(2, 8):
            width = round(n / 3)
            for values in product("10?", repeat=n):
                result = _omit_third(values)
                remaining = [values[:i] + values[i + width:] for i in range(n - width + 1)]
                lows = [r.count("1") for r in remaining]
                highs = [len(r) - r.count("0") for r in remaining]
                self.assertEqual(result["bounds"], [min(lows), max(highs)])
                self.assertEqual(result["first_omitted_start"],
                                 [1 + lows.index(min(lows)), 1 + highs.index(max(highs))])
