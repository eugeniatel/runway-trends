"""Synthetic histories for one question per panel, with all years kept in place."""

from copy import deepcopy
import json
import unittest

from runway_core.trends import history
from tests.phase9_fixture import HistoryFixture
from tests.phase9_panel import panel, report


def describe_house(marks):
    return history.analyze(panel({"H": marks}))["houses"]["H"]


class PresenceHistories(unittest.TestCase):
    def test_three_seasons(self):
        for bits, expected in {"000": "absent", "001": "isolated", "010": "isolated",
                               "011": "emerging_candidate", "100": "isolated",
                               "101": "returning", "110": "mixed", "111": "persistent"}.items():
            with self.subTest(bits=bits):
                h = describe_house(list(bits))
                self.assertEqual(h["pattern"], expected)
                self.assertEqual(h["years"], [2023, 2024, 2025])
                self.assertEqual([s["presence_transition"] for s in h["steps"]],
                                 [h["presence_path"][:2], h["presence_path"][1:]])

    def test_endpoints_alone(self):
        for bits in ("1", "11", "01", "00", "10"):
            h = describe_house(list(bits))
            self.assertEqual(h["pattern"], "insufficient")
            self.assertEqual(h["prevalence_path"], "insufficient")
            self.assertEqual(len(h["steps"]), len(bits)-1)
        self.assertEqual(describe_house(["0", "1"])["steps"][0]["difference_pp"], 100)

    def test_isolated_final_sighting_and_terminal_run(self):
        self.assertEqual(describe_house(["0", "0", "0", "111"])["pattern"], "isolated")
        h = describe_house(["0", "0", "11", "100"])
        self.assertEqual(h["pattern"], "emerging_candidate")
        self.assertEqual(h["steps"][-1]["direction"], "lower")
        self.assertEqual(h["prevalence_path"], "mixed")

    def test_multiple_returns_and_distinct_gaps(self):
        h = describe_house(list("11001011"))
        self.assertEqual(h["pattern"], "returning")
        self.assertEqual([(r["start"], r["end"], r["length"]) for r in h["runs"]],
                         [(2023, 2024, 2), (2027, 2027, 1), (2029, 2030, 2)])
        self.assertEqual([(r["open_left"], r["open_right"]) for r in h["runs"]],
                         [(True, False), (False, False), (False, True)])
        self.assertEqual([(g["earlier"], g["later"], g["absent_years"]) for g in h["returns"]],
                         [(2024, 2027, [2025, 2026]), (2027, 2029, [2028])])
        self.assertEqual(h["returns"][0]["longest_absence_limits"], [2, 2])
        self.assertFalse(h["separated_sightings"])

    def test_interrupted_appearance_keeps_completed_spells(self):
        h = describe_house(list("01100"))
        self.assertEqual(h["pattern"], "mixed")
        self.assertEqual(h["runs"], [dict(start=2024, end=2025, length=2,
                                         open_left=False, open_right=False)])
        h = describe_house(list("1010"))
        self.assertEqual(h["pattern"], "mixed")
        self.assertEqual(len(h["returns"]), 1)
        self.assertEqual(h["presence_path"][-1], "absent")

    def test_unexamined_indeterminate_and_missing_are_distinct(self):
        for mark, state in (("-", "unresolved"), ("?", "unresolved"), (None, "withheld")):
            with self.subTest(mark=mark):
                h = describe_house(["1", mark, "1"])
                self.assertEqual(h["pattern"], "unresolved")
                self.assertEqual(h["presence_path"], ["present", state, "present"])
                self.assertEqual([s["presence_transition"] for s in h["steps"]], [None, None])
                self.assertEqual([s["direction"] for s in h["steps"]], [state, state])
                self.assertEqual(h["baseline_changes"][-1]["direction"], "equal")
                self.assertEqual([r["length"] for r in h["runs"]], [1, 1])
                self.assertTrue(h["runs"][0]["open_right"] and h["runs"][1]["open_left"])
                self.assertFalse(h["returns"])
                gap, = h["separated_sightings"]
                self.assertEqual(gap["longest_absence_limits"], [0, 1])
                self.assertEqual(gap["unresolved_years"], [2024])
                middle = h["periods"][1]
                if mark is None:
                    self.assertEqual(middle["status"], "missing")
                    self.assertEqual(middle["reasons"], ["No coverage"])
                    self.assertIsNone(middle["selected"])
                else:
                    key = "not_examined" if mark == "-" else "indeterminate"
                    self.assertEqual(middle["selected"][key], 1)

    def test_unknown_does_not_hide_local_return_or_close_another_gap(self):
        h = describe_house(["1", "0", "1", "0", "0", None, "0", "1"])
        self.assertEqual(h["pattern"], "unresolved")
        self.assertEqual([g["absent_years"] for g in h["returns"]], [[2024]])
        gap, = h["separated_sightings"]
        self.assertEqual(gap["longest_absence_limits"], [2, 4])
        self.assertEqual(gap["absent_years"], [2026, 2027, 2029])
        self.assertEqual(gap["unresolved_years"], [2028])

    def test_unlisted_years_never_count_as_steps(self):
        data = panel({"H": ["1", "0", "1", "1"]})
        data["years"].remove(2025)
        data["cells"]["H"].pop("2025")
        data["aliases"].pop("H-2025")
        h = history.analyze(data)["houses"]["H"]
        self.assertEqual(h["pattern"], "unresolved")
        self.assertEqual([(s["earlier"], s["later"]) for s in h["steps"]], [(2023, 2024)])
        self.assertFalse(h["returns"])
        gap, = h["separated_sightings"]
        self.assertEqual(gap["unlisted_count"], 1)
        self.assertEqual(gap["longest_absence_limits"], [1, 2])
        self.assertEqual(h["baseline_changes"][-1]["later"], 2026)

    def test_blocked_year_cannot_supply_counts_with_or_without_reports(self):
        data = panel({"H": ["10", "00", "11"]})
        cell = data["cells"]["H"]["2024"]
        cell.update(status="blocked", reasons=["Incompatible evidence"])
        h = history.analyze(data)["houses"]["H"]
        self.assertEqual(h["pattern"], "unresolved")
        self.assertFalse(h["returns"])
        self.assertEqual(h["periods"][1]["reasons"], cell["reasons"])
        self.assertIsNone(h["periods"][1]["selected"])
        self.assertEqual([s["direction"] for s in h["steps"]], ["withheld", "withheld"])
        self.assertEqual(h["baseline_changes"][-1]["difference_pp"], 50)
        cell.pop("reports")
        self.assertEqual(h, history.analyze(data)["houses"]["H"])

    def test_no_baseline_substitution(self):
        h = describe_house([None, "0", "1", "1"])
        self.assertEqual(h["baseline_year"], 2023)
        self.assertTrue(all(s["direction"] == "withheld" for s in h["baseline_changes"]))
        self.assertEqual([s["direction"] for s in h["steps"]], ["withheld", "higher", "equal"])
        self.assertEqual(h["pattern"], "unresolved")


class Rates(unittest.TestCase):
    def test_unequal_sizes_constant_presence_declining_intensity(self):
        h = describe_house(["1", "110", "1000"])
        self.assertEqual(h["pattern"], "persistent")
        self.assertTrue(any("signature" in limit for limit in h["limitations"]))
        self.assertEqual(h["prevalence_path"], "decreasing")
        self.assertEqual([p["selected"]["eligible"] for p in h["periods"]], [1, 3, 4])
        self.assertEqual([s["direction"] for s in h["steps"]], ["lower", "lower"])
        self.assertAlmostEqual(h["steps"][0]["difference_pp"], -100/3)
        self.assertEqual(h["baseline_changes"][-1]["difference_pp"], -75)

    def test_plateau_and_reversals_despite_equal_endpoints(self):
        h = describe_house(["10", "11", "1", "100", "1100"])
        self.assertEqual(h["pattern"], "persistent")
        self.assertEqual(h["prevalence_path"], "mixed")
        self.assertEqual(h["baseline_changes"][-1]["difference_pp"], 0)
        self.assertEqual(h["plateaus"], [[2024, 2025]])
        self.assertEqual(h["reversals"], [
            dict(kind="peak", start=2023, end=2026, turn_start=2024, turn_end=2025),
            dict(kind="trough", start=2025, end=2027, turn_start=2026, turn_end=2026)])

    def test_equal_and_one_way_paths(self):
        for marks, path in [(["10", "1100", "01"], "equal"), (["0", "10", "1"], "increasing"),
                            (["1", "10", "10"], "nonincreasing"), (["0", "0", "1"], "nondecreasing")]:
            self.assertEqual(describe_house(marks)["prevalence_path"], path)

    def test_touching_zero_is_unresolved_in_either_direction(self):
        h = describe_house(["10", "1?", "10"])
        self.assertEqual(h["pattern"], "persistent")
        self.assertEqual(h["prevalence_path"], "unresolved")
        self.assertEqual([s["bounds_pp"] for s in h["steps"]], [[0, 50], [-50, 0]])
        self.assertEqual([s["direction"] for s in h["steps"]], ["unresolved", "unresolved"])
        self.assertTrue(all(s["difference_pp"] is None for s in h["steps"]))
        self.assertFalse(h["reversals"])

    def test_strict_bounds_with_no_point_estimate(self):
        h = describe_house(["100?", "111-", "100?"])
        self.assertEqual(h["pattern"], "persistent")
        self.assertEqual([s["direction"] for s in h["steps"]], ["higher", "lower"])
        self.assertEqual(h["steps"][0]["bounds_pp"], [25, 75])
        self.assertIsNone(h["steps"][0]["difference_pp"])
        self.assertEqual(h["reversals"][0]["kind"], "peak")

    def test_rate_bounds_cannot_resolve_a_presence_transition(self):
        h = describe_house(["1", "000?", "1"])
        self.assertEqual([s["direction"] for s in h["steps"]], ["lower", "higher"])
        self.assertTrue(all(s["presence_transition"] is None for s in h["steps"]))
        self.assertEqual(h["prevalence_path"], "unresolved")
        self.assertFalse(h["returns"] or h["reversals"])

    def test_unknown_or_missing_link_breaks_a_reversal(self):
        for middle in ("1?", None):
            h = describe_house(["100", "10", middle, "10", "100"])
            self.assertFalse(h["reversals"])
            self.assertEqual(h["prevalence_path"], "unresolved")

    def test_alternative_eligibility_reverses_selected_direction(self):
        data = panel({"H": ["10", "100", "10"]})
        cell = data["cells"]["H"]["2024"]
        cell["reports"]["restrict"] = report("1xx")
        h = history.analyze(data)["houses"]["H"]
        self.assertEqual(h["pattern"], "persistent")
        self.assertEqual(h["prevalence_path"], "unresolved")
        self.assertEqual(h["periods"][1]["selected"]["eligible"], 3)
        self.assertEqual(h["periods"][1]["alternatives"]["restrict"]["eligible"], 1)
        self.assertEqual(h["steps"][0]["direction"], "unresolved")
        self.assertAlmostEqual(h["steps"][0]["bounds_pp"][0], -100/6)
        self.assertEqual(h["steps"][0]["bounds_pp"][1], 50)
        cell["scenario"] = "restrict"
        other = history.analyze(data)["houses"]["H"]
        self.assertEqual(other["steps"], h["steps"])
        self.assertEqual(other["periods"][1]["selected"]["eligible"], 1)

    def test_alternative_disputes_presence(self):
        data = panel({"H": ["0", "10", "1"]})
        data["cells"]["H"]["2024"]["reports"]["exclude"] = report("x0")
        h = history.analyze(data)["houses"]["H"]
        self.assertEqual(h["pattern"], "unresolved")
        self.assertEqual(h["periods"][1]["bounds_pct"], [0, 50])
        self.assertEqual(h["presence_path"], ["absent", "unresolved", "present"])

    def test_empty_and_withheld_alternatives_suppress_estimate(self):
        for alt in (report("xx"), dict(report("00"), withheld_reason="Unreconciled")):
            data = panel({"H": ["1", "00", "1"]})
            data["cells"]["H"]["2024"]["reports"]["other"] = alt
            h = history.analyze(data)["houses"]["H"]
            self.assertIsNone(h["periods"][1]["bounds_pct"])
            self.assertEqual(h["presence_path"][1], "withheld")
            self.assertFalse(h["returns"])
            self.assertTrue(all(s["bounds_pp"] is None for s in h["steps"]))
        self.assertEqual(h["periods"][1]["alternatives"]["other"]["withheld_reason"], "Unreconciled")
        self.assertEqual(describe_house(["x", "x", "x"])["pattern"], "unresolved")


class Contract(unittest.TestCase):
    def test_independent_houses_json_roundtrip_no_aliasing(self):
        data = panel({"H": ["0", "1", "1"], "J": ["1", "0", "1"]})
        data["limitations"].append("Target years only")
        data["cells"]["H"]["2023"]["cautions"].append("Synthetic caution")
        before = deepcopy(data)
        result = history.analyze(data)
        self.assertEqual(data, before)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(history.analyze(json.loads(json.dumps(data, sort_keys=True))), result)
        self.assertIn("Target years only", result["limitations"])
        h, j = result["houses"]["H"], result["houses"]["J"]
        self.assertEqual(h["pattern"], "emerging_candidate")
        self.assertEqual(j["pattern"], "returning")
        self.assertEqual(j, history.analyze(panel({"J": ["1", "0", "1"]}))["houses"]["J"])
        h["periods"][0]["selected"].clear()
        h["periods"][0]["pin"].clear()
        h["periods"][0]["cautions"].clear()
        j["years"].clear()
        self.assertEqual(data, before)

    def test_mislabeled_or_missing_cells_fail_closed(self):
        for field, wrong in (("house", "J"), ("year", 2023)):
            data = panel({"H": ["1", "0", "1"]})
            data["cells"]["H"]["2024"][field] = wrong
            with self.assertRaises(ValueError):
                history.analyze(data)
        data["cells"]["H"].pop("2024")
        with self.assertRaises(ValueError):
            history.analyze(data)

    def test_invalid_year_sequence(self):
        for years in ([], [2024, 2023], [2023, 2023], [True]):
            with self.assertRaises(ValueError):
                history.analyze(dict(panel({"H": ["1", "0"]}), years=years))

    def test_no_foreign_event_or_nonfinite_rate(self):
        for key, value in (("house", "J"), ("season", "SS"), ("line", "Couture")):
            data = panel({"H": ["0", "1", "1"]})
            data["cells"]["H"]["2024"]["event"][key] = value
            with self.assertRaises(ValueError):
                history.analyze(data)
        data = panel({"H": ["0", "1", "1"]})
        data["cells"]["H"]["2024"]["reports"]["fixed"]["counts"]["minimum"] = float("nan")
        with self.assertRaises(ValueError):
            history.analyze(data)


class MeasuredHistory(HistoryFixture):
    def test_counts_and_pins_from_phase_six(self):
        marks = ["000", "1?0-", "11"]
        data = panel({"H": marks})
        for year, readings in zip(data["years"], marks):
            dataset = self.show("H", year, {"skirt": readings})
            q = dataset["questions"]["skirt"]
            cell = data["cells"]["H"][str(year)]
            cell.update(pin=q["pin"], scenario=q["scenario"], reports=q["payload"]["reports"],
                        event=dataset["event"], inputs=q["payload"]["inputs"])
        h = history.analyze(data)["houses"]["H"]
        self.assertEqual(h["pattern"], "emerging_candidate")
        p = h["periods"][1]
        self.assertEqual(p["event_id"], "H-2024")
        self.assertEqual(p["pin"], data["cells"]["H"]["2024"]["pin"])
        self.assertEqual(p["bounds_pct"], [25, 75])
        self.assertEqual(p["selected"]["not_examined"], 1)
        self.assertEqual(p["selected"]["indeterminate"], 1)
        self.assertEqual(p["selected"]["coverage"], .5)
        self.assertEqual(p["selected"]["resolved_share"], .5)
        self.assertEqual(h["prevalence_path"], "increasing")
