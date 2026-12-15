"""Synthetic fixed pairs, conditional assignments and separate placement checks."""

from copy import deepcopy
from fractions import Fraction
from itertools import product
import json

from runway_core import collection, dependencies, evidence, measurement, observations, sequence
from runway_core.compare import sensitivity
from tests.phase8_fixture import FEATURE, META, SCOPE, PairFixture


WALK = dict(name="walk", kind="reconciled")
REQUEST = dict(question="skirt")
WITHHELD = dict(bounds_pp=None, difference_pp=None, direction="withheld")
MARGINS = dict(lower_pp=-5, upper_pp=10, justification="Synthetic visual references",
               predeclared=True)


def align(left, right, name="skirt"):
    from runway_core.compare import alignment

    aliases = dict(left=next(iter(left["questions"])), right=next(iter(right["questions"])))
    return alignment.align(left, right, {name: aliases})


def one(pair, name="skirt", **options):
    result = sensitivity.analyze(pair, dict(question=name, **options))
    row, = result["results"]
    return row


class Sensitivity(PairFixture):
    def pair(self, left, right, *, orders=False):
        a = self.event("L", {"skirt": left})
        b = self.event("R", {"skirt": right})
        if orders:
            a, b = (sequence.with_orders(self.c, d) for d in (a, b))
        return align(a, b)

    def test_selected_counts_signed_bounds_ledgers_and_deterministic_replay(self):
        pair = self.pair("0-00", "1?11")
        request = dict(REQUEST)
        before = deepcopy((pair, request))
        result = sensitivity.analyze(pair, request)
        row, = result["results"]
        self.assertEqual((row["module"], row["kind"], row["question_ids"], row["status"]),
                         ("sensitivity", "sensitivity", ["skirt"], "descriptive"))
        self.assertEqual(row["request"], request)
        self.assertEqual(row["limitations"], result["limitations"])
        self.assertTrue(all(isinstance(v, str) for v in row["limitations"]))
        summary = row["summary"]
        expected = dict(difference_pp=None, bounds_pp=[50, 100], direction="higher")
        self.assertEqual(summary["contrast"], expected)
        self.assertEqual(summary["envelope"], expected)
        self.assertEqual(summary["offset_to_zero_pp"], -50)
        self.assertEqual(row["support"], dict(left=[], right=["a", "c", "d"]))
        self.assertEqual(row["counterexamples"], dict(left=["a", "c", "d"], right=[]))
        self.assertEqual(row["unresolved"], dict(left=["b"], right=["b"]))
        self.assertEqual(summary["left"]["not_examined"], 1)
        self.assertEqual(summary["right"]["indeterminate"], 1)
        self.assertEqual(summary["population"]["left"]["unregistered"], 0)
        for index, side in enumerate(("left", "right")):
            q = pair[side]["questions"]["skirt"]
            self.assertEqual(row["pins"][index], q["pin"])
            self.assertEqual(summary[side], q["payload"]["reports"]["fixed"]["counts"])
            self.assertEqual(summary["ledgers"][side]["fixed"]["members"],
                             q["payload"]["reports"]["fixed"]["members"])
        self.assertEqual(len(row["pins"]), 2)
        self.assertEqual((pair, request), before)
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(result, sensitivity.analyze(pair, request))
        summary["left"]["eligible"] = 999
        row["request"]["question"] = "changed"
        self.assertEqual((pair, request), before)

    def test_sign_reversal_with_missing_classifications(self):
        s = one(self.pair("1?0", "0-1"))["summary"]
        self.assertEqual(s["contrast"]["direction"], "unresolved")
        self.assertEqual(s["possible_directions"], ["lower", "equal", "higher"])
        self.assertEqual(s["relation"], "unresolved")
        self.assertIsNone(s["contrast"]["difference_pp"])
        self.assertEqual(s["envelope"]["bounds_pp"], [-100 / 3, 100 / 3])

    def test_touching_zero_is_neither_direction_nor_equality(self):
        s = one(self.pair("10", "1?"))["summary"]
        self.assertEqual(s["envelope"], dict(direction="unresolved", bounds_pp=[0, 50],
                                             difference_pp=None))
        self.assertEqual(s["possible_directions"], ["equal", "higher"])
        self.assertEqual(s["relation"], "unresolved")

    def test_equality_impossible_despite_zero_in_the_interval(self):
        s = one(self.pair("10", "10?"))["summary"]
        self.assertEqual(s["envelope"]["direction"], "unresolved")
        self.assertEqual(s["possible_directions"], ["lower", "higher"])
        self.assertEqual(s["relation"], "different")
        self.assertEqual(s["stability"]["status"], "unsupported")

    def test_small_integer_limits_against_full_enumeration(self):
        from runway_core.compare.sensitivity._ranges import summarize

        def bases():
            for n in range(1, 6):
                for p in range(n + 1):
                    for u in range(n - p + 1):
                        yield dict(present=p, unresolved=u, eligible=n)

        def shares(c):
            return [Fraction(i, c["eligible"]) for i in
                    range(c["present"], c["present"] + c["unresolved"] + 1)]

        for a, b in product(bases(), repeat=2):
            answer = summarize(dict(left={"a": a}, right={"b": b}), dict(left="a", right="b"))
            diffs = [100 * (y - x) for x, y in product(shares(a), shares(b))]
            signs = {"higher" if d > 0 else "lower" if d < 0 else "equal" for d in diffs}
            self.assertEqual(set(answer["possible_directions"]), signs)
            self.assertEqual(answer["envelope"]["bounds_pp"], [float(min(diffs)), float(max(diffs))])
            self.assertEqual(answer["envelope"]["direction"],
                             next(iter(signs)) if len(signs) == 1 else "unresolved")

    def test_equal_fixed_proportions_do_not_establish_stability(self):
        s = one(self.pair("1100", "01"))["summary"]
        self.assertEqual(s["envelope"], dict(direction="equal", bounds_pp=[0, 0], difference_pp=0))
        self.assertEqual(s["relation"], "equal")
        self.assertEqual(s["stability"], dict(status="unsupported"))
        self.assertIsNone(s["offset_to_zero_pp"])

    def test_margin_assumption_only_on_classification_range(self):
        pair = self.pair("10", "100?")
        for lower, upper, claim in ((-26, 10, "inside"), (-25, 5, "touches_or_crosses"),
                                    (-10, 5, "touches_or_crosses")):
            margins = dict(MARGINS, lower_pp=lower, upper_pp=upper)
            check = one(pair, margins=margins)["summary"]["stability"]
            self.assertEqual(check["status"], "unsupported")
            self.assertEqual(check["classification_envelope"], claim)
            self.assertEqual(check["margins"], margins)

    def test_signed_decrease_outside_declared_limits(self):
        s = one(self.pair("111", "0?"), margins=MARGINS)["summary"]
        self.assertEqual(s["envelope"]["direction"], "lower")
        self.assertEqual(s["offset_to_zero_pp"], 50)
        self.assertEqual(s["stability"]["classification_envelope"], "outside")
        self.assertIsNone(s["contrast"]["difference_pp"])

    def test_unsupported_requests_and_invalid_margins(self):
        pair = self.pair("1", "1")
        for request in (None, {}, dict(question="unknown"), dict(REQUEST, p_value=True),
                        dict(REQUEST, scenarios=[]), dict(REQUEST, stability=True)):
            with self.subTest(request=request), self.assertRaises(ValueError):
                sensitivity.analyze(pair, request)
        for bad in (None, {}, dict(MARGINS, justification=" "), dict(MARGINS, predeclared=1),
                    dict(MARGINS, predeclared=False), dict(MARGINS, lower_pp=1),
                    dict(MARGINS, upper_pp=True), dict(MARGINS, lower_pp=float("-inf")),
                    dict(MARGINS, upper_pp=float("nan")), dict(MARGINS, p_value=0)):
            with self.subTest(margins=bad), self.assertRaises(ValueError):
                one(pair, margins=bad)

    def test_blocked_question_and_same_event_rejected(self):
        left = self.event("L", {"skirt": "1"})
        right = self.event("R", {"coat": "0"})
        pair = align(left, right)
        self.assertEqual(pair["matches"]["skirt"]["status"], "blocked")
        with self.assertRaises(ValueError):
            one(pair)
        pair["matches"]["skirt"].update(status="comparable", right="skirt")
        with self.assertRaises(ValueError):
            one(dict(pair, right=left))

    def test_repeated_family_changes_only_the_omission_population(self):
        pair = self.pair("11100", "1001")
        groups = {"repeat": {"left": ["a", "b", "c"]}, "narrow": {"left": ["a", "b"]},
                  "none left": {"left": list("abcde")}, "both": {"left": ["a"], "right": ["b"]}}
        original = one(pair)["summary"]
        row = one(pair, families=groups, margins=MARGINS)
        s = row["summary"]
        self.assertEqual(row["status"], "exploratory")
        self.assertEqual(s["envelope"], original["envelope"])
        self.assertEqual(s["contrast"]["difference_pp"], -10)
        self.assertEqual(s["stability"]["classification_envelope"], "outside")
        alternatives = s["families"]["alternatives"]
        self.assertEqual(set(alternatives), set(groups))
        self.assertEqual(alternatives["repeat"]["envelope"]["difference_pp"], 50)
        self.assertEqual(alternatives["repeat"]["right"], s["right"])
        self.assertEqual(alternatives["narrow"]["left"]["eligible"], 3)
        self.assertEqual(alternatives["none left"]["envelope"], WITHHELD)
        self.assertEqual(alternatives["both"]["omitted"], groups["both"])
        self.assertEqual(alternatives["both"]["right"]["present"], 2)
        self.assertEqual(row["support"]["left"], ["a", "b", "c"])
        self.assertNotIn("families", original)

    def test_family_preserves_missingness_excludes_only_the_named_cases(self):
        s = one(self.pair("01?-", "1"), families={"assumed": {"left": ["a", "b"]}})["summary"]
        after = s["families"]["alternatives"]["assumed"]
        self.assertEqual(after["left"]["missing_ids"], ["d"])
        self.assertEqual(after["left"]["indeterminate"], 1)
        self.assertIsNone(after["left"]["resolved_share"])
        self.assertEqual(after["envelope"]["bounds_pp"], [0, 100])

    def test_reject_ambiguous_or_invalid_family_assumptions(self):
        pair = self.pair("11", "0")
        for bad in ({}, None, {"repeat": {}}, {"repeat": {"right": ["b"]}},
                    {"repeat": {"left": []}}, {"repeat": {"left": ["a", "a"]}},
                    {"repeat": {"left": "ab"}}, {"repeat": {"other": ["a"]}},
                    {"": {"right": ["a"]}}, {"repeat": {"left": ("a", "b")}}):
            with self.subTest(families=bad), self.assertRaises(ValueError):
                one(pair, families=bad)

    def test_equal_prevalence_different_placement_and_counterfactual_swap(self):
        pair = self.pair("11100", "10101", orders=True)
        swap = dict(kind="hypothetical", name="grouped", positions=list("acebd"),
                    basis="What if the three occurrences opened together?")
        row = one(pair, orders=dict(left=[WALK], right=[WALK, swap]))
        self.assertEqual(row["summary"]["envelope"]["direction"], "equal")
        self.assertEqual(row["status"], "exploratory")
        order = row["summary"]["orders"]
        base, alternative = order["comparisons"]
        self.assertEqual(order["left"]["scenarios"][0]["run_lengths"], [3])
        self.assertEqual(order["right"]["scenarios"][0]["run_lengths"], [1, 1, 1])
        self.assertEqual(base["run_count_difference"], 2)
        self.assertFalse(base["same_occurrence_positions"])
        self.assertFalse(base["hypothetical"])
        self.assertTrue(alternative["counterfactual"])
        self.assertTrue(alternative["same_occurrence_positions"])
        self.assertEqual(alternative["run_count_difference"], 0)
        self.assertEqual({(p["event_id"], p["order_id"]) for p in row["pins"]
                          if p["kind"] == "order"},
                         set(product(("L", "R"), ("ab", "bc", "cd", "de"))))

    def test_missing_center_remains_open_across_linked_pairs(self):
        pair = self.pair("1?1", "111", orders=True)
        spec = dict(positions=list("abc"), kind="hypothetical", basis="Resolve the middle once")
        alternatives = [dict(spec, name=status, assignments={"skirt": {"b": status}})
                        for status in ("present", "absent")]
        row = one(pair, orders=dict(left=[WALK] + alternatives, right=[WALK]))
        self.assertEqual(row["support"]["left"], ["a", "c"])
        self.assertEqual(row["unresolved"]["left"], ["b"])
        s = row["summary"]
        self.assertEqual(s["contrast"]["bounds_pp"], [0, 100 / 3])
        orders = s["orders"]
        self.assertEqual([r["run_count_difference"] for r in orders["comparisons"]], [None, 0, -1])
        spans = [r["spans"][0] for r in orders["left"]["scenarios"]]
        self.assertEqual([r["transition"]["count"] for r in spans], [None, 2, 0])
        self.assertEqual([len(r["returns"]) for r in spans], [0, 0, 1])

    def test_incomplete_precedence_tie_and_unknown_gap_do_not_create_adjacency(self):
        left = self.event("L", {"skirt": "1111"})
        right = self.event("R", {"skirt": "1111"})
        evidence.record_order(self.c, "L", "bc", before_view="v-b", after_view="v-c",
                              source_id="studio", locator="urn:synthetic:L", kind="reconciled",
                              status="disputed", basis="Uncertain cut", reviewer="alignment",
                              expected_revision=1, alternative="Reverse order")
        pair = align(sequence.with_orders(self.c, left), sequence.with_orders(self.c, right))
        tie = dict(name="tie", kind="hypothetical", basis="Simultaneous entrance",
                   positions=["a", ["b", "c"], "d"])
        s = one(pair, orders=dict(left=[WALK, tie], right=[WALK]))["summary"]
        a, b = s["orders"]["left"]["scenarios"]
        self.assertIsNone(a["positions"])
        self.assertEqual(a["spans"], [])
        self.assertEqual([span["positions"] for span in b["spans"]], [["a"], ["d"]])
        for case in s["orders"]["comparisons"]:
            self.assertTrue(case["withheld_reason"])
            self.assertIsNone(case["run_count_difference"])
        # The fixture has a verified complete event. Inserting a gap contradicts that record.
        invalid = dict(tie, positions=["a", {"gap": "unknown"}, "b", "c", "d"])
        with self.assertRaises(ValueError):
            one(pair, orders=dict(left=[invalid], right=[WALK]))

    def test_never_assume_id_order_or_accept_injected_positions(self):
        pair = self.pair("11", "11")
        with self.assertRaises(ValueError):
            one(pair, orders=dict(left=[WALK], right=[WALK]))
        for side in ("left", "right"):
            pair[side] = sequence.with_orders(self.c, pair[side])
        for bad in ({}, dict(left=[WALK]), dict(left=[], right=[WALK]),
                    dict(left=[dict(WALK, positions=["a", "b"])], right=[WALK]),
                    dict(left=[WALK, WALK], right=[WALK])):
            with self.subTest(orders=bad), self.assertRaises(ValueError):
                one(pair, orders=bad)

    def test_documented_omission_is_not_an_unresolved_registered_member(self):
        # Keep two registered sightings with an unavailable intervening look.
        evidence.intake(self.c, dict(
            event=dict(event_id="L", scope=SCOPE, verified_total=3, total_basis="Synthetic census",
                       sequence_gaps=1, gap_basis="One uncaptured walk"),
            sources=[dict(source_id="studio", medium="photo", locator="urn:synthetic", version="v1")],
            appearances=[dict(appearance_id=a, walk_id=a, basis="Synthetic") for a in "ac"],
            slots=[dict(slot_id=a, capture_id=a, source_id="studio", kind="photo",
                        locator="urn:synthetic:" + a, views=[dict(view_id="v-" + a,
                        subject_id="wearer", usable=True)]) for a in "ac"]))
        for a in "ac":
            evidence.review(self.c, "L", "v-" + a, "matched", a, reviewer="r", basis="Synthetic",
                            expected_revision=0)
            observations.add_entity(self.c, "L", a, "look-" + a, "appearance", "Whole look")
            self.revise("L", "skirt", a, "1")
        evidence.record_order(self.c, "L", "ac", before_view="v-a", after_view="v-c",
                              source_id="studio", locator="urn:synthetic", kind="reconciled",
                              reviewer="r", basis="Observed precedence only")
        roster = measurement.freeze_roster(self.c, "L", "skirts", feature_id=FEATURE,
                    rule_revision=self.rule_revision, scope=SCOPE, level="attribute",
                    unit="appearance", bindings=[dict(appearance_id=a, entity_id="look-" + a)
                                                 for a in "ac"], qualifier="skirt", **META)
        count = measurement.measure(self.c, "L", "count", roster_revision=roster, **META)
        left = collection.build(self.c, "L", {"skirts": dependencies.measurement("L", count)})
        right = self.event("R", {"skirt": "11"})
        pair = align(sequence.with_orders(self.c, left), sequence.with_orders(self.c, right))
        gap = dict(name="gap", kind="hypothetical", basis="One omitted appearance",
                   positions=["a", None, "c"])
        s = one(pair, orders=dict(left=[WALK, gap], right=[WALK]))["summary"]
        self.assertEqual(s["population"]["left"]["unregistered"], 1)
        self.assertEqual(s["left"]["unresolved"], 0)
        self.assertEqual(s["left"]["eligible"], 2)
        self.assertEqual(s["envelope"]["direction"], "equal")
        walk, assumed = s["orders"]["left"]["scenarios"]
        self.assertIsNone(walk["positions"])
        span, = assumed["spans"]
        self.assertEqual(span["counts"]["missing_positions"], 1)
        self.assertEqual(span["transition"]["hits"], [])
        self.assertEqual(span["returns"], [])
        self.assertTrue(all(c["withheld_reason"] for c in s["orders"]["comparisons"]))


class Eligibility(PairFixture):
    def bags(self, event, marks, scenarios, selected="first"):
        """One string per look. Each character is a bag. X leaves a target unmapped."""
        looks = self.event(event, {"skirt": "-" * len(marks)})["appearances"]
        feature = "bag_support"
        rule = observations.rule(self.c, feature)["rule_revision"]
        targets, bindings = [], []
        for look, units in zip(looks, marks):
            wearer = "wearer-" + look
            observations.add_entity(self.c, event, look, wearer, "subject", "Synthetic wearer")
            for index, mark in enumerate(units):
                key = f"bag-{look}{index}"
                targets.append(dict(target_id=key, feature=feature, unit=f"bag-{index}", region="strap",
                                    appearance_id=look, side="unspecified", eligibility="unknown",
                                    basis="Synthetic alternatives", requirement="Check load path"))
                if mark == "X":
                    continue
                observations.add_entity(self.c, event, look, key, "physical_item", "Synthetic bag",
                                        subject_id=wearer)
                bindings.append(dict(target_id=key, entity_id=key))
                args = self.c, event, key, feature, "present" if mark == "1" else "absent"
                fields = dict(origin="human", rule_revision=rule, method="fixture", region="strap",
                              reason="Synthetic example", evidence=[dict(view_id="v-" + look,
                                  match_revision=1, visibility="clear", clue="Full load path")])
                if mark == "1":
                    fields.update(value="Shared support")
                else:
                    fields.update(negative_coverage="Only hand support")
                review = observations.record(*args, stage="assisted", author="reader",
                                             unproposed=True, **fields)
                observations.record(*args, stage="adjudication", author="adjudicator",
                                    inputs=[review], **fields)
        evidence.intake(self.c, dict(event=dict(event_id=event), targets=targets))
        roster = measurement.freeze_roster(self.c, event, "bags", feature_id=feature,
                    rule_revision=rule, scope="Registered bags", level="attribute",
                    unit="target", bindings=bindings, **META)
        assignments = {name: {t["target_id"]: flag == "1" for t, flag in zip(targets, flags)}
                       for name, flags in scenarios.items()}
        revision = measurement.measure(self.c, event, "support", roster_revision=roster,
                                       scenarios=assignments, **META)
        alias = "local-" + event
        return collection.build(self.c, event, {alias: dependencies.measurement(event, revision)},
                                scenarios={alias: selected})

    def test_every_joint_assignment_including_duplicate_names_and_mixed_member_roles(self):
        left = self.bags("L", ["10", "0"], dict(first="110", second="100", same="110"))
        right = self.bags("R", ["10", "0"], dict(first="100", second="010"))
        pair = align(left, right, "load")
        row = one(pair, "load", families={"assumption": {"left": ["a"]}})
        s = row["summary"]
        self.assertEqual(row["support"], dict(left=["a"], right=["a"]))
        self.assertEqual(row["counterexamples"], dict(left=["a"], right=[]))
        self.assertEqual(s["left"]["eligible"], 2)
        self.assertEqual(s["unit"], "target")
        self.assertEqual(s["contrast"]["difference_pp"], 50)
        self.assertEqual(s["envelope"], dict(difference_pp=None, bounds_pp=[-100, 50],
                                             direction="unresolved"))
        self.assertEqual(s["possible_directions"], ["lower", "equal", "higher"])
        self.assertEqual({(x["left"], x["right"]) for x in s["alternatives"]},
                         set(product(("first", "second", "same"), ("first", "second"))))
        self.assertEqual(s["ledgers"]["left"]["first"]["excluded_slots"][0]["target_id"], "bag-b0")
        self.assertEqual(s["ledgers"]["right"]["first"]["exclusions"], {"scenario": 2})
        family = s["families"]["alternatives"]["assumption"]
        self.assertEqual(family["left"]["eligible"], 0)
        self.assertEqual(family["envelope"], WITHHELD)
        self.assertEqual(len(family["alternatives"]), 6)

    def test_alternative_reverses_sign_but_no_assignment_yields_equality(self):
        left = self.bags("L", "10", dict(first="01", swapped="10"))
        right = self.bags("R", "10", dict(first="11"))
        s = one(align(left, right, "load"), "load", margins=MARGINS)["summary"]
        self.assertEqual(s["contrast"]["direction"], "higher")
        self.assertEqual(s["envelope"]["bounds_pp"], [-50, 50])
        self.assertEqual(s["envelope"]["direction"], "unresolved")
        self.assertEqual(s["possible_directions"], ["lower", "higher"])
        self.assertEqual(s["relation"], "different")
        self.assertEqual(s["stability"]["classification_envelope"], "touches_or_crosses")

    def test_unchanged_sign_with_different_denominators_is_not_a_point(self):
        left = self.bags("L", "10", dict(first="01", both="11"))
        right = self.bags("R", "1", dict(first="1"))
        s = one(align(left, right, "load"), "load")["summary"]
        self.assertEqual(s["contrast"]["difference_pp"], 100)
        self.assertEqual(s["envelope"], dict(direction="higher", bounds_pp=[50, 100],
                                             difference_pp=None))
        self.assertEqual(s["offset_to_zero_pp"], -50)

    def test_empty_alternative_blocks_the_envelope_even_when_selection_is_resolved(self):
        left = self.bags("L", "10", dict(first="11", empty="00"))
        right = self.bags("R", "1", dict(first="1"))
        row = one(align(left, right, "load"), "load", margins=MARGINS)
        s = row["summary"]
        self.assertEqual(s["contrast"]["direction"], "higher")
        self.assertEqual(s["envelope"], WITHHELD)
        self.assertEqual(s["stability"]["classification_envelope"], "withheld")
        self.assertEqual(row["status"], "withheld")
        self.assertIsNone(s["possible_directions"])
        self.assertEqual(s["ledgers"]["left"]["empty"]["counts"]["eligible"], 0)
        self.assertEqual(s["ledgers"]["left"]["empty"]["exclusions"], {"scenario": 2})
        self.assertEqual(len(s["alternatives"]), 2)

    def test_unmapped_alternative_withheld_even_when_omitting_unmapped_look(self):
        left = self.bags("L", "1X", dict(first="10", unknown="11"))
        right = self.bags("R", "0", dict(first="1"))
        s = one(align(left, right, "load"), "load",
                families={"repeat": {"left": ["b"]}})["summary"]
        self.assertEqual(s["contrast"]["difference_pp"], -100)
        self.assertEqual(s["envelope"], WITHHELD)
        self.assertEqual(s["ledgers"]["left"]["unknown"]["counts"]["eligible"], 2)
        self.assertTrue(s["ledgers"]["left"]["unknown"]["withheld_reason"])
        self.assertEqual(s["families"]["alternatives"]["repeat"]["envelope"], WITHHELD)

    def test_selected_withheld_cannot_use_other_assignments_or_positive_descriptions(self):
        left = self.bags("L", "1X", dict(first="11", mapped="10"))
        right = self.bags("R", "1", dict(first="1"))
        row = one(align(left, right, "load"), "load")
        self.assertEqual(row["support"]["left"], [])
        self.assertEqual(row["unresolved"]["left"], ["a", "b"])
        self.assertEqual(row["summary"]["contrast"], WITHHELD)
        self.assertEqual(row["summary"]["envelope"], WITHHELD)
        self.assertEqual(row["summary"]["alternatives"][1]["contrast"]["direction"], "equal")

    def test_nonappearance_units_cannot_establish_runs(self):
        left = self.bags("L", "01", dict(first="11"))
        right = self.bags("R", "10", dict(first="11"))
        pair = align(sequence.with_orders(self.c, left), sequence.with_orders(self.c, right), "load")
        s = one(pair, "load", orders=dict(left=[WALK], right=[WALK]))["summary"]
        self.assertEqual(s["contrast"]["direction"], "equal")
        self.assertTrue(s["orders"]["comparisons"][0]["withheld_reason"])
        self.assertEqual(s["orders"]["left"]["scenarios"][0]["spans"], [])

    def test_altered_unselected_assignment_is_rejected(self):
        left = self.bags("L", "10", dict(first="01", swapped="10"))
        right = self.bags("R", "10", dict(first="11"))
        pair = align(left, right, "load")
        pair["left"]["questions"]["local-L"]["payload"]["reports"]["swapped"]["counts"]["present"] = 0
        with self.assertRaises(ValueError):
            one(pair, "load")
