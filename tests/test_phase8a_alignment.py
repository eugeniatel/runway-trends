"""Fixed synthetic events with real Phase 6 snapshots and disposable ledgers."""

from copy import deepcopy
from hashlib import sha256
import json
import sqlite3
from unittest.mock import patch

from runway_core import collection, db, dependencies as dep, evidence, measurement, observations, sequence
from runway_core.compare.alignment import align
from runway_core.observations.definitions import DEFINITIONS
from runway_core.observations.storage import dump
from tests.phase8_fixture import FEATURE, META, SCOPE, PairFixture

MATCH = {"skirt": {"left": "skirt", "right": "skirt"}}


def single(left, right, **options):
    return align(left, right, {"one": dict(left="skirt", right="skirt", **options)})["matches"]["one"]


def rehash(data):
    data.pop("fingerprint")
    data["fingerprint"] = sha256(dump(data).encode()).hexdigest()
    return data


class Alignment(PairFixture):
    def measure(self, event, *, name="extra", scenarios=None, selected=None, **kwargs):
        spec = dict(feature_id=FEATURE, level="attribute", scope=SCOPE, qualifier="skirt",
                    bindings=[dict(target_id="a", entity_id="look-a")], unit="appearance")
        spec.update(kwargs)
        rev = observations.rule(self.c, spec["feature_id"])["rule_revision"]
        roster = measurement.freeze_roster(self.c, event, name, rule_revision=rev, **spec, **META)
        count = measurement.measure(self.c, event, name, roster_revision=roster, scenarios=scenarios, **META)
        pins = {"skirt": dep.measurement(event, count)}
        return collection.build(self.c, event, pins, scenarios={"skirt": selected} if selected else None)

    def registered(self, event, *, event_info=None, **target):
        record = dict(target_id="a", appearance_id="a", feature=FEATURE, region="whole",
                      side="unspecified", unit="appearance", eligibility="eligible",
                      basis="Synthetic roster", requirement="Inspect all regions for visible forms")
        record.update(target)
        evidence.intake(self.c, dict(event=dict(event_id=event, **(event_info or {})),
                        appearances=[dict(appearance_id="a", walk_id="a", basis="Test")],
                        targets=[record]))
        observations.add_entity(self.c, event, "a", "look-a", "appearance", "Whole look")

    def test_explicit_aliases_orders_colliding_local_ids_and_repeatability(self):
        left = self.event("L", {"skirt": "11?-", "coat": "1010"})
        right = self.event("R", {"skirt": "00", "coat": "10"})
        pins = {k + "-R": q["pin"] for k, q in right["questions"].items()}
        right = sequence.with_orders(self.c, collection.build(self.c, "R", pins))
        matches = {"ok": dict(left="skirt", right="skirt-R"),
                   "bad": dict(left="coat", right="skirt-R"),
                   "also": dict(left="coat", right="coat-R")}
        before = deepcopy((left, right, matches))
        pair = align(left, right, matches)
        self.assertEqual(before, (left, right, matches))
        self.assertEqual((left, right), (pair["left"], pair["right"]))
        self.assertEqual(pair, json.loads(dump(pair)))
        self.assertEqual(dump(pair), dump(align(left, right, dict(reversed(list(matches.items()))))))
        ok, bad = pair["matches"]["ok"], pair["matches"]["bad"]
        self.assertEqual(ok["status"], "comparable")
        self.assertEqual(ok["reasons"], [])
        self.assertEqual(ok["right"], "skirt-R")
        self.assertEqual(bad["status"], "blocked")
        self.assertIn("qualifier", str(bad["reasons"]))
        self.assertFalse(bad["prevalence_available"])
        self.assertIn("unresolved", str(ok["cautions"]))
        self.assertNotIn("unresolved", str(pair["matches"]["also"]["cautions"]))
        self.assertEqual(ok["coverage"]["left"]["counts"]["missing_ids"], ["d"])
        self.assertEqual(ok["coverage"]["left"]["counts"]["present"], 2)
        self.assertEqual(ok["coverage"]["right"]["counts"]["present"], 0)
        pair["left"]["appearances"].clear()
        self.assertEqual(before, (left, right, matches))

    def test_requires_two_distinct_events_and_explicit_aliases(self):
        left, right = (self.event(e, {"skirt": "1"}) for e in ("L", "R"))
        with self.assertRaisesRegex(ValueError, "distinct"):
            align(left, left, MATCH)
        for matches in (None, [], {}, {"": MATCH["skirt"]}, {4: {}}, {"m": "skirt"},
                        {"m": {"left": "skirt"}}, {"m": dict(left="skirt", right="missing")},
                        {"m": dict(left="skirt", right="skirt", recode={"skirt": "coat"})}):
            with self.subTest(matches=matches), self.assertRaises(ValueError):
                align(left, right, matches)

    def test_documented_correspondence_exact_measured_scopes_only(self):
        left = self.event("L", {"skirt": "1"})
        self.event("R", {"skirt": "0"})
        scope = "Every synthetic R walk"
        right = self.measure("R", scope=scope)
        self.assertEqual(single(left, right)["status"], "blocked")
        note = dict(left=SCOPE, right=scope, common_scope="All registered looks",
                    basis="Both rosters count every registered walk once.")
        ok = single(left, right, scope_correspondence=note)
        self.assertEqual(ok["status"], "comparable")
        self.assertEqual(ok["scope_correspondence"], note)
        self.assertIn(note["basis"], str(ok["cautions"]))
        for bad in (True, {}, dict(note, left=scope), dict(note, common_scope=""),
                    dict(note, basis=" "), dict(note, recode=True)):
            with self.subTest(note=bad), self.assertRaises(ValueError):
                single(left, right, scope_correspondence=bad)
        for field, value in (("unit", "target"), ("level", "identity"),
                             ("value", "Integrated form"), ("qualifier", "coat")):
            with self.subTest(field=field):
                other = self.measure("R", name=field, scope=scope, **{field: value})
                blocked = single(left, other, scope_correspondence=note)
                self.assertEqual(blocked["status"], "blocked")
                self.assertIn(field, str(blocked["reasons"]))
                if field == "unit":
                    self.assertIn("denominator", str(blocked["reasons"]))

    def test_source_claims_are_separate_from_visible_evidence(self):
        left, right = (self.event(e, {"skirt": "1"}) for e in ("L", "R"))
        claims = []
        for event in ("L", "R"):
            claim = observations.add_claim(self.c, event, "notes", scope="appearance", source_id="studio",
                locator="urn:notes", statement="Synthetic skirt statement", appearance_id="a", **META)
            args = self.c, event, "look-a", FEATURE, "present"
            kw = dict(qualifier="skirt", rule_revision=self.rule_revision, region="whole",
                      basis="claim", claims=[claim], method="fixture", origin="human",
                      reason="Synthetic notes", value="skirt")
            review = observations.record(*args, stage="assisted", author="reader", unproposed=True, **kw)
            observations.record(*args, stage="adjudication", author="reviewer", inputs=[review], **kw)
            claims.append(self.measure(event, basis="claim"))
        mixed = single(left, claims[1])
        self.assertEqual(mixed["status"], "blocked")
        self.assertIn("basis", str(mixed["reasons"]))
        aligned = single(*claims)
        self.assertEqual(aligned["status"], "comparable")
        self.assertIn("source claims", str(aligned["cautions"]))
        self.assertEqual(aligned["coverage"]["right"]["counts"]["present"], 1)
        self.assertIsNone(aligned["coverage"]["right"]["counts"]["evidence_coverage"])

    def test_family_names_do_not_establish_identity(self):
        data = []
        for event in ("L", "R"):
            self.event(event, {"skirt": "1"})
            observations.add_family(self.c, event, "shared", scope="top", principle="cut " + event)
            data.append(self.measure(event, feature_id="family_membership", qualifier="",
                                     family_id="shared", bindings=[], level="family"))
        match = single(*data)
        self.assertEqual(match["status"], "blocked")
        self.assertIn("family identity", str(match["reasons"]))

    def test_same_definition_different_local_rule_numbers(self):
        left = self.event("L", {"skirt": "0"})
        with sqlite3.connect(":memory:") as other, patch.object(self, "c", other):
            self.addCleanup(other.close)
            db.migrate(other)
            self.rule_revision = observations.define_rule(other, FEATURE, DEFINITIONS[FEATURE], **META)
            right = self.event("R", {"skirt": "1"})
        self.assertNotEqual(left["rules"][FEATURE]["rule_revision"], self.rule_revision)
        match = single(left, right)
        self.assertEqual(match["status"], "comparable")
        self.assertTrue(match["prevalence_available"])

    def test_same_number_conflicting_rule_or_methodology(self):
        self.registered("L")
        left = self.measure("L", unit="target")
        for field in ("required_evidence", "methodology"):
            with self.subTest(field=field), sqlite3.connect(":memory:") as other, patch.object(self, "c", other):
                self.addCleanup(other.close)
                db.migrate(other)
                for key, original in DEFINITIONS.items():
                    rule = dict(original)
                    if key == FEATURE and field == "required_evidence":
                        rule[field] = "A different cue is required."
                    edition = "Other edition" if field == "methodology" else "Edition 5"
                    observations.define_rule(other, key, rule, methodology=edition, **META)
                self.registered("R")
                right = self.measure("R", unit="target")
                self.assertEqual(left["rules"][FEATURE]["rule_revision"], right["rules"][FEATURE]["rule_revision"])
                match = single(left, right)
                self.assertEqual(match["status"], "blocked")
                self.assertIn("methodology" if field == "methodology" else "definition", str(match["reasons"]))

    def test_different_opportunities_eligibility_or_roles(self):
        left = self.event("L", {"skirt": "1"})
        for key, value in (("side", "left"), ("region", "waist"), ("unit", "selected item"),
                           ("basis", "Selected appearances only"), ("requirement", "Front panel only")):
            self.registered(key, **{key: value})
            result = single(left, self.measure(key))
            self.assertEqual(result["status"], "blocked")
            self.assertIn("target roles", str(result["reasons"]))
        self.registered("R")
        observations.add_entity(self.c, "R", "a", "wearer", "subject", "Synthetic wearer")
        observations.add_entity(self.c, "R", "a", "panel", "visible_form", "Panel", subject_id="wearer")
        right = self.measure("R", bindings=[dict(target_id="a", entity_id="panel")])
        result = single(left, right)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("participant roles", str(result["reasons"]))

    def test_coverage_selection_and_local_scenario_are_preserved(self):
        left = self.event("L", {"skirt": "1"})
        self.registered("R", eligibility="unknown", event_info=dict(
            verified_total=3, total_basis="Test", sequence_gaps=2, gap_basis="Missing walks",
            scope="Partial", exclusions="Other line", line="Synthetic line"))
        scenarios = {"out": {"a": False}, "in": {"a": True}}
        right = self.measure("R", scenarios=scenarios, selected="out")
        pair = align(left, right, MATCH)
        match = pair["matches"]["skirt"]
        self.assertEqual(match["status"], "comparable")
        self.assertFalse(match["prevalence_available"])
        detail = match["coverage"]["right"]
        self.assertEqual(detail["assignment"], scenarios["out"])
        self.assertEqual(detail["exclusions"], {"scenario": 1})
        self.assertEqual(detail["counts"]["eligible"], 0)
        self.assertIn("source", str(match["cautions"]))
        self.assertIn("verified total", str(pair["limitations"]))
        self.assertIn("sequence gaps", str(pair["limitations"]))
        self.assertIn("selection", str(pair["limitations"]))

    def test_identical_withheld_reports_keep_description_only(self):
        data = []
        for event in ("L", "R"):
            self.event(event, {"skirt": "1"})
            data.append(self.measure(event, value="Integrated form"))
        match = single(*data)
        self.assertEqual(match["status"], "comparable")
        self.assertFalse(match["prevalence_available"])
        self.assertIn("withheld", str(match["cautions"]))
        counts = match["coverage"]["left"]["counts"]
        self.assertIsNone(counts["minimum"])
        self.assertEqual(counts["unresolved"], 1)
        self.assertEqual(data[0]["questions"]["skirt"]["payload"]["reports"]["fixed"]
                         ["target_descriptions"], {"skirt": 1})

    def test_more_source_views_do_not_change_the_unit_or_count(self):
        left = self.event("L", {"skirt": "1"})
        self.event("R", {"skirt": "1"})
        evidence.intake(self.c, dict(event=dict(event_id="R"), slots=[
            dict(slot_id="detail", source_id="studio", kind="photo", locator="urn:detail",
                 views=[dict(view_id="extra", subject_id="wearer", usable=True)])]))
        evidence.review(self.c, "R", "extra", "matched", "a", reviewer="alignment",
                        basis="Synthetic match", expected_revision=0)
        evidence.assess(self.c, "R", "a", "extra", visibility="clear", adequate=True,
                        reviewer="coverage", cue="Synthetic second view")
        match = single(left, self.measure("R"))
        self.assertEqual(match["status"], "comparable")
        self.assertEqual(match["coverage"]["left"]["counts"], match["coverage"]["right"]["counts"])
        self.assertEqual(match["coverage"]["right"]["assessment_sources"]["studio"],
                         dict(targets=1, adequate_targets=1, views=2, captures=2))
        self.assertIn("Source records", str(match["cautions"]))

    def test_bilateral_gaps_and_different_counting_units(self):
        appearances, sides = [], []
        for event, side in (("L", "left"), ("R", "right")):
            self.registered(event, feature="toe_exposure", region="toe", side=side, unit="footwear side")
            args = dict(feature_id="toe_exposure", qualifier="", bindings=[])
            appearances.append(self.measure(event, **args))
            sides.append(self.measure(event, name="side", unit="side", **args))
        bilateral = single(*appearances)
        self.assertEqual(bilateral["status"], "comparable")
        self.assertEqual(bilateral["coverage"]["left"]["counts"]["not_examined"], 1)
        self.assertEqual(single(*sides)["status"], "blocked")
        self.assertEqual(single(appearances[0], sides[1])["status"], "blocked")

    def test_named_state_roles_use_the_description_and_keep_ids_local(self):
        self.registered("L")
        self.registered("R")
        for event in ("L", "R"):
            states = [dict(appearance_id="a", state_id=event, description="During the turn")]
            if event == "R":
                states.append(dict(appearance_id="a", state_id="L", description="After the turn"))
            evidence.intake(self.c, dict(event=dict(event_id=event), states=states))

        def state(event, key):
            return self.measure(event, name=key, bindings=[
                dict(target_id="a", entity_id="look-a", state_id=key)])

        left = state("L", "L")
        self.assertEqual(single(left, state("R", "R"))["status"], "comparable")
        self.assertEqual(single(left, state("R", "L"))["status"], "blocked")

    def test_same_alias_and_denominator_cannot_merge_features(self):
        sides = []
        for event, feature in (("L", "toe_exposure"), ("R", "toe_division")):
            self.registered(event, feature=feature, region="toe", side="left", unit="footwear side")
            sides.append(self.measure(event, feature_id=feature, qualifier="", bindings=[]))
        match = single(*sides)
        self.assertEqual(match["status"], "blocked")
        self.assertIn("feature", str(match["reasons"]))
        self.assertEqual(match["coverage"]["left"]["counts"]["denominator"],
                         match["coverage"]["right"]["counts"]["denominator"])

    def test_unmapped_targets_do_not_license_a_rate(self):
        data = []
        for event in ("L", "R"):
            self.registered(event, feature="bag_support", region="strap", unit="bag")
            bindings = []
            if event == "R":
                observations.add_entity(self.c, event, "a", "person", "subject", "Wearer")
                observations.add_entity(self.c, event, "a", "bag", "physical_item", "Bag",
                                        subject_id="person")
                bindings.append(dict(target_id="a", entity_id="bag"))
            data.append(self.measure(event, feature_id="bag_support", qualifier="", unit="target",
                                     bindings=bindings))
        match = single(*data)
        self.assertEqual(match["status"], "comparable")
        self.assertFalse(match["prevalence_available"])
        self.assertIn("Unmapped", match["coverage"]["left"]["withheld_reason"])
        self.assertIsNone(match["coverage"]["right"]["withheld_reason"])

    def test_reject_complete_looking_report_on_partial_roster(self):
        from runway_core.measurement.counts import _report

        left, right = (self.event(e, {"skirt": "1-"}) for e in ("L", "R"))
        p = right["questions"]["skirt"]["payload"]
        p["inputs"].pop()
        p["reports"]["fixed"] = _report(right["rosters"]["skirt"]["payload"], p["inputs"], {})
        with self.assertRaisesRegex(ValueError, "entire frozen roster"):
            single(left, rehash(right))

    def test_software_version_mismatch_at_each_measurement_stage(self):
        left, right = (self.event(e, {"skirt": "1"}) for e in ("L", "R"))
        for field in ("questions", "rosters", None):
            other = deepcopy(right)
            item = other[field]["skirt"] if field else other
            item["method"] = "other-version"
            result = single(left, rehash(other))
            self.assertEqual(result["status"], "blocked")
            self.assertIn("method versions", str(result["reasons"]))

    def test_rehashed_inconsistent_pins_status_and_ledgers_rejected(self):
        left, right = (self.event(e, {"skirt": "1"}) for e in ("L", "R"))
        for path, value in (("pin.namespace", "observation"), ("pin.revision", True),
                            ("event_id", "L"), ("parent_pin.kind", "measurement"),
                            ("parent", 1), ("invalid", ["stale"]), ("current", 1),
                            ("payload.event_id", "L"), ("payload.stage", "draft"),
                            ("payload.policy.denominator", "Selected looks only"),
                            ("payload.rule_revision", True), ("scenario", "out"),
                            ("payload.reports.fixed.counts.present", True),
                            ("payload.reports.fixed.members", []), ("observation_pins", [])):
            altered = deepcopy(right)
            node = altered["questions"]["skirt"]
            *steps, field = path.split(".")
            for step in steps:
                node = node[step]
            node[field] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                single(left, rehash(altered))
        for path, value in (("event", dict(right["event"], event_id="L")), ("appearances", ["z"]),
                            ("assignments", {"x": True}), ("rules", {}), ("rosters", {})):
            with self.subTest(path=path), self.assertRaises(ValueError):
                single(left, rehash(dict(right, **{path: value})))

    def test_reject_malformed_or_nonfinite_inputs(self):
        left, right = (self.event(e, {"skirt": "1"}) for e in ("L", "R"))
        for data in (None, {}, [], dict(right, fingerprint=""), dict(right, method=float("nan")),
                     dict(right, transitions=[{"pin": dep.measurement("R", 1)}]),
                     dict(right, orders=sequence.with_orders(self.c, left)["orders"])):
            with self.subTest(fields=list(data or {})), self.assertRaises(ValueError):
                single(left, data)
