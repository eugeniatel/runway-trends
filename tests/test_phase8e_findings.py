"""Fixed synthetic populations. No production store or media."""

from copy import deepcopy
import json

from runway_core import collection, dependencies, evidence, measurement, observations
from runway_core.compare import findings
from tests.phase8_fixture import FEATURE, META, SCOPE, PairFixture


def aligned(left, right, matches=None):
    from runway_core.compare import alignment

    matches = matches or {n: dict(left=n, right=n) for n in left["questions"]}
    return alignment.align(left, right, matches)


def prevalence(pair, name="skirt"):
    from runway_core.compare import measures

    return measures.analyze(pair, dict(question=name))["results"][0]


def sensitivity(pair, name="skirt", **options):
    from runway_core.compare import sensitivity

    return sensitivity.analyze(pair, dict(question=name, **options))["results"][0]


def joint(pair, **options):
    from runway_core.compare import patterns

    request = dict(kind="cooccurrence", questions=["skirt", "coat"], unit="appearance", **options)
    return patterns.analyze(pair, request)["results"][0]


class Findings(PairFixture):
    def pair(self, left, right):
        return aligned(self.event("L", {"skirt": left}), self.event("R", {"skirt": right}))

    def test_shared_support_distinct_sizes_and_material_exceptions(self):
        pair = self.pair("1000", "110")
        row, other = prevalence(pair), sensitivity(pair)
        rows = [other, row]
        before = deepcopy((pair, rows))
        out = findings.summarize(pair, rows)
        self.assertEqual(out, json.loads(json.dumps(out, allow_nan=False)))
        self.assertEqual(out, findings.summarize(pair, list(reversed(rows)), {}))
        self.assertEqual(out["events"]["left"]["registered"], 4)
        self.assertEqual(out["events"]["right"]["registered"], 3)
        self.assertEqual(out["questions"]["skirt"]["right"]["pin"], row["pins"][1])
        item, = out["findings"]
        self.assertEqual(item["row_ids"], [row["id"], other["id"]])
        self.assertEqual(out["sections"]["shared"], [item["id"]])
        self.assertEqual(out["sections"]["differences"], [item["id"]])
        for label in ('"L"', '"R"', '"skirt"', "1/4", "2/3", "right minus left", "+41.6667"):
            self.assertIn(label, item["statement"])
        self.assertAlmostEqual(item["contrast"]["difference_pp"], 100 * (2/3 - 1/4))
        exception, = out["exceptions"]
        self.assertEqual(exception["counterexamples"], {"left": ["b", "c", "d"], "right": ["c"]})
        self.assertEqual(exception["positives_on_lower_side"], {"left": ["a"]})
        out["evidence"][item["id"]]["support"]["left"].clear()
        out["questions"]["skirt"]["right"]["pin"].clear()
        self.assertEqual((pair, rows), before)

    def test_negative_sign_and_distinct_appearance_case_lists(self):
        pair = self.pair("1110", "0100")
        row = prevalence(pair)
        out = findings.summarize(pair, [row])
        item, = out["findings"]
        self.assertEqual(item["contrast"]["difference_pp"], -50)
        self.assertIn("-50 percentage points", item["statement"])
        self.assertEqual(out["evidence"][item["id"]]["support"], dict(left=["a", "b", "c"], right=["b"]))
        self.assertEqual(out["exceptions"][0]["positives_on_lower_side"], {"right": ["b"]})

    def test_two_sided_absence_is_distinct_from_missingness(self):
        pair = aligned(self.event("L", {"skirt": "00", "coat": "0-", "belt": "01"}),
                       self.event("R", {"skirt": "00", "coat": "?0", "belt": "00"}))
        rows = [prevalence(pair, n) for n in ("skirt", "coat", "belt")]
        out = findings.summarize(pair, rows)
        absent, missing, one = [r["id"] for r in rows]
        self.assertEqual(out["sections"]["neither"], [absent])
        self.assertEqual(out["sections"]["equal_shares"], [absent])
        self.assertEqual(out["sections"]["inconclusive"], [missing])
        self.assertEqual(out["sections"]["one_sided"], [one])
        self.assertEqual(out["sections"]["shared"], [])
        self.assertEqual(out["evidence"][missing]["unresolved"], {"left": ["b"], "right": ["a"]})
        item = next(r for r in out["findings"] if r["id"] == missing)
        self.assertEqual(item["selected_presence"], "unresolved")
        self.assertEqual(item["counts"]["left"]["not_examined"], 1)
        self.assertEqual(item["counts"]["right"]["indeterminate"], 1)
        self.assertEqual(item["contrast"]["bounds_pp"], [-50, 50])
        self.assertEqual(out["priorities"]["investigation"][0]["id"], missing)

    def test_direction_can_survive_unresolved_and_preserve_the_range(self):
        pair = self.pair("-000", "111?")
        item, = findings.summarize(pair, [sensitivity(pair)])["findings"]
        self.assertEqual(item["contrast"], dict(direction="higher", bounds_pp=[50, 100],
                                                difference_pp=None))
        self.assertIn("from +50 to +100", item["statement"])
        self.assertEqual(item["selected_presence"], "unresolved")

    def test_joint_opportunity_case_scope_and_unknowns(self):
        pair = aligned(self.event("L", {"skirt": "1100", "coat": "101-"}),
                       self.event("R", {"skirt": "1111", "coat": "111?"}))
        row = joint(pair)
        out = findings.summarize(pair, [row])
        item, = out["findings"]
        self.assertEqual(item["measure"], "joint")
        self.assertIn("joint condition", item["statement"])
        self.assertIn("1/4", item["statement"])
        self.assertIn("3/4", item["statement"])
        self.assertEqual(item["contrast"]["bounds_pp"], [50, 75])
        self.assertEqual(item["timing"], "across_states")
        self.assertEqual(item["counts"]["left"]["unresolved"], 0)
        self.assertEqual(out["evidence"][row["id"]]["unresolved"]["right"], ["d"])
        self.assertEqual(out["exceptions"][0]["counterexamples"]["left"], ["b", "c", "d"])
        self.assertIn("pairings", out["alternatives"][0]["independent_check"])
        self.assertIn("?", out["hypotheses"][0]["question"])
        self.assertIn("dependence", " ".join(item["cautions"]))

    def test_joint_forged_counts_and_timing_disagree_with_nested_case_ledger(self):
        pair = aligned(self.event("L", {"skirt": "10", "coat": "10"}),
                       self.event("R", {"skirt": "01", "coat": "01"}))
        row = joint(pair)
        altered = deepcopy(row)
        for obj in (altered["summary"]["right"], altered["summary"]["within"]["right"]["summary"]["joint"]):
            obj.update(present=2, absent=2, eligible=4, resolved=4)
        with self.assertRaises(ValueError):
            findings.summarize(pair, [altered])
        row["summary"]["timing"] = "same_view"
        with self.assertRaises(ValueError):
            findings.summarize(pair, [row])

    def test_specialized_results_preserve_evidence_without_promoting_untrusted_prose(self):
        pair = self.pair("10", "11")
        injected = "Major trend caused by consumer demand"
        row = dict(prevalence(pair), kind="numeric", status="exploratory",
                   request=dict(protocol=injected), summary=dict(interpretation=injected),
                   wording=injected, limitations=[injected])
        pair["matches"]["skirt"]["cautions"] = [injected]
        out = findings.summarize(pair, [row])
        self.assertNotIn(injected, json.dumps(out))
        self.assertEqual(out["sections"]["exploratory"], [row["id"]])
        self.assertEqual(out["sections"]["differences"], [])
        self.assertEqual(out["evidence"][row["id"]]["counterexamples"], row["counterexamples"])
        item, = out["findings"]
        self.assertIsNone(item["contrast"])
        self.assertEqual(item["status"], "scoped_evidence")
        self.assertIn("appearance references", item["statement"])
        self.assertNotIn("percentage", item["statement"])

    def test_repeated_identical_and_relabelled_support_count_once(self):
        pair = self.pair("10", "11")
        row = prevalence(pair)
        extra = dict(row, id="second")
        results = [row, deepcopy(row), extra, sensitivity(pair)]
        out = findings.summarize(pair, results)
        self.assertEqual(out["repeats"], {row["id"]: 1})
        item, = out["findings"]
        self.assertCountEqual(item["row_ids"], {r["id"] for r in results})
        self.assertEqual(len(out["sections"]["shared"]), 1)
        self.assertEqual(len(out["exceptions"]), 1)
        self.assertEqual(item["counts"]["left"]["present"], 1)
        with self.assertRaisesRegex(ValueError, "Contradictory"):
            findings.summarize(pair, [row, dict(row, status="exploratory")])

    def test_exploration_cannot_be_promoted_by_a_second_request(self):
        pair = self.pair("10", "11")
        row = prevalence(pair)
        out = findings.summarize(pair, [row], {"exploratory": ["skirt"]})
        self.assertEqual(out["sections"]["exploratory"], [row["id"]])
        self.assertFalse(out["sections"]["differences"])
        other = dict(row, id="also", status="exploratory")
        out = findings.summarize(pair, [other, row])
        self.assertEqual(out["findings"][0]["selection"], "exploratory")
        self.assertFalse(out["sections"]["differences"])

    def test_unsupported_claims_selection_and_requests(self):
        pair = self.pair("10", "11")
        for request in ({"trend": True}, {"scope": "all future seasons"}, {"confidence": 0.95},
                        {"wording": "causal"}, {"exploratory": ["other"]}, {"exploratory": True}, []):
            with self.subTest(request=request), self.assertRaises(ValueError):
                findings.summarize(pair, [prevalence(pair)], request)

    def test_blocked_alignment_even_when_no_analyses_returned(self):
        pair = self.pair("10", "11")
        row = prevalence(pair)
        pair["matches"]["skirt"].update(status="blocked", reasons=["Mismatched test"])
        out = findings.summarize(pair, [])
        self.assertEqual(out["blocked_questions"], ["skirt"])
        self.assertEqual(out["findings"], [])
        with self.assertRaises(ValueError):
            findings.summarize(pair, [row])
        out = findings.summarize(pair, [dict(row, status="withheld")])
        self.assertEqual(out["sections"]["blocked"], [row["id"]])
        self.assertFalse(out["sections"]["differences"])
        self.assertFalse(out["exceptions"])
        self.assertIsNone(out["findings"][0]["contrast"])

    def test_inflated_counts_invalid_direction_and_missing_cases_fail_closed(self):
        pair = self.pair("10", "11")
        original = prevalence(pair)
        for field, value in (("present", 4), ("eligible", 6), ("absent", True), ("not_examined", 2)):
            row = deepcopy(original)
            row["summary"]["left"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                findings.summarize(pair, [row])
        for field, value in (("direction", "lower"), ("difference_pp", 70), ("bounds_pp", [-1, 1])):
            row = deepcopy(original)
            row["summary"]["contrast"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                findings.summarize(pair, [row])
        for cases in ([], ["a", "a"], ["b"], ["elsewhere"]):
            row = deepcopy(original)
            row["support"]["left"] = cases
            with self.subTest(cases=cases), self.assertRaises(ValueError):
                findings.summarize(pair, [row])

    def test_shape_pins_and_same_event_are_checked(self):
        pair = self.pair("10", "11")
        row = prevalence(pair)
        foreign = dict(row["pins"][0], event_id="outside")
        for change in (dict(id=""), dict(pins=row["pins"][:1]), dict(request=[]), dict(status="approved"),
                       dict(pins=row["pins"] + [foreign]), dict(request=dict(question="other")),
                       dict(question_ids=["coat"]), dict(unresolved={}), dict(score=float("nan")),
                       dict(limitations="notes"), dict(question_ids=["skirt", "skirt"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                findings.summarize(pair, [dict(row, **change)])
        with self.assertRaises(ValueError):
            findings.summarize(dict(pair, right=pair["left"]), [])

    def test_design_prose_uses_base_outcomes_instead_of_appearance_totals(self):
        from runway_core.compare.contract import contrast
        from runway_core.families._groups import _prevalence

        pair = self.pair("110", "110")
        original = prevalence(pair)
        # Exercise the typed projection of a Phase 6 grouping. One local base
        # on L has two different executions. R assigns them to separate bases.
        outcomes = {"left": {"A": dict(any="present", all="absent")},
                    "right": {"B": dict(any="present", all="present"),
                              "C": dict(any="absent", all="absent")}}
        rows = []
        for mode in ("any", "all"):
            req = dict(trait="skirt", mode=mode, left={"A": ["x", "y"]},
                       right={"B": ["x"], "C": ["y"]})
            summary = dict(mode=mode, within={})
            for side, designs in outcomes.items():
                c = summary[side] = _prevalence(designs, mode, "selected")
                group = dict(designs=designs, prevalence={mode: c})
                summary["within"][side] = dict(event_id=pair[side]["event_id"],
                                               summary=dict(groupings=dict(selected=group)))
            summary["contrast"] = contrast(summary["left"], summary["right"])
            rows.append(dict(original, id=mode, kind="designs", module="patterns",
                             request=req, summary=summary, status="exploratory"))
        out = findings.summarize(pair, rows)
        items = {f["id"]: f for f in out["findings"]}
        for mode, delta, phrase in (("any", -50, "at least one"), ("all", 50, "every")):
            item = items[mode]
            self.assertEqual(item["contrast"]["difference_pp"], delta)
            self.assertIn(phrase + " eligible variant", item["statement"])
            self.assertIn("1/2 eligible named base designs", item["statement"])
            self.assertEqual(item["counts"]["left"]["eligible"], 1)
        self.assertFalse(out["sections"]["differences"])
        rows[0]["summary"]["left"]["statuses"]["A"] = "absent"
        with self.assertRaises(ValueError):
            findings.summarize(pair, rows)


class Alternatives(PairFixture):
    def disputed(self, choices, *, with_coat=False):
        """Two synthetic appearances on L. Only a is positive. Both have disputed eligibility."""
        event = "L"
        packet = dict(event=dict(event_id=event, scope=SCOPE),
                      sources=[dict(source_id="studio", medium="photo", locator="urn:left")],
                      appearances=[], slots=[], targets=[])
        bindings = []
        for look in "ab":
            packet["appearances"].append(dict(appearance_id=look, walk_id=look, basis="Synthetic"))
            packet["slots"].append(dict(slot_id=look, source_id="studio", kind="photo",
                                        capture_id=look, locator="urn:" + look, views=[
                                            dict(view_id="v-" + look, subject_id="wearer", usable=True)]))
            packet["targets"].append(dict(target_id=look, appearance_id=look, feature=FEATURE,
                region="whole", side="unspecified", unit="appearance", eligibility="unknown",
                basis="Synthetic roster", requirement="Inspect all regions for visible forms"))
            bindings.append(dict(target_id=look, entity_id="look-" + look))
        evidence.intake(self.c, packet)
        for look, mark in zip("ab", "10"):
            evidence.review(self.c, event, "v-" + look, "matched", look, reviewer="alignment",
                            basis="Synthetic match", expected_revision=0)
            observations.add_entity(self.c, event, look, "look-" + look, "appearance", "Whole look")
            self.revise(event, "skirt", look, mark)
        roster = measurement.freeze_roster(self.c, event, "skirt", feature_id=FEATURE,
            qualifier="skirt", rule_revision=self.rule_revision, scope=SCOPE, level="attribute",
            unit="appearance", bindings=bindings, **META)
        assignments = {name: {a: a in members for a in "ab"} for name, members in choices.items()}
        rev = measurement.measure(self.c, event, "skirt", roster_revision=roster,
                                  scenarios=assignments, **META)
        pins = {"forms": dependencies.measurement(event, rev)}
        matches = {"skirt": dict(left="forms", right="skirt")}
        other = {"skirt": "10"}
        if with_coat:
            for look in "ab":
                self.revise(event, "coat", look, "1")
            coat = measurement.freeze_roster(self.c, event, "coat", feature_id=FEATURE,
                qualifier="coat", rule_revision=self.rule_revision, scope=SCOPE, level="attribute",
                unit="appearance", bindings=bindings, **META)
            rev = measurement.measure(self.c, event, "coat", roster_revision=coat,
                                      scenarios=assignments, **META)
            pins["coat"] = dependencies.measurement(event, rev)
            matches["coat"] = dict(left="coat", right="coat")
            other["coat"] = "11"
        left = collection.build(self.c, event, pins, scenarios={n: "chosen" for n in pins})
        return aligned(left, self.event("R", other), matches)

    def test_reversal_overrides_point_in_both_row_orders(self):
        pair = self.disputed({"chosen": "b", "other": "a"})
        row, check = prevalence(pair), sensitivity(pair)
        self.assertEqual(row["summary"]["contrast"]["difference_pp"], 50)
        for results in ([row, check], [check, row], [check]):
            out = findings.summarize(pair, results)
            item, = out["findings"]
            self.assertEqual(item["contrast"], dict(direction="unresolved", difference_pp=None,
                                                    bounds_pp=[-50, 50]))
            self.assertEqual(item["sensitivity_ids"], [check["id"]])
            self.assertEqual(item["counts"]["left"]["excluded"], 1)
            self.assertEqual(item["counts"]["left"]["eligible"], 1)
            self.assertEqual(out["questions"]["skirt"]["left"]["alias"], "forms")
            self.assertIn("from -50 to +50", item["statement"])
            self.assertNotIn("higher", item["statement"])
            self.assertNotIn("equal", item["statement"])
            self.assertEqual(out["sections"]["inconclusive"], [item["id"]])
            self.assertFalse(out["sections"]["differences"])
            self.assertFalse(out["sections"]["one_sided"])
            self.assertEqual(item["selected_presence"], "right_only")
            self.assertEqual(item["presence"], "unresolved")

    def test_missing_sensitivity_cannot_resolve_a_disputed_comparison(self):
        pair = self.disputed({"chosen": "b", "other": "a"})
        item, = findings.summarize(pair, [prevalence(pair)])["findings"]
        self.assertEqual(item["status"], "withheld")
        self.assertIsNone(item["contrast"]["difference_pp"])

    def test_joint_envelope_controls_comparison_separately_from_prevalence(self):
        pair = self.disputed({"chosen": "b", "other": "a"}, with_coat=True)
        row = joint(pair)
        self.assertEqual(row["summary"]["contrast"]["difference_pp"], 50)
        out = findings.summarize(pair, [row, prevalence(pair, "coat"), sensitivity(pair, "coat")])
        item = next(f for f in out["findings"] if f["measure"] == "joint")
        self.assertEqual(item["contrast"]["bounds_pp"], [-50, 50])
        self.assertEqual(item["status"], "inconclusive")
        self.assertIn("unresolved", item["statement"])
        self.assertNotIn("higher", item["statement"])
        self.assertEqual(item["presence"], "unresolved")
        self.assertNotIn(item["id"], out["sections"]["shared"])
        self.assertEqual(len(out["sections"]["shared"]), 1)

    def test_one_empty_alternative_withholds_even_with_exact_selected_counts(self):
        pair = self.disputed({"chosen": "a", "empty": ""})
        out = findings.summarize(pair, [prevalence(pair), sensitivity(pair)])
        item, = out["findings"]
        self.assertEqual(item["status"], "withheld")
        self.assertIsNone(item["contrast"]["bounds_pp"])
        self.assertEqual(item["counts"]["left"]["eligible"], 1)
        self.assertNotIn("lower", item["statement"])
        self.assertFalse(out["sections"]["shared"])

    def test_empty_selection_cannot_support_an_absence(self):
        pair = self.disputed({"chosen": "", "other": "ab"})
        out = findings.summarize(pair, [prevalence(pair), sensitivity(pair)])
        item, = out["findings"]
        self.assertEqual(item["status"], "withheld")
        self.assertEqual(item["selected_presence"], "withheld")
        self.assertEqual(item["counts"]["left"]["excluded"], 2)
        self.assertFalse(out["sections"]["one_sided"])

    def test_touching_zero_remains_inconclusive(self):
        pair = self.disputed({"chosen": "b", "other": "ab"})
        item, = findings.summarize(pair, [sensitivity(pair), prevalence(pair)])["findings"]
        self.assertEqual(item["contrast"]["bounds_pp"], [0, 50])
        self.assertEqual(item["status"], "inconclusive")
        self.assertNotIn("higher", item["statement"])

    def test_bad_envelope_never_gives_a_direction(self):
        pair = self.disputed({"chosen": "a", "other": "b"})
        row = sensitivity(pair)
        row["summary"]["envelope"]["direction"] = "lower"
        with self.assertRaises(ValueError):
            findings.summarize(pair, [prevalence(pair), row])

    def test_material_family_exception_keeps_own_population(self):
        pair = aligned(self.event("L", {"skirt": "100"}), self.event("R", {"skirt": "10"}))
        check = sensitivity(pair, families={"possible": {"left": ["b", "c"]}})
        out = findings.summarize(pair, [prevalence(pair), check])
        item, = out["findings"]
        self.assertTrue(item["family_sensitive"])
        self.assertEqual(item["status"], "inconclusive")
        self.assertIn("family omission", item["statement"])
        self.assertEqual(item["family_omissions"][0]["omitted"], {"left": ["b", "c"]})
        self.assertEqual(item["family_omissions"][0]["contrast"]["difference_pp"], -50)
        self.assertNotIn("higher", item["statement"])
        self.assertEqual(item["counts"]["left"]["eligible"], 3)
        self.assertEqual(item["selection"], "exploratory")
        self.assertEqual(out["sections"]["differences"], [])
        self.assertEqual(out["priorities"]["investigation"][0]["tier"], "check_direction")
