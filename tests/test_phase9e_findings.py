"""Synthetic operator projections. No other producer or database is required."""

from copy import deepcopy
import json
import unittest

from runway_core.trends import findings
from runway_core.trends.contract import describe
from tests.phase9_panel import panel, report


def inputs(data, patterns=None, assessment="insufficient", flags=()):
    """Use only the producer contract, without deriving the proposed readings."""
    paths = {}
    for h in data["houses"]:
        paths[h] = dict(years=data["years"][:], pattern=(patterns or {}).get(h, "insufficient"),
                        limitations=[])
    periods = []
    for y in data["years"]:
        row = dict(year=y, present=[], absent=[], unresolved=[], unavailable=[])
        for h in data["houses"]:
            state = describe(data["cells"][h][str(y)])["presence"]
            row["unavailable" if state == "withheld" else state].append(h)
        periods.append(row)
    return (data, dict(houses=paths, limitations=[]),
            dict(periods=periods, assessment=assessment, limitations=[]),
            dict(flags=list(flags), limitations=[]))


def draft(*args, **kwargs):
    return findings.summarize(*inputs(*args, **kwargs))["findings"]


def flag(code, house=None, material=True, **values):
    return dict(code=code, house=house, material=material, reason="Synthetic challenge", **values)


class Findings(unittest.TestCase):
    def test_persistence_versus_falling_share_and_other_houses(self):
        data = panel({"H": ["111", "110", "1000"], "J": ["11", "10", "10"]})
        h, j, both = draft(data, dict(H="persistent", J="persistent"), "unchanged")
        self.assertEqual([r["house"] for r in (h, j, both)], ["H", "J", None])
        self.assertEqual([r["scope"] for r in (h, j, both)], ["house", "house", "panel"])
        self.assertEqual(h["status"], "descriptive")
        for term in ('"H"', '"skirt"', "2023", "H-2024", "3/3", "1/4", "lower",
                     "every measured season", "distinctiveness"):
            self.assertIn(term, h["statement"])
        self.assertIn("signature", h["independent_check"])
        self.assertIn("peers", h["independent_check"])
        self.assertEqual(both["periods"][2]["present"], ["H", "J"])
        self.assertEqual(both["changes"], [])
        self.assertIn("2/2", both["statement"])
        self.assertEqual(h["events"][2]["cases"]["absent"], [
            dict(unit_id=i, appearance_id=i) for i in "bcd"])
        self.assertEqual(h["events"][2]["cases"]["present"][0]["unit_id"], "a")
        self.assertIn(dict(role="sole_positive", year=2025, state="present", count=1,
                           event_id="H-2025", scenario="fixed", compared_with=None), h["exceptions"])
        for key, year, count in (("positive_at_lower_share", 2025, 1),
                                 ("negative_at_higher_share", 2024, 1)):
            self.assertTrue(any(r["role"] == key and r["year"] == year and r["count"] == count
                                for r in h["exceptions"]))
        self.assertEqual(both["periods"][2]["events"], {"H": "H-2025", "J": "J-2025"})

    def test_distinct_units_in_one_appearance_and_unrepresented_look(self):
        for unit in ("target", "physical_item"):
            data = panel({"H": ["10", "11"]})
            for cell in data["cells"]["H"].values():
                cell["unit"] = unit
                fixed = cell["reports"]["fixed"]
                fixed["counts"]["unit"] = unit
                fixed["members"][1]["appearance_id"] = "a"
            h, _ = draft(data, flags=[flag("roster_coverage", "H", False, year=2023, scenario="fixed")])
            self.assertIn("1/2", h["statement"])
            self.assertIn("items" if unit == "physical_item" else "targets", h["statement"])
            self.assertEqual(h["events"][0]["cases"]["absent"], [dict(appearance_id="a", unit_id="b")])
            self.assertEqual(h["events"][0]["registered"], 2)

    def test_return_and_countermovement_despite_equal_net_breadth(self):
        data = panel({"H": ["10", "00", "11"], "J": ["00", "11", "00"]})
        h, j, both = draft(data, dict(H="returning", J="isolated"), "mixed")
        self.assertIn("return after an observed absence", h["statement"])
        self.assertIn("negative seasons", h["independent_check"])
        self.assertIn("isolated to one season", j["statement"])
        self.assertEqual(len(both["changes"]), 4)
        self.assertEqual(both["changes"][0], dict(earlier=2023, later=2024, before="present",
                                                 after="absent", houses=["H"]))
        self.assertIn('from absent to present for "J"', both["statement"])
        self.assertEqual([p["bounds"] for p in both["periods"]], [[1, 1]] * 3)

    def test_candidates_and_continuing_exception(self):
        data = panel({"H": ["0", "1", "1"], "J": ["00", "01", "11"], "K": ["0", "0", "0"]})
        h, j, k, both = draft(data, dict(H="emerging_candidate", J="emerging_candidate",
                                        K="absent"), "broadening_candidate")
        for row in (h, j, both):
            self.assertEqual(row["status"], "exploratory")
            self.assertTrue(row["alternative"] and row["independent_check"])
        self.assertIn("possible emergence", h["statement"])
        self.assertIn("earlier comparable collections", h["independent_check"])
        self.assertEqual(k["status"], "descriptive")
        self.assertIn("negative", k["statement"])
        self.assertIn("possible broadening", both["statement"])
        self.assertEqual(both["periods"][2]["absent"], ["K"])
        self.assertIn("2/3", both["statement"])

    def test_narrowing_does_not_require_a_lower_share_at_every_house(self):
        data = panel({"H": ["1", "0", "0"], "J": ["1", "0", "0"], "K": ["01", "11", "11"]})
        h, j, k, both = draft(data, dict(H="isolated", J="isolated", K="persistent"),
                              "narrowing_candidate")
        self.assertIn("possible narrowing", both["statement"])
        self.assertIn("higher", k["statement"])
        self.assertEqual(both["periods"][-1]["present"], ["K"])

    def test_gaps_are_not_absences_or_returns(self):
        data = panel({"H": ["10", None, "11"], "J": ["0", "?", "0"]})
        h, j, both = draft(data, dict(H="unresolved", J="unresolved"), "unresolved")
        self.assertEqual(h["status"], "inconclusive")
        self.assertIn("2024 has no measurement", h["statement"])
        self.assertNotIn("return", h["statement"])
        self.assertIsNone(h["events"][1]["counts"])
        self.assertEqual([c["direction"] for c in h["contrasts"]], ["withheld", "withheld"])
        self.assertEqual(both["periods"][1]["unavailable"], ["H"])
        self.assertEqual(both["periods"][1]["unresolved"], ["J"])
        self.assertEqual(both["periods"][1]["bounds"], [0, 2])
        self.assertIn("0 to 2 possible", both["statement"])
        self.assertEqual(both["changes"], [])

    def test_blocked_event_preserves_look_gap_but_supplies_no_counts(self):
        data = panel({"H": ["1", "0", "1"]})
        cell = data["cells"]["H"]["2024"]
        cell.update(status="blocked", verified_total=3, reasons=["Incomplete"])
        cell["event"]["verified_total"] = 3
        del cell["reports"]
        h, both = draft(data, dict(H="unresolved"))
        self.assertEqual(h["events"][1]["missing_looks"], 2)
        self.assertIn("1/3 looks", h["statement"])
        self.assertEqual(h["events"][1]["presence"], "withheld")
        self.assertNotIn("cases", h["events"][1])
        self.assertEqual(both["periods"][1]["unavailable"], ["H"])

    def test_omitted_looks_are_outside_classification_bounds(self):
        data = panel({"H": ["0", "1", "1"]})
        cell = data["cells"]["H"]["2023"]
        cell["event"]["verified_total"] = cell["verified_total"] = 2
        h, _ = draft(data, dict(H="emerging_candidate"))
        self.assertEqual(h["status"], "inconclusive")
        self.assertNotIn("possible emergence", h["statement"])
        self.assertEqual(h["events"][0]["bounds_pct"], [0, 0])
        self.assertIn("1/2 looks", h["statement"])
        cell["event"]["verified_total"] = cell["verified_total"] = None
        h, _ = draft(data, dict(H="emerging_candidate"))
        self.assertIn("full look count is unknown", h["statement"])
        self.assertIsNone(h["events"][0]["missing_looks"])

    def test_only_two_events(self):
        h, both = draft(panel({"H": ["00", "11"]}))
        self.assertEqual(h["status"], "inconclusive")
        self.assertEqual(both["status"], "inconclusive")
        self.assertEqual(h["contrasts"][0]["difference_pp"], 100)
        self.assertIn("+100 percentage points", h["statement"])
        self.assertIn("insufficient", h["statement"])
        self.assertNotIn("emergence", h["statement"])

    def test_credible_direction_and_touching_zero(self):
        h, _ = draft(panel({"H": ["000x", "1?-x", "111x"]}), dict(H="mixed"))
        counts = h["events"][1]["counts"]
        self.assertEqual([counts[k] for k in ("eligible", "present", "absent", "unresolved",
                                               "indeterminate", "not_examined", "not_applicable")],
                         [3, 1, 0, 2, 1, 1, 1])
        self.assertEqual([s["direction"] for s in h["contrasts"]], ["higher", "unresolved"])
        self.assertIn("direction remains unresolved", h["statement"])
        self.assertIn("equal or higher", h["statement"])
        self.assertIn("1 unexamined", h["statement"])
        self.assertEqual(h["events"][1]["cases"]["not_applicable"][0]["unit_id"], "d")

    def test_scenarios_can_reverse_a_selected_rate(self):
        data = panel({"H": ["10", "11x", "11x"]})
        cell = data["cells"]["H"]["2024"]
        cell["reports"]["other"] = report("100")
        h, _ = draft(data, dict(H="persistent"))
        self.assertEqual(h["events"][1]["counts"]["eligible"], 2)
        self.assertEqual(h["events"][1]["scenarios"]["other"]["eligible"], 3)
        self.assertEqual(h["contrasts"][0]["direction"], "unresolved")
        self.assertIsNone(h["contrasts"][0]["difference_pp"])
        self.assertIn("33.3333% to 100%", h["statement"])
        self.assertIn("Both increases and decreases", h["statement"])
        self.assertNotIn("share is higher", h["statement"])
        cell["reports"]["other"] = report("xxx")
        h, _ = draft(data, dict(H="unresolved"))
        self.assertIsNone(h["events"][1]["bounds_pct"])
        self.assertIn("alternative has no estimate", h["statement"])
        self.assertEqual(h["contrasts"][0]["direction"], "withheld")

    def test_conflicting_and_unobservable_units_remain_eligible(self):
        data = panel({"H": ["1??0", "1000"]})
        fixed = data["cells"]["H"]["2023"]["reports"]["fixed"]
        fixed["members"][1]["status"] = "conflicting"
        fixed["members"][2]["status"] = "not_observable"
        fixed["counts"].update(indeterminate=0, conflicting=1, not_observable=1, observable=3)
        h, _ = draft(data)
        event = h["events"][0]
        self.assertEqual(event["counts"]["eligible"], 4)
        self.assertEqual(event["counts"]["unresolved"], 2)
        self.assertEqual(event["bounds_pct"], [25, 75])
        self.assertEqual(event["cases"]["conflicting"][0]["appearance_id"], "b")
        self.assertEqual(event["cases"]["not_observable"][0]["appearance_id"], "c")
        self.assertIn("lower or equal", h["statement"])

    def test_wholly_unavailable_and_empty_denominators(self):
        h, j, both = draft(panel({"H": [None, None], "J": ["xx", "xx"]}))
        for row in (h, j, both):
            self.assertEqual(row["status"], "withheld")
            self.assertNotIn("0/0", row["statement"])
        self.assertIn("no estimate", j["statement"])

    def test_material_flag_targeting_preserves_observations(self):
        data = panel({"H": ["00", "01", "11"], "J": ["00", "10", "11"]})
        flags = [flag("family_presence", "H", year=2025, event_id="H-2025"),
                 flag("source_change", "J", False), flag("house_influence", omitted_house="H")]
        h, j, both = draft(data, dict(H="emerging_candidate", J="emerging_candidate"),
                           "broadening_candidate", flags)
        self.assertEqual([r["status"] for r in (h, j, both)],
                         ["inconclusive", "exploratory", "inconclusive"])
        self.assertIn("2/2", h["statement"])
        self.assertIn("design omission", h["statement"])
        self.assertNotIn("possible emergence", h["statement"])
        self.assertIn("Verify design memberships", h["independent_check"])
        self.assertEqual([f["index"] for f in j["flags"]], [1])
        self.assertEqual([f["index"] for f in both["flags"]], [0, 1, 2])
        self.assertNotIn("possible broadening", both["statement"])

    def test_qualified_return_and_actual_negatives_survive_a_changed_baseline(self):
        h, _ = draft(panel({"H": ["1", "0", "1"]}), dict(H="returning"),
                     flags=[flag("baseline_change", "H")])
        self.assertEqual(h["status"], "inconclusive")
        self.assertIn("baseline", h["statement"])
        self.assertIn("observed absence", h["statement"])
        self.assertEqual(h["events"][1]["cases"]["absent"][0]["appearance_id"], "a")

    def test_house_limitation_does_not_become_a_panel_fact(self):
        h, j, both = draft(panel({"H": ["1", "0", None], "J": ["1", "1", "1"]}),
                           dict(H="unresolved", J="persistent"), "unresolved",
                           flags=[flag("short_history", "H")])
        self.assertEqual([r["status"] for r in (h, j, both)],
                         ["inconclusive", "descriptive", "inconclusive"])
        self.assertIn("At most two usable events", h["statement"])
        self.assertNotIn("At most two usable events", both["statement"])
        self.assertIn("one house", both["statement"])

    def test_prose_cannot_set_findings(self):
        text = "This is a confirmed global trend."
        args = inputs(panel({"H": ["01", "00", None]}), dict(H="unresolved"),
                      flags=[dict(flag("other", "H"), reason=text)])
        data, history, spread, checks = args
        for item in args:
            item["limitations"].append(text)
        data["selection"] = data["gaps"][0]["reason"] = text
        data["cells"]["H"]["2023"]["cautions"] = [text]
        history["houses"]["H"]["statement"] = spread["reason"] = text
        self.assertNotIn(text, json.dumps(findings.summarize(*args)))
        for request in ({"statement": text}, {"approval": True}, [], False):
            with self.assertRaises(ValueError):
                findings.summarize(*args, request)
        h, both = draft(panel({text: ["10", "00"]}, question=text))
        for item in (h, both):
            self.assertNotIn(text, item["statement"])

    def test_wrong_targets_or_invalid_statuses_fail_closed(self):
        args = inputs(panel({"H": ["10", "01", "11"]}), dict(H="persistent"))
        for change in (dict(status="ok"), dict(house="K"), dict(year=2024),
                       dict(alias="other"), dict(scenario="unknown"), dict(unit="pair"),
                       dict(pin={"event_id": "elsewhere"}), dict(basis="claim")):
            altered = deepcopy(args)
            altered[0]["cells"]["H"]["2023"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                findings.summarize(*altered)
        for warning in (flag("x", "K"), flag("x", material=1), flag("x", year=1901),
                        flag("x", "H", year=2023, event_id="H-2025"), flag("x", omitted_house="K")):
            with self.subTest(flag=warning), self.assertRaises(ValueError):
                draft(args[0], dict(H="persistent"), flags=[warning])

    def test_contradictory_case_counts_duplicate_units_and_invalid_numbers(self):
        for change in (dict(present=2, absent=0), dict(eligible=True), dict(not_examined=-1),
                       dict(unresolved=float("nan")), dict(resolved=0), dict(not_applicable=1)):
            data = panel({"H": ["10"]})
            cell = data["cells"]["H"]["2023"]
            cell["reports"]["other"] = report("10")
            cell["reports"]["other"]["counts"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                draft(data)
        for change in (dict(unit_id="a"), dict(status="present"), dict(status="unknown")):
            data = panel({"H": ["10"]})
            data["cells"]["H"]["2023"]["reports"]["fixed"]["members"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                draft(data)

    def test_conflicting_history_spread_and_missing_targets(self):
        args = inputs(panel({"H": ["10", "00", "11"]}), dict(H="returning"))
        for change in (dict(pattern="persistent"), dict(pattern="invented"), dict(years=[2023]),
                       dict(steps=[]), dict(presence_path=["present"] * 3)):
            altered = deepcopy(args)
            altered[1]["houses"]["H"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                findings.summarize(*altered)
        for change in (dict(present=["H", "H"]), dict(absent=["H"]), dict(year=2024),
                       dict(unavailable=["K"]), dict(frame=dict(n=2))):
            altered = deepcopy(args)
            altered[2]["periods"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                findings.summarize(*altered)
        for change in (dict(question="other"), dict(assessment="broadening_candidate"),
                       dict(assessment="unchanged"), dict(assessment="invented")):
            altered = deepcopy(args)
            altered[2].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                findings.summarize(*altered)

    def test_optional_period_and_step_ledgers_preserve_exact_targets(self):
        data = panel({"H": ["10", "10", "10"]})
        args = inputs(data, dict(H="persistent"))
        path = args[1]["houses"]["H"]
        path["periods"] = [dict(cell, **describe(cell)) for cell in data["cells"]["H"].values()]
        path["steps"] = [dict(earlier=y, later=y+1, direction="equal", bounds_pp=[0.0, 0.0],
                              difference_pp=0.0) for y in (2023, 2024)]
        findings.summarize(*args)
        for field, change in (("periods", dict(status="blocked")), ("periods", dict(scenario="other")),
                              ("periods", dict(event_id="H-2025")), ("periods", dict(selected={})),
                              ("steps", dict(difference_pp=False)), ("steps", dict(direction="higher"))):
            altered = deepcopy(args)
            altered[1]["houses"]["H"][field][0].update(change)
            with self.subTest(field=field, change=change), self.assertRaises(ValueError):
                findings.summarize(*altered)

    def test_detached_repeatable_finite_json(self):
        args = inputs(panel({"Z": ["1", "0", None], "A": ["0", "1", "1"]}),
                      dict(Z="unresolved", A="emerging_candidate"), "unresolved")
        before = deepcopy(args)
        out = findings.summarize(*args)
        self.assertTrue(out["limitations"])
        self.assertEqual(out, json.loads(json.dumps(out, allow_nan=False)))
        self.assertEqual(out, findings.summarize(*args, {}))
        self.assertEqual(out["findings"][0]["house"], "Z")
        out["findings"][0]["events"][0]["pin"].clear()
        out["findings"][2]["periods"][1]["present"].clear()
        out["houses"].clear()
        self.assertEqual(args, before)
