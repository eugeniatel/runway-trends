"""D44/D64. Identically named eligibility choices remain local to each season."""

from copy import deepcopy

from runway_core import collection, trends
from . import test_integration_compare_scenarios as scenarios
from .phase9_fixture import HistoryFixture


class HistoricalEligibility(HistoryFixture):
    def event(self, event_id, traits):
        # Use the reviewed Phase 8 roster with look b disputed. HistoryFixture
        # registers the house and season before the measurement is frozen.
        spec = scenarios.EligibilityContrast.disputed_event(self, event_id, traits["skirt"], "skirt")
        return collection.build(self.c, **spec)

    def setUp(self):
        super().setUp()
        years = [2023, 2024, 2025]
        events = {}
        for year, marks in zip(years, ("1100", "11000", "1100")):
            data = self.show("A", year, {"skirt": marks})
            question = data["questions"]["skirt"]
            events[data["event_id"]] = dict(measurements={"skirt": question["pin"]},
                                             scenarios={"skirt": question["scenario"]})
        self.plan = dict(houses=["A"], years=years, season="PF", line="RTW", positioning="women",
                         selection="All three synthetic seasons", events=events, gaps=[],
                         questions={"skirt": dict(aliases={key: "skirt" for key in events})})

    def test_opposite_selected_turns_leave_both_steps_unresolved(self):
        # Including b everywhere gives a trough. Excluding b at the endpoints
        # gives a peak. Neither turn holds across the event-local choices.
        for choice, counts in (("include", [(2, 4), (2, 5), (2, 4)]),
                               ("exclude", [(1, 3), (2, 5), (1, 3)])):
            with self.subTest(endpoints=choice):
                plan = deepcopy(self.plan)
                for event in ("A-2023", "A-2025"):
                    plan["events"][event]["scenarios"]["skirt"] = choice
                draft = trends.analyze(self.c, plan)
                path = draft["results"]["skirt"]["history"]["houses"]["A"]
                selected = [p["selected"] for p in path["periods"]]
                self.assertEqual([(c["present"], c["eligible"]) for c in selected], counts)
                self.assertTrue(all(c["unresolved"] == 0 for c in selected))
                self.assertEqual(path["pattern"], "persistent")
                self.assertEqual(path["prevalence_path"], "unresolved")
                self.assertEqual(path["reversals"], [])
                first, second = path["steps"]
                for step, bounds in ((first, [-25, 20 / 3]), (second, [-20 / 3, 25])):
                    self.assertEqual(step["bounds_pp"], bounds)
                    self.assertEqual(step["direction"], "unresolved")
                    self.assertIsNone(step["difference_pp"])
                self.assertEqual(trends.recheck(self.c, draft), draft)

    def test_every_disputed_season_requires_its_own_selection(self):
        for event in self.plan["events"]:
            plan = deepcopy(self.plan)
            del plan["events"][event]["scenarios"]
            with self.subTest(event=event), self.assertRaisesRegex(ValueError, "scenario"):
                trends.analyze(self.c, plan)
