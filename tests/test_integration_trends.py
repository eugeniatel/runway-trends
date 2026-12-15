"""D35–46 and D63–68. Histories across synthetic shows on a single work file."""

from copy import deepcopy
import json
import unittest

from runway_core import trends
from runway_core.trends.contract import contrast, describe
from .phase9_fixture import HistoryFixture
from .phase9_panel import panel, report


class Bounds(unittest.TestCase):
    def test_distinct_scenario_bounds_can_round_to_the_same_percentage(self):
        first, last = panel({"A": ["0", "1"]})["cells"]["A"].values()
        n = 2 ** 54
        last["reports"]["other"] = dict(counts=dict(present=n - 1, eligible=n, unresolved=0))
        change = contrast(first, last)
        self.assertEqual(change["direction"], "higher")
        self.assertIsNone(change["difference_pp"])

    def test_positive_witness_is_distinct_from_rate_and_complete_classification(self):
        first, second, third, fourth = panel({"A": ["1?", "100", "-?", None]})["cells"]["A"].values()
        self.assertEqual(describe(first)["presence"], "present")
        self.assertEqual(describe(first)["bounds_pct"], [50, 100])
        self.assertEqual(contrast(first, second)["direction"], "lower")
        self.assertEqual(describe(third)["presence"], "unresolved")
        self.assertEqual(describe(fourth)["presence"], "withheld")
        self.assertIsNone(contrast(first, fourth)["bounds_pp"])
        self.assertIsNone(contrast(dict(first, status="blocked"), second)["bounds_pp"])

    def test_unavailable_alternative_and_crossing_zero(self):
        a, b = panel({"A": ["00", "10"]})["cells"]["A"].values()
        a["reports"]["different"] = report("11")
        self.assertEqual(describe(a)["presence"], "unresolved")
        self.assertEqual(contrast(a, b), dict(bounds_pp=[-50, 50], difference_pp=None,
                                               direction="unresolved"))
        b["reports"]["empty"] = report("xx")
        self.assertEqual(describe(b)["presence"], "withheld")
        self.assertEqual(contrast(a, b)["direction"], "withheld")


class HistoricalAnalysis(HistoryFixture):
    def plan(self, histories, *, metadata=None):
        """A string codes skirt. A mapping can supply different questions per event."""
        years = list(range(2023, 2023 + len(next(iter(histories.values())))))
        events, gaps, questions = {}, [], {}
        for house, sequence in histories.items():
            for year, entry in zip(years, sequence):
                if entry is None:
                    gaps.append(dict(house=house, year=year, reason="No synthetic evidence"))
                    continue
                traits = {"skirt": entry} if isinstance(entry, str) else entry
                data = self.show(house, year, traits, **(metadata or {}).get((house, year), {}))
                eid = data["event_id"]
                events[eid] = dict(measurements={})
                for name, q in data["questions"].items():
                    alias = f"{name}-{year}"
                    events[eid]["measurements"][alias] = q["pin"]
                    questions.setdefault(name, dict(aliases={}))["aliases"][eid] = alias
        return dict(houses=list(histories), years=years, season="PF", line="RTW", positioning="women",
                    selection="Every synthetic year for the selected houses", events=events,
                    gaps=gaps, questions=questions)

    def test_emerging_returning_isolated_and_persistent_in_one_search(self):
        plan = self.plan({"H": [
            {"skirt": "00", "coat": "10", "cape": "00", "hood": "11"},
            {"skirt": "10", "coat": "00", "cape": "01", "hood": "10"},
            {"skirt": "11", "coat": "10", "cape": "00", "hood": "01"}]})
        plan["prior_searches"] = [dict(houses=["H"], years=[2021, 2022], questions=["dress"],
                                       reason="Different earlier exploratory window")]
        original = deepcopy(plan)
        draft = trends.analyze(self.c, plan)
        self.assertEqual(plan, original)
        self.assertEqual(draft["search"]["questions"], ["cape", "coat", "hood", "skirt"])
        self.assertEqual(draft["search"]["prior_searches"], plan["prior_searches"])
        self.assertEqual(draft["search"]["mode"], "exploratory")
        expected = dict(skirt="emerging_candidate", coat="returning", cape="isolated", hood="persistent")
        for name, result in draft["results"].items():
            house = result["history"]["houses"]["H"]
            self.assertEqual(house["pattern"], expected[name])
            self.assertEqual(result["spread"]["assessment"], "insufficient")
            self.assertTrue(result["findings"]["findings"])
        self.assertEqual(draft["results"]["hood"]["distinctiveness"]["H"]["assessment"], "insufficient")
        self.assertEqual(draft, trends.recheck(self.c, json.loads(json.dumps(draft))))

    def test_gap_does_not_become_a_return_or_a_zero(self):
        plan = self.plan({"A": ["10", None, "11"], "B": ["00", "00", "00"]})
        answer = trends.analyze(self.c, plan)["results"]["skirt"]
        a = answer["history"]["houses"]["A"]
        self.assertEqual(a["pattern"], "unresolved")
        self.assertFalse(a["returns"])
        self.assertEqual([s["direction"] for s in a["steps"]], ["withheld", "withheld"])
        self.assertEqual(answer["spread"]["periods"][1]["unavailable"], ["A"])
        self.assertEqual(answer["spread"]["periods"][1]["absent"], ["B"])
        self.assertNotEqual(answer["spread"]["assessment"], "broadening_candidate")

    def test_missing_measurement_preserves_other_questions_for_this_season(self):
        plan = self.plan({"A": [{"skirt": "10", "coat": "00"}, {"skirt": "00"},
                                {"skirt": "10", "coat": "11"}]})
        with self.assertRaises(ValueError):
            trends.analyze(self.c, plan)
        plan["questions"]["coat"]["unmeasured"] = {"A-2024": "No usable coat measurement"}
        results = trends.analyze(self.c, plan)["results"]
        self.assertEqual(results["skirt"]["history"]["houses"]["A"]["pattern"], "returning")
        self.assertEqual(results["coat"]["history"]["houses"]["A"]["pattern"], "unresolved")
        self.assertEqual(results["coat"]["panel"]["cells"]["A"]["2024"]["status"], "missing")

    def test_shared_persistence_does_not_establish_house_specificity(self):
        plan = self.plan({house: ["10", "10", "10"] for house in ("A", "B", "C")})
        answer = trends.analyze(self.c, plan)["results"]["skirt"]
        self.assertEqual(answer["spread"]["assessment"], "unchanged")
        for house, profile in answer["distinctiveness"].items():
            self.assertEqual(profile["assessment"], "not_consistently_higher")
            peers = profile["house_minus_peer_pp"]
            self.assertEqual(set(peers), {"A", "B", "C"} - {house})
            self.assertTrue(all(delta["difference_pp"] == 0 for p in peers.values() for delta in p.values()))
        self.assertEqual(len(answer["distinctiveness"]), 3)

    def test_named_peers_differ_at_every_measurement(self):
        plan = self.plan({"A": ["11"] * 3, "B": ["10"] * 3, "C": ["10"] * 3})
        answer = trends.analyze(self.c, plan)["results"]["skirt"]
        profile = answer["distinctiveness"]["A"]
        self.assertEqual(profile["assessment"], "consistently_higher_in_panel")
        self.assertEqual(profile["house_minus_peer_pp"]["B"]["2024"]["difference_pp"], 50)
        self.assertEqual(answer["spread"]["assessment"], "unchanged")

    def test_two_events_cannot_establish_a_historical_pattern(self):
        draft = trends.analyze(self.c, self.plan({"A": ["00", "11"]}))
        answer = draft["results"]["skirt"]
        self.assertEqual(answer["history"]["houses"]["A"]["pattern"], "insufficient")
        self.assertEqual(answer["spread"]["assessment"], "insufficient")
        self.assertEqual(answer["history"]["houses"]["A"]["steps"][0]["difference_pp"], 100)

    def test_pooling_masked_two_within_house_decreases(self):
        plan = self.plan({"A": ["1110", "1110", "1" * 10 + "0" * 6],
                          "B": ["1111" + "0" * 12, "1111" + "0" * 12, "0000"]})
        draft = trends.analyze(self.c, plan)
        answer = draft["results"]["skirt"]
        comparison = answer["spread"]["transitions"][-1]
        self.assertEqual(comparison["within_house_prevalence"]["lower"], ["A", "B"])
        self.assertEqual(comparison["losses"], ["B"])
        weight = comparison["matched_weighting"]
        self.assertEqual(weight["earlier"]["selected_counts"]["eligible"], 20)
        self.assertEqual(weight["later"]["selected_counts"]["eligible"], 20)
        self.assertEqual(weight["change"]["pooled_looks"]["difference_pp"], 15)
        self.assertEqual(weight["change"]["equal_house"]["difference_pp"], -18.75)
        self.assertNotEqual(answer["spread"]["assessment"], "broadening_candidate")
        overview = trends.overview(self.c, draft)
        self.assertEqual(overview["fingerprint"], draft["fingerprint"])
        review = overview["questions"]["skirt"]
        self.assertTrue(review["previous_weighting"]["different_directions"])
        self.assertEqual(review["latest_breadth"]["present"], ["A"])
        self.assertEqual(review["latest_breadth"]["lost"], ["B"])
        self.assertEqual(review["houses"]["A"]["latest"]["selected_counts"]["eligible"], 16)
        self.assertEqual(review["houses"]["A"]["previous_change"]["difference_pp"], -12.5)

    def test_single_year_overview_preserves_missing_comparisons(self):
        draft = trends.analyze(self.c, self.plan({"A": ["1?"], "B": [None]}))
        review = trends.overview(self.c, draft)["questions"]["skirt"]
        self.assertIsNone(review["previous_weighting"])
        self.assertIsNone(review["endpoint_weighting"])
        self.assertIsNone(review["houses"]["A"]["previous_change"])
        self.assertIsNone(review["houses"]["B"]["latest"]["selected_counts"])
        self.assertEqual(review["houses"]["B"]["unavailable_years"], [2023])
        self.assertEqual(review["houses"]["A"]["latest"]["bounds_pct"], [50, 100])
        draft["results"]["skirt"]["spread"]["assessment"] = "unchanged"
        with self.assertRaises(ValueError):
            trends.overview(self.c, draft)

    def test_multiple_houses_repeat_a_gain_but_a_last_year_spike_lacks_follow_up(self):
        series = [{"coat": "00", "skirt": "00"}, {"coat": "10", "skirt": "00"},
                  {"coat": "10", "skirt": "10"}]
        plan = self.plan({"A": series, "B": series, "C": [{"coat": "00", "skirt": "00"}] * 3})
        results = trends.analyze(self.c, plan)["results"]
        self.assertEqual(results["coat"]["spread"]["assessment"], "broadening_candidate")
        self.assertEqual(results["skirt"]["spread"]["assessment"], "insufficient")
        self.assertEqual(results["coat"]["spread"]["periods"][2]["continuing"], ["A", "B"])
        self.assertEqual(results["skirt"]["history"]["houses"]["B"]["pattern"], "isolated")

    def test_incomplete_gallery_keeps_observed_counts_outside_comparable_panel(self):
        plan = self.plan({"A": ["1100", "1100", "11"]},
                         metadata={("A", 2025): {"verified_total": 4}})
        result = trends.analyze(self.c, plan)["results"]["skirt"]
        cell = result["panel"]["cells"]["A"]["2025"]
        self.assertEqual((cell["registered"], cell["verified_total"]), (2, 4))
        self.assertEqual(cell["reports"]["fixed"]["counts"]["present"], 2)
        self.assertEqual(cell["status"], "blocked")
        self.assertIsNone(result["history"]["houses"]["A"]["steps"][-1]["bounds_pp"])
        self.assertEqual(result["spread"]["periods"][-1]["unavailable"], ["A"])

    def test_no_substitution_of_silent_match_or_different_collection_line(self):
        plan = self.plan({"A": [{"skirt": "10"}, {"coat": "10"}, {"skirt": "11"}]})
        plan["questions"]["skirt"]["aliases"].update(plan["questions"].pop("coat")["aliases"])
        result = trends.analyze(self.c, plan)["results"]["skirt"]
        self.assertEqual(result["panel"]["cells"]["A"]["2024"]["status"], "blocked")
        self.assertNotEqual(result["history"]["houses"]["A"]["pattern"], "persistent")
        with self.assertRaises(ValueError):
            trends.analyze(self.c, dict(plan, line="different line"))

    def test_reject_partial_search_malformed_plan_and_foreign_pins(self):
        plan = self.plan({"A": ["11", "10", "00"]})
        altered = deepcopy(plan)
        altered["events"]["A-2023"] = altered["events"]["A-2024"]
        for i, bad in enumerate([altered, dict(plan, search={"mode": "confirmed"}),
                dict(plan, prior_searches=[{"questions": []}]), dict(plan, gaps={}),
                dict(plan, questions={}), dict(plan, results={}), dict(plan, years=[2023, 2025])]):
            with self.subTest(case=i), self.assertRaises(ValueError):
                trends.analyze(self.c, bad)
            self.assertFalse(self.c.in_transaction)
        self.c.execute("BEGIN")
        with self.assertRaises(ValueError):
            trends.analyze(self.c, plan)
        self.assertTrue(self.c.in_transaction)
        self.c.rollback()
