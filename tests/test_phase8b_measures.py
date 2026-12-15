"""Offline, paired D44/D64 counts and direct-member distributions."""

from collections import Counter
from copy import deepcopy
import json
from string import ascii_lowercase

from runway_core import collection, composition, dependencies, evidence, measurement, observations, visual
from runway_core.compare import measures
from tests.phase8_fixture import META, PairFixture


def paired(left, right, name="q"):
    from runway_core.compare import alignment

    match = dict(left=next(iter(left["questions"])), right=next(iter(right["questions"])))
    return alignment.align(left, right, {name: match})


class Measures(PairFixture):
    def row(self, pair, **options):
        name, = pair["matches"]
        request = dict(question=name, **options)
        before = deepcopy((pair, request))
        out = measures.analyze(pair, request)
        self.assertEqual((pair, request), before)
        self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)
        row, = out["results"]
        self.assertEqual(row["module"], "measures")
        self.assertEqual(row["request"], request)
        self.assertEqual(row["question_ids"], [name])
        self.assertEqual(row["kind"], request.get("kind", "prevalence"))
        self.assertEqual(row["limitations"], out["limitations"])
        self.assertTrue(set(pair["matches"][name]["cautions"]) <= set(out["limitations"]))
        pins = []
        for side in ("left", "right"):
            alias = pair["matches"][name][side]
            local, = composition.analyze(pair[side], dict(request, question=alias))["results"]
            pins.extend(local["pins"])
            ledger = row["summary"]["composition"][side]
            self.assertEqual(ledger["id"], local["id"])
            for key in ("members", "excluded", "exclusions", "coverage", "evidence", "gaps"):
                self.assertEqual(ledger[key], local["summary"][key])
            for role in ("support", "counterexamples", "unresolved"):
                self.assertEqual(row[role][side], local[role])
            q = pair[side]["questions"][alias]
            counts = q["payload"]["reports"][q["scenario"]]["counts"]
            self.assertEqual(row["summary"].get("prevalence", row["summary"])[side], counts)
        self.assertEqual(row["pins"], pins)
        return row


class Prevalence(Measures):
    def data(self, left, right):
        return paired(self.event("L", {"skirt": left}), self.event("R", {"skirt": right}), "skirt")

    def test_unequal_sizes_equal_counts_and_local_aliases(self):
        def renamed(event, alias, marks):
            pin = self.event(event, {"skirt": marks})["questions"]["skirt"]["pin"]
            return collection.build(self.c, event, {alias: pin})

        pair = paired(renamed("L", "left alias", "11000"), renamed("R", "right alias", "011"), "skirt")
        row = self.row(pair)
        self.assertEqual(row["status"], "descriptive")
        self.assertEqual(row["support"], dict(left=["a", "b"], right=["b", "c"]))
        self.assertEqual(row["counterexamples"], dict(left=["c", "d", "e"], right=["a"]))
        self.assertEqual(row["summary"]["grain"], "appearance")
        delta = row["summary"]["contrast"]
        self.assertEqual(delta["direction"], "higher")
        self.assertAlmostEqual(delta["difference_pp"], 100 * (2/3 - 2/5))
        self.assertEqual(row, self.row(json.loads(json.dumps(pair))))
        row["summary"]["composition"]["left"]["members"].clear()
        self.assertEqual(len(pair["left"]["questions"]["left alias"]["payload"]["reports"]
                             ["fixed"]["members"]), 5)

    def test_identical_label_and_count_different_evidence(self):
        pair = self.data("100", "001")
        row = self.row(pair, kind="prevalence")
        self.assertEqual(row["summary"]["contrast"]["direction"], "equal")
        self.assertEqual(row["support"], dict(left=["a"], right=["c"]))
        for side, look in (("left", "a"), ("right", "c")):
            data = row["summary"]["composition"][side]
            member, = [m for m in data["members"] if m["status"] == "present"]
            link = data["evidence"][member["slots"][0]]
            self.assertEqual(link["observation_pin"]["event_id"], pair[side]["event_id"])
            self.assertEqual(link["evidence"][0]["view_id"], "v-" + look)
        other = self.row(paired(pair["right"], pair["left"], "skirt"), kind="prevalence")
        self.assertNotEqual(row["id"], other["id"])
        self.assertEqual(other["support"], dict(left=["c"], right=["a"]))

    def test_overlapping_questions_retain_separate_denominators_and_pins(self):
        from runway_core.compare import alignment

        left = self.event("L", {"skirt": "110", "coat": "101"})
        right = self.event("R", {"skirt": "11", "coat": "1-"})
        pair = alignment.align(left, right, {k: dict(left=k, right=k) for k in ("skirt", "coat")})
        skirt, coat = (measures.analyze(pair, dict(question=q))["results"][0] for q in ("skirt", "coat"))
        self.assertEqual(skirt["support"]["left"], ["a", "b"])
        self.assertEqual(coat["support"]["left"], ["a", "c"])
        self.assertEqual(skirt["summary"]["right"]["minimum"], 1)
        self.assertEqual(coat["summary"]["right"]["minimum"], .5)
        self.assertEqual(coat["unresolved"]["right"], ["b"])
        for row in (skirt, coat):
            name, = row["question_ids"]
            self.assertEqual(row["pins"], [d["questions"][name]["pin"] for d in (left, right)])

    def test_unknowns_and_observable_resolved_bases(self):
        row = self.row(self.data("1?0-", "1100"))
        self.assertEqual(row["unresolved"], dict(left=["b", "d"], right=[]))
        s = row["summary"]
        self.assertEqual((s["left"]["not_examined"], s["left"]["indeterminate"]), (1, 1))
        self.assertEqual(s["contrast"], dict(difference_pp=None, bounds_pp=[-25, 25],
                                             direction="unresolved"))
        resolved = s["conditional"]["resolved"]
        self.assertEqual(resolved["left"], dict(present=1, denominator=2, share=.5))
        self.assertEqual(resolved["contrast"]["difference_pp"], 0)
        observable = s["conditional"]["observable"]
        self.assertEqual(observable["left"]["denominator"], 3)
        self.assertEqual(observable["contrast"]["bounds_pp"], [-100/6, 100/6])

    def test_bounds_touching_zero_allow_equality_at_either_end(self):
        pair = self.data("1?", "10")
        for bounds in ([-50, 0], [0, 50]):
            s = self.row(pair)["summary"]
            self.assertEqual(s["contrast"], dict(difference_pp=None, bounds_pp=bounds,
                                                 direction="unresolved"))
            pair = paired(pair["right"], pair["left"], "skirt")

    def test_robust_direction_still_has_no_point(self):
        summary = self.row(self.data("111-", "100?"))["summary"]
        self.assertEqual(summary["contrast"], dict(difference_pp=None, bounds_pp=[-75, -25],
                                                   direction="lower"))

    def test_no_resolved_or_observable_coverage(self):
        s = self.row(self.data("--", "??"))["summary"]
        self.assertEqual(s["contrast"]["bounds_pp"], [-100, 100])
        for estimate in s["conditional"].values():
            self.assertEqual(estimate["contrast"]["direction"], "withheld")
            self.assertIsNone(estimate["contrast"]["bounds_pp"])

    def test_blocked_or_different_definitions_and_stale_inputs(self):
        pair = self.data("1", "0")
        match = pair["matches"]["skirt"]
        match.update(status="blocked", reasons=["Unmatched protocol"])
        with self.assertRaises(ValueError):
            measures.analyze(pair, {"question": "skirt"})
        match.update(status="comparable", reasons=[])
        for bad in ({}, None, {"question": "missing"}, {"question": "skirt", "kind": "numeric"},
                    {"question": "skirt", "unit": "design"}, {"question": "skirt", "kind": "test"}):
            with self.subTest(request=bad), self.assertRaises(ValueError):
                measures.analyze(pair, bad)
        for other in (pair["left"], self.event("C", {"coat": "0"})):
            with self.assertRaises(ValueError):
                measures.analyze(paired(pair["left"], other), {"question": "q"})
        pair["right"]["questions"]["skirt"]["current"] = False
        with self.assertRaises(ValueError):
            measures.analyze(pair, {"question": "skirt"})


class Distributions(Measures):
    """Add directly measured items or pairs to the two in-memory synthetic walks."""

    def setUp(self):
        super().setUp()
        self.rules = visual.install_rules(self.c, ["garments", "styling"])["revisions"]

    def describe(self, event, feature, rows, *, unit="target", value=None, scenario=None):
        looks = self.event(event, {"seed": "--"})["appearances"]
        for look in looks:
            observations.add_entity(self.c, event, look, "wearer-" + look, "subject", "Synthetic")
        basis = "claim" if feature == "garments_bag_dimension" else "visual"
        targets, bindings, positions = [], [], Counter()
        for i, (look, answer, *options) in enumerate(rows):
            key = "member-" + ascii_lowercase[i]
            subject = "wearer-" + look
            observations.add_entity(self.c, event, look, key, "physical_item", "Bag", subject_id=subject)
            region = "whole"
            entity = key
            if feature == "styling_extension":
                region = "hem"
                observations.add_entity(self.c, event, look, "edge-" + key, "component",
                                        "Edge", subject_id=subject)
                entity = observations.add_relationship(self.c, event, "pair-" + key, feature,
                                                        ["edge-" + key, key])
            positions[look] += 1
            targets.append(dict(appearance_id=look, feature=feature, target_id=key, region=region,
                                side="unspecified", unit=f"{unit} {positions[look]}",
                                basis="Synthetic roster", eligibility=options[0] if options else "eligible",
                                requirement="Check the named unit"))
            bindings.append(dict(entity_id=entity, target_id=key))
            if answer is None:
                continue
            status = "absent" if answer == "absent" else "present"
            fields = dict(rule_revision=self.rules[feature], region=region, origin="human",
                          method="fixture", reason="Synthetic evidence", basis=basis)
            if status == "absent":
                fields.update(negative_coverage="Whole unit inspected")
            else:
                fields.update(value=answer)
            if basis == "claim":
                claim = observations.add_claim(self.c, event, "claim-" + key, scope="entity",
                    source_id="studio", locator="urn:synthetic:" + key, statement="Synthetic " + answer,
                    entity_id=entity, appearance_id=look, **META)
                fields.update(claims=[claim])
            else:
                fields.update(evidence=[dict(view_id="v-" + look, match_revision=1, visibility="clear",
                                             clue="Synthetic unit " + key)])
            args = self.c, event, entity, feature, status
            reader = observations.record(*args, stage="assisted", author="reader",
                                         unproposed=True, **fields)
            observations.record(*args, stage="adjudication", author="adjudicator",
                                inputs=[reader], **fields)
        evidence.intake(self.c, dict(event=dict(event_id=event), targets=targets))
        roster = measurement.freeze_roster(self.c, event, "study", feature_id=feature,
            rule_revision=self.rules[feature], scope="Registered synthetic units", level="attribute",
            value=value, basis=basis, unit=unit, bindings=bindings, **META)
        alias = "local-" + event
        disputed = [t["target_id"] for t in targets if t["eligibility"] == "unknown"]
        scenarios = (dict(include=dict.fromkeys(disputed, True), exclude=dict.fromkeys(disputed, False))
                     if disputed else None)
        revision = measurement.measure(self.c, event, "study", roster_revision=roster,
                                       scenarios=scenarios, **META)
        return collection.build(self.c, event, {alias: dependencies.measurement(event, revision)},
                                scenarios={alias: scenario} if scenario else None)

    def data(self, feature, left, right, **options):
        return paired(self.describe("L", feature, left, **options),
                      self.describe("R", feature, right, **options))

    def test_categorical_mix_withheld_prevalence_multiple_units_and_exclusions(self):
        pair = self.data("garments_bag_scale",
                         [("a", "mini"), ("a", "small"), ("b", "mini"), ("b", "small", "excluded")],
                         [("a", "mini"), ("b", "small"), ("a", None)])
        p = self.row(pair)
        self.assertEqual(p["status"], "withheld")
        self.assertIsNone(p["summary"]["contrast"]["bounds_pp"])
        self.assertTrue(p["summary"]["left"]["withheld_reason"])
        self.assertIsNone(p["summary"]["conditional"]["resolved"]["left"])
        row = self.row(pair, kind="categorical")
        self.assertEqual(row["status"], "descriptive")
        s = row["summary"]
        self.assertEqual(s["prevalence"]["contrast"], p["summary"]["contrast"])
        self.assertEqual(s["grain"], "bag_in_state")
        self.assertEqual(s["composition"]["left"]["exclusions"], {"roster": 1})
        self.assertEqual(s["composition"]["left"]["excluded"], ["member-d"])
        self.assertEqual(s["left"]["used"], 3)
        self.assertEqual(s["right"]["used"], 2)
        self.assertEqual(s["coverage_contrast"]["difference_pp"], -100/3)
        self.assertEqual(row["support"], dict(left=["a", "b"], right=["a", "b"]))
        self.assertEqual(row["unresolved"]["right"], ["a"])
        mini = s["contrast"]["mini"]
        self.assertEqual(mini["unit_ids"]["left"], ["member-a", "member-c"])
        self.assertEqual(mini["share"]["difference_pp"], -100/6)
        self.assertEqual(mini["share_of_contributing_looks"]["difference_pp"], -50)
        self.assertEqual(mini["equal_look_difference_pp"], -25)

    def test_empty_eligible_and_empty_conditional_distribution(self):
        pair = self.data("garments_bag_scale", [("a", "mini", "excluded")],
                         [("b", "small")], value="mini")
        row = self.row(pair)
        self.assertEqual(row["status"], "withheld")
        self.assertEqual(row["summary"]["left"]["eligible"], 0)
        self.assertIsNone(row["summary"]["contrast"]["difference_pp"])
        self.assertEqual(row["summary"]["contrast"]["direction"], "withheld")
        self.assertEqual(row["unresolved"]["left"], [])
        cat = self.row(pair, kind="categorical")
        self.assertEqual(cat["status"], "withheld")
        self.assertIsNone(cat["summary"]["left"]["coverage"])
        self.assertEqual(cat["summary"]["contrast"]["small"]["share"]["direction"], "withheld")

    def test_variant_prevalence_and_mix_have_different_denominators(self):
        pair = self.data("garments_bag_scale", [("a", "mini"), ("a", None)],
                         [("a", "mini"), ("a", "small")], value="mini")
        s = self.row(pair, kind="categorical")["summary"]
        self.assertEqual(s["prevalence"]["contrast"]["bounds_pp"], [-50, 0])
        self.assertEqual(s["contrast"]["mini"]["share"]["difference_pp"], -50)
        self.assertEqual(s["contrast"]["small"]["share"]["direction"], "withheld")

    def test_selected_scenarios_and_multiple_roles_in_one_appearance(self):
        args = "garments_bag_scale", [("a", "mini"), ("a", "small", "unknown")]
        pair = paired(self.describe("L", *args, value="mini", scenario="include"),
                      self.describe("R", *args, value="mini", scenario="exclude"))
        row = self.row(pair)
        s = row["summary"]
        self.assertEqual((s["left"]["eligible"], s["right"]["eligible"]), (2, 1))
        self.assertEqual(s["contrast"]["difference_pp"], 50)
        self.assertEqual(row["support"], dict(left=["a"], right=["a"]))
        self.assertEqual(row["counterexamples"], dict(left=["a"], right=[]))
        self.assertEqual(s["composition"]["right"]["exclusions"], dict(scenario=1))
        self.assertEqual(s["composition"]["right"]["assignment"], {"member-b": False})
        self.assertEqual(s["composition"]["left"]["scenario"], "include")

    def test_same_category_mix_with_different_unit_membership_and_depth(self):
        pair = self.data("garments_identity", [("a", "Western shirt"), ("b", "pencil skirt")],
                         [("a", "pencil skirt"), ("b", "Western shirt")])
        with self.assertRaises(ValueError):
            measures.analyze(pair, dict(question="q", kind="categorical"))
        s = self.row(pair, kind="categorical", depth=3)["summary"]
        term = s["contrast"]["garment > upper-body garment > shirt"]
        self.assertEqual(term["share"]["direction"], "equal")
        self.assertEqual(term["unit_ids"], dict(left=["member-a"], right=["member-b"]))
        self.assertEqual(s["left"]["depth"], 3)

    def test_multilabel_overlap_distinct_allocations_and_one_sided_label(self):
        pair = self.data("garments_bag_other_load",
                         [("a", "direct grip, wrist"), ("b", "wrist"), ("a", None, "excluded")],
                         [("a", "wrist"), ("b", "wrist, forearm"), ("b", "direct grip")])
        s = self.row(pair, kind="multilabel")["summary"]
        self.assertTrue(s["left"]["overlapping"])
        self.assertEqual(sum(term["share"] for term in s["left"]["distribution"].values()), 1.5)
        wrist = s["contrast"]["wrist"]
        self.assertEqual(wrist["share"]["difference_pp"], -100/3)
        self.assertEqual(wrist["share_of_contributing_looks"]["difference_pp"], 0)
        self.assertEqual(wrist["occurrence_share"]["difference_pp"], -100/6)
        self.assertNotIn("forearm", s["left"]["distribution"])
        self.assertIsNone(s["contrast"]["forearm"]["unit_ids"]["left"])
        self.assertIsNone(s["contrast"]["forearm"]["share"]["difference_pp"])
        self.assertIsNone(s["contrast"]["forearm"]["equal_look_difference_pp"])
        with self.assertRaises(ValueError):
            measures.analyze(pair, dict(question="q", kind="categorical"))

    def test_disjoint_labels_preserve_both_lists_without_a_rate(self):
        pair = self.data("garments_bag_other_load", [("a", "wrist")], [("b", "elbow")])
        row = self.row(pair, kind="multilabel")
        self.assertEqual(row["status"], "withheld")
        self.assertEqual(set(row["summary"]["contrast"]), {"wrist", "elbow"})
        self.assertEqual(row["support"], dict(left=["a"], right=["b"]))

    def test_numeric_same_center_different_spread_and_coverage(self):
        pair = self.data("garments_bag_dimension",
                         [("a", "width 10 cm"), ("b", "width 20 cm"), ("b", "width 30 cm")],
                         [("a", "width 5 cm"), ("a", "width 35 cm"), ("b", None)])
        row = self.row(pair, kind="numeric", dimension="width", scale="cm")
        self.assertEqual(row["status"], "descriptive")
        self.assertEqual(row["unresolved"]["right"], ["b"])
        s = row["summary"]
        self.assertEqual(s["basis"], "claim")
        self.assertEqual(s["left"]["value_unit"], "cm")
        self.assertEqual(s["contrast"], dict(mean=0, median=0, minimum=-5, maximum=5,
                                             range=10, median_absolute_deviation=5))
        self.assertEqual((s["right"]["used"], s["right"]["eligible"]), (2, 3))
        self.assertEqual(s["prevalence"]["contrast"]["direction"], "withheld")
        self.assertIsNone(s["composition"]["right"]["coverage"]["evidence_coverage"])

    def test_numeric_missing_values_and_cross_event_scale_or_dimension(self):
        feature = "garments_bag_dimension"
        left = self.describe("L", feature, [("a", "width 12 cm")])
        request = dict(kind="numeric", dimension="width", scale="cm")
        missing = self.describe("R", feature, [("a", None)])
        row = self.row(paired(left, missing), **request)
        self.assertEqual(row["status"], "withheld")
        self.assertEqual(row["summary"]["right"]["coverage"], 0)
        self.assertTrue(all(v is None for v in row["summary"]["contrast"].values()))
        for event, amount in (("mm", "width 24 mm"), ("height", "height 24 cm"),
                              ("overflow", "width 1e400 cm")):
            other = self.describe(event, feature, [("b", amount)])
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                measures.analyze(paired(left, other), dict(question="q", **request))

    def test_projections_require_protocol_and_use_ratios_not_pixels(self):
        pair = self.data("styling_extension", [("a", "10 px below (0.5 reference spans)"),
                                              ("a", None, "excluded")],
                         [("a", "40 px below (0.25 reference spans)"), ("b", "25 px below"),
                          ("b", "absent")], unit="pair")
        options = dict(kind="numeric", dimension="below", scale="px", protocol="Front hem, cuff span")
        with self.assertRaises(ValueError):
            measures.analyze(pair, dict(question="q", **options))
        row = self.row(pair, matched_endpoints=True, **options)
        s = row["summary"]
        self.assertEqual(s["grain"], "interface")
        self.assertEqual(s["right"]["value_unit"], "reference spans")
        self.assertEqual(s["contrast"]["mean"], -.25)
        self.assertEqual(s["right"]["used"], 1)
        self.assertEqual(row["counterexamples"]["right"], ["b"])
        self.assertEqual(row["unresolved"]["right"], ["b"])

    def test_incompatible_grains_do_not_compare_descriptions_or_counts(self):
        left = self.describe("L", "garments_bag_scale", [("a", "mini")], value="mini")
        right = self.describe("R", "garments_bag_scale", [("a", "mini")],
                              unit="appearance", value="mini")
        for kind in ("prevalence", "categorical"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                measures.analyze(paired(left, right), dict(question="q", kind=kind))
