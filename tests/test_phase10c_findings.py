"""Check the rehearsal reports with independently assembled synthetic appearance rosters."""

from copy import deepcopy
import json

from runway_core import compare, synthesis, trends
from .phase9_fixture import HistoryFixture
from .rehearsal import findings


class RehearsalFindings(HistoryFixture):
    def panel(self, opening="11100", split="1100?"):
        pins = {}
        for house in ("A", "B"):
            for year in (2023, 2024, 2025):
                traits = dict(open="11000", split="10101")
                if (house, year) == ("A", 2025):
                    traits = dict(open=opening, split=split)
                data = self.show(house, year, traits)
                pins[data["event_id"]] = {k: q["pin"] for k, q in data["questions"].items()}
        return pins

    def test_replay_and_scope_of_a_correction_to_an_earlier_show(self):
        pins = self.panel()
        original, changes = deepcopy(pins), self.c.total_changes
        packets = json.loads(json.dumps(findings.analyze(self.c, pins), allow_nan=False))
        self.assertEqual(set(packets), {"collection", "pair", "history"})
        overview = trends.overview(self.c, packets["history"])
        self.assertEqual((pins, self.c.total_changes), (original, changes))
        self.assertFalse(self.c.in_transaction)
        before = findings.summary(packets)
        collection = before["collection"]
        self.assertEqual(collection["split"], dict(present=2, absent=2, unresolved=1, eligible=5,
            minimum=0.4, maximum=0.6, resolved_share=0.5, coverage=0.8))
        self.assertEqual(collection["overlap"]["looks"], ["a", "b"])
        self.assertEqual(collection["overlap"]["unresolved"], 0)
        self.assertEqual(collection["open_sequence"]["run_lengths"], [3])
        self.assertEqual(before["pair"]["open"]["difference_pp"], 20)
        self.assertEqual(before["pair"]["split"]["bounds_pp"], [-20, 0])
        self.assertIsNone(before["pair"]["split"]["difference_pp"])
        history = before["history"]["open"]
        self.assertEqual(history["houses"]["A"]["latest_change_pp"], [20, 20])
        self.assertEqual(history["panel"]["equal_house_change_pp"], [10, 10])
        self.assertEqual(history["panel"]["material_flags"], overview["questions"]["open"]["material_flags"])

        # All shows reuse the same local look IDs. Only the history uses this earlier show.
        self.revise("B-2024", "open", "b", "0")
        for check in (trends.recheck, trends.overview):
            with self.subTest(check=check.__name__), self.assertRaisesRegex(ValueError, "Stale measurement"):
                check(self.c, packets["history"])
        draft = packets["collection"]
        self.assertEqual(synthesis.verify(self.c, draft["context"], draft["request"]), draft)
        self.assertEqual(compare.recheck(self.c, packets["pair"]), packets["pair"])

    def test_different_denominator_and_unresolved_joint_case(self):
        packets = findings.analyze(self.c, self.panel(opening="0001", split="110?"))
        report = findings.summary(packets)
        overlap = report["collection"]["overlap"]
        self.assertEqual((overlap["present"], overlap["unresolved"], overlap["eligible"]), (0, 1, 4))
        self.assertEqual(report["collection"]["open_sequence"]["present_looks"], ["d"])
        self.assertEqual(report["pair"]["open"]["difference_pp"], -15)
        panel = report["history"]["open"]["panel"]
        self.assertEqual(panel["equal_house_change_pp"], [-7.5, -7.5])
        self.assertAlmostEqual(panel["pooled_looks_change_pp"][0], 100 * (3 / 9 - 4 / 10))
