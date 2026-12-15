"""Synthetic D45 and D175–180 checks. All databases in memory, no external evidence."""

from copy import deepcopy
import json
from unittest.mock import patch

from runway_core import dependencies as dep, evidence, measurement, synthesis
from tests.test_phase5a_measurement import Fixture, META, target


def notes(**kw):
    return dict(dict(wording="The recorded detail occurs among these opportunities.",
                     selection="systematic", claim_type="description", scope="observed",
                     alternatives=["A second presentation of the same design."],
                     evidence_needed="Check independently matched rear views.",
                     impact="A join could change the grouping.", review_cost="One matched view.",
                     design_relevance="Compare openings on different designs."), **kw)


class Synthesis(Fixture):
    def pin(self, roster, name="count", **kw):
        return dep.measurement("E", measurement.measure(
            self.c, "E", name, roster_revision=roster, **kw, **META))

    def sample(self):
        from runway_core import collection, composition

        slots = self.targets(target("a"), target("b"))
        roster = self.roster(slots)
        self.judge()
        self.judge("b", "absent")
        for k in "ab":
            evidence.assess(self.c, "E", k + "-left", "v-" + k, visibility="clear",
                            adequate=True, cue="Synthetic boundary", reviewer="fixture")
        data = collection.build(self.c, "E", {"toe": self.pin(roster)})
        row, = composition.analyze(data, dict(question="toe"))["results"]
        return data, row

    def verify_one(self, data, row, **kwargs):
        request = dict(results=[row], challenges={row["id"]: notes(**kwargs)})
        out = synthesis.verify(self.c, data, request)
        self.assertEqual(out, json.loads(json.dumps(out, allow_nan=False)))
        return out, out["results"][0]

    def test_snapshot_never_verifies_itself_or_dispatches_arbitrary_import(self):
        data = dict(event_id="E", appearances=["a", "b"], questions={})
        row = dict(id="submitted", module="os.path", kind="measurement", summary={"validated": True})
        with patch("runway_core.synthesis.replay.import_module") as load:
            out = synthesis.analyze(data, dict(results=[row]))
            load.assert_not_called()
        self.assertEqual(len(out["sections"]), 7)
        self.assertFalse(any(out["sections"].values()))
        self.assertEqual(out["results"][0]["status"], "provisional")
        self.assertFalse(out["profiles"])
        self.assertFalse(out["replays"])

    def test_unverified_adjudication_never_grounds_language(self):
        data, row = self.sample()
        spec = dict(results=[row], challenges={row["id"]: notes()})
        out = synthesis.analyze(data, spec)
        self.assertIsNone(out["context"])
        self.assertIsNone(out["results"][0]["draft"])
        self.assertFalse(any(out["sections"].values()))
        self.assertEqual(out["priorities"]["synthesis"][0]["tier"], "hold")
        self.assertEqual(out["request"], spec)

    def test_real_count_round_trip_provenance_and_no_marks_of_approval(self):
        data, row = self.sample()
        wording = "Every future collection will have this feature."
        spec = dict(results=[row], challenges={row["id"]: notes(
            wording=wording, nearest_counterexample="b",
            counts={"toe": dict(present=1, eligible=2, minimum=0.5)})},
            history=[dict(settings={"region": "back"}, outcome="unsuccessful")])
        originals = deepcopy([data, spec])
        writes = self.c.total_changes
        out = synthesis.analyze(data, spec, db=self.c)
        self.assertEqual(out, synthesis.verify(self.c, data, spec))
        self.assertEqual([data, spec], originals)
        self.assertEqual(writes, self.c.total_changes)
        self.assertFalse(self.c.in_transaction)
        f, = out["results"]
        self.assertEqual(f["replay"]["status"], "matched")
        self.assertEqual(f["status"], "bounded_draft")
        self.assertEqual(f["proposed_wording"], wording)
        self.assertEqual((f["module"], f["kind"], f["request"]), ("synthesis", "finding", spec))
        self.assertEqual(f["summary"]["conclusion"], f["draft"])
        self.assertEqual(f["summary"]["marginal_context"]["toe"]["unit"], "target")
        self.assertNotIn(wording, json.dumps(out["sections"]))
        self.assertEqual(out["sections"]["exceptions"][0]["appearance_ids"], ["b"])
        self.assertEqual(f["assessments"]["statistical_evidence"], "inapplicable_to_description")
        self.assertEqual(out["validation"]["independent"], "not_evaluated")
        self.assertEqual(out["request"]["history"], spec["history"])
        self.assertEqual(out["profiles"]["toe"]["counts"]["eligible"], 2)
        q = out["context"]["questions"]["toe"]["payload"]
        member = q["reports"]["fixed"]["members"][0]
        slot, = [i for i in q["inputs"] if i["slot_id"] in member["slots"]]
        view = slot["evidence"][0]
        self.assertEqual((view["view_id"], view["source_id"], view["match_revision"]),
                         ("v-a", "studio", 1))
        self.assertEqual(out["replays"][f["replay"]["run"]]["output"]["results"], [row])
        self.assertEqual(out["priorities"]["synthesis"][0]["tier"], "bounded")

    def test_stale_reading_while_old_detail_says_current(self):
        data, row = self.sample()
        initial, _ = self.verify_one(data, row)
        self.read(stage="assisted", author="additional", unproposed=True)
        self.assertTrue(data["questions"]["toe"]["current"])
        stale, f = self.verify_one(data, row)
        self.assertEqual(f["status"], "provisional")
        self.assertFalse(stale["profiles"])
        self.assertFalse(stale["replays"])
        self.assertTrue(any("stale" in text.lower() for text in f["replay"]["issues"]))
        change = synthesis.changes(initial, stale, reason="A review reopened the question")
        self.assertEqual(change["previous"], initial["revision"])
        self.assertEqual(change["reassess"], [row["id"]])
        self.assertIn("sections", change["changed"])
        stale["results"].clear()
        with self.assertRaises(ValueError):
            synthesis.changes(initial, stale, reason="changed")

    def test_forged_event_population_payload_and_digest(self):
        data, row = self.sample()
        for kind in ("population", "member", "stage", "pin", "digest", "scenario"):
            other = deepcopy(data)
            q = other["questions"]["toe"]
            if kind == "population":
                other["appearances"].append("other")
            elif kind == "member":
                q["payload"]["reports"]["fixed"]["members"][0]["status"] = "absent"
            elif kind == "stage":
                q["payload"]["stage"] = "draft"
            elif kind == "pin":
                q["pin"] = dep.observation("E", q["revision"])
            elif kind == "digest":
                other["fingerprint"] = "fabricated"
            else:
                q["scenario"] = "forged"
            with self.subTest(kind=kind):
                out, f = self.verify_one(other, row)
                self.assertIsNone(f["draft"])
                self.assertFalse(any(out["sections"].values()))
                self.assertFalse(out["profiles"])

    def test_wrong_ledger_same_integer_and_unknown_module(self):
        data, row = self.sample()
        for change in (dict(pins=[dep.observation("E", row["pins"][0]["revision"])]),
                       dict(pins=[dep.measurement("E", True)]),
                       dict(pins=[dep.measurement("other", 1)]),
                       dict(module="synthesis"), dict(module="os.path"),
                       dict(event_id="other"), dict(support=["a", "a"]),
                       dict(unresolved=["missing"]), dict(question_ids=["q"])):
            with self.subTest(change=change):
                out, f = self.verify_one(data, dict(row, **change))
                self.assertFalse(out["replays"])
                self.assertTrue(f["replay"]["issues"])
                self.assertEqual(f["status"], "provisional")

    def test_arbitrary_numbers_ignored_even_if_typed_pins_match(self):
        data, row = self.sample()
        for value in (True, 1.0, 2):
            modified = deepcopy(row)
            modified["summary"]["counts"]["present"] = value
            with self.subTest(value=value):
                out, f = self.verify_one(data, modified)
                self.assertEqual(f["replay"]["differences"]["summary_fields"], ["counts"])
                self.assertIsNone(f["draft"])
                self.assertFalse(any(out["sections"].values()))
        modified = dict(row, summary=dict(row["summary"], validated=True, statement="Approved."))
        _, f = self.verify_one(data, modified)
        self.assertEqual(f["status"], "provisional")

    def test_changed_identifier_missing_counterexample_and_equal_totals_different_cases(self):
        data, row = self.sample()
        for changes in (dict(counterexamples=[]), dict(counterexamples=["a"], support=["b"])):
            out, f = self.verify_one(data, dict(row, **changes))
            self.assertEqual(f["replay"]["differences"]["counterexamples"]["missing"], ["b"])
            self.assertEqual(out["priorities"]["investigation"][0]["tier"], "reconstruct")
            self.assertIsNone(f["draft"])
        _, f = self.verify_one(data, dict(row, id="forged"))
        self.assertEqual(f["replay"]["status"], "unverified")

    def test_weaker_claim_required_for_strong_prose_and_omissions(self):
        data, row = self.sample()
        for change in (dict(scope="house"), dict(scope="collection"),
                       dict(claim_type="causal"), dict(claim_type="confirmation"),
                       dict(claim_type="stability"), dict(claim_type="interpretation"),
                       dict(counts={"toe": dict(present=1, eligible=1)}),
                       dict(nearest_counterexample="a"),
                       dict(cases=dict(support=["a"], counterexamples=[], unresolved=[]))):
            with self.subTest(change=change):
                out, f = self.verify_one(data, row, **change)
                self.assertEqual(f["replay"]["status"], "matched")
                self.assertEqual(f["status"], "provisional")
                self.assertTrue(f["challenge"]["issues"])
                self.assertIsNone(f["draft"])
                self.assertFalse(any(out["sections"].values()))

    def test_duplicate_is_not_a_replication_and_conflicting_ids_are_held(self):
        data, row = self.sample()
        out = synthesis.verify(self.c, data, dict(results=[row, row]))
        first, second = out["results"]
        self.assertEqual(second["duplicate_of"], first["id"])
        self.assertEqual(len(out["replays"]), 1)
        self.assertEqual(len(out["sections"]["exceptions"]), 1)
        out = synthesis.verify(self.c, data, dict(results=[row, dict(row, counterexamples=[])]))
        self.assertFalse(any(out["sections"].values()))
        self.assertTrue(all(f["replay"]["issues"] for f in out["results"]))

    def test_different_priorities_explicit_checks_and_history(self):
        data, row = self.sample()
        weaker = dict(row, id="synthetic", request={"question": "toe", "kind": "prevalence"})
        spec = dict(results=[row, weaker], challenges={
            row["id"]: notes(nearest_counterexample="b"),
            weaker["id"]: notes(claim_type="confirmation")})
        out = synthesis.verify(self.c, data, spec)
        first, second = out["results"]
        self.assertEqual(out["priorities"]["synthesis"][0]["id"], first["id"])
        self.assertEqual(out["priorities"]["investigation"][0]["id"], second["id"])
        self.assertTrue(all(entry["reasons"] for q in out["priorities"].values() for entry in q))

    def test_empty_and_disputed_populations(self):
        from runway_core import collection, composition
        empty = self.pin(self.roster())
        data = collection.build(self.c, "E", {"q": empty})
        row, = composition.analyze(data, {"question": "q"})["results"]
        out, f = self.verify_one(data, row)
        self.assertIsNone(f["draft"])
        self.assertIsNone(out["profiles"]["q"]["counts"]["minimum"])
        slots = self.targets(target("a"), target("b", eligibility="unknown"))
        self.judge()
        self.judge("b", "absent")
        pin = self.pin(self.roster(slots, name="disputed"), name="alternate", scenarios={
            "include": {"b-left": True}, "exclude": {"b-left": False}})
        data = collection.build(self.c, "E", {"q": pin}, scenarios={"q": "include"})
        row, = composition.analyze(data, {"question": "q"})["results"]
        out, f = self.verify_one(data, row)
        p = out["profiles"]["q"]
        self.assertEqual(p["counts"]["eligible"], 2)
        self.assertEqual(p["alternatives"]["exclude"]["counts"]["eligible"], 1)
        self.assertEqual(p["alternatives"]["exclude"]["changed_members"], ["b-left"])
        self.assertEqual(out["priorities"]["synthesis"][0]["tier"], "qualified")

    def test_invalid_json_challenges_or_stale_transaction(self):
        data, row = self.sample()
        for spec in (dict(results=[], history=[float("inf")]), dict(results=[row], history=[(1,)]),
                     dict(results=[], challenges={"missing": {}}), dict(results=[], history=[{1: 1}]),
                     dict(results=[row], challenges={row["id"]: dict(cases={"support": ["a"]})}),
                     dict(results=[row], dominance=["toe", "toe"]), dict(results="no")):
            with self.subTest(spec=list(spec)), self.assertRaises(ValueError):
                synthesis.analyze(data, spec)
        self.c.execute("BEGIN")
        with self.assertRaisesRegex(ValueError, "fresh read"):
            synthesis.verify(self.c, data, dict(results=[row]))
        self.assertTrue(self.c.in_transaction)
        self.c.rollback()

    def looks(self, first="1100", second="0110"):
        from runway_core import collection

        self.register(["c", "d"])
        pins = {}
        for key, feature, pattern in (("toe", "toe_exposure", first), ("split", "toe_division", second)):
            roster = self.roster(self.sides(*"abcd"), feature_id=feature, unit="appearance", name=key)
            for look, bit in zip("abcd", pattern):
                if bit != "?":
                    for side in ("left", "right"):
                        self.judge(look, "present" if bit == "1" else "absent",
                                   feature_id=feature, side=side)
            pins[key] = self.pin(roster, name=key)
        return collection.build(self.c, "E", pins)

    def edge(self, key, before, after, previous=0):
        evidence.record_order(self.c, "E", key, before_view="v-" + before, after_view="v-" + after,
                              kind="published", reviewer="fixture", basis="Named source only",
                              source_id="studio", locator="urn:fixture", expected_revision=previous)

    def test_same_totals_sensitive_neighbors_and_revised_source_order(self):
        from runway_core import sequence

        data = self.looks()
        for a, b in zip("abc", "bcd"):
            self.edge(a + b, a, b)
        ordered = sequence.with_orders(self.c, data)
        request = dict(questions=["toe", "split"], scenarios=[
            dict(name="gallery", kind="published", source_id="studio"),
            dict(name="swap", kind="hypothetical", basis="Swap adjacent appearances",
                 positions=["a", "c", "b", "d"])])
        row, = sequence.analyze(ordered, request)["results"]
        out, f = self.verify_one(ordered, row)
        self.assertEqual(f["replay"]["status"], "matched")
        reading, = out["sections"]["internal_structure"]
        self.assertIn(["toe", "present"], reading["measure"]["invariant"])
        self.assertIn(["toe", "run_lengths"], reading["measure"]["changed"])
        self.assertEqual(reading["orders"][1]["kind"], "hypothetical")
        self.assertEqual(out["priorities"]["synthesis"][0]["tier"], "qualified")
        forged = deepcopy(row)
        forged["summary"]["scenarios"][0]["spans"][0]["positions"] = ["a", "c", "b", "d"]
        _, held = self.verify_one(ordered, forged)
        self.assertIn("scenarios", held["replay"]["differences"]["summary_fields"])
        self.assertIsNone(held["draft"])
        _, absent = self.verify_one(data, row)
        self.assertIsNone(absent["draft"])
        self.edge("bc", "c", "b", previous=1)
        self.assertTrue(self.detail(data["questions"]["toe"]["revision"])["current"])
        stale, held = self.verify_one(ordered, row)
        self.assertIsNone(held["draft"])
        self.assertIn("Order context changed", held["replay"]["issues"][0])
        self.assertFalse(stale["replays"])
        refreshed = sequence.with_orders(self.c, data)
        _, different = self.verify_one(refreshed, row)
        self.assertEqual(different["status"], "provisional")

    def test_unsupported_sequence_has_no_declarative_run(self):
        from runway_core import sequence

        data = sequence.with_orders(self.c, self.looks())
        row, = sequence.analyze(data, dict(questions=["toe"], scenarios=[
            dict(name="walk", kind="reconciled")]))["results"]
        out, f = self.verify_one(data, row)
        self.assertEqual(f["replay"]["status"], "matched")
        self.assertIsNone(f["draft"])
        self.assertFalse(out["sections"]["internal_structure"])

    def test_withheld_prevalence_never_reconstructed_from_usable_descriptions(self):
        from runway_core import collection, composition, visual

        self.rules.update(visual.install_rules(self.c, ["garments"])["revisions"])
        feature = "garments_shoulder_coverage"
        bindings = self.targets(*(target(k, side, feature=feature, region="shoulder", unit="side",
                      eligibility="excluded" if k == "b" and side == "right" else "eligible")
                      for k in "ab" for side in ("left", "right")))
        roster = self.roster(bindings, feature_id=feature, unit="side")
        for k in "ab":
            for side, value in (("left", "full"), ("right", "none")):
                self.judge(k, side=side, feature_id=feature, region="shoulder", value=value)
        data = collection.build(self.c, "E", {"shoulder": self.pin(roster)})
        base, = composition.analyze(data, {"question": "shoulder"})["results"]
        narrower, = composition.analyze(data, {"question": "shoulder", "kind": "categorical"})["results"]
        out = synthesis.verify(self.c, data, dict(results=[base, narrower], challenges={
            narrower["id"]: notes(parent=base["id"], added_information="Distribution of comparable values")}))
        broad, specific = out["results"]
        self.assertIsNone(broad["draft"])
        self.assertIsNone(out["profiles"]["shoulder"]["counts"]["minimum"])
        self.assertEqual(out["profiles"]["shoulder"]["exclusions"], {"roster": 1})
        self.assertEqual(specific["draft"]["measure"]["used"], 3)
        self.assertEqual(specific["draft"]["measure"]["distribution"]["full"]["count"], 2)
        self.assertTrue(specific["comparisons"][0]["checked"])
        self.assertIn("no prevalence", out["sections"]["composition"][-1]["statement"])
        _, held = self.verify_one(data, narrower, counts={"shoulder": dict(present=2, eligible=3)})
        self.assertIsNone(held["draft"])

    def test_discovery_keeps_trial_exceptions_and_declared_scope(self):
        from runway_core import discovery

        data = self.looks()
        row, = discovery.analyze(data, {"questions": ["toe", "split"], "mode": "screened",
            "resolution": "Two visual features", "allocation": "equal_look", "search": {"widths": [2]},
            "alternatives": [{"name": "earlier", "reason": "Remove last two looks",
                              "changes": {"population": ["a", "b"]}}]})["results"]
        out, f = self.verify_one(data, row)
        self.assertEqual(f["selection"], "exploratory")
        self.assertEqual(out["sections"]["dominant_characteristics"][0]["measure"]["richness"], 2)
        self.assertEqual(out["sections"]["exceptions"][0]["appearance_ids"], ["a", "c"])
        self.assertEqual(f["draft"]["measure"]["outcomes"], {"observed_once": 1})
        run = out["replays"][f["replay"]["run"]]["output"]["results"][0]
        self.assertEqual(run["summary"]["search"]["trials"][0]["counts"]["support"], ["b"])
        self.assertEqual(run["summary"]["alternatives"][0]["population"], ["a", "b"])

    def test_cooccurrence_uses_joint_denominator_and_open_contrast(self):
        from runway_core import cooccurrence

        data = self.looks("1111", "1?00")
        row, = cooccurrence.analyze(data, dict(left="toe", right="split", unit="appearance"))["results"]
        out = synthesis.verify(self.c, data, dict(results=[row], dominance=["toe", "split"]))
        f, = out["results"]
        joint = f["draft"]["measure"]["joint"]
        self.assertEqual((joint["present"], joint["unresolved"], joint["eligible"]), (1, 1, 4))
        self.assertTrue(f["draft"]["measure"]["contrast_limits"])
        self.assertEqual(out["sections"]["dominant_characteristics"][0]["leaders"], ["toe"])
        self.assertTrue(any("dependence" in x for x in f["challenge"]["cautions"]))

    def test_no_lead_when_uncertainty_overlaps(self):
        from runway_core import cooccurrence

        data = self.looks("1100", "1?00")
        row, = cooccurrence.analyze(data, dict(left="toe", right="split", unit="appearance"))["results"]
        out = synthesis.verify(self.c, data, dict(results=[row], dominance=["toe", "split"]))
        rank, = out["sections"]["dominant_characteristics"]
        self.assertEqual(rank["status"], "unresolved")
        self.assertEqual(rank["leaders"], [])
        self.assertEqual(rank["count_ranges"], {"toe": [2, 2], "split": [1, 2]})

    def test_family_comparison_keeps_reference_and_does_not_promote_a_history(self):
        from runway_core import families

        data, _ = self.sample()
        row, = families.analyze(data, dict(kind="transformations", axes={"toe": "component"},
            nodes={"a": {"toe": "a-left"}, "b": {"toe": "b-left"}},
            links={"ab": dict(reference="a", target="b", selection="First example",
                              alternative="Pose", alignment="Matched left toe views")}))["results"]
        out, f = self.verify_one(data, row)
        self.assertEqual(f["status"], "bounded_draft")
        section, = out["sections"]["variation_and_transformation"]
        link = section["measure"]["ab"]
        self.assertEqual((link["reference"], link["target"]), ("a", "b"))
        self.assertEqual(link["changed"], ["toe"])
        self.assertTrue(any("history" in s for s in f["limitations"]))
        stale = dict(data, transitions=[{"pin": dep.observation("E", 1, kind="transformation")}])
        _, held = self.verify_one(stale, row)
        self.assertIsNone(held["draft"])

    def test_forged_input_is_never_rescued_by_same_replay_text(self):
        from runway_core import composition

        data, row = self.sample()
        forged = dict(row, counterexamples=[])
        with patch.object(composition, "analyze", return_value=dict(
                event_id="E", results=[forged], limitations=["Synthetic faulty analysis"])):
            out, f = self.verify_one(data, forged)
            self.assertEqual(f["replay"]["status"], "unverified")
            self.assertIsNone(f["draft"])
            self.assertFalse(out["profiles"])

    def test_selected_search_stays_within_its_actual_cases(self):
        from runway_core import discovery

        data = self.looks()
        spec = dict(questions=["toe", "split"], allocation="occurrence",
                    resolution="toe features", mode="fixed", population=["a", "c"])
        row, = discovery.analyze(data, spec)["results"]
        out, f = self.verify_one(data, row, scope="selected")
        self.assertEqual(f["selection"], "systematic")
        self.assertEqual(f["draft"]["population"], ["a", "c"])
        self.assertEqual(f["draft"]["outside_population"], ["b", "d"])
        self.assertFalse(out["sections"]["composition"])
        self.assertEqual(out["profiles"]["toe"]["counts"]["eligible"], 4)

    def test_real_sensitivity_links_and_investigation_order(self):
        from runway_core import collection, composition

        data, first = self.sample()
        selected = self.roster([dict(target_id=k + "-left", entity_id="shoe-" + k) for k in "ab"],
                               name="all", unit="appearance")
        base = collection.build(self.c, "E", dict(toe=data["questions"]["toe"]["pin"],
                                                  wider=self.pin(selected, name="all")))
        second, = composition.analyze(base, dict(question="wider"))["results"]
        out = synthesis.verify(self.c, base, dict(results=[first, second], challenges={
            first["id"]: notes(nearest_counterexample="b"),
            second["id"]: notes(sensitivity=[first["id"]], evidence_needed="Check each right side.")}))
        a, b = out["results"]
        self.assertEqual(a["status"], "bounded_draft")
        self.assertEqual(b["status"], "bounded_draft")
        comparison, = b["comparisons"]
        self.assertTrue(comparison["checked"])
        self.assertTrue(comparison["changed"])
        self.assertEqual(b["same_wording_as"], a["id"])
        self.assertEqual(out["priorities"]["synthesis"][0]["id"], a["id"])
        self.assertEqual(out["priorities"]["investigation"][0]["id"], b["id"])
        self.assertEqual(out["priorities"]["investigation"][0]["proposed_cost"], "One matched view.")

    def test_two_aliases_of_one_pin_are_not_independent_recurrence(self):
        from runway_core import collection, composition

        data, row = self.sample()
        pin = data["questions"]["toe"]["pin"]
        paired = collection.build(self.c, "E", dict(toe=pin, alias=pin))
        another, = composition.analyze(paired, {"question": "alias"})["results"]
        out = synthesis.verify(self.c, paired, dict(results=[row, another]))
        a, b = out["results"]
        self.assertEqual(b["duplicate_of"], a["id"])
        self.assertEqual(len(out["sections"]["composition"]), 1)

    def test_synthetic_measurement_with_injected_producer_preserves_missing_candidates(self):
        # Only Phase 5 APIs and a fixed JSON response are used in this test.
        from unittest.mock import Mock

        roster = self.roster(self.targets(target("a"), target("b")))
        self.judge()
        self.judge("b", "absent")
        pin = self.pin(roster)
        q = dict(self.detail(pin["revision"]), scenario="fixed")
        data = dict(event_id="E", questions={"q": q}, appearances=["a", "b"])
        row = dict(id="fixture", module="composition", kind="prevalence",
                   request={"question": "q"}, pins=[pin], question_ids=["q"],
                   summary={"counts": q["payload"]["reports"]["fixed"]["counts"]},
                   support=["a"], counterexamples=["b"], unresolved=[])
        builder, producer = Mock(), Mock()
        builder.build.return_value = data
        producer.analyze.return_value = dict(event_id="E", results=[row, dict(row, id="other")],
                                             limitations=["Only the specified synthetic cases."])
        with patch("runway_core.synthesis.replay._module",
                   side_effect={"collection": builder, "composition": producer}.__getitem__):
            result = synthesis.verify(self.c, data, dict(results=[row, row]))
            producer.analyze.assert_called_once_with(data, row["request"])
            record, = result["replays"].values()
            self.assertEqual(record["omitted"], ["other"])
            self.assertEqual(result["results"][0]["status"], "bounded_draft")
            forged = dict(row, pins=[pin, dep.observation("E", pin["revision"], kind="finding")])
            producer.analyze.return_value["results"] = [forged]
            _, held = self.verify_one(data, forged)
            self.assertEqual(held["status"], "provisional")
            self.assertTrue(held["replay"]["issues"])

    def test_provisional_review_diagnoses_internal_conflicts_without_live_replay(self):
        data, row = self.sample()
        changed = dict(row, counterexamples=[])
        provisional = synthesis.analyze(data, dict(results=[changed, changed]))
        first, repeat = provisional["results"]
        self.assertEqual(provisional["unverified_context"], data)
        self.assertEqual(repeat["duplicate_of"], first["id"])
        self.assertTrue(any("disagree" in issue for issue in first["replay"]["issues"]))
        self.assertFalse(any(provisional["sections"].values()))
