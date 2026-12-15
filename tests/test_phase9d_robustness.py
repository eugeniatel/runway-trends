"""Synthetic historical challenges under all submitted eligibility alternatives."""

from copy import deepcopy
from fractions import Fraction
from itertools import product
import json
import unittest

from runway_core.trends import robustness
from tests.phase9_panel import panel, report


def flags(result, code):
    return [f for f in result["flags"] if f["code"] == code]


def house(marks):
    return robustness.analyze(panel({"H": marks}))["houses"]["H"]


class Baselines(unittest.TestCase):
    def test_window_reversal_and_each_prior(self):
        result = robustness.analyze(panel({"H": ["111", "000", "100"]}))
        readings = result["houses"]["H"]
        self.assertEqual([r["direction"] for r in readings["each_prior"]], ["lower", "higher"])
        full, recent = readings["windows"]
        self.assertEqual(full["baseline_years"], [2023, 2024])
        self.assertAlmostEqual(full["equal_show"]["difference_pp"], -100 / 6)
        self.assertAlmostEqual(recent["equal_show"]["difference_pp"], 100 / 3)
        self.assertTrue(flags(result, "baseline_change")[0]["material"])
        change = next(f for f in flags(result, "show_influence") if f["year"] == 2023)
        self.assertEqual(change["changes"]["equal_show"], ["lower", "higher"])

    def test_single_endpoint_is_not_replication(self):
        result = robustness.analyze(panel({"H": ["00", "00", "11"]}))
        self.assertEqual(flags(result, "single_show")[0]["year"], 2025)
        omit = result["houses"]["H"]["omit_show"][-1]
        self.assertEqual(omit["against_final"]["direction"], "withheld")
        self.assertEqual(omit["shortened_series"]["final_year"], 2024)
        self.assertEqual(omit["shortened_series"]["equal_show"]["direction"], "equal")
        self.assertEqual(flags(result, "show_influence")[0]["alternative_final_year"], 2024)

    def test_middle_outlier(self):
        result = robustness.analyze(panel({"H": ["0", "1", "0"]}))
        self.assertEqual(flags(result, "single_show")[0]["year"], 2024)
        drop = result["houses"]["H"]["omit_show"][1]
        self.assertEqual(drop["against_final"]["baseline_years"], [2023])
        self.assertEqual(drop["against_final"]["equal_show"]["difference_pp"], 0)

    def test_equal_show_versus_pooled_units(self):
        result = robustness.analyze(panel({"H": ["1111111110", "0", "110"]}))
        window = result["houses"]["H"]["windows"][0]
        self.assertEqual(window["equal_show"]["earlier_pct"], [45, 45])
        self.assertEqual(window["equal_show"]["direction"], "higher")
        self.assertAlmostEqual(window["pooled_units"]["earlier_pct"][0], 900 / 11)
        self.assertEqual(window["pooled_units"]["direction"], "lower")
        self.assertTrue(flags(result, "weighting_change"))

    def test_gap_does_not_disappear_in_windows_or_create_an_endpoint(self):
        result = robustness.analyze(panel({"H": ["00", None, "01", "11"]}))
        h = result["houses"]["H"]
        self.assertEqual(h["each_prior"][1]["direction"], "withheld")
        self.assertEqual(h["windows"][0]["unavailable_years"], [2024])
        self.assertIsNone(h["windows"][1]["pooled_units"]["bounds_pp"])
        self.assertEqual(h["available_prior"]["baseline_years"], [2023, 2025])
        self.assertEqual(h["available_prior"]["equal_show"]["difference_pp"], 75)
        self.assertEqual([r["year"] for r in h["omit_show"]], [2023, 2025, 2026])
        self.assertEqual(flags(result, "missing_season")[0]["year"], 2024)
        missing_last = house(["0", "1", None])
        self.assertEqual(missing_last["final_year"], 2025)
        self.assertIsNone(missing_last["available_prior"]["equal_show"]["bounds_pp"])

    def test_missing_penultimate_year_is_not_backfilled(self):
        h = house(["0", "0", "1", None, "1"])
        shorter = h["omit_show"][-1]["shortened_series"]
        self.assertEqual(shorter["final_year"], 2026)
        self.assertIsNone(shorter["pooled_units"]["bounds_pp"])

    def test_incomplete_blocked_show_never_votes(self):
        data = panel({"H": ["00", "11", "00"]})
        bad = data["cells"]["H"]["2024"]
        bad.update(verified_total=3, status="blocked", reasons=["One missing appearance"])
        del bad["reports"]
        result = robustness.analyze(data)
        self.assertTrue(flags(result, "incomplete_coverage")[0]["material"])
        self.assertTrue(flags(result, "blocked_season"))
        self.assertEqual(result["panel"]["participation"][1]["available"], [])
        cell = result["houses"]["H"]["cells"]["2024"]
        self.assertEqual(cell["presence"], "withheld")
        self.assertNotIn("scenarios", cell)

    def test_empty_groups_and_single_year(self):
        result = robustness.analyze(panel({"H": [None, "xx"], "J": ["xx", None]}))
        self.assertEqual(result["panel"]["balanced_houses"], [])
        self.assertEqual(result["houses"]["H"]["omit_show"], [])
        for k in ("available", "paired", "balanced"):
            stats = result["panel"]["each_prior"][0][k]
            self.assertEqual(stats["house_presence"]["direction"], "withheld")
            self.assertIsNone(stats["mean_prevalence"]["difference_pp"])
        self.assertTrue(flags(result, "short_history"))
        single = house(["0"])
        self.assertEqual(single["each_prior"], [])
        self.assertEqual(single["windows"], [])
        self.assertIsNone(single["available_prior"]["equal_show"]["bounds_pp"])

    def test_unknowns_touch_zero_and_strict_direction(self):
        history = house(["1?0", "0-0", "11?"])
        first, second = history["each_prior"]
        self.assertEqual(first["bounds_pp"], [0, 200 / 3])
        self.assertEqual(first["direction"], "unresolved")
        self.assertIsNone(first["difference_pp"])
        self.assertIsNone(first["offset_to_zero_pp"])
        self.assertEqual(second["direction"], "higher")
        self.assertEqual(second["offset_to_zero_pp"], -100 / 3)
        self.assertEqual(history["cells"]["2024"]["presence"], "unresolved")
        self.assertEqual(history["cells"]["2024"]["scenarios"]["fixed"]["counts"]["missing_ids"],
                         ["b"])

    def test_pooled_bounds_match_all_denominator_combinations(self):
        histories = [["1?00", "1xxx", "0x0x"], ["??00", "x?xx"], ["0010", "??xx"]]
        data = panel({"H": [group[0] for group in histories] + ["0011"]})
        for year, group in enumerate(histories, 2023):
            cell = data["cells"]["H"][str(year)]
            cell["reports"].update({str(i): report(s) for i, s in enumerate(group[1:])})
        trial = robustness.analyze(data)["houses"]["H"]["windows"][0]
        options = ["".join(choice) for choice in product(*histories)]
        low = min(Fraction(s.count("1"), len(s.replace("x", ""))) for s in options)
        high = max(Fraction(s.count("1") + s.count("?"), len(s.replace("x", ""))) for s in options)
        self.assertEqual(trial["pooled_units"]["earlier_pct"], [float(low*100), float(high*100)])
        self.assertEqual(trial["pooled_units"]["direction"], "unresolved")

    def test_withheld_or_empty_alternative_cannot_be_dropped(self):
        for extra in (report("xx"), dict(report("01"), withheld_reason="No defensible denominator")):
            data = panel({"H": ["00", "00", "11"]})
            data["cells"]["H"]["2024"]["reports"]["other"] = extra
            result = robustness.analyze(data)
            history = result["houses"]["H"]
            self.assertEqual(history["each_prior"][1]["direction"], "withheld")
            self.assertEqual(history["windows"][0]["pooled_units"]["direction"], "withheld")
            self.assertTrue(flags(result, "withheld_scenario"))


class HouseSensitivity(unittest.TestCase):
    def test_single_house_drives_breadth(self):
        result = robustness.analyze(panel({"H": ["0", "0", "1"], "J": ["1", "1", "1"]}))
        r = result["panel"]["each_prior"][0]
        self.assertEqual(r["paired"]["house_presence"]["difference_pp"], 50)
        self.assertEqual(r["omit_house"]["H"]["house_presence"]["difference_pp"], 0)
        self.assertEqual(r["omit_house"]["J"]["house_presence"]["difference_pp"], 100)
        self.assertEqual({f["omitted_house"] for f in flags(result, "house_influence")}, {"H"})

    def test_changed_participation_and_fixed_cohort(self):
        data = panel({"H": ["0", "0", "0"], "J": [None, "1", "1"], "K": ["0", None, "0"]})
        result = robustness.analyze(data)
        pair = result["panel"]["each_prior"][0]
        self.assertEqual(pair["available"]["house_presence"]["direction"], "higher")
        self.assertEqual(pair["paired"]["earlier_houses"], ["H", "K"])
        self.assertEqual(pair["paired"]["house_presence"]["direction"], "equal")
        self.assertEqual(pair["balanced"]["later_houses"], ["H"])
        self.assertTrue(flags(result, "participation_change")[0]["material"])
        self.assertTrue(flags(result, "composition_change"))

    def test_unknown_presence_and_mean_prevalence_differ(self):
        result = robustness.analyze(panel({"H": ["10", "10", "11"], "J": ["00", "00", "0?"]}))
        pair = result["panel"]["each_prior"][0]["paired"]
        self.assertEqual(pair["house_presence"]["bounds_pp"], [0, 50])
        self.assertEqual(pair["house_presence"]["direction"], "unresolved")
        self.assertEqual(pair["mean_prevalence"]["bounds_pp"], [25, 50])
        self.assertEqual(pair["mean_prevalence"]["direction"], "higher")

    def test_omitting_only_house_withholds(self):
        result = robustness.analyze(panel({"H": ["1", "0"]}))
        row = result["panel"]["each_prior"][0]["omit_house"]["H"]
        self.assertEqual(row["later_houses"], [])
        self.assertIsNone(row["mean_prevalence"]["bounds_pp"])
        self.assertIsNone(row["house_presence"]["difference_pp"])

    def test_no_unrequested_flags_from_expected_source_changes(self):
        data = panel({"H": ["01", "01", "01"], "J": ["11", "11", "11"]})
        for y, cell in data["cells"]["H"].items():
            cell["event"].update(name="show " + y, shown=y)
            cell["sources"][0].update(source_id="source" + y, recorded_on=y, published_on=y)
        result = robustness.analyze(data)
        self.assertFalse(flags(result, "source_change"))
        self.assertFalse(any(f["material"] for f in result["flags"]))

    def test_finite_deterministic_detached_result(self):
        data = panel({"H": ["0?", "00", "11"], "J": [None, "11", "1-"]})
        request = {"families": {"one": {"H-2025": ["a"]}}}
        original = deepcopy((data, request))
        result = robustness.analyze(data, request)
        self.assertEqual((data, request), original)
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(result, robustness.analyze(data, request))
        result["houses"]["H"]["cells"]["2023"]["scenarios"]["fixed"]["counts"].clear()
        self.assertEqual((data, request), original)

    def test_reject_duplicate_event_off_grid_and_incompatible_units(self):
        for key, value in (("year", 2024), ("house", "K"), ("event_id", "H-2024"),
                           ("unit", "garment")):
            data = panel({"H": ["1", "1", "1"]})
            data["cells"]["H"]["2023"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                robustness.analyze(data)
