"""Only synthetic media, predetermined cue packets and disposable databases."""

import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from runway_core import db as database, evidence as ev, observations as obs, runs, visual
from runway_core.observations.definitions import DEFINITIONS
from runway_core.visual import adapters
from runway_core.visual.__main__ import _example

EVENT = "example"
PIXELS = b"P6\n1 1\n255\n\x11\x44\x22"


class VisualCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "test.sqlite"
        self.db = database.connect(self.path, create=True)
        self.addCleanup(self.db.close)
        database.migrate(self.db)
        fixture = ev.synthetic_case()
        slot = fixture.pop("slots")[0]
        ev.intake(self.db, fixture)
        self.allow("gallery", "storage", "automated_analysis")
        self.image = self.root / "image.ppm"
        self.image.write_bytes(PIXELS)
        self.add_slot(dict(slot, local_path=str(self.image)), PIXELS)
        self.match("front")
        obs.add_entity(self.db, EVENT, "a", "wearer", "subject", "wearer")
        self.add("shoe", "physical_item")
        self.versions = visual.install_rules(self.db)["revisions"]
        self.plan, self.fixture = _example(self.db).values()

    def add(self, name, kind):
        obs.add_entity(self.db, EVENT, "a", name, kind, name, subject_id="wearer")

    def allow(self, source, *actions, decision="allowed", expires=None):
        for action in actions:
            rev = ev.permissions(self.db, EVENT, source)[action]["revision"]
            ev.set_permission(self.db, EVENT, source, action, decision, reviewer="fixture",
                              basis="synthetic case", expected_revision=rev, expires_on=expires)

    def add_slot(self, slot, data):
        if data:
            slot.update(sha256=hashlib.sha256(data).hexdigest())
        ev.intake(self.db, dict(event=dict(event_id=EVENT), slots=[slot]))

    def match(self, view, rev=0, decision="matched", appearance="a", **kwargs):
        return ev.review(self.db, EVENT, view, decision, appearance, reviewer="fixture",
                         basis="Synthetic braid placement", expected_revision=rev, **kwargs)

    def extra(self, view="side", *, source="gallery", data=b"synthetic detail", usable=True,
              subject="primary", kind="detail", appearance="a", local=True, state_id=None, **kwargs):
        slot = dict(slot_id=view, source_id=source, kind=kind, locator="urn:test:" + view,
                    views=[dict(view_id=view, subject_id=subject, usable=usable)], **kwargs)
        if local:
            path = self.root / view
            path.write_bytes(data)
            slot.update(local_path=str(path))
        self.add_slot(slot, data)
        self.match(view, appearance=appearance, state_id=state_id)
        self.plan["views"].append(dict(view_id=view, match_revision=1))

    def source(self, name, medium="photo"):
        ev.intake(self.db, dict(event=dict(event_id=EVENT),
                                sources=[dict(source_id=name, locator="urn:" + name, medium=medium)]))

    def question(self, key, feature, entity, name, **kwargs):
        q = dict(self.plan["questions"][0], key=key, domain=name, feature_id=feature,
                 rule_revision=self.versions[feature], entity_id=entity)
        q.update(kwargs)
        self.plan["questions"].append(q)
        return q

    def execute(self, **options):
        return visual.run(self.db, self.plan, visual.FixtureAdapter(self.fixture), **options)


class Workflow(VisualCase):
    def test_eight_passes_opaque_fresh_reading_unproposed_regions_and_replay(self):
        calls = {}

        def exchange(line):
            request = json.loads(line)
            name = request["call"]
            self.assertEqual(base64.b64decode(request["views"]["v1"]["data_base64"]), PIXELS)
            self.assertNotIn(str(self.image), line)
            calls[name] = request
            return json.dumps(dict(request_id=request["request_id"], result=self.fixture[name]))

        model = visual.JsonAdapter("offline-1", exchange)
        state = visual.run(self.db, self.plan, model)
        self.assertEqual(state["status"], "completed")
        self.assertEqual(list(state["completed"]), list(visual.PASSES))
        self.assertEqual(list(calls), ["inventory", "sweep", "boundaries", "features/left",
                                      "relationships", "composition", "verification", "check/left"])
        for name in ("inventory", "sweep", "verification"):
            self.assertEqual(set(calls[name]["context"]), {"zones"})
            self.assertNotIn("toe_exposure", json.dumps(calls[name]))
            self.assertNotIn("possible shoe opening", json.dumps(calls[name]))
        self.assertEqual(len(calls["sweep"]["context"]["zones"]), 14)
        self.assertEqual(calls["boundaries"]["context"]["sweep"], self.fixture["sweep"]["readings"])
        coverage = state["completed"]["sweep"]["coverage"]
        self.assertFalse(coverage["ankles_feet"]["inventory_proposed"])
        self.assertTrue(coverage["ankles_feet"]["sweep_proposed"])
        self.assertEqual(coverage["ankles_feet"]["sweep_only"], [["left", "possible shoe opening"]])
        self.assertEqual(coverage["nails"]["visibility"]["v1"], ["not_examined"])
        self.assertEqual(state["completed"]["motion"]["inspection"], "not_observable")
        self.assertEqual(state["completed"]["verification"]["coverage"]["by_status"], {"present": 1})
        self.assertNotIn(base64.b64encode(PIXELS).decode(), json.dumps(state))
        self.assertNotIn(str(self.image), json.dumps(state))
        draft, = obs.current(self.db, EVENT)
        self.assertEqual((draft["feature_id"], draft["side"], draft["region"], draft["status"]),
                         ("toe_exposure", "left", "toe", "present"))
        self.assertEqual(draft["rule_revision"], self.versions["toe_exposure"])
        self.assertEqual((draft["author"], draft["origin"], draft["stage"]), ("fixture", "machine", "draft"))
        self.assertEqual(draft["run_id"], state["run_id"])
        self.assertEqual(obs.current(self.db, EVENT, stage="adjudication"), [])
        self.assertEqual(tuple(self.db.execute("SELECT view_id,match_revision,side FROM obs_evidence").fetchone()),
                         ("front", 1, "left"))
        calls.clear()
        self.assertEqual(visual.run(self.db, self.plan, model)["run_id"], state["run_id"])
        self.assertFalse(calls)
        self.assertEqual(len(obs.history(self.db, EVENT)), 1)
        self.match("front", 1, "disputed")
        self.assertEqual(obs.current(self.db, EVENT), [])
        self.assertEqual(visual.status(self.db, state["run_id"])["current_drafts"], {"left": False})

    def test_retry_rolls_back_whole_final_batch(self):
        self.question("right", "toe_exposure", "shoe", "garments", side="right")
        right = deepcopy(self.fixture["features/left"])
        right["evidence"][0].update(side="right")
        self.fixture["features/right"] = right
        self.fixture["verification"]["readings"].append(
            dict(self.fixture["verification"]["readings"][0], side="right"))
        self.fixture["check/right"] = self.fixture["check/left"]
        model = visual.FixtureAdapter(self.fixture)
        checkpoint = visual.run(self.db, self.plan, model, through="motion")
        self.assertEqual(checkpoint["next_step"], "composition")
        run_id = checkpoint["run_id"]
        original = model.respond

        def faulty(request):
            if request["call"] == "check/right":
                self.assertEqual(self.db.execute("SELECT count(*) FROM obs_readings").fetchone()[0], 1)
                raise ValueError("must not leak transport details")
            return original(request)

        with patch.object(model, "respond", side_effect=faulty):
            with self.assertRaisesRegex(ValueError, "check/right"):
                visual.resume(self.db, run_id, model)
        self.assertFalse(obs.history(self.db, EVENT))
        self.assertNotIn("must not leak", json.dumps(runs.status(self.db, run_id)))
        with self.assertRaisesRegex(ValueError, "Retry"):
            visual.resume(self.db, run_id, model)
        with self.assertRaisesRegex(ValueError, "version"):
            visual.resume(self.db, run_id, visual.FixtureAdapter({}), retry=True)
        with patch.object(model, "respond", wraps=original) as calls:
            done = visual.resume(self.db, run_id, model, retry=True)
        self.assertEqual([call.args[0]["call"] for call in calls.call_args_list],
                         ["verification", "check/left", "check/right"])
        self.assertEqual([h["kind"] for h in done["history"][-3:]], ["failed", "retry", "completed"])
        self.assertEqual([r["side"] for r in obs.current(self.db, EVENT)], ["left", "right"])

    def test_prior_draft_needs_explicit_previous_and_cannot_be_overwritten(self):
        self.execute()
        first, = obs.current(self.db, EVENT)
        self.plan["author"] = "second model"
        with self.assertRaisesRegex(ValueError, "previous draft"):
            self.execute()
        self.plan["questions"][0]["previous"] = first["revision_id"]
        self.execute()
        current, = obs.current(self.db, EVENT)
        self.assertEqual(current["previous"], first["revision_id"])
        self.assertEqual(len(obs.history(self.db, EVENT)), 2)

    def test_only_explicitly_inspected_negative(self):
        self.fixture["features/left"]["cues"] = dict(
            visibility="clear", front="closed", edge_traced=True, enclosure_inspected=True)
        self.fixture["features/left"]["evidence"][0]["clue"] = "Closed upper and traced front"
        self.fixture["sweep"]["readings"][0].update(clue="Enclosed front", proposals=[])
        self.fixture["verification"] = deepcopy(self.fixture["sweep"])
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(obs.current(self.db, EVENT))
        self.fixture["features/left"]["inspected"] = "Entire left front"
        self.fixture["check/left"]["reason"] = "Closed on the same side"
        done = self.execute()
        row, = obs.current(self.db, EVENT)
        self.assertEqual(row["status"], "absent")
        self.assertIn("Entire left front", row["negative_coverage"])
        zone = done["completed"]["sweep"]["coverage"]["ankles_feet"]
        self.assertTrue(zone["examined"])
        self.assertFalse(zone["sweep_proposed"])

    def test_withheld_and_unexamined_questions_are_not_absence(self):
        self.question("right", "toe_exposure", "shoe", "garments", side="right")
        self.fixture["features/right"] = dict(cues={}, evidence=[])
        self.fixture["check/left"] = dict(verdict="withhold", reason="Opening could be simulated.",
                                          alternatives=["transparent upper"], missing="Oblique detail")
        state = self.execute()
        self.assertEqual([r["status"] for r in obs.current(self.db, EVENT)],
                         ["indeterminate", "not_examined"])
        self.assertEqual(state["completed"]["verification"]["routes"]["left"]["need"], "Oblique detail")

    def test_unusable_and_omitted_views_have_no_implied_negative(self):
        self.extra(usable=False)
        self.plan["views"].pop(0)
        self.fixture = {}
        result = self.execute()["completed"]["verification"]
        self.assertEqual(result["coverage"]["withheld"][0]["view_id"], "side")
        self.assertEqual(result["coverage"]["omitted"][0]["view_id"], "front")
        self.assertEqual(result["coverage"]["by_status"], {"not_examined": 1})
        self.assertEqual(len(result["coverage"]["unexamined_regions"]), 14)

    def test_inapplicability_requires_support_and_no_visibility_is_distinct(self):
        self.fixture["features/left"]["cues"] = dict(inapplicable="No footwear on this foot")
        self.fixture["features/left"]["evidence"] = []
        with self.assertRaisesRegex(ValueError, "clear support"):
            self.execute()
        self.fixture["features/left"]["evidence"] = [
            dict(view="v1", side="left", visibility="clear", role="support", clue="Full bare foot")]
        self.fixture["verification"]["readings"][0].update(clue="Bare left foot", proposals=[])
        self.fixture["check/left"]["reason"] = "Entire bare foot in view"
        self.question("right", "toe_exposure", "shoe", "garments", side="right")
        self.fixture["features/right"] = dict(
            cues=dict(visibility="occluded", limitation="Foot hidden by hem"),
            evidence=[dict(view="v1", side="right", role="context", visibility="occluded",
                           clue="Hem conceals foot", limitation="Foot hidden")])
        done = self.execute()["completed"]["verification"]
        self.assertEqual(done["coverage"]["by_status"], {"not_applicable": 1, "not_observable": 1})

    def test_conflict_needs_distinct_pinned_captures(self):
        packet = self.fixture["features/left"]
        packet["cues"] = dict(visibility="conflicting", readings=["opening", "enclosed"],
                              alignment_checked=True)
        packet["evidence"].append(dict(packet["evidence"][0], role="challenge", clue="Closed front"))
        with self.assertRaisesRegex(ValueError, "distinct captures"):
            self.execute()
        self.extra()
        packet["evidence"][1]["view"] = "v2"
        self.execute()
        self.assertEqual(obs.current(self.db, EVENT)[0]["status"], "conflicting")

    def test_no_cross_side_unknown_views_missing_negative_or_authorship_injection(self):
        valid = self.fixture["features/left"]
        link = valid["evidence"][0]
        for invalid in (dict(valid, author="human"), dict(valid, stage="adjudication"),
                        dict(valid, evidence=[]), dict(valid, evidence=[dict(link, side="right")]),
                        dict(valid, evidence=[dict(link, role="challenge")]),
                        dict(valid, evidence=[dict(link, view="front")]),
                        dict(valid, evidence=[dict(link, match_revision=2)]),
                        dict(valid, evidence=[dict(link, visibility="partial")]),
                        dict(valid, cues=dict(valid["cues"], basis="claim"))):
            with self.subTest(invalid=invalid):
                self.fixture["features/left"] = invalid
                with self.assertRaises(ValueError):
                    self.execute()
                self.assertFalse(obs.history(self.db, EVENT))

    def test_bilateral_scope_duplicate_questions_wrong_view_and_state(self):
        model = visual.FixtureAdapter(self.fixture)
        q = self.plan["questions"][0]
        for bad in (dict(q, side="both"), dict(q, side="unspecified"),
                    dict(q, rule_revision=True), dict(q, entity_id="wearer"),
                    dict(q, domain="surface"), dict(q, feature_id="invented")):
            with self.assertRaises(ValueError):
                visual.start(self.db, dict(self.plan, questions=[bad]), model)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            visual.start(self.db, dict(self.plan, questions=[q, dict(q, key="repeat")]), model)
        self.extra(appearance="b")
        with self.assertRaisesRegex(ValueError, "mismatched view"):
            self.execute()
        self.plan["views"].pop()
        ev.intake(self.db, dict(event=dict(event_id=EVENT),
                                states=[dict(appearance_id="a", state_id="turn", description="turn")]))
        self.plan["state_id"] = "turn"
        with self.assertRaisesRegex(ValueError, "state"):
            self.execute()

    def test_stale_revision_midway_blocks_remaining_passes(self):
        result = self.execute(through="features")
        self.match("front", 1)
        with self.assertRaisesRegex(ValueError, "Stale"):
            visual.resume(self.db, result["run_id"], visual.FixtureAdapter(self.fixture))
        self.assertFalse(obs.history(self.db, EVENT))

    def test_rule_installation_never_reverts_or_runs_revised_head(self):
        new = obs.define_rule(self.db, "toe_exposure", DEFINITIONS["toe_exposure"],
                              previous=self.versions["toe_exposure"], author="fixture", reason="revision")
        result = visual.install_rules(self.db)
        self.assertEqual(result["incompatible"]["toe_exposure"], new)
        self.assertNotIn("toe_exposure", result["revisions"])
        for revision in (self.versions["toe_exposure"], new):
            self.plan["questions"][0]["rule_revision"] = revision
            with self.assertRaisesRegex(ValueError, "revised"):
                self.execute()

    def test_incomplete_schema_and_response_identity_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            adapters.parse('{"result": 1, "result": 2}')
        with self.assertRaises(ValueError):
            adapters.parse('{"result": 1e500}')
        model = visual.JsonAdapter("wrong", lambda line: '{"request_id":"wrong","result":{}}')
        with self.assertRaisesRegex(ValueError, "Mismatched model"):
            visual.run(self.db, self.plan, model)
        self.fixture["verification"] = dict(readings=[])
        with self.assertRaisesRegex(ValueError, "fresh reading"):
            self.execute()
        self.assertFalse(obs.history(self.db, EVENT))
