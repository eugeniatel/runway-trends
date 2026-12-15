"""Event-local appearance omissions, evidence changes and synthetic ledger checks."""

import unittest

from runway_core import evidence
from runway_core.trends import robustness
from tests.phase9_fixture import HistoryFixture
from tests.phase9_panel import panel, report


def omit(data, **families):
    return robustness.analyze(data, {"families": families})


def codes(result, material=None):
    return {f["code"] for f in result["flags"] if material is None or f["material"] is material}


class FamilySensitivity(unittest.TestCase):
    def test_repeated_group_reverses_direction(self):
        data = panel({"H": ["100", "100", "110"], "J": ["000", "000", "111"]})
        result = omit(data, related={"H-2025": ["a", "b"]})
        base = result["houses"]["H"]
        trial = result["families"]["related"]
        after = trial["houses"]["H"]
        self.assertEqual(base["each_prior"][0]["direction"], "higher")
        self.assertEqual(after["each_prior"][0]["direction"], "lower")
        self.assertEqual(after["windows"][0]["equal_show"]["difference_pp"], -100 / 3)
        self.assertEqual(trial["events"]["H-2025"]["presence"], "absent")
        self.assertEqual(set(trial["houses"]), {"H"})
        paired = trial["panel"]["each_prior"][0]["paired"]
        self.assertEqual(paired["house_presence"]["difference_pp"], 0)
        self.assertTrue({"family_influence", "family_presence", "family_panel"} <= codes(result, True))
        self.assertEqual(data["cells"]["H"]["2025"]["reports"]["fixed"]["counts"]["eligible"], 3)

    def test_overlapping_alternatives_and_multiple_local_groups(self):
        data = panel({"H": ["110", "100", "110"]})
        result = omit(data, single={"H-2025": ["b"]},
                      broad={"H-2025": ["b", "a"], "H-2023": ["c"]})
        broad = result["families"]["broad"]
        self.assertEqual(broad["events"]["H-2025"]["omitted"], ["a", "b"])
        self.assertEqual(broad["houses"]["H"]["each_prior"][0]["difference_pp"], -100)
        single = result["families"]["single"]["events"]["H-2025"]
        self.assertEqual(single["scenarios"]["fixed"]["counts"]["eligible"], 2)
        self.assertEqual(single["bounds_pct"], [50, 50])

    def test_alternatives_keep_ineligible_and_unexamined_members(self):
        data = panel({"H": ["0000", "0000", "1-?0"]})
        cell = data["cells"]["H"]["2025"]
        cell["reports"]["restricted"] = report("1-?x")
        result = omit(data, group={"H-2025": ["a"]})
        trial = result["families"]["group"]
        event = trial["events"]["H-2025"]
        self.assertEqual(event["presence"], "unresolved")
        self.assertEqual(event["bounds_pct"], [0, 100])
        self.assertEqual(trial["houses"]["H"]["each_prior"][0]["direction"], "unresolved")
        chosen = event["scenarios"]["fixed"]["counts"]
        self.assertEqual(chosen["eligible"], 3)
        self.assertEqual(chosen["not_examined"], 1)
        self.assertEqual(chosen["indeterminate"], 1)
        self.assertEqual(chosen["missing_ids"], ["b"])
        alternative = event["scenarios"]["restricted"]["counts"]
        self.assertEqual(alternative["eligible"], 2)
        self.assertEqual(alternative["not_applicable"], 1)

    def test_empty_group_makes_every_affected_comparison_unavailable(self):
        data = panel({"H": ["00", None, "10"]})
        cell = data["cells"]["H"]["2025"]
        cell["reports"]["alternate"] = report("1x")
        result = omit(data, all_units={"H-2025": ["a", "b"]}, all_eligible={"H-2025": ["a"]})
        for trial in result["families"].values():
            event = trial["events"]["H-2025"]
            self.assertEqual(event["presence"], "withheld")
            self.assertIsNone(event["bounds_pct"])
            self.assertIsNone(event["scenarios"]["alternate"]["counts"]["minimum"])
            self.assertEqual(trial["houses"]["H"]["each_prior"][0]["direction"], "withheld")
            self.assertEqual(trial["houses"]["H"]["windows"][0]["unavailable_years"],
                             [2024, 2025])
            self.assertEqual(trial["panel"]["participation"][-1]["unavailable"], ["H"])

    def test_cannot_release_withheld_alternative(self):
        data = panel({"H": ["01", "01"]})
        cell = data["cells"]["H"]["2024"]
        cell["reports"]["limited"] = dict(report("10"), withheld_reason="Withheld result")
        event = omit(data, case={"H-2024": ["b"]})["families"]["case"]["events"]["H-2024"]
        restricted = event["scenarios"]["limited"]
        self.assertEqual(restricted["counts"]["withheld_reason"], "Withheld result")
        self.assertIsNone(restricted["counts"]["maximum"])
        self.assertEqual(event["presence"], "withheld")

    def test_several_units_in_one_appearance(self):
        data = panel({"H": ["00110", "11?-x"]})
        for cell in data["cells"]["H"].values():
            cell["registered"] = cell["verified_total"] = 3
            cell["event"].update(verified_total=3, expected=3)
            cell["unit"] = "garment"
            r = cell["reports"]["fixed"]
            r["counts"].update(unit="garment", denominator="eligible garments", opportunity="garment")
            for m, a in zip(r["members"], "aabbc"):
                m["appearance_id"] = a
        result = omit(data, group={"H-2024": ["a"]})
        event = result["families"]["group"]["events"]["H-2024"]
        kept = event["scenarios"]["fixed"]
        self.assertEqual(event["unit"], "garment")
        self.assertEqual(kept["omitted_units"], ["a", "b"])
        self.assertEqual([m["unit_id"] for m in kept["members"]], ["c", "d", "e"])
        self.assertEqual(kept["counts"]["eligible"], 2)
        self.assertEqual(kept["counts"]["unresolved"], 2)
        self.assertEqual(kept["counts"]["not_applicable"], 1)
        self.assertEqual(event["bounds_pct"], [0, 100])

    def test_no_material_flag_for_same_direction_and_presence(self):
        data = panel({"H": ["1000", "1100", "1110"]})
        result = omit(data, one={"H-2025": ["a"]})
        self.assertFalse(any(k.startswith("family_") for k in codes(result, True)))
        self.assertEqual(result["families"]["one"]["events"]["H-2025"]["bounds_pct"],
                         [200 / 3, 200 / 3])

    def test_family_input_errors(self):
        data = panel({"H": ["00", "01", "10"]})
        data["cells"]["H"]["2024"].update(status="blocked", reasons=["Unusable"])
        invalid = [None, [], True, {"cutoff": 0}, {"families": {}}, {"families": None},
                   {"families": {" ": {"H-2025": ["a"]}}}, {"families": {"case": {}}}]
        for group in ([], {"X": ["a"]}, {"H-2024": ["a"]}, {"H-2025": "a"},
                      {"H-2025": ["b", "b"]}, {"H-2025": []}, {"H-2025": ["unknown"]},
                      {"H-2025": [" a"]}, {"H-2025": [1]}, {"H-2025": [float("nan")]},
                      {"H-2025": ("a",)}):
            invalid.append({"families": {"case": group}})
        for request in invalid:
            with self.subTest(request=request), self.assertRaises(ValueError):
                robustness.analyze(data, request)


class EvidenceChecks(unittest.TestCase):
    def test_resolved_answer_without_adequate_assessment_requires_review(self):
        data = panel({"H": ["11"] * 3, "J": ["10"] * 3})
        selected = data["cells"]["H"]["2023"]["reports"]["fixed"]
        selected["members"][1].update(adequate=False, inspected=False)
        selected["counts"].update(adequate=1, assessed=1, evidence_coverage=0.5)
        result = robustness.analyze(data)
        gap = next(f for f in result["flags"] if f["code"] == "assessment_gap")
        self.assertEqual(gap["units"], ["b"])
        self.assertTrue(gap["material"])
        self.assertTrue("assessment_change" in codes(result, False))

    def test_same_visibility_different_assessment_volume_and_measurability(self):
        data = panel({"H": ["11"] * 3, "J": ["10"] * 3})
        for year, cell in data["cells"]["H"].items():
            entries = [dict(source_id="studio", visibility="clear", measurable=True)]
            if year == "2024":
                entries.append(dict(source_id="studio", visibility="clear", measurable=False))
            cell["inputs"] = [dict(slot_id="a", assessments=entries)]
        result = robustness.analyze(data)
        self.assertFalse(codes(result, True))
        self.assertNotIn("visibility_change", codes(result))
        changes = [f["fields"] for f in result["flags"] if f["code"] == "assessment_change"]
        self.assertEqual(changes, [["measurable", "assessments_per_unit"]] * 2)

    def test_changed_eligibility_uses_opportunities_instead_of_show_size(self):
        data = panel({"H": ["10", "1100", "10xx"]})
        result = robustness.analyze(data)
        changed = [f for f in result["flags"] if f["code"] == "eligibility_change"]
        self.assertEqual([f["year"] for f in changed], [2025])
        self.assertFalse(changed[0]["material"])

    def test_count_disagreement_in_unselected_scenario(self):
        data = panel({"H": ["10", "10", "10"]})
        other = report("1x")
        other["counts"]["eligible"] = 2
        data["cells"]["H"]["2025"]["reports"]["other"] = other
        with self.assertRaisesRegex(ValueError, "counts disagree"):
            robustness.analyze(data)

    def test_recorded_evidence_changes_without_directional_bias_claim(self):
        data = panel({"H": ["10", "10", "10"], "J": ["00", "00", "00"]})
        for year, cell in data["cells"]["H"].items():
            last = year == "2025"
            cell["inputs"] = [dict(slot_id="a", method="method2" if last else "method1",
                                   assessments=[dict(source_id="studio",
                                                     visibility="partial" if last else "clear")],
                                   evidence=[dict(source_id="studio", visibility="clear")])]
            if last:
                cell["sources"][0].update(quality="compressed", publisher="Other", version="v2")
                cell["event"].update(format="lookbook", creative_direction="Another team")
        result = robustness.analyze(data)
        self.assertTrue({"source_change", "visibility_change", "measurement_change", "format_change",
                         "creative_direction_change"} <= codes(result, False))
        self.assertFalse(codes(result, True))
        source = next(f for f in result["flags"] if f["code"] == "source_change")
        self.assertEqual(source["earlier_year"], 2024)
        self.assertEqual(source["year"], 2025)

    def test_selection_and_assessment_changes(self):
        data = panel({"H": ["10", "10", "1-"]})
        data["cells"]["H"]["2025"]["event"].update(exclusions="Selected appearances only")
        result = robustness.analyze(data)
        self.assertTrue({"assessment_gap", "assessment_change", "classification_gap"} <= codes(result))
        self.assertTrue({"selection_change", "unresolved_change"} <= codes(result, True))
        cell = result["houses"]["H"]["cells"]["2025"]
        self.assertEqual(cell["scenarios"]["fixed"]["counts"]["evidence_coverage"], 0.5)


class SyntheticMeasurement(HistoryFixture):
    def test_adjudication_gaps_and_assessments_survive_omission(self):
        data = panel({"H": ["00", "011", "11--0"]})
        for year, marks in enumerate(["00", "011", "11--0"], 2023):
            show = self.show("H", year, {"skirt": marks}, format="runway")
            question = show["questions"]["skirt"]
            payload = question["payload"]
            sources = evidence.registry(self.c, show["event_id"])["sources"]
            cell = data["cells"]["H"][str(year)]
            cell.update(event=show["event"], pin=question["pin"], inputs=payload["inputs"],
                        sources=sources, reports=payload["reports"], scenario=question["scenario"])
        result = omit(data, group={"H-2025": ["a", "b", "c"]})
        h = result["houses"]["H"]
        selected = h["cells"]["2025"]["scenarios"]["fixed"]
        self.assertEqual(selected["conditions"]["assessments"]["visibility"], {"clear": 5})
        self.assertEqual(selected["conditions"]["evidence"]["records"], 3)
        self.assertEqual(selected["gaps"], {"missing": 2})
        reduced = result["families"]["group"]["events"]["H-2025"]["scenarios"]["fixed"]
        self.assertEqual(reduced["gaps"], {"missing": 1})
        self.assertEqual(reduced["counts"]["missing_ids"], ["d"])
        self.assertEqual(reduced["counts"]["eligible"], 2)
        self.assertEqual(reduced["counts"]["adequate"], 2)
        self.assertEqual(reduced["counts"]["not_examined"], 1)
        self.assertEqual(reduced["counts"]["assessed"], 2)
        self.assertEqual(reduced["counts"]["maximum"], 0.5)
        self.assertEqual(reduced["counts"]["minimum"], 0)
