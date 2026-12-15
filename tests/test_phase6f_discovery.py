"""Edition 5 discovery on synthetic adjudications in disposable databases."""

from copy import deepcopy
from itertools import combinations
import json
import unittest

from runway_core import dependencies, discovery, evidence, measurement, observations, visual
from tests.test_phase5a_measurement import Fixture, META, target


def request(*questions, **updates):
    return dict(dict(questions=list(questions), allocation="occurrence",
                     resolution="synthetic traits per appearance", mode="fixed"), **updates)


def result(data, **updates):
    config = request(*data["questions"], **updates)
    response = discovery.analyze(data, config)
    assert len(response["results"]) == 1
    return response["results"][0]


class Discovery(Fixture):
    def freeze(self, alias, roster, scenarios=None, selected="fixed"):
        revision = measurement.measure(self.c, "E", alias, roster_revision=roster,
                                       scenarios=scenarios, **META)
        return dict(self.detail(revision), scenario=selected)

    def forms(self, **traits):
        """1 positive, 0 absent, ? indeterminate, - unexamined."""
        looks = list("abcdef"[:len(next(iter(traits.values())))])
        if len(looks) > 2:
            self.register(looks[2:])
        for look in looks:
            observations.add_entity(self.c, "E", look, "look-" + look, "appearance", "synthetic look")
        bindings = [dict(appearance_id=k, entity_id="look-" + k) for k in looks]
        questions = {}
        for name, vector in traits.items():
            self.assertEqual(len(vector), len(looks))
            for k, value in zip(looks, vector):
                if value == "-":
                    continue
                self.judge(k, {"1": "present", "0": "absent", "?": "indeterminate"}[value],
                           region="whole", side="unspecified", entity_id="look-" + k,
                           feature_id="form_presence", qualifier=name, value=name if value == "1" else None)
            roster = self.roster(bindings, unit="appearance", feature_id="form_presence",
                                 qualifier=name, name=name)
            questions[name] = self.freeze(name, roster)
        return dict(event_id="E", questions=questions, appearances=looks)

    def toes(self, opening="10", division="01", adequate=True):
        questions = {}
        for f, vector in (("toe_exposure", opening), ("toe_division", division)):
            items = [target(k, side, target_id=f+k+side, feature=f)
                     for k in "ab" for side in ("left", "right")]
            roster = self.roster(self.targets(*items), name=f, unit="appearance", feature_id=f)
            for item in items:
                k = item["appearance_id"]
                status = vector["ab".index(k)]
                if status != "-":
                    self.judge(k, "present" if status == "1" else "absent", side=item["side"], feature_id=f)
                    if adequate:
                        evidence.assess(self.c, "E", item["target_id"], "v-" + k, visibility="clear",
                                        reviewer="fixture", cue="Synthetic inspection", adequate=True)
            questions[f] = self.freeze(f, roster)
        return dict(event_id="E", appearances=["a", "b"], questions=questions)

    def test_d163_occurrences_and_overlapping_look_shares(self):
        data = self.forms(skirt="11", coat="10")
        row = result(data)
        d = row["summary"]["diversity"]
        self.assertEqual(d["coverage"]["skirt"]["bounds"], [1, 1])
        self.assertEqual(d["coverage"]["coat"]["bounds"], [.5, .5])
        self.assertEqual(d["distribution"]["metrics"]["shares"]["skirt"], 2 / 3)
        self.assertEqual(d["alternative_weighting"]["metrics"]["shares"]["skirt"], .75)
        self.assertEqual(d["distribution"]["total_mass"], 3)
        self.assertEqual(d["alternative_weighting"]["total_mass"], 2)
        self.assertEqual(d["contributions"]["a"]["lost_if_removed"], ["coat"])
        self.assertEqual(d["contributions"]["b"]["recurrence_lost_if_removed"], ["skirt"])
        self.assertNotIn("first_observed", d["contributions"]["a"])

    def test_d164_examples_and_empty_mass(self):
        data = self.forms(skirt="111000", coat="000100", dress="000010")
        d = result(data)["summary"]["diversity"]
        self.assertEqual(d["resolved_empty"], ["f"])
        m = d["distribution"]["metrics"]
        self.assertEqual((m["richness"], m["largest_share"], m["leaders"]), (3, .6, ["skirt"]))
        self.assertEqual(m["simpson_concentration"], 11 / 25)
        self.assertAlmostEqual(m["inverse_simpson"], 25 / 11)
        self.assertAlmostEqual(m["shannon_effective"], 2.586409289858933)
        for ids in ([], ["f"]):
            d = result(data, population=ids)["summary"]["diversity"]
            self.assertIsNone(d["distribution"]["metrics"])
            self.assertEqual(d["observed_richness"], 0 if ids else None)
        even = result(data, population=["a", "d", "e"])["summary"]["diversity"]["distribution"]["metrics"]
        self.assertEqual(even["leaders"], ["coat", "dress", "skirt"])
        self.assertAlmostEqual(even["shannon_effective"], 3)
        self.assertEqual(even["inverse_simpson"], 3)

    def test_groups_turnover_and_matched_effort(self):
        data = self.forms(coat="11000", skirt="00100", belt="00010", dress="00001")
        spec = dict(groups=dict(early=["a", "b", "c"], late=["d", "e"]),
                    effort=dict(looks=2, max_subsets=3))
        groups = result(data, **spec)["summary"]["diversity"]["groups"]
        self.assertEqual(groups["pooled_union"]["metrics"]["richness"], 4)
        self.assertEqual(groups["local"]["early"]["metrics"]["richness"], 2)
        self.assertEqual(groups["local"]["late"]["metrics"]["richness"], 2)
        self.assertEqual(groups["contrasts"][0]["observed_both"], [])
        self.assertEqual(groups["equal_group"]["metrics"]["shares"]["coat"], 1 / 3)
        self.assertEqual(groups["equal_look"]["metrics"]["shares"]["coat"], 2 / 5)
        matched = groups["local"]["early"]["matched_effort"]
        self.assertEqual(matched["range"], [1, 2])
        self.assertEqual(matched["expected"], 5 / 3)
        spec["effort"]["max_subsets"] = 1
        groups = result(data, **spec)["summary"]["diversity"]["groups"]
        self.assertIsNone(groups["local"]["early"]["matched_effort"]["range"])

    def test_overlap_and_repeated_family_change_lead(self):
        data = self.forms(coat="11100", skirt="00011")
        r = result(data, groups={"one": ["a", "b"], "two": ["b", "c", "d", "e"]},
                   families={"A": ["a", "b", "c"], "B": ["d"], "C": ["e"]})
        d = r["summary"]["diversity"]
        self.assertEqual(d["groups"]["overlapping_looks"], ["b"])
        self.assertEqual(d["groups"]["pooled_union"]["total_mass"], 5)
        self.assertEqual(d["family_by_group"]["A"]["two"], ["b", "c"])
        self.assertEqual(d["distribution"]["metrics"]["leaders"], ["coat"])
        self.assertEqual(d["families"]["equal_group"]["metrics"]["leaders"], ["skirt"])
        self.assertEqual(d["families"]["omit_repeated_family"]["A"]["metrics"]["richness"], 1)

    def test_d166_question_changes_closest_pair_partial_and_empty(self):
        data = self.forms(coat="10110", belt="011-0", dress="00000")
        d = result(data, dimensions=dict(outer=["coat"], waist=["belt"], both=["belt", "coat"],
                                         empty=["dress"]))["summary"]["diversity"]
        s = d["similarity"]
        self.assertIn(["a", "c"], s["outer"]["closest"])
        self.assertEqual(s["waist"]["closest"], [["b", "c"]])
        self.assertIsNone(s["empty"]["maximum"])
        pair = next(p for p in s["both"]["pairs"] if p["looks"] == ["a", "d"])
        self.assertEqual(pair["jaccard"], 1)
        self.assertFalse(pair["rankable"])
        self.assertEqual(pair["assessed"], ["coat"])
        self.assertNotIn("d", d["complete_only"]["looks"])
        self.assertEqual(d["coverage"]["belt"]["bounds"], [2/5, 3/5])

    def test_d64_allocation_changes_with_unresolved_categories(self):
        data = self.forms(belt="11", skirt="1?")
        d = result(data, allocation="equal_look")["summary"]["diversity"]
        self.assertEqual(d["distribution"]["metrics"]["leaders"], ["belt"])
        self.assertEqual(d["ambiguity"]["mass_bounds"], {"belt": [1, 1.5], "skirt": [.5, 1]})
        self.assertIsNone(d["ambiguity"]["strict_leader"])
        d = result(data)["summary"]["diversity"]
        self.assertEqual(d["ambiguity"]["mass_bounds"], {"belt": [2, 2], "skirt": [1, 2]})

    def test_d68_fixed_limits_and_open_classifications(self):
        data = self.forms(coat="101?")
        limits = dict(first="early", second="late", category="coat", prespecified=True,
                      bounds_pp=[-10, 10], justification="Synthetic comparison only")
        spec = dict(stability=limits, groups=dict(early=["a", "b"], late=["c", "d"]))
        d = result(data, **spec)["summary"]["diversity"]
        self.assertEqual(d["stability"]["change_pp"], [0, 50])
        self.assertEqual(d["stability"]["containment"], "unresolved")
        self.assertIsNone(d["stability"]["inference"])
        spec["groups"] = dict(early=["a"], late=["c"])
        d = result(data, **spec)["summary"]["diversity"]
        self.assertEqual(d["stability"]["containment"], "inside_declared_limits")
        with self.assertRaises(ValueError):
            result(data, mode="screened", **spec)
        limits["prespecified"] = False
        with self.assertRaises(ValueError):
            result(data, **spec)

    def test_no_resolved_looks_is_not_an_empty_roster(self):
        data = self.forms(belt="--")
        d = result(data)["summary"]["diversity"]
        self.assertIsNone(d["observed_richness"])
        self.assertEqual(d["possible_additions"], ["belt"])
        self.assertEqual(d["coverage"]["belt"]["bounds"], [0, 1])
        self.assertIsNone(d["distribution"]["metrics"])

    def test_missing_combination_with_adequate_opportunities(self):
        data = self.toes()
        r = result(data, search={"combinations": [list(data["questions"])]})
        trial = r["summary"]["search"]["trials"][0]
        self.assertEqual(trial["outcome"], "missing_combination")
        self.assertTrue(trial["candidate"])
        self.assertEqual(trial["counts"]["counterexamples"], ["a", "b"])
        self.assertEqual(trial["counts"]["adequate"], ["a", "b"])
        self.assertEqual(trial["counts"]["eligible"], 2)
        self.assertIsNone(r["summary"]["inference"])

    def test_missing_needs_adequacy(self):
        data = self.toes(adequate=False)
        s = result(data, mode="screened", search={"widths": [2]})["summary"]["search"]
        self.assertEqual(s["trials"][0]["outcome"], "insufficient_observation")
        self.assertEqual(s["ranked_trials"], [])

    def test_dependency_blocks_missing_lead_but_preserves_trial(self):
        data = self.toes()
        dependencies = [dict(traits=list(data["questions"]), reason="Synthetic dependency challenge")]
        row = result(data, mode="screened", search={"widths": [2]}, dependencies=dependencies)
        trial = row["summary"]["search"]["trials"][0]
        self.assertEqual(trial["outcome"], "no_informative_contrast")
        self.assertEqual(trial["dependencies"], dependencies)
        self.assertEqual(trial["adequate_complete"]["eligible"], 2)
        self.assertFalse(trial["candidate"])

    def test_constant_sides_allow_description_only(self):
        data = self.toes(opening="11", division="11")
        row = result(data, search={"combinations": [list(data["questions"])]})
        trial = row["summary"]["search"]["trials"][0]
        self.assertEqual(trial["outcome"], "recurrent")
        self.assertEqual(set(trial["constants"]), set(data["questions"]))
        self.assertIsNone(row["summary"]["search"]["inference"])

    def test_empty_search_population_retained(self):
        data = self.toes()
        row = result(data, population=[], mode="screened", search={"widths": [2]})
        trial = row["summary"]["search"]["trials"][0]
        self.assertEqual(trial["outcome"], "no_eligible_opportunities")
        self.assertIsNone(trial["counts"]["bounds"])
        self.assertFalse(trial["candidate"])

    def test_one_absence_excludes_but_missing_opportunities_stay_open(self):
        data = self.toes(opening="10", division="--")
        r = result(data, mode="screened", search={"widths": [2]})
        trial = r["summary"]["search"]["trials"][0]
        self.assertEqual((trial["counts"]["counterexamples"], trial["counts"]["unresolved"]), (["b"], ["a"]))
        self.assertEqual(trial["counts"]["bounds"], [0, .5])
        self.assertEqual(trial["outcome"], "insufficient_observation")
        self.assertEqual(r["unresolved"], ["a", "b"])

    def test_search_keeps_rare_and_failed_trials_constant_variable_and_exception(self):
        data = self.forms(coat="111", skirt="110", belt="001", dress="000")
        r = result(data, mode="screened", search={"widths": [2, 3]},
                   families={"one": ["a", "b"], "other": ["c"]})
        s = r["summary"]["search"]
        self.assertEqual(len(s["trials"]), 10)
        self.assertEqual(s["outcomes"]["observed_once"], 1)
        best = s["trials"][s["ranked_trials"][0] - 1]
        self.assertEqual(best["traits"], ["coat", "skirt"])
        self.assertEqual(best["constants"], ["coat"])
        self.assertEqual(best["single_exceptions"], ["c"])
        self.assertEqual(best["support_by_family"]["one"], ["a", "b"])
        self.assertEqual(best["omit_repeated_family"]["one"]["present"], 0)
        self.assertIn("one declared family", best["challenges"][-1])
        rare = s["trials"][s["ranked_trials"][1] - 1]
        self.assertEqual(rare["counts"]["support"], ["c"])
        self.assertEqual(s["mode"], "screened")
        self.assertIsNone(s["inference"])

    def test_similar_labels_are_separate_and_merging_is_explicit(self):
        data = self.forms(skirt="110", **{"skirt-like": "101", "belt": "011"})
        alt = dict(name="broader", reason="Test the parent grouping", changes=dict(
            resolution="both skirt readings together", categories={"skirts": ["skirt", "skirt-like"],
                                                                   "belts": ["belt"]}))
        r = result(data, mode="screened", search={"widths": [2]}, alternatives=[alt])
        s, other = r["summary"], r["summary"]["alternatives"][0]
        self.assertEqual(s["diversity"]["observed_richness"], 3)
        self.assertEqual(other["diversity"]["observed_richness"], 2)
        self.assertEqual(other["diversity"]["coverage"]["skirts"]["present"], 3)
        self.assertEqual(len(s["search"]["trials"]), 3)
        self.assertEqual(len(other["search"]["trials"]), 1)
        self.assertEqual(other["highlights"]["leaders"], ["skirts"])

    def test_scenario_and_exclusion_provenance(self):
        data = {}
        for key, f in (("A", "toe_exposure"), ("B", "toe_division")):
            items = [target(k, side, "unknown" if k == "a" else "eligible",
                            target_id=key+k+side, feature=f)
                     for k in "ab" for side in ("left", "right")]
            roster = self.roster(self.targets(*items), name=key, unit="appearance", feature_id=f)
            scenarios = {name: {t["target_id"]: value for t in items if t["appearance_id"] == "a"}
                         for name, value in (("include", True), ("omit", False))}
            self.judge("a", feature_id=f)
            self.judge("b", feature_id=f)
            data[key] = self.freeze(key, roster, scenarios, "include")
        frame = dict(event_id="E", appearances=["a", "b"], questions=data)
        r = result(frame)
        self.assertEqual(r["summary"]["diversity"]["undisputed_only"]["looks"], ["b"])
        for q in data.values():
            q["scenario"] = "omit"
        other = result(frame)
        self.assertEqual(other["summary"]["evidence"]["A"]["exclusions"], {"scenario": 2})
        self.assertEqual(other["summary"]["scenarios"]["B"], "omit")
        self.assertEqual(other["unresolved"], ["a"])
        self.assertNotEqual(other["id"], r["id"])

    def test_withheld_prevalence_and_wrong_unit_never_reconstructed(self):
        self.rules.update(visual.install_rules(self.c, ["garments"])["revisions"])
        f = "garments_shoulder_coverage"
        self.judge("a", feature_id=f, region="shoulder", value="full")
        roster = self.roster(self.sides("a", "b"), feature_id=f, name="shoulder", unit="appearance")
        unsupported = self.freeze("shoulder", roster)
        direct = self.freeze("foot", self.roster(self.targets(target("a")), name="foot"))
        data = dict(event_id="E", appearances=["a", "b"], questions=dict(shoulder=unsupported, foot=direct))
        row = result(data, mode="screened", search={"widths": [2]})
        self.assertEqual(row["support"], [])
        self.assertIsNone(row["summary"]["diversity"])
        self.assertEqual(set(row["summary"]["withheld"]), {"shoulder", "foot"})
        self.assertEqual(row["summary"]["search"]["trials"][0]["outcome"], "withheld")

    def test_disallow_forged_review_wrong_pin_and_missing_slot(self):
        data = self.forms(belt="10")
        for failure in ("current", "slot", "origin", "pin", "foreign", "duplicate", "draft"):
            frame = deepcopy(data)
            q = frame["questions"]["belt"]
            if failure == "current":
                q["current"] = False
            elif failure == "slot":
                q["payload"]["inputs"].pop()
            elif failure == "origin":
                q["payload"]["inputs"][0]["origin"] = "machine"
            elif failure == "pin":
                q["pin"] = dependencies.observation("E", q["revision"])
            elif failure == "foreign":
                q["payload"]["event_id"] = "other"
            elif failure == "duplicate":
                frame["questions"]["repeat"] = deepcopy(q)
            elif failure == "draft":
                q["payload"]["stage"] = "draft"
            with self.subTest(failure=failure), self.assertRaises(ValueError):
                result(frame)

    def test_no_implicit_screen_or_malformed_settings(self):
        data = self.toes()
        aliases = list(data["questions"])
        for bad in (dict(mode="confirmatory"), dict(search={"widths": [2]}),
                    dict(search={"combinations": [aliases, aliases[::-1]]}), dict(population=["other"]),
                    dict(allocation="look_share"), dict(allocation=float("nan")),
                    dict(categories={"group": aliases, "again": aliases[:1]}),
                    dict(groups={"one": ["a", "a"]}), dict(dimensions={"test": ["other"]}),
                    dict(order={"kind": "reconciled", "name": "walk"}), dict(p_value=True)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                result(data, **bad)

    def test_replay_and_actual_invalidated_measurement(self):
        data = self.toes(opening="11", division="10")
        config = request(*data["questions"], mode="screened", search={"widths": [2]},
                         history=[dict(id="prior", reason="Add division to the search")])
        before = deepcopy((data, config))
        answer = discovery.analyze(data, config)
        self.assertEqual(before, (data, config))
        row = answer["results"][0]
        self.assertEqual(json.loads(json.dumps(answer, allow_nan=False)), answer)
        self.assertEqual(discovery.analyze(data, row["request"]), answer)
        self.assertEqual([d["namespace"] for d in row["pins"]], ["measurement"] * 2)
        links = row["summary"]["evidence"]["toe_exposure"]["members"][0]["slots"]
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0]["observation_pin"]["namespace"], "observation")
        self.assertEqual(links[0]["evidence"][0]["view_id"], "v-a")
        self.assertEqual(row["summary"]["diversity"]["distribution"]["occurrences"], 3)
        self.match("a", "disputed", 1)
        for alias, item in data["questions"].items():
            data["questions"][alias] = dict(self.detail(item["revision"]), scenario="fixed")
        with self.assertRaises(ValueError):
            discovery.analyze(data, config)
        self.assertEqual(row["support"], ["a", "b"])

    def test_first_occurrence_requires_named_order_and_preserves_unknowns(self):
        from runway_core import sequence

        data = self.forms(belt="1?", skirt="11")
        evidence.record_order(self.c, "E", "source", before_view="v-b", after_view="v-a",
                              source_id="studio", kind="published", reviewer="fixture",
                              locator="urn:example", basis="Synthetic source ordering")
        ordered = sequence.with_orders(self.c, data)
        row = result(ordered, order=dict(name="source", kind="published", source_id="studio"))
        contributions = row["summary"]["diversity"]["contributions"]
        self.assertEqual(contributions["b"]["first_observed"], ["skirt"])
        self.assertEqual(contributions["a"]["first_observed"], ["belt"])
        self.assertEqual(contributions["a"]["possible_earlier"], ["belt"])
        self.assertIn(dependencies.order("E", "source", 1), row["pins"])
        unresolved = result(ordered, order=dict(name="no order", kind="reconciled"))
        self.assertTrue(unresolved["summary"]["order"]["withheld_reason"])
        self.assertNotIn("position", unresolved["summary"]["diversity"]["contributions"]["a"])


class Reference(unittest.TestCase):
    def test_d177_fixed_versus_scanned_and_unjustified_reference(self):
        ref = discovery.placement_reference(12, 4, 3, assumption="uniform_fixed_total")
        self.assertEqual(ref["fixed_close"]["probability"], 9/495)
        self.assertEqual(ref["scanned_anywhere"]["probability"], 81/495)
        self.assertEqual(ref["scanned_anywhere"]["windows"], 10)
        other = discovery.placement_reference(12, 4, 3, assumption="coordinated_groups")
        self.assertIsNone(other["scanned_anywhere"])
        self.assertTrue(other["withheld_reason"])
        with self.assertRaises(ValueError):
            discovery.placement_reference(12, 4, True, assumption="uniform_fixed_total")

    def test_exact_reference_against_exhaustive_binary_strings(self):
        for n in range(1, 9):
            for k in range(n + 1):
                layouts = list(map(set, combinations(range(n), k)))
                for w in range(1, n + 1):
                    ref = discovery.placement_reference(n, k, w, assumption="uniform_fixed_total")
                    windows = [set(range(i, i+w)) for i in range(n-w+1)]
                    self.assertEqual(ref["scanned_anywhere"]["favorable"],
                                     sum(any(x <= s for x in windows) for s in layouts))
                    self.assertEqual(ref["fixed_close"]["favorable"], sum(windows[-1] <= s for s in layouts))
