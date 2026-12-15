"""Synthetic checks for breadth, membership, missed seasons and weighting."""

from copy import deepcopy
from fractions import Fraction
from itertools import product
import json
import unittest

from runway_core.trends import spread
from tests.phase9_panel import panel, report


def analyze(histories):
    return spread.analyze(panel(histories))


class Breadth(unittest.TestCase):
    def test_persistent_gains_at_multiple_houses(self):
        result = analyze({"H": ["00", "1?", "11", "10"],
                          "J": ["0", "0", "1", "1"],
                          "K": ["1", "1", "1", "1"]})
        self.assertEqual(result["assessment"], "broadening_candidate")
        self.assertEqual(result["balanced_houses"], ["H", "J", "K"])
        self.assertEqual([p["frame"]["bounds"] for p in result["periods"]],
                         [[1, 1], [2, 2], [3, 3], [3, 3]])
        self.assertEqual(result["periods"][0]["first_observed"], ["K"])
        self.assertEqual(result["periods"][0]["newly_observed"], [])
        self.assertEqual(result["periods"][1]["newly_observed"], ["H"])
        self.assertEqual(result["periods"][2]["continuing"], ["H", "K"])
        self.assertEqual(result["endpoints"]["gains"], ["H", "J"])
        self.assertEqual(result["endpoints"]["matched_change"]["difference"], 2)
        self.assertEqual(result["transitions"][0]["gain_among_resolved"],
                         dict(count=1, opportunities=2, pct=50))

    def test_repeated_absences_after_losses(self):
        result = analyze({"H": ["11", "00", "00"], "J": ["1", "0", "0"]})
        self.assertEqual(result["assessment"], "narrowing_candidate")
        self.assertEqual(result["periods"][1]["lost"], ["H", "J"])
        self.assertEqual(result["periods"][2]["lost"], [])
        step = result["transitions"][0]
        self.assertEqual(step["loss_among_resolved"]["pct"], 100)
        self.assertIsNone(step["gain_among_resolved"]["pct"])
        self.assertEqual(step["matched_change"]["bounds_pp"], [-100, -100])

    def test_one_house_or_one_year_supplies_no_spread_history(self):
        for data in ({"H": ["1", "0", "0"]}, {"H": ["1"], "J": ["1"]}):
            with self.subTest(data=data):
                self.assertEqual(analyze(data)["assessment"], "insufficient")
        self.assertIsNone(analyze({"H": ["1"], "J": ["0"]})["endpoints"])

    def test_no_candidate_from_two_years_or_a_final_year_alone(self):
        for a, b in ((["0", "1"], ["0", "1"]), (["0", "0", "1"], ["0", "0", "1"]),
                     (["0", "1", "1"], ["0", "0", "1"]), (["1", "0"], ["1", "0"])):
            with self.subTest(a=a, b=b):
                self.assertEqual(analyze({"H": a, "J": b})["assessment"], "insufficient")

    def test_one_exception_cannot_supply_corroboration(self):
        result = analyze({"H": ["0", "1" * 60, "1" * 80], "J": ["1", "1", "1"]})
        self.assertEqual(result["assessment"], "insufficient")
        self.assertIn("one house", result["reason"])
        self.assertEqual(result["endpoints"]["gains"], ["H"])

    def test_turnover_despite_constant_breadth(self):
        result = analyze({"H": ["1", "0", "0"], "J": ["0", "1", "1"]})
        self.assertEqual(result["assessment"], "mixed")
        first = result["transitions"][0]
        self.assertEqual(first["matched_change"]["direction"], "equal")
        self.assertEqual(first["losses"], ["H"])
        self.assertEqual(first["gains"], ["J"])

    def test_churn_despite_net_gain_and_repeated_gains(self):
        result = analyze({"H": ["1", "0", "0"], "J": ["0", "1", "1"],
                          "K": ["0", "1", "1"]})
        self.assertEqual(result["endpoints"]["frame_change"]["difference"], 1)
        self.assertEqual(result["assessment"], "mixed")

    def test_reversal_and_supported_return(self):
        result = analyze({"H": ["1", "0", "0", "1"], "J": ["0", "1", "0", "0"]})
        self.assertEqual(result["assessment"], "mixed")
        self.assertEqual(result["periods"][3]["returning"], ["H"])
        self.assertEqual(result["periods"][3]["newly_observed"], [])
        self.assertEqual(result["periods"][2]["lost"], ["J"])

    def test_an_unknown_between_sightings_is_not_an_interruption(self):
        data = {"H": ["1", None, "1"], "J": ["1", "?", "1"], "K": ["0", "-", "1"],
                "L": [None, "0", "1"]}
        result = analyze(data)
        last = result["periods"][-1]
        self.assertEqual(last["separated_sightings"], ["H", "J"])
        self.assertEqual(last["first_after_gap"], ["K", "L"])
        self.assertEqual(last["first_observed"], ["K", "L"])
        self.assertFalse(last["continuing"] or last["returning"] or last["newly_observed"])
        self.assertEqual(result["assessment"], "unresolved")
        self.assertEqual(result["transitions"][-1]["gains"], ["L"])
        self.assertEqual(result["endpoints"]["present_both"], ["H", "J"])

    def test_unlisted_year_cannot_create_an_adjacent_pair(self):
        data = panel({"H": ["1", "1", "1"], "J": ["0", "0", "1"]})
        skipped = data["years"].pop(1)
        for row in data["cells"].values():
            event = row.pop(str(skipped))["event_id"]
            del data["aliases"][event]
        result = spread.analyze(data)
        self.assertFalse(result["transitions"])
        self.assertFalse(result["endpoints"]["adjacent"])
        self.assertEqual(result["assessment"], "unresolved")
        self.assertEqual(result["periods"][-1]["separated_sightings"], ["H"])


class Coverage(unittest.TestCase):
    def test_changed_participation_and_balanced_subset(self):
        result = analyze({"H": ["0", None, None], "J": [None, "1", "1"],
                          "K": ["1", "1", "1"], "L": ["0", "1", None]})
        self.assertEqual(result["balanced_houses"], ["K"])
        self.assertEqual(result["assessment"], "unresolved")
        first = result["transitions"][0]
        self.assertEqual(first["entered_coverage"], ["J"])
        self.assertEqual(first["left_coverage"], ["H"])
        self.assertEqual(first["matched"], ["K", "L"])
        self.assertEqual(first["gains"], ["L"])
        self.assertEqual(first["matched_change"]["bounds_pp"], [50, 50])
        self.assertEqual(first["balanced_change"]["bounds_pp"], [0, 0])
        self.assertEqual(first["frame_change"]["bounds"], [1, 3])
        self.assertEqual(result["endpoints"]["matched"], ["K"])
        self.assertEqual(result["periods"][1]["balanced"]["breadth"]["n"], 1)
        self.assertEqual(result["periods"][1]["measured"]["breadth"]["n"], 3)

    def test_distinguish_unavailable_and_measured_unknowns(self):
        data = panel({"H": ["?", "1"], "J": [None, "1"], "K": ["1", "0"],
                      "L": ["xx", "0"], "M": ["0-", "1"], "N": ["0", "0"]})
        blocked = data["cells"]["K"]["2023"]
        blocked.update(status="blocked", reasons=["Incomplete scope"])
        del blocked["reports"]
        result = spread.analyze(data)
        first = result["periods"][0]
        self.assertEqual(first["missing"], ["J"])
        self.assertEqual(first["blocked"], ["K"])
        self.assertEqual(first["withheld"], ["L"])
        self.assertEqual(first["unavailable"], ["J", "K", "L"])
        self.assertEqual(first["unresolved"], ["H", "M"])
        self.assertEqual(first["absent"], ["N"])
        self.assertEqual(first["frame"]["bounds"], [0, 5])
        self.assertEqual(first["measured"]["breadth"]["bounds"], [0, 2])
        self.assertEqual(result["balanced_houses"], ["H", "M", "N"])
        step = result["transitions"][0]
        self.assertEqual(step["resolved"], ["N"])
        self.assertEqual(step["unresolved"], ["H", "M"])
        self.assertEqual(step["gain_among_resolved"], dict(count=0, opportunities=1, pct=0))
        self.assertEqual(step["matched_change"]["direction"], "unresolved")
        self.assertEqual(step["matched_change"]["bounds"], [0, 2])
        self.assertEqual(step["matched_gain_bounds"], [0, 2])
        self.assertEqual(step["matched_loss_bounds"], [0, 0])
        self.assertEqual(step["resolved_change"]["difference"], 0)
        self.assertIsNone(step["matched_change"]["difference"])

    def test_no_comparable_population_gives_no_rate(self):
        result = analyze({"H": [None, "1"], "J": [None, "0"]})
        first = result["periods"][0]
        self.assertEqual(first["frame"]["bounds"], [0, 2])
        self.assertIsNone(first["frame"]["among_resolved_pct"])
        self.assertIsNone(first["measured"]["breadth"]["bounds_pct"])
        self.assertIsNone(first["measured"]["weighting"]["equal_house"])
        self.assertIsNone(first["balanced"]["weighting"]["pooled_looks"])
        step = result["transitions"][0]
        self.assertEqual(step["matched_change"]["direction"], "withheld")
        self.assertIsNone(step["matched_weighting"]["change"]["equal_house"]["bounds_pp"])
        self.assertIsNone(step["gain_among_resolved"]["pct"])
        self.assertIsNone(step["matched_gain_bounds"])
        self.assertFalse(step["gains"] or step["losses"])

    def test_transition_bounds_against_all_uncertain_assignments(self):
        histories = {"H": ["0", "1"], "J": ["1", "0"], "K": ["?", "?"],
                     "L": ["0", "-"], "M": ["1", "-"], "N": ["?", "0"], "O": ["?", "1"]}
        step = analyze(histories)["transitions"][0]
        gains, losses, net = [], [], []
        for choices in product("01", repeat=6):
            replacements = iter(choices)
            pairs = ["".join(next(replacements) if c in "?-" else c for c in marks)
                     for marks in histories.values()]
            gains.append(pairs.count("01"))
            losses.append(pairs.count("10"))
            net.append(gains[-1] - losses[-1])
        self.assertEqual(step["matched_gain_bounds"], [min(gains), max(gains)])
        self.assertEqual(step["matched_loss_bounds"], [min(losses), max(losses)])
        self.assertEqual(step["matched_change"]["bounds"], [min(net), max(net)])

    def test_alternative_empty_or_withheld_prevents_pooling_that_house(self):
        for other in (report("x"), dict(report("1"), withheld_reason="No estimate")):
            data = panel({"H": ["0", "1", "1"], "J": ["0", "1", "1"]})
            data["cells"]["H"]["2024"]["reports"]["other"] = other
            result = spread.analyze(data)
            self.assertEqual(result["periods"][1]["unavailable"], ["H"])
            self.assertEqual(result["balanced_houses"], ["J"])
            self.assertEqual(result["assessment"], "unresolved")
            self.assertEqual(result["transitions"][0]["gains"], ["J"])

    def test_eligibility_disagreement_preserves_unknown_presence(self):
        data = panel({"H": ["00", "01", "01"], "J": ["00", "01", "01"]})
        data["cells"]["H"]["2024"]["reports"]["exclude"] = report("0x")
        result = spread.analyze(data)
        middle = result["periods"][1]
        self.assertEqual(middle["unresolved"], ["H"])
        self.assertEqual(middle["frame"]["bounds"], [1, 2])
        self.assertEqual(middle["measured"]["weighting"]["equal_house"]["bounds_pct"], [25, 50])
        self.assertEqual(result["assessment"], "unresolved")
        step = result["transitions"][0]
        self.assertEqual(step["gains"], ["J"])
        self.assertEqual(step["matched_change"]["direction"], "higher")
        self.assertEqual(step["matched_change"]["bounds"], [1, 2])

    def test_refuse_duplicate_house_event_or_inconsistent_year(self):
        data = panel({"H": ["0", "1"], "J": ["1", "1"]})
        for target, field, invalid in ((data, "houses", ["H", "J", "H"]),
                                       (data["cells"]["J"]["2023"], "event_id", "H-2023"),
                                       (data["cells"]["J"]["2023"], "year", 2024)):
            before = target[field]
            target[field] = invalid
            with self.assertRaises(ValueError):
                spread.analyze(data)
            target[field] = before

    def test_json_replay_and_detachment(self):
        data = panel({"J": ["1", "0", "?"], "H": ["0", None, "1"]})
        original = deepcopy(data)
        result = spread.analyze(data)
        self.assertEqual(data, original)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(spread.analyze(json.loads(json.dumps(data, sort_keys=True))), result)
        result["houses"].append("X")
        result["periods"][0]["present"].clear()
        result["limitations"].append("Changed output")
        self.assertEqual(data, original)


class Weighting(unittest.TestCase):
    def test_changing_volume_reverses_the_pooled_direction(self):
        result = analyze({"H": ["1", "1111111110", "1111111110"], "J": ["0" * 10, "0", "0"]})
        self.assertEqual(result["assessment"], "unchanged")
        step = result["transitions"][0]
        self.assertEqual(step["matched_change"]["difference"], 0)
        changes = step["matched_weighting"]["change"]
        self.assertEqual(changes["equal_house"]["difference_pp"], -5)
        self.assertAlmostEqual(changes["pooled_looks"]["difference_pp"], 800 / 11)
        self.assertEqual(changes["pooled_looks"]["direction"], "higher")
        self.assertEqual(step["within_house_prevalence"]["lower"], ["H"])
        weights = [p["measured"]["weighting"]["selected_by_house"]["H"] for p in result["periods"]]
        self.assertEqual([w["eligible"] for w in weights], [1, 10, 10])
        self.assertEqual([w["equal_weight_pct"] for w in weights], [50, 50, 50])
        self.assertEqual([w["pooled_weight_pct"] for w in weights], [100 / 11, 1000 / 11, 1000 / 11])

    def test_opposite_movements_cancel_in_a_mean(self):
        result = analyze({"H": ["100", "111"], "J": ["111", "100"]})
        step = result["transitions"][0]
        self.assertEqual(step["within_house_prevalence"]["higher"], ["H"])
        self.assertEqual(step["within_house_prevalence"]["lower"], ["J"])
        self.assertEqual(step["matched_weighting"]["change"]["equal_house"]["direction"], "equal")
        self.assertEqual(step["present_both"], ["H", "J"])
        self.assertEqual(result["assessment"], "unchanged")

    def test_unexamined_retained_and_inapplicable_excluded(self):
        result = analyze({"H": ["1-x"], "J": ["0?0?"]})
        weights = result["periods"][0]["measured"]["weighting"]
        self.assertEqual(weights["selected_counts"], dict(present=1, absent=2, unresolved=3,
                         eligible=6, not_examined=1, not_applicable=1))
        self.assertEqual(weights["equal_house"]["bounds_pct"], [25, 75])
        self.assertEqual(weights["pooled_looks"]["bounds_pct"], [100 / 6, 400 / 6])

    def test_matched_denominators_exclude_coverage_arrivals(self):
        result = analyze({"H": ["1000", "1000"], "J": [None, "11111111"]})
        later = result["periods"][1]
        self.assertEqual(later["measured"]["weighting"]["pooled_looks"]["bounds_pct"], [75, 75])
        self.assertEqual(later["balanced"]["weighting"]["pooled_looks"]["bounds_pct"], [25, 25])
        matched = result["transitions"][0]["matched_weighting"]
        self.assertEqual(matched["later"]["selected_counts"]["eligible"], 4)
        self.assertEqual(matched["change"]["pooled_looks"]["difference_pp"], 0)
        self.assertEqual(result["assessment"], "unresolved")

    def test_weighted_scenarios_against_joint_enumeration(self):
        choices = {"H": ["10xxx", "10?00", "x0?xx"],
                   "J": ["111xx", "1110x", "1xx0-"],
                   "K": ["0xxxxx", "0?11xx", "0?1111"]}
        data = panel({h: [marks[0]] for h, marks in choices.items()})
        for h, options in choices.items():
            data["cells"][h]["2023"].update(scenario="0", reports={
                str(i): report(marks) for i, marks in enumerate(options)})
        weights = spread.analyze(data)["periods"][0]["measured"]["weighting"]
        pooled, equal = [], []
        for assignment in product(*choices.values()):
            for replacement in ("0", "1"):
                marks = [s.replace("x", "").replace("?", replacement).replace("-", replacement)
                         for s in assignment]
                total = "".join(marks)
                pooled.append(Fraction(total.count("1"), len(total)))
                equal.append(sum(Fraction(s.count("1"), len(s)) for s in marks) / len(marks))
        for name, rates in (("pooled_looks", pooled), ("equal_house", equal)):
            self.assertEqual(weights[name]["bounds_pct"], [float(100 * f(rates)) for f in (min, max)])
            self.assertEqual(weights[name]["selected_bounds_pct"], [float(100 * rates[0])] * 2)

    def test_touching_bounds_are_not_strict_increases(self):
        result = analyze({"H": ["?00", "100"], "J": ["0", "0"]})
        for change in result["transitions"][0]["matched_weighting"]["change"].values():
            self.assertEqual(change["bounds_pp"][0], 0)
            self.assertEqual(change["direction"], "unresolved")
            self.assertIsNone(change["difference_pp"])

    def test_no_look_pool_for_other_units_or_mixed_grains(self):
        data = panel({"H": ["1", "0"], "J": ["0", "1"]})
        for row in data["cells"].values():
            for cell in row.values():
                cell["unit"] = cell["reports"]["fixed"]["counts"]["unit"] = "side"
        result = spread.analyze(data)
        weights = result["periods"][0]["measured"]["weighting"]
        self.assertEqual(weights["unit"], "side")
        self.assertIsNone(weights["pooled_looks"])
        self.assertEqual(weights["equal_house"]["bounds_pct"], [50, 50])
        self.assertEqual(result["endpoints"]["matched_weighting"]["change"]["pooled_looks"]["direction"],
                         "withheld")
        cell = data["cells"]["H"]["2023"]
        cell["unit"] = cell["reports"]["fixed"]["counts"]["unit"] = "appearance"
        with self.assertRaises(ValueError):
            spread.analyze(data)
