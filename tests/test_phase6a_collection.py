"""Phase 6A with Phase 5 synthetic measurements. Review roles are test inputs."""

from copy import deepcopy
from hashlib import sha256
import json
from unittest.mock import patch

from runway_core import collection, dependencies as dep, evidence, measurement as m, observations as obs
from runway_core.measurement import storage
from runway_core.observations.storage import dump
from tests.test_phase5a_measurement import Fixture, META, target


def selected(dataset, alias="toes"):
    q = dataset["questions"][alias]
    return q["payload"]["reports"][q["scenario"]]


class Collection(Fixture):
    def pin(self, roster, name="count", **kwargs):
        rev = m.measure(self.c, "E", name, roster_revision=roster, **META, **kwargs)
        return dep.measurement("E", rev)

    def build(self, pin, **kwargs):
        return collection.build(self.c, "E", {"toes": pin}, **kwargs)

    def test_all_registered_appearances_and_exact_questions_at_different_grains(self):
        self.intake(appearances=[dict(appearance_id="10", walk_id="first", basis="Unexamined")],
                    sources=[dict(source_id="studio", medium="photo", locator="urn:example", version="v2")])
        bindings = self.targets(target("a"), target("a", "right"), target("b", eligibility="excluded"))
        sides = self.roster(bindings, unit="side")
        looks = self.roster(bindings, name="looks", unit="appearance", scope="Registered looks")
        decision = self.judge(value="Partial opening")
        self.judge("a", "not_observable", side="right")
        pins = {"toes": self.pin(looks), "sides": self.pin(sides, "sides")}
        original = deepcopy(pins)
        data = collection.build(self.c, "E", pins)
        self.assertEqual(pins, original)
        self.assertEqual(data["event_id"], "E")
        self.assertEqual(data["appearances"], ["10", "a", "b"])
        self.assertNotIn("orders", data)
        self.assertIsNone(data["event"]["verified_total"])
        self.assertIsNone(data["event"]["sequence_gaps"])
        for alias, roster in (("toes", looks), ("sides", sides)):
            q = data["questions"][alias]
            self.assertEqual(q, dict(self.detail(pins[alias]["revision"]), scenario="fixed"))
            self.assertEqual(q["source_versions"], {"studio": "v2"})
            self.assertIn(dep.observation("E", decision), q["observation_pins"])
            self.assertEqual(q["parent_pin"], dep.population("E", roster))
            self.assertEqual(data["rosters"][alias], self.detail(roster))
            self.assertEqual(data["rules"]["toe_exposure"], obs.rule(self.c, "toe_exposure"))
            report = selected(data, alias)
            ids = [s for member in report["members"] for s in member["slots"]]
            self.assertCountEqual(ids, [o["slot_id"] for o in report["opportunities"]])
            self.assertCountEqual(ids, [i["slot_id"] for i in q["payload"]["inputs"]])
        self.assertEqual(selected(data, "sides")["exclusions"], {"roster": 1})
        self.assertEqual(len(selected(data, "sides")["opportunities"]), 3)
        # Excluding b's left side leaves its right side unexamined.
        self.assertEqual(selected(data)["counts"]["missing_ids"], ["10", "b"])
        self.assertEqual(selected(data)["counts"]["present"], 1)

    def test_withheld_measurement_retains_descriptions_and_gaps(self):
        self.entity("a", "bag")
        feature = "bag_support"
        self.intake(targets=[target(k, "unspecified", target_id=k, region="strap",
                                    unit="bag", feature=feature) for k in ("a", "b")])
        r = self.roster([dict(target_id="a", entity_id="bag")], feature_id=feature)
        self.judge(feature_id=feature, entity_id="bag", region="strap", side="unspecified",
                   value="Shared support")
        pin = self.pin(r)
        data = collection.build(self.c, "E", {"support": pin})
        report = selected(data, "support")
        self.assertEqual(report, self.result(r))
        self.assertEqual(report["target_descriptions"], {"Shared support": 1})
        self.assertEqual(report["gaps"], {"unmapped": 1})
        self.assertTrue(report["withheld_reason"])
        self.assertTrue(all(report["counts"][key] is None for key in ("minimum", "maximum", "resolved_share")))

    def test_empty_target_roster_stays_empty_despite_registered_appearances(self):
        data = self.build(self.pin(self.roster()))
        self.assertEqual(data["appearances"], ["a", "b"])
        self.assertEqual(data["rosters"]["toes"]["payload"]["slots"], [])
        self.assertEqual(selected(data)["members"], [])
        self.assertIsNone(selected(data)["counts"]["minimum"])

    def test_empty_rosters_still_need_the_recorded_evidence_basis_and_target_unit(self):
        frame = self.detail(self.roster())["payload"]
        for key, value in (("basis", "claim"), ("target_unit", "view"), ("methodology", "unknown")):
            altered = dict(frame, **{key: value})
            roster = storage.append(self.c, "E", "roster", key, None, None, "fixture", "test", altered)
            pin = self.pin(roster, key)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Roster scope"):
                self.build(pin)

    def test_drafts_and_unsupported_origins_do_not_resolve_appearances(self):
        r = self.roster(self.sides("a", "b"), unit="appearance")
        self.read()
        self.judge("b", origin="machine")
        report = selected(self.build(self.pin(r)))
        self.assertEqual(report["gaps"], {"missing": 3, "nonhuman_adjudication": 1})
        self.assertEqual([member["status"] for member in report["members"]], ["not_examined"] * 2)

    def test_request_rejects_untyped_wrong_ledger_and_false_event(self):
        self.read()
        obs_id = self.read("b")
        roster = self.roster()
        good = self.pin(roster)
        self.assertEqual(obs_id, good["revision"])
        for invalid in (True, obs_id, {}, None, dep.observation("E", obs_id),
                        dep.observation("E", obs_id, kind="measurement"), dep.population("E", roster),
                        dep.measurement("E", roster), dict(good, kind="predictions"), dict(good, extra=0),
                        dict(good, event_id="F"), dict(good, revision=True), dict(good, revision=2.0),
                        dict(good, revision="2"), dict(good, revision=0), dict(good, revision=2**63)):
            with self.subTest(pin=invalid), self.assertRaises(ValueError):
                self.build(invalid)
        for mapping in (None, [], {}, [good], {"": good}, {" untrimmed": good}, {1: good}):
            with self.subTest(mapping=mapping), self.assertRaises(ValueError):
                collection.build(self.c, "E", mapping)
        evidence.intake(self.c, evidence.synthetic_case("F"))
        for event in ("", "F", "missing", 1):
            with self.subTest(event=event), self.assertRaises(ValueError):
                collection.build(self.c, event, {"other": dict(good, event_id=event)})

    def test_scenarios_require_exact_alias_and_existing_report(self):
        fixed = self.pin(self.roster())
        for choice in ([], {"other": "fixed"}, {"toes": None}, {"toes": "bad"}, {"toes": ""}):
            with self.subTest(choice=choice), self.assertRaises(ValueError):
                self.build(fixed, scenarios=choice)
        r = self.roster(self.targets(target("a", eligibility="unknown")), name="uncertain")
        one = self.pin(r, "single", scenarios={"fixed": {"a-left": True}})
        with self.assertRaisesRegex(ValueError, "explicit scenario"):
            self.build(one)
        self.assertEqual(self.build(one, scenarios={"toes": "fixed"})["assignments"], {"a-left": True})

    def test_shared_targets_require_compatible_assignments_by_id_not_report_name(self):
        r = self.roster(self.targets(target("a", eligibility="unknown"), target("b", eligibility="unknown")))
        include = {"a-left": True, "b-left": False}
        neither = {"a-left": False, "b-left": False}
        pins = {"a": self.pin(r, scenarios={"case": include, "empty": neither}),
                "b": self.pin(r, "second", scenarios={"case": neither, "first": include})}
        choices = {"a": "case", "b": "first"}
        ok = collection.build(self.c, "E", pins, scenarios=choices)
        self.assertEqual(ok["assignments"], include)
        self.assertEqual(set(ok["questions"]["a"]["payload"]["reports"]), {"case", "empty"})
        self.assertEqual(choices, {"a": "case", "b": "first"})
        with self.assertRaisesRegex(ValueError, "Incompatible"):
            collection.build(self.c, "E", pins, scenarios={"a": "case", "b": "case"})
        with self.assertRaisesRegex(ValueError, "explicit scenario"):
            collection.build(self.c, "E", pins, scenarios={"a": "case"})
        other = collection.build(self.c, "E", pins, scenarios={"a": "empty", "b": "case"})
        self.assertIsNone(selected(other, "b")["counts"]["minimum"])
        self.assertNotEqual(other["fingerprint"], ok["fingerprint"])
        self.assertEqual(collection.recheck(self.c, ok), ok)

    def test_changed_stage_scope_and_report_ledger_rejected_even_with_current_inputs(self):
        roster = self.roster(self.targets(target("a")))
        self.judge()
        for n, key in enumerate(("stage", "event_id", "roster_revision", "scope", "rule_revision",
                                 "policy", "reports", "members", "opportunities", "counts")):
            data = m.calculate(self.c, "E", roster)
            report = data["reports"]["fixed"]
            if key == "counts":
                report[key]["present"] = True  # Python considers this equal to 1.
            elif key in ("members", "opportunities"):
                report[key] = []
            else:
                data[key] = "draft"
            rev = storage.append(self.c, "E", "measurement", str(n), None, roster, "fixture", "test", data)
            self.assertTrue(self.detail(rev)["current"])
            with self.subTest(field=key), self.assertRaises(ValueError):
                self.build(dep.measurement("E", rev))

    def test_reproducible_fingerprint_canonical_json_no_order_dependency(self):
        r = self.roster(self.sides("a"), unit="appearance")
        self.judge()
        pins = {"bé": self.pin(r), "a": self.pin(self.roster(name="sides"), "sides")}
        first = collection.build(self.c, "E", pins)
        evidence.record_order(self.c, "E", "new", before_view="v-b", after_view="v-a",
                              kind="observed", source_id="studio", locator="test", reviewer="fixture",
                              basis="Synthetic sequence", status="supported", expected_revision=0)
        again = collection.build(self.c, "E", dict(reversed(list(pins.items()))), scenarios={"a": "fixed"})
        self.assertEqual(first, again)
        self.assertEqual(collection.recheck(self.c, json.loads(dump(first))), again)
        fingerprint = again.pop("fingerprint")
        self.assertEqual(fingerprint, sha256(dump(again).encode()).hexdigest())

    def test_recheck_rejects_edited_payload_even_if_rehashed(self):
        data = self.build(self.pin(self.roster()))
        for invalid in (None, {}, dict(data, fingerprint=""), dict(data, appearances=["b"]),
                        dict(data, orders=[]), dict(data, questions={"broken": {}})):
            with self.subTest(keys=list(invalid or {})), self.assertRaises(ValueError):
                collection.recheck(self.c, invalid)
        del data["fingerprint"]
        selected(data)["counts"]["minimum"] = 0
        data["fingerprint"] = sha256(dump(data).encode()).hexdigest()
        with self.assertRaisesRegex(ValueError, "differs"):
            collection.recheck(self.c, data)

    def test_reopened_review_stales_saved_count_until_explicit_recalculation(self):
        r = self.roster(self.targets(target("a")))
        self.judge()
        pin = self.pin(r)
        original = self.build(pin)
        self.read(stage="assisted", author="new", status="absent", unproposed=True)
        with self.assertRaisesRegex(ValueError, "readings_or_coverage"):
            collection.recheck(self.c, original)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.build(pin)
        revised = self.build(self.pin(r, previous=pin["revision"]))
        self.assertEqual(selected(revised)["gaps"], {"outstanding_review": 1})
        self.assertEqual(selected(revised)["counts"]["unresolved"], 1)
        self.assertEqual(selected(original)["counts"]["present"], 1)
        self.assertEqual(original["questions"]["toes"]["payload"], self.detail(pin["revision"])["payload"])

    def test_coverage_and_match_changes_stale_counts_but_keep_missing_evidence_explicit(self):
        r = self.roster(self.targets(target("a")))
        self.judge()
        pin = self.pin(r)
        old = self.build(pin)
        evidence.assess(self.c, "E", "a-left", "v-a", visibility="clear", adequate=True,
                        reviewer="fixture", cue="Synthetic boundary", expected_revision=0)
        with self.assertRaisesRegex(ValueError, "readings_or_coverage"):
            collection.recheck(self.c, old)
        current_pin = self.pin(r, previous=pin["revision"])
        current = self.build(current_pin)
        self.assertEqual(selected(current)["counts"]["evidence_coverage"], 1)
        self.match("a", "disputed", 1)
        with self.assertRaisesRegex(ValueError, "readings_or_coverage"):
            collection.recheck(self.c, current)
        replacement = self.build(self.pin(r, previous=current_pin["revision"]))
        self.assertEqual(selected(replacement)["gaps"], {"stale": 1})
        self.assertEqual(selected(replacement)["members"][0]["status"], "not_examined")

    def test_stale_population_method_source_and_supersession_never_rebind(self):
        r = self.roster(self.sides("a"), unit="appearance")
        self.judge()
        pin = self.pin(r)
        data = self.build(pin)
        self.assertEqual(data["questions"]["toes"]["source_versions"], {"studio": None})
        for key in ("roster", "measurement"):
            with patch.dict(storage.METHODS, {key: "changed"}), self.assertRaisesRegex(ValueError, "method"):
                collection.recheck(self.c, data)
        self.intake(sources=[dict(source_id="studio", medium="photo", locator="urn:example", version="v2")])
        with self.assertRaisesRegex(ValueError, "source_version"):
            collection.recheck(self.c, data)
        newer = self.pin(r, previous=pin["revision"])
        latest = self.pin(r, previous=newer["revision"])
        with self.assertRaisesRegex(ValueError, "superseded"):
            self.build(newer)
        current = self.build(latest)
        self.register(["new"])
        with self.assertRaisesRegex(ValueError, "population"):
            collection.recheck(self.c, current)

    def test_read_only_and_savepoint_preserves_outer_work_on_success_and_failure(self):
        self.c.execute("BEGIN")
        pin = self.pin(self.roster())
        self.c.execute("PRAGMA query_only=ON")
        before = self.c.total_changes
        data = self.build(pin)
        with self.assertRaises(ValueError):
            self.build(pin, scenarios={"toes": "unknown"})
        with self.assertRaisesRegex(ValueError, "fresh"):
            collection.recheck(self.c, data)
        self.assertTrue(self.c.in_transaction)
        self.assertEqual(before, self.c.total_changes)
        self.c.rollback()
        self.assertEqual(m.history(self.c, "E"), [])
