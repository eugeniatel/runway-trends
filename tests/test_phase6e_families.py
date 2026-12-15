"""Synthetic D151/D169–174. Exercise actual SQLite review and measurement paths."""

import copy
import json

from runway_core import dependencies as dep, evidence, families, measurement as m, observations as obs
from runway_core import styling, visual
from tests.test_phase5a_measurement import Fixture, META, target


def link(start, end, **extra):
    return dict(reference=start, target=end, selection="named analytical reference",
                alignment="same region, paired frontal landmarks, matched pose and view",
                alternative="pose or illumination", **extra)


class FamilyFixture(Fixture):
    def setUp(self):
        super().setUp()
        self.register(["c"])
        self.rules.update(visual.install_rules(self.c, ["garments", "styling"])["revisions"])
        self.pins = {}
        self.bindings = {}

    def stage(self, alias, feature, values, *, level="attribute", parent=None, side="left",
              region="toe", qualifier="", skip=(), eligibility=None, scenarios=None,
              unit="target", nonhuman=(), unbound=()):
        family = alias if feature == "family_membership" else None
        if family:
            obs.add_family(self.c, "E", alias, scope="toe construction", level=level,
                           parent_id=parent, principle="Synthetic " + alias)
        if feature not in self.bindings:
            targets = [target(look, side=side, region=region, unit="candidate", feature=feature,
                              eligibility=(eligibility or {}).get(look, "eligible"),
                              target_id=("u" if family else alias) + look) for look in values]
            self.bindings[feature] = [b for b in self.targets(*targets) if b["target_id"] not in unbound]
        for look, value in values.items():
            if look in skip:
                continue
            status = {"+": "present", "-": "absent", "?": "indeterminate",
                      "hidden": "not_observable"}.get(value, "present")
            args = dict(feature_id=feature, family_id=family, side=side, region=region, qualifier=qualifier)
            if value not in ("+", "-", "?", "hidden"):
                args["value"] = value
            self.judge(look, status, origin="machine" if look in nonhuman else "human", **args)
        roster = self.roster(self.bindings[feature], name=alias, feature_id=feature, level=level,
                             qualifier=qualifier, family_id=family, unit=unit)
        revision = m.measure(self.c, "E", alias, roster_revision=roster, scenarios=scenarios, **META)
        self.pins[alias] = dep.family(self.c, "E", alias, revision) if family else dep.measurement("E", revision)

    def group(self, alias, signs, level="family", **kwargs):
        self.stage(alias, "family_membership", dict(zip("abc", signs)), level=level, **kwargs)

    def dataset(self, **scenarios):
        from runway_core import collection
        return collection.build(self.c, "E", self.pins, scenarios=scenarios)

    def run_request(self, request, dataset=None):
        data = self.dataset() if dataset is None else dataset
        original = copy.deepcopy((data, request))
        out = families.analyze(data, request)
        self.assertEqual((data, request), original)
        self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)
        self.assertEqual(out["event_id"], "E")
        result, = out["results"]
        self.assertEqual(result["request"], request)
        self.assertEqual(result["module"], "families")
        for k in ("support", "counterexamples", "unresolved"):
            self.assertEqual(result[k], sorted(set(result[k])))
            self.assertLessEqual(set(result[k]), set(data["appearances"]))
        for alias in result["question_ids"]:
            self.assertIn(self.pins[alias], result["pins"])
        return result


class Groups(FamilyFixture):
    def test_appearance_rollup_preserves_missing_whole_look_evidence(self):
        self.group("edge", "+--", unit="appearance")
        self.group("division", "++-", unit="appearance")
        r = self.run_request(dict(kind="families", memberships=["edge", "division"]))
        self.assertEqual(r["summary"]["unit"], "appearance")
        self.assertEqual(r["summary"]["overlapping_memberships"], {"a": ["edge", "division"]})
        # A negative on one shoe is insufficient to exclude the entire look.
        self.assertEqual(r["counterexamples"], [])
        self.assertEqual(r["unresolved"], ["b", "c"])

    def test_empty_membership_roster_has_no_estimate(self):
        self.group("base", "", "base_design")
        r = self.run_request(dict(kind="families", memberships=["base"],
                                  groupings={"plan": {"base": []}}))
        self.assertIsNone(r["summary"]["profiles"]["base"]["supported_count"])
        self.assertIsNone(r["summary"]["groupings"]["plan"]["supported_design_count"])
        self.assertIsNone(r["summary"]["evidence"]["base"]["counts"]["minimum"])

    def test_overlap_is_not_transitive_and_never_supplies_a_partition(self):
        self.group("edge", "++-")
        self.group("division", "-++")
        request = dict(kind="families", memberships=["edge", "division"])
        r = self.run_request(request)
        self.assertEqual(r["support"], ["a", "b", "c"])
        self.assertEqual(r["counterexamples"], ["a", "c"])
        s = r["summary"]
        self.assertFalse(s["partition_established"])
        pairs = {tuple(p["units"]): p for p in s["pairs"]}
        self.assertEqual(pairs["ua", "ub"]["shared"], ["edge"])
        self.assertEqual(pairs["ub", "uc"]["shared"], ["division"])
        self.assertEqual(pairs["ua", "uc"]["shared"], [])
        self.assertEqual(pairs["ua", "uc"]["opposed"], ["edge", "division"])
        self.assertEqual(s["overlapping_memberships"], {"ub": ["edge", "division"]})
        single = self.run_request(dict(request, memberships=["edge"]))
        self.assertFalse(single["summary"]["partition_established"])
        self.assertEqual(single["summary"]["unassigned"], ["uc"])
        self.assertNotEqual(single["id"], r["id"])
        self.assertEqual(single["pins"], [self.pins["edge"]])

    def test_unreviewed_similarity_chain_supplies_no_membership(self):
        self.group("edge", "???")
        self.group("divider", "???")
        self.stage("open", "toe_exposure", dict(a="+", b="+", c="-"))
        self.stage("split", "toe_division", dict(a="-", b="+", c="+"))
        shared = dict(variation="trim", competitor="repeated styling", alignment="same toe and view")
        request = dict(kind="families", memberships=["edge", "divider"],
                       definitions={"edge": dict(shared, defining={"open": "present"}),
                                    "divider": dict(shared, defining={"split": "present"})})
        r = self.run_request(request)
        pairs = r["summary"]["pairs"]
        self.assertEqual([p["shared_candidates"] for p in pairs], [["edge"], [], ["divider"]])
        self.assertFalse(any(p["shared"] for p in pairs))
        self.assertFalse(r["support"])
        self.assertEqual(r["summary"]["unassigned"], ["ua", "ub", "uc"])

    def test_multiple_slots_remain_one_candidate(self):
        feature = "family_membership"
        obs.add_family(self.c, "E", "toe", scope="front", principle="forked edge")
        targets = [target("a", feature=feature, target_id=k, region=k) for k in ("toe", "vamp")]
        for k in ("toe", "vamp"):
            self.judge("a", feature_id=feature, region=k, family_id="toe")
        roster = self.roster(self.targets(*targets), feature_id=feature, family_id="toe")
        self.pins["toe"] = dep.measurement("E", m.measure(self.c, "E", "toe", roster_revision=roster, **META))
        s = self.run_request(dict(kind="families", memberships=["toe"]))["summary"]
        self.assertEqual(s["profiles"]["toe"]["supported_count"], 1)
        self.assertEqual(len(s["evidence"]["toe"]["members"][0]["slots"]), 2)
        self.assertEqual(s["pairs"], [])

    def test_defining_cues_competitor_common_feature_and_opposition(self):
        self.group("edge", "?++")
        self.stage("open", "toe_exposure", dict(a="+", b="-", c="hidden"))
        self.stage("split", "toe_division", dict(a="+", b="+", c="+"))
        definition = dict(defining={"open": "present"}, common=["split"],
                          variation="color", competitor="shared division only",
                          alignment="left toe frontal projection")
        req = dict(kind="families", memberships=["edge"], definitions={"edge": definition})
        r = self.run_request(req)
        profile = r["summary"]["profiles"]["edge"]
        self.assertEqual(profile["supported"], ["ub", "uc"])
        a, b, c = [profile["screen"][k] for k in ("ua", "ub", "uc")]
        self.assertEqual((a["screen"], a["decision"]), ("candidate", "indeterminate"))
        self.assertEqual(b["opposing"], ["open"])
        self.assertTrue(b["review_disagreement"])
        self.assertEqual(profile["cue_counts"]["split"]["supported"], {"present": 2})
        self.assertEqual(c["screen"], "insufficient")
        self.assertEqual(c["cues"]["open"]["status"], "not_observable")
        self.assertEqual(r["summary"]["evidence"]["split"]["counts"]["present"], 3)
        self.assertEqual(r["unresolved"], ["a", "b"])
        self.assertEqual(self.run_request(req)["id"], r["id"])

    def test_wrong_side_gap_and_exclusion_not_negative(self):
        self.group("edge", "?+-", eligibility={"c": "unknown"},
                   scenarios={"include": {"uc": True}, "omit": {"uc": False}})
        self.stage("open", "toe_exposure", dict(a="+", b="-", c="+"), side="right")
        definition = dict(defining={"open": "absent"}, competitor="other front",
                          variation="finish", alignment="toe silhouette")
        req = dict(kind="families", memberships=["edge"], definitions={"edge": definition})
        omitted = self.run_request(req, self.dataset(edge="omit"))
        included = self.run_request(req, self.dataset(edge="include"))
        self.assertNotEqual(omitted["id"], included["id"])
        self.assertEqual(included["counterexamples"], ["c"])
        self.assertEqual(omitted["counterexamples"], [])
        p = omitted["summary"]["profiles"]["edge"]
        self.assertEqual(p["excluded"], ["uc"])
        self.assertEqual(p["screen"]["ub"]["screen"], "insufficient")
        self.assertEqual(omitted["summary"]["evidence"]["edge"]["assignment"], {"uc": False})

    def test_repeats_variants_and_conditional_split_effects(self):
        self.group("base", "+++", "base_design")
        self.group("first", "++-", "variant", parent="base")
        self.group("last", "--+", "variant", parent="base")
        self.group("left", "++-", "base_design")
        self.group("right", "--+", "base_design")
        self.group("one", "++-", "variant", parent="left")
        self.group("two", "--+", "variant", parent="right")
        self.stage("open", "toe_exposure", dict(a="+", b="+", c="-"))
        req = dict(kind="families", memberships=[k for k in self.pins if k != "open"],
                   groupings={"coarse": {"base": ["first", "last"]},
                              "fine": {"left": ["one"], "right": ["two"]}}, trait="open")
        s = self.run_request(req)["summary"]
        coarse, fine = (s["groupings"][k] for k in ("coarse", "fine"))
        self.assertEqual((coarse["supported_design_count"], fine["supported_design_count"]), (1, 2))
        self.assertEqual(fine["singletons"], ["right"])
        d = coarse["designs"]["base"]
        self.assertEqual(d["supported_variant_count"], 2)
        self.assertEqual(d["variants"]["first"]["appearances"], ["a", "b"])
        self.assertEqual(coarse["prevalence"]["any"]["minimum"], 1)
        self.assertEqual(coarse["prevalence"]["all"]["maximum"], 0)
        self.assertEqual(fine["prevalence"]["all"]["minimum"], .5)
        self.assertEqual(s["sensitivity"][0]["split_pairs"], [["ua", "uc"], ["ub", "uc"]])
        self.assertTrue(s["sensitivity"][0]["same_covered_appearances"])

    def test_one_unresolved_variant_keeps_all_open(self):
        self.group("base", "+++", "base_design")
        self.group("v", "++?", "variant", parent="base")
        self.stage("open", "toe_exposure", dict(a="+", b="+", c="-"))
        req = dict(kind="families", memberships=["base", "v"], trait="open",
                   groupings={"selected": {"base": ["v"]}})
        d = self.run_request(req)["summary"]["groupings"]["selected"]
        self.assertEqual(d["designs"]["base"]["unassigned"], ["uc"])
        self.assertEqual(d["prevalence"]["any"]["present"], 1)
        self.assertEqual(d["prevalence"]["all"]["unresolved"], 1)
        self.assertIsNone(d["prevalence"]["all"]["resolved_share"])

    def test_conflicting_repeats_and_empty_population(self):
        self.group("base", "++-", "base_design")
        self.group("v", "++-", "variant", parent="base")
        self.group("absent", "---", "base_design")
        self.stage("open", "toe_exposure", dict(a="+", b="-", c="-"))
        req = dict(kind="families", memberships=["base", "v", "absent"], trait="open",
                   groupings={"one": {"base": ["v"]}, "empty": {"absent": []}})
        groups = self.run_request(req)["summary"]["groupings"]
        self.assertEqual(groups["one"]["designs"]["base"]["variants"]["v"]["status"], "conflicting")
        self.assertEqual(groups["one"]["prevalence"]["any"]["unresolved"], 1)
        self.assertEqual(groups["empty"]["prevalence"]["any"]["eligible"], 0)
        self.assertIsNone(groups["empty"]["prevalence"]["any"]["minimum"])
        self.assertEqual(groups["one"]["prevalence"]["any"]["eligible"], 1)

    def test_overlapping_and_competing_design_assignments_stay_open(self):
        self.group("a", "++-", "base_design")
        self.group("b", "-++", "base_design")
        self.group("first", "++-", "variant", parent="a")
        self.group("second", "-+-", "variant", parent="a")
        self.stage("open", "toe_exposure", dict(a="+", b="+", c="-"))
        req = dict(kind="families", memberships=["a", "b", "first", "second"], trait="open",
                   groupings={"both": {"a": ["first"], "b": []},
                              "incompatible": {"a": ["first", "second"]}})
        r = self.run_request(req)
        groups = r["summary"]["groupings"]
        self.assertEqual(groups["both"]["overlaps"], {"ub": ["a", "b"]})
        self.assertIsNone(groups["both"]["supported_design_count"])
        self.assertNotIn("prevalence", groups["both"])
        d = groups["incompatible"]["designs"]["a"]
        self.assertIsNone(d["supported_variant_count"])
        self.assertEqual(d["any"], "indeterminate")
        self.assertIn("b", r["unresolved"])
        with self.assertRaises(ValueError):
            self.run_request(dict(req, groupings={"reverse": {"first": ["a"]}}))

    def test_withheld_trait_does_not_supply_any_or_all(self):
        self.group("design", "+++", "base_design")
        self.group("v", "+++", "variant", parent="design")
        self.stage("edges", "styling_edges", dict(a="meeting", b="meeting", c="meeting"))
        r = self.run_request(dict(kind="families", memberships=["design", "v"],
                                  groupings={"test": {"design": ["v"]}}, trait="edges"))
        plan = r["summary"]["groupings"]["test"]
        self.assertTrue(plan["withheld_reason"])
        self.assertNotIn("prevalence", plan)
        self.assertNotIn("any", plan["designs"]["design"])

    def test_missing_provenance_and_historical_pins(self):
        self.group("front", "+++", nonhuman=["b"], skip=["c"])
        req = dict(kind="families", memberships=["front"])
        data = self.dataset()
        r = self.run_request(req, data)
        self.assertEqual(r["support"], ["a"])
        self.assertEqual(r["unresolved"], ["b", "c"])
        audit = r["summary"]["evidence"]["front"]
        self.assertEqual(audit["slots"][0]["observation"]["namespace"], "observation")
        self.assertNotIn("value", audit["slots"][1])
        self.assertEqual(audit["slots"][2]["source"], "missing")
        self.match("a", "disputed", 1)
        q = data["questions"]["front"]
        stale = self.detail(q["pin"]["revision"])
        self.assertFalse(stale["current"])
        data["questions"]["front"] = dict(stale, scenario="fixed")
        with self.assertRaises(ValueError):
            families.analyze(data, req)
        self.assertEqual(r["summary"]["profiles"]["front"]["supported"], ["ua"])

    def test_withheld_membership_never_rebuilt_from_rows(self):
        self.group("base", "+++", "base_design", unbound=["uc"])
        req = dict(kind="families", memberships=["base"], groupings={"one": {"base": []}})
        r = self.run_request(req)
        self.assertEqual(r["support"], [])
        self.assertIsNone(r["summary"]["profiles"]["base"]["supported_count"])
        self.assertIsNone(r["summary"]["groupings"]["one"]["supported_design_count"])

    def test_only_real_current_pins_and_eligible_adjudications(self):
        self.group("front", "+++")
        req = dict(kind="families", memberships=["front"])
        data = self.dataset()
        for change in ({"pin": dep.observation("E", 2)}, {"current": False},
                       {"pin": dep.measurement("F", 2)}, {"scenario": "guess"}):
            bad = copy.deepcopy(data)
            bad["questions"]["front"].update(change)
            with self.assertRaises(ValueError):
                families.analyze(bad, req)
        for key, value in (("stage", "draft"), ("origin", "machine"), ("review_pins", [])):
            bad = copy.deepcopy(data)
            bad["questions"]["front"]["payload"]["inputs"][0][key] = value
            with self.assertRaises(ValueError):
                families.analyze(bad, req)
        for invalid in (dict(req, memberships=["front", "front"]), dict(req, typo=True),
                        dict(req, groupings={"a": {"front": ["front"]}})):
            with self.assertRaises(ValueError):
                families.analyze(data, invalid)


class Transformations(FamilyFixture):
    def request(self, axes, links=None, **extra):
        links = links or {"ab": link("a", "b")}
        nodes = {x: {a: a + x for a in axes} for spec in links.values()
                 for x in (spec["reference"], spec["target"])}
        return dict(kind="transformations", axes=axes, links=links, nodes=nodes, **extra)

    def test_presentation_execution_and_repeated_comparison(self):
        self.stage("edge", "styling_edges", dict(a="meeting", b="separated", c="separated"))
        self.stage("finish", "garments_accessory_surface",
                   dict(a="gold-tone", b="gold-tone", c="silver-tone"))
        req = self.request(dict(edge="presentation", finish="execution"),
                           dict(ab=link("a", "b"), bc=link("b", "c")))
        r = self.run_request(req)
        s = r["summary"]
        self.assertEqual(s["stage"], "draft")
        ab, bc = [s["links"][k] for k in ("ab", "bc")]
        self.assertEqual((ab["invariant"], ab["changed"]), (["finish"], ["edge"]))
        self.assertEqual((bc["invariant"], bc["changed"]), (["edge"], ["finish"]))
        self.assertEqual(ab["relationship"], "analytical_comparison")
        self.assertIsNone(s["evidence"]["edge"]["counts"]["minimum"])
        self.assertTrue(s["evidence"]["edge"]["withheld_reason"])
        self.assertNotIn("variant_count", s)
        with self.assertRaises(ValueError):
            self.run_request(dict(req, axes=dict(edge="execution", finish="presentation")))

    def test_reversed_reference_repeated_operations_and_return(self):
        self.stage("scale", "garments_bag_scale", dict(a="small", b="medium", c="large"))
        req = self.request({"scale": "component"}, dict(ab=link("a", "b"), bc=link("b", "c"),
                                                        ba=link("b", "a")),
                           paths={"return": ["ab", "ba"], "rise": ["ab", "bc"]})
        s = self.run_request(req)["summary"]
        a, b = [s["links"][k]["differences"]["scale"] for k in ("ab", "ba")]
        self.assertEqual((a["direction"], b["direction"]), ("increase", "decrease"))
        self.assertEqual(a["start"], b["end"])
        self.assertEqual([r["links"] for r in s["operations"] if r["repeated"]], [["ab", "bc"]])
        self.assertTrue(s["paths"]["return"]["return_to_reference"])
        with self.assertRaises(ValueError):
            self.run_request(dict(req, paths={"broken": ["ba", "bc"]}))

    def test_measured_operations_are_distinct_from_link_differences(self):
        self.stage("op", "styling_operation", dict(a="integration", b="integration", c="inversion"),
                   qualifier="synthetic reference")
        req = self.request({"op": "component"}, dict(ab=link("a", "b"), bc=link("b", "c")))
        s = self.run_request(req)["summary"]
        self.assertTrue(s["evidence"]["op"]["withheld_reason"])
        self.assertEqual(s["links"]["ab"]["invariant"], ["op"])
        self.assertEqual(s["operations"][0]["links"], ["bc"])
        ops = {r["operation"]: r for r in s["recorded_operations"]}
        self.assertTrue(ops["integration"]["repeated_across_members"])
        self.assertEqual(ops["integration"]["contribution"], "built_in")
        self.assertEqual(ops["inversion"]["contribution"], "unresolved")

    def test_signed_projected_difference_requires_alignment(self):
        feature = "styling_extension"
        targets, bindings = [], []
        for look, amount in (("a", "12.4"), ("b", "21.5")):
            self.entity(look, "edge" + look, "component")
            pair = styling.add_pair(self.c, "E", "pair" + look, feature,
                                    ["edge" + look, "shoe-" + look])
            targets.append(target(look, target_id="gap" + look, feature=feature))
            bindings.append(dict(target_id="gap" + look, entity_id=pair))
            self.judge(look, entity_id=pair, feature_id=feature, value=amount + " px below")
        self.intake(targets=targets)
        roster = self.roster(bindings, feature_id=feature, unit="pair")
        self.pins["gap"] = dep.measurement("E", m.measure(self.c, "E", "gap", roster_revision=roster, **META))
        req = self.request({"gap": "presentation"}, dict(ab=link("a", "b"), ba=link("b", "a")))
        self.assertEqual(self.run_request(req)["support"], [])
        for spec in req["links"].values():
            spec["matched_endpoints"] = True
        links = self.run_request(req)["summary"]["links"]
        self.assertEqual(links["ab"]["differences"]["gap"]["delta"], "9.1")
        self.assertEqual(links["ba"]["differences"]["gap"]["delta"], "-9.1")
        self.assertEqual(links["ba"]["differences"]["gap"]["unit"], "px")

    def test_disputed_link_removal_and_separate_alternate_route(self):
        self.stage("edge", "styling_edges", dict(a="meeting", b="separated", c="crossed"))
        links = dict(ab=link("a", "b"), bc=link("b", "c", disputed="oblique view"))
        req = self.request({"edge": "presentation"}, links, paths={"chain": ["ab", "bc"]})
        r = self.run_request(req)
        p = r["summary"]["paths"]["chain"]
        self.assertEqual(r["unresolved"], ["b", "c"])
        self.assertFalse(p["uninterrupted_without_uncertain"])
        self.assertFalse(p["remove_one"]["bc"]["endpoints_connected"])
        links["ac"] = link("a", "c")
        s = self.run_request(req)["summary"]["paths"]["chain"]
        self.assertFalse(s["remove_one"]["bc"]["path_intact"])
        self.assertTrue(s["endpoints_connected_without_uncertain"])

    def test_positional_substitution_requires_positive_shared_position(self):
        self.stage("item", "garments_identity", dict(a="tote", b="clutch", c="clutch"), region="whole")
        self.stage("place", "garments_bag_placement", dict(a="hip", b="hip", c="hidden"), region="hip")
        req = self.request(dict(item="component", place="presentation"),
                           dict(ab=link("a", "b"), ac=link("a", "c")),
                           substitution={"identity": "item", "role": "place"})
        s = self.run_request(req)["summary"]["links"]
        self.assertEqual(s["ab"]["substitution"], "same_position")
        self.assertEqual(s["ac"]["substitution"], "unresolved")
        self.assertEqual(s["ac"]["unassessable"], ["place"])
        req["nodes"]["b"]["place"] = "placea"
        with self.assertRaises(ValueError):
            self.run_request(req)

    def test_disputed_exclusion_cannot_resolve_difference(self):
        self.stage("edge", "styling_edges", dict(a="meeting", b="separated"),
                   eligibility={"b": "unknown"}, scenarios={"in": {"edgeb": True}, "out": {"edgeb": False}})
        req = self.request({"edge": "presentation"})
        out = self.run_request(req, self.dataset(edge="out"))
        self.assertEqual(out["support"], [])
        self.assertEqual(out["unresolved"], ["a", "b"])
        self.assertEqual(out["summary"]["links"]["ab"]["changed"], [])
        self.assertEqual(self.run_request(req, self.dataset(edge="in"))["support"], ["a", "b"])

    def test_equal_descriptions_and_distinct_multilabel_changes(self):
        self.stage("carry", "garments_bag_other_load",
                   dict(a="direct grip, wrist", b="wrist, direct grip", c="wrist, forearm"))
        req = self.request({"carry": "presentation"}, dict(ab=link("a", "b"), bc=link("b", "c")))
        r = self.run_request(req)
        self.assertEqual(r["counterexamples"], ["a", "b"])
        self.assertEqual(r["support"], ["b", "c"])
        d = r["summary"]["links"]["bc"]["differences"]["carry"]
        self.assertEqual((d["gained"], d["lost"], d["retained"]), (["forearm"], ["direct grip"], ["wrist"]))

    def test_witnessed_action_needs_current_matching_adjudications_and_preserves_draft(self):
        from tests.test_phase4e_store import tracks
        tracks(self.c)
        by_feature = {"styling_edges": ("start", "end"), "styling_action": ("adjust",)}
        values = {"start": "meeting", "end": "separated", "adjust": "unfastening"}
        revisions = {}
        for feature, states in by_feature.items():
            targets = [target("a", feature=feature, target_id=k, unit="front " + k, region="waist",
                              side="unspecified") for k in states]
            slots = [dict(b, state_id=b["target_id"]) for b in self.targets(*targets)]
            for k in states:
                args = dict(feature_id=feature, state_id=k, region="waist", side="unspecified",
                            value=values[k], evidence=[dict(view_id=k, match_revision=1,
                                                          visibility="clear", clue="synthetic " + k)])
                review = self.read("a", stage="assisted", unproposed=True, **args)
                revisions[k] = self.read("a", stage="adjudication", inputs=[review], **args)
            roster = self.roster(slots, name=feature, feature_id=feature)
            rev = m.measure(self.c, "E", feature, roster_revision=roster, **META)
            self.pins[feature] = dep.measurement("E", rev)
        revision = styling.derive_transformation(
            self.c, "E", "opening", author="test", reference="start", reference_kind="earlier_state",
            target=revisions["end"], baseline=revisions["start"], transition=revisions["adjust"],
            selection="first matched state", alignment="waist", start="meeting", retained="edging",
            change="separated", effect="inner layer visible", alternative="pose",
            dimension="presentation", direction="apart", magnitude="qualitative")
        pin = dep.observation("E", revision, kind="transformation")
        req = dict(kind="transformations", axes={"styling_edges": "presentation"},
                   nodes={k: {"styling_edges": k} for k in ("start", "end")},
                   links={"step": link("start", "end")})
        base = self.dataset()
        self.assertEqual(self.run_request(req, base)["summary"]["links"]["step"]["relationship"],
                         "analytical_comparison")
        req["links"]["step"]["transition"] = dict(pin=pin, axis="styling_edges", action="styling_action")
        with self.assertRaises(ValueError):
            self.run_request(req, base)
        checked = families.with_transitions(self.c, base, [pin])
        r = self.run_request(req, checked)
        self.assertIn(pin, r["pins"])
        self.assertNotIn("transitions", base)
        step = r["summary"]["links"]["step"]
        self.assertEqual(step["relationship"], "demonstrated_reconfiguration")
        self.assertEqual(step["transition"]["stage"], "draft")
        self.assertEqual(step["transition"]["action"], dep.observation("E", revisions["adjust"]))
        req["links"]["step"].update(reference="end", target="start")
        with self.assertRaises(ValueError):
            self.run_request(req, checked)
        with self.assertRaises(ValueError):
            families.with_transitions(self.c, base, [dep.measurement("E", revision)])
        self.c.execute("BEGIN")
        self.intake(slots=[dict(slot_id="cut", source_id="video", capture_id="walk",
                                locator="urn:synthetic:cut", kind="frame", start_ms=950, edit="cut",
                                views=[dict(view_id="splice", subject_id="one", usable=True)])])
        with self.assertRaisesRegex(ValueError, "cuts"):
            families.with_transitions(self.c, base, [pin])
        self.c.rollback()
        evidence.review(self.c, "E", "adjust", "disputed", "a", expected_revision=1, reviewer="fixture",
                        basis="Synthetic correction")
        with self.assertRaises(ValueError):
            families.with_transitions(self.c, base, [pin])
