"""Operator queues against real migrated ledgers, disposable synthetic media only."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from runway_core import evidence, inspection, observations as obs, runs, visual
from tests.test_phase4a_visual import EVENT, VisualCase


class InspectionCase(VisualCase):
    def data(self, appearance="a"):
        return inspection.report(self.db, EVENT, appearance_id=appearance)

    def items(self, kind, appearance="a"):
        return [t for t in self.data(appearance)["tasks"] if t["kind"] == kind]

    def item(self, kind):
        record, = self.items(kind)
        return record

    def discovery(self):
        self.q = self.plan["questions"].pop()
        return self.execute()

    def route(self, proposal, decision="plan", **fields):
        return inspection.review_discovery(self.db, EVENT, proposal["task_id"],
            input_digest=proposal["input_digest"], based_on=proposal["review_revision"],
            reviewer="operator", origin="human", reason="Synthetic routing only",
            decision=decision, **fields)


class Passes(InspectionCase):
    def test_empty_roster_is_not_completion_or_a_negative(self):
        state = self.discovery()
        self.assertEqual(len(state["completed"]), 8)
        self.assertEqual(state["completed"]["verification"]["coverage"]["questions"], 0)
        data = self.data()
        self.assertEqual(data["summary"]["questions"], 0)
        self.assertEqual(self.item("features")["status"], "no_visual_questions")
        self.assertTrue(data["summary"]["outstanding"])
        inv = self.item("inventory")
        self.assertTrue(inv["attempted"])
        self.assertFalse(inv["complete"])
        proposal = self.item("proposal")
        self.assertIn(proposal["task_id"], data["queue"])
        self.assertTrue(proposal["sweep"])
        self.assertFalse(proposal["inventory"])
        self.assertEqual(proposal["term"], "possible shoe opening")
        self.assertEqual({r["run_id"] for r in proposal["readings"]}, {state["run_id"]})
        self.assertEqual(obs.history(self.db, EVENT), [])
        runs.review(self.db, state["run_id"], "reviewed", "audit", "Run only", 0)
        self.assertFalse(self.item("proposal")["complete"])

    def test_fourteen_independent_zones_and_one_toe_draft(self):
        self.execute()
        data = self.data()
        self.assertEqual(data["summary"]["unexamined_regions"], 13)
        scope, = data["appearances"]
        self.assertEqual(set(scope["unexamined_regions"]), set(visual.ZONES)-{"ankles_feet"})
        self.assertIn("nails", scope["unexamined_regions"])
        self.assertEqual(len(self.items("zone")), 14)
        self.assertFalse(self.item("question")["supported"])
        self.assertEqual(self.item("question")["status"], "needs_review")
        self.assertEqual(self.item("proposal")["status"], "provisional")
        self.assertEqual(data["queue"], [t["task_id"] for t in inspection.review_queue(
            self.db, EVENT, appearance_id="a")])
        self.assertEqual(self.data("b")["summary"]["unexamined_regions"], 14)
        self.assertEqual(self.data(None)["summary"]["appearances"], 2)
        self.assertNotIn(str(self.image), json.dumps(data))

    def test_inventory_and_fresh_readings_cannot_fill_independent_sweep(self):
        reading = dict(self.fixture["sweep"]["readings"][0], zone="nails", proposals=["unfamiliar edge"])
        self.fixture["inventory"]["readings"].append(reading)
        self.fixture["verification"]["readings"].append(deepcopy(reading))
        self.discovery()
        self.assertEqual(self.data()["summary"]["unexamined_regions"], 13)
        proposal = next(p for p in self.items("proposal") if p["zone"] == "nails")
        self.assertTrue(proposal["inventory"])
        self.assertFalse(proposal["sweep"])
        self.assertEqual(proposal["term"], "unfamiliar edge")
        self.assertNotIn("feature_id", proposal)

    def test_partial_checkpoint_is_attempted_but_without_draft(self):
        state = self.execute(through="features")
        question = self.item("question")
        self.assertTrue(question["attempted"])
        self.assertFalse(question["supported"])
        self.assertEqual(question["heads"], [])
        self.assertIsNone(question["plans"][0]["observation_revision"])
        self.assertEqual(self.item("run")["run_ids"], [state["run_id"]])
        self.execute()
        self.assertFalse(self.items("run"))
        self.assertEqual(self.item("question")["task_id"], question["task_id"])

    def test_repeated_runs_and_replay_add_links_not_discoveries(self):
        self.discovery()
        before = self.data()
        self.execute()
        self.assertEqual(self.data(), before)
        self.extra("repeat")
        self.match("repeat", 1, role="replay")
        self.plan["views"][1]["match_revision"] = 2
        link = dict(self.fixture["sweep"]["readings"][0], view="v2")
        self.fixture["sweep"]["readings"].extend([link, deepcopy(link)])
        self.execute()
        after = self.data()
        self.assertEqual(before["queue"], after["queue"])
        self.assertEqual(len(after["runs"]), 2)
        self.assertEqual(after["event_coverage"]["sequence"]["repeated_views"], 1)
        self.assertEqual({r["view_id"] for r in self.item("proposal")["readings"]}, {"front", "repeat"})

    def test_withheld_omitted_and_later_revoked_rights(self):
        self.extra("blur", usable=False)
        self.plan["views"].pop(0)
        self.fixture = {}
        self.execute()
        views = self.item("views")
        self.assertEqual(views["omitted"], ["front"])
        self.assertEqual(views["withheld"], ["blur"])
        self.assertEqual(self.item("question")["status"], "not_examined")
        self.assertEqual(self.data()["summary"]["unexamined_regions"], 14)
        self.allow("gallery", "automated_analysis", decision="denied")
        self.assertEqual(self.item("views")["status"], "withheld")
        self.assertIn("automated_analysis", self.data()["event_views"]["front"]["blocked"])

    def test_matched_and_unmatched_positions_are_not_appearances(self):
        self.add_slot(dict(slot_id="extra", kind="photo", source_id="gallery", position="7",
                           locator="urn:extra", views=[dict(view_id="unknown", subject_id="X")]), None)
        gap, = self.items("match", None)
        self.assertEqual(gap["positions"][0]["position"], "7")
        self.assertEqual(gap["positions"][0]["status"], "unmatched")
        self.assertEqual(self.data(None)["summary"]["appearances"], 2)
        self.assertEqual(self.data(None)["event_coverage"]["collection"]["matched_appearances"], 1)

    def test_configurations_keep_independent_sweeps(self):
        evidence.intake(self.db, dict(event=dict(event_id=EVENT), states=[
            dict(appearance_id="a", state_id="turn", description="Synthetic turn")]))
        self.extra("back", state_id="turn")
        self.plan["views"].pop()
        self.execute()
        summaries = {r["state_id"]: r for r in self.data()["appearances"]}
        self.assertEqual(summaries[None]["examined_regions"], 1)
        self.assertEqual(summaries["turn"]["examined_regions"], 0)
        self.assertEqual(self.data()["summary"]["appearances"], 1)


class Routing(InspectionCase):
    def test_review_creates_scoped_plan_only_then_reconciles(self):
        self.discovery()
        p = self.item("proposal")
        routed = self.route(p, question=self.q, author="second")
        self.assertEqual(self.item("proposal")["status"], "follow_up")
        self.assertEqual(routed["plan"]["views"], self.plan["views"])
        self.assertEqual(obs.history(self.db, EVENT), [])
        self.assertNotIn(p["term"], json.dumps(routed["plan"]))
        with self.assertRaisesRegex(ValueError, "stale"):
            self.route(p, question=self.q, author="second")
        self.plan = routed["plan"]
        self.execute()
        self.assertEqual(self.item("proposal")["status"], "mapped")
        self.assertEqual(self.item("question")["task_id"], routed["question_id"])
        self.assertEqual(self.item("question")["status"], "needs_review")
        self.assertFalse(obs.current(self.db, EVENT, stage="adjudication"))
        self.match("front", 1, "disputed")
        self.assertEqual(self.item("proposal")["status"], "stale")
        self.assertEqual(self.item("question")["status"], "stale")
        self.assertEqual(self.data()["summary"]["unexamined_regions"], 14)

    def test_review_rejects_wrong_side_zone_pin_or_feature(self):
        self.discovery()
        p = self.item("proposal")
        for changes in (dict(side="right"), dict(zone="nails"), dict(rule_revision=999),
                        dict(feature_id="unknown"), dict(entity_id="absent")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.route(p, question=dict(self.q, **changes), author="fixture")
        with self.assertRaises(ValueError):
            self.route(p, "defer", status="absent", missing="no scan")
        self.assertEqual(self.item("proposal")["review_revision"], 0)
        self.allow("gallery", "storage", decision="denied")
        with self.assertRaises(ValueError):
            self.route(p, question=self.q, author="fixture")
        with self.assertRaisesRegex(ValueError, "currently supported"):
            self.route(self.item("proposal"), question=self.q, author="fixture")

    def test_exhaustion_defers_without_answer_and_new_evidence_reopens(self):
        self.discovery()
        p = self.item("proposal")
        self.route(p, "defer", status="indeterminate", missing="side view of the edge")
        deferred = self.item("proposal")
        self.assertTrue(deferred["complete"])
        self.assertNotIn(deferred["task_id"], self.data()["queue"])
        self.assertEqual(deferred["unresolved"], "indeterminate")
        self.assertFalse(obs.history(self.db, EVENT))
        self.extra("side")
        stale = self.item("proposal")
        self.assertEqual(stale["status"], "stale")
        self.assertFalse(stale["complete"])
        self.route(stale, "reopen")
        self.assertEqual(self.item("proposal")["status"], "provisional")


class CLI(InspectionCase):
    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-E", "-S", "-m", "runway_core.inspection", *args],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)

    def test_cli_versioned_follow_up_does_not_execute_plan(self):
        self.discovery()
        p = self.item("proposal")
        args = dict(event_id=EVENT, task_id=p["task_id"], input_digest=p["input_digest"], based_on=0,
                    origin="human", reviewer="synthetic", reason="test", decision="plan",
                    author="fixture", question=self.q)
        source = self.root / "routing.json"
        source.write_text(json.dumps(args))
        result = self.cli("--db", self.path, "review-discovery", source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["plan"]["questions"], [self.q])
        self.assertFalse(obs.history(self.db, EVENT))
        self.assertEqual(self.item("proposal")["review_revision"], 1)
        stale = self.cli("--db", self.path, "review-discovery", source)
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn("stale", stale.stderr)

    def test_explicit_read_only_work_file(self):
        self.discovery()
        before = self.path.read_bytes()
        for cmd, expected in (("report", self.data()), ("queue", inspection.review_queue(
                self.db, EVENT, appearance_id="a"))):
            result = self.cli("--db", self.path, cmd, EVENT, "--appearance", "a")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), expected)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertNotEqual(self.cli("report", EVENT).returncode, 0)
        typo = self.root / "missing.db"
        self.assertNotEqual(self.cli("--db", typo, "queue", EVENT).returncode, 0)
        self.assertFalse(typo.exists())
        with patch("runway_core.db.ROOT", self.root):
            (self.root / "runway.sqlite").symlink_to(self.path)
            with self.assertRaisesRegex(ValueError, "work database"):
                self.data()


class Decisions(InspectionCase):
    def read(self, stage, status="present", author=None, **kw):
        args = dict(origin="human", author=author or stage, method="synthetic review", reason="test",
                    region="toe", side="left", stage=stage, rule_revision=self.versions["toe_exposure"])
        if status == "present":
            args["evidence"] = [dict(view_id="front", match_revision=1, visibility="clear",
                                     clue="Synthetic visible opening")]
        args.update(kw)
        return obs.record(self.db, EVENT, "shoe", "toe_exposure", status, **args)

    def test_updated_review_reopens_decision_and_match_dispute_invalidates_all(self):
        self.execute()
        q = self.item("question")
        draft = q["heads"][0]["observation_revision"]
        review = self.read("assisted", inputs=[draft])
        self.assertEqual(self.item("question")["status"], "needs_adjudication")
        decision = self.read("adjudication", inputs=[review])
        judged = self.item("question")
        self.assertEqual(judged["task_id"], q["task_id"])
        self.assertNotEqual(judged["input_digest"], q["input_digest"])
        self.assertTrue(judged["classification_resolved"])
        self.assertNotIn(q["task_id"], self.data()["queue"])
        updated = self.read("assisted", inputs=[draft], previous=review)
        stale = self.item("question")
        self.assertEqual(stale["status"], "stale")
        self.assertIn(q["task_id"], self.data()["queue"])
        self.assertIn(dict(cause="superseded", cause_id=review), next(
            h for h in stale["heads"] if h["stage"] == "adjudication")["invalid"])
        self.read("adjudication", inputs=[updated], previous=decision)
        self.assertTrue(self.item("question")["complete"])
        self.match("front", 1, "disputed")
        after = self.item("question")
        self.assertEqual(after["status"], "stale")
        self.assertFalse(any(h["current"] for h in after["heads"]))
        self.assertEqual(self.data()["summary"]["classifications_resolved"], 0)

    def test_new_review_outside_adjudication_is_routed(self):
        first = self.read("assisted", unproposed=True)
        self.read("adjudication", inputs=[first])
        self.read("assisted", unproposed=True, author="second reader")
        question = self.item("question")
        self.assertEqual(question["status"], "outstanding_review")
        self.assertFalse(question["classification_resolved"])

    def test_context_change_is_not_loss_of_cited_match(self):
        self.extra("context")
        self.execute()
        self.match("context", 1, "disputed")
        question = self.item("question")
        self.assertEqual(question["status"], "context_changed")
        self.assertTrue(question["heads"][0]["current"])
        changes = question["plans"][0]["input_changes"]
        self.assertFalse(changes["cited"])
        self.assertEqual(changes["context"][0]["view_id"], "context")

    def test_changed_model_context_preserves_supported_human_adjudication(self):
        self.extra("context")
        self.execute()
        draft = self.item("question")["heads"][0]["observation_revision"]
        review = self.read("assisted", inputs=[draft])
        self.read("adjudication", inputs=[review])
        self.match("context", 1, "disputed")
        q = self.item("question")
        self.assertEqual(q["status"], "context_changed")
        self.assertFalse(q["complete"])
        self.assertTrue(q["supported"])
        self.assertTrue(q["classification_resolved"])
        self.assertEqual(q["adjudicated_status"], "present")

    def test_assisted_discovery_and_exhausted_unresolved_adjudication_outside_plan(self):
        self.discovery()
        fields = dict(status="not_observable", missing="The other side is hidden.", side="right")
        assisted = self.read("assisted", unproposed=True, **fields)
        item = self.item("question")
        self.assertEqual(item["omissions"], ["assisted"])
        self.assertTrue(item["outside_plan"])
        self.read("adjudication", inputs=[assisted], **fields)
        result = self.item("question")
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["adjudicated_status"], "not_observable")
        self.assertTrue(result["complete"])
        self.assertFalse(result["classification_resolved"])
        self.assertEqual(self.data()["summary"]["adjudicated_unresolved"], 1)
        self.assertEqual(self.data()["summary"]["classifications_resolved"], 0)

    def test_blind_omission_has_revision_but_no_blind_answer_or_tokens(self):
        self.allow("gallery", "evaluation")
        reviewer = "synthetic blind reviewer"
        token = obs.blind_packet(self.db, EVENT, "a", reviewer=reviewer)[0]["token"]
        rev = self.read("blind", author=reviewer, reason="private reasoning", evidence=[
            dict(token=token, visibility="clear", clue="private cue")])
        item = self.item("question")
        self.assertEqual(item["omissions"], ["blind"])
        self.assertTrue(item["blind_only"])
        self.assertNotIn("entity_id", item)
        self.assertNotIn("status", item["heads"][0])
        self.assertEqual(item["heads"][0]["observation_revision"], rev)
        packet = json.dumps(self.data())
        for forbidden in (token, reviewer, "private cue", "private reasoning", "urn:test", "file://"):
            self.assertNotIn(forbidden, packet)

    def test_new_rule_reopens_even_without_changed_match(self):
        self.execute()
        old = self.item("question")
        feature = "toe_exposure"
        revised = obs.define_rule(self.db, feature, obs.rule(self.db, feature)["definition"],
            previous=self.versions[feature], author="fixture", reason="Synthetic revision")
        new = self.item("question")
        self.assertEqual(old["task_id"], new["task_id"])
        self.assertTrue(new["plans"][0]["stale_rule"])
        self.assertEqual(new["rule_revision"], revised)
        self.assertEqual(new["status"], "stale")

    def test_withheld_verification_and_skipped_question_have_distinct_next_actions(self):
        self.question("right", "toe_exposure", "shoe", "garments", side="right")
        self.fixture["features/right"] = dict(cues={}, evidence=[])
        self.fixture["check/left"] = dict(verdict="withhold", reason="May be transparent",
                                          alternatives=["transparent upper"], missing="Side view")
        self.execute()
        left, right = sorted(self.items("question"), key=lambda q: q["side"])
        self.assertEqual(left["status"], "withheld")
        self.assertEqual(left["plans"][0]["route"]["need"], "Side view")
        self.assertEqual(left["heads"][0]["alternatives"], ["transparent upper"])
        self.assertEqual(right["status"], "not_examined")
        self.assertNotEqual(left["next_action"], right["next_action"])

    def test_scoped_observations_do_not_merge_sides_or_infer_origins(self):
        self.read("draft", origin="machine")
        review = self.read("assisted", side="right", unproposed=True)
        self.read("adjudication", side="right", origin="unspecified", inputs=[review])
        left, right = sorted(self.items("question"), key=lambda q: q["side"])
        self.assertEqual(left["status"], "needs_review")
        self.assertEqual(right["status"], "unsupported_origin")
        self.assertEqual(self.data()["summary"]["observations_outside_plan"], 2)


class Targets(InspectionCase):
    def target(self, **kw):
        target = dict(target_id="left", appearance_id="a", region="toe", side="left",
                      feature="toe_exposure", unit="footwear side", eligibility="eligible",
                      basis="Synthetic roster", requirement="Trace aperture")
        target.update(kw)
        evidence.intake(self.db, dict(event=dict(event_id=EVENT), targets=[target]))

    def test_latest_assessment_visible_and_stale_after_dispute(self):
        self.target()
        self.assertEqual(self.item("target")["status"], "not_examined")
        evidence.assess(self.db, EVENT, "left", "front", reviewer="fixture",
                        visibility="clear", cue="Traced", adequate=True)
        self.assertEqual(self.item("target")["status"], "adequate")
        evidence.assess(self.db, EVENT, "left", "front", reviewer="fixture",
                        visibility="partial", cue="Only one edge", limitation="Blur",
                        next_evidence="Oblique", expected_revision=1)
        limited = self.item("target")
        self.assertEqual(limited["status"], "limited")
        self.assertEqual(limited["assessments"][0]["next_evidence"], "Oblique")
        self.assertEqual(limited["assessments"][0]["revision"], 2)
        self.assertFalse(limited["adequate"])
        self.match("front", 1, "disputed")
        self.assertEqual(self.item("target")["status"], "stale")
        self.assertFalse(self.item("target")["assessments"][0]["current"])

    def test_exclusions_unknown_and_unfamiliar_have_no_invented_mappings(self):
        self.target(eligibility="excluded")
        self.target(target_id="R", side="right", eligibility="unknown", feature="unfamiliar detail")
        self.assertEqual({t["status"] for t in self.items("target")}, {"excluded", "eligibility_unknown"})
        self.assertEqual(self.item("mapping")["status"], "provisional")
        self.assertFalse(self.items("question"))

    def test_roster_maps_target_without_guessing_from_unit_or_plan(self):
        from runway_core import measurement

        self.target(unit="shoe")
        self.execute()
        self.assertFalse(self.item("question")["bindings"])
        self.assertEqual(self.item("mapping")["status"], "unmapped")
        fields = dict(feature_id="toe_exposure", level="attribute", scope="synthetic",
                      rule_revision=self.versions["toe_exposure"], author="fixture", reason="test")
        first = measurement.freeze_roster(self.db, EVENT, "feet", **fields)
        self.assertEqual(self.item("mapping")["measurement_revision"], first)
        second = measurement.freeze_roster(self.db, EVENT, "feet", **fields, previous=first,
                                           bindings=[dict(target_id="left", entity_id="shoe")])
        self.assertFalse(self.items("mapping"))
        q = self.item("question")
        self.assertEqual(q["bindings"][0]["measurement_revision"], second)
        self.assertEqual(self.item("target")["bindings"][0]["question_id"], q["task_id"])
        self.assertEqual(self.item("target")["status"], "not_examined")
        self.target(target_id="right", side="right")
        self.assertEqual(self.items("roster", None)[0]["status"], "stale")
        self.assertFalse(self.item("question")["bindings"])

    def test_unscheduled_expected_question_is_an_opportunity_not_an_answer(self):
        from runway_core import measurement

        self.target()
        measurement.freeze_roster(self.db, EVENT, "feet", feature_id="toe_exposure", level="attribute",
            scope="synthetic", rule_revision=self.versions["toe_exposure"], author="fixture",
            reason="test", bindings=[dict(target_id="left", entity_id="shoe")])
        q = self.item("question")
        self.assertFalse(q["attempted"])
        self.assertFalse(q["scheduled"])
        self.assertFalse(q["outside_plan"])
        self.assertEqual(q["status"], "unscheduled")


class Reconciliation(InspectionCase):
    def test_linking_assisted_discovery_does_not_accept_or_resolve_it(self):
        self.discovery()

        def record(side="left", **kw):
            return obs.record(self.db, EVENT, "shoe", "toe_exposure", "present",
                rule_revision=self.versions["toe_exposure"], stage="assisted", origin="human",
                author="fixture review", method="synthetic", reason="fixture", unproposed=True,
                region="toe", side=side, evidence=[dict(view_id="front", match_revision=1,
                    visibility="clear", clue="Synthetic boundary")], **kw)
        left, right = record(), record("right")
        with self.assertRaisesRegex(ValueError, "same scope"):
            self.route(self.item("proposal"), "link", observation_revision=right)
        self.route(self.item("proposal"), "link", observation_revision=left)
        p = self.item("proposal")
        self.assertTrue(p["complete"])
        self.assertIn(p["question_id"], self.data()["queue"])
        self.assertEqual(self.data()["summary"]["classifications_resolved"], 0)
        record(previous=left)
        self.assertEqual(self.item("proposal")["status"], "stale")

    def test_attribution_does_not_count_as_an_extra_review(self):
        self.source("note", "document")
        self.add("cuff", "component")
        claim = obs.add_claim(self.db, EVENT, "material", source_id="note", locator="urn:fixture",
            scope="entity", author="source", reason="fixture", statement="Synthetic material claim",
            entity_id="cuff", appearance_id="a")

        def read(stage, **kw):
            return obs.record(self.db, EVENT, "cuff", "component_material", "present",
                rule_revision=self.versions["component_material"], region="cuff", stage=stage,
                origin="human", author=stage, method="fixture", reason="test", qualifier="silk",
                basis="claim", claims=[claim], **kw)
        reviewer = read("assisted", unproposed=True)
        read("adjudication", inputs=[reviewer])
        q = self.item("question")
        self.assertEqual(q["status"], "resolved")
        self.assertEqual(q["heads"][-1]["claim_revisions"], [claim])
        self.assertEqual(q["heads"][-1]["review_inputs"], [reviewer])
        self.assertEqual(self.data()["summary"]["unexamined_regions"], 14)

    def test_matching_terms_on_another_side_are_batched_without_merging(self):
        self.fixture["sweep"]["readings"].append(
            dict(self.fixture["sweep"]["readings"][0], side="right"))
        self.discovery()
        p1, p2 = self.items("proposal")
        self.assertNotEqual(p1["task_id"], p2["task_id"])
        self.assertEqual(p1["batch_id"], p2["batch_id"])
        self.assertEqual(len(self.data()["batches"][p1["batch_id"]]), 2)
        self.assertEqual(self.data()["summary"]["outstanding_by_route"]["map"], 2)

    def test_incomplete_partial_order_even_when_every_appearance_has_an_edge(self):
        evidence.intake(self.db, dict(event=dict(event_id=EVENT, sequence_gaps=0, gap_basis="fixture"),
            appearances=[dict(appearance_id="c", walk_id="walk-c", basis="synthetic")]))
        self.extra("second", appearance="b", data=b"second")
        self.extra("third", appearance="c", data=b"third")

        def order(before, after):
            evidence.record_order(self.db, EVENT, before + "-" + after,
                before_view=before, after_view=after, source_id="gallery", locator="urn:synthetic",
                kind="reconciled", reviewer="operator", basis="synthetic sequence")
        order("front", "second")
        order("front", "third")
        sequence, = self.items("sequence", None)
        self.assertFalse(sequence["unique_supported_order"])
        order("second", "third")
        self.assertFalse(self.items("sequence", None))
        self.match("second", 1, "disputed", appearance="b")
        sequence, = self.items("sequence", None)
        self.assertEqual(sequence["stale_orders"], ["front-second", "second-third"])

    def test_arbitrary_run_note_cannot_close_a_task(self):
        self.discovery()
        review = self.route(self.item("proposal"), "defer", status="not_observable", missing="New view")
        runs.review(self.db, review["run_id"], "reviewed", "operator", '{"decision":"defer"}', 1)
        self.assertEqual(self.item("proposal")["status"], "stale")
        self.assertFalse(self.item("proposal")["complete"])
