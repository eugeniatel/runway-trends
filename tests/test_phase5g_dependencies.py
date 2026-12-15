"""D35/D44/D45/D180 synthetic dependencies. No source assets or production files."""

import sqlite3
from unittest.mock import patch

from runway_core import dependencies as dep, evidence, measurement as m, observations as obs
from runway_core.measurement import storage
from runway_core.observations import results
from tests.test_phase5a_measurement import Fixture, META, target


FINDING = dict(statement="Synthetic description", limitations="Only registered opportunities",
               uncertainty="Missing cells remain unresolved")
FIELDS = dict(META, scope="Synthetic event", method="fixture-v1", origin="software", payload=FINDING)


class Dependencies(Fixture):
    def count(self, roster, name="count"):
        revision = m.measure(self.c, "E", name, roster_revision=roster, **META)
        return dep.measurement("E", revision)

    def finding(self, name, *inputs, **kwargs):
        return dep.derive(self.c, "E", "finding", name, inputs=inputs, **dict(FIELDS, **kwargs))

    def item(self, pin):
        return obs.detail(self.c, "E", pin["revision"])

    def trace(self, pin):
        return obs.trace(self.c, "E", pin["revision"])

    def current(self):
        return [r["object_id"] for r in results.current(self.c, "E")]

    def order(self, previous=0, status="supported", key="pair"):
        first, last = ("v-b", "v-a") if previous else ("v-a", "v-b")
        rev = evidence.record_order(self.c, "E", key, before_view=first, after_view=last,
                                    kind="observed", source_id="studio", locator="test",
                                    reviewer="fixture", basis="Synthetic walk", status=status,
                                    expected_revision=previous)
        return dep.order("E", key, rev)

    def test_two_is_not_two(self):
        # Unrelated observation 2 and count 2 are both current in the same event.
        self.read("a")
        unrelated = self.read("b")
        roster = self.roster(unit="appearance")
        count = self.count(roster)
        self.assertEqual((unrelated, count["revision"]), (2, 2))
        pin = self.finding("count only", count)
        self.assertEqual(self.item(pin)["inputs"], [count])
        self.assertEqual(self.item(pin)["pins"], [count])
        self.assertEqual([r["pin"] for r in self.trace(pin)], [dep.population("E", roster), count, pin])
        legacy = obs.derive(self.c, "E", "finding", "legacy", inputs=[unrelated], **FIELDS)
        self.assertEqual(obs.detail(self.c, "E", legacy)["inputs"], [2])
        self.read("b", previous=unrelated)
        self.assertEqual(self.current(), ["count only"])
        self.assertTrue(self.item(pin)["current"])

    def test_malformed_foreign_and_mixed_pins_rollback(self):
        self.read()
        count = self.count(self.roster())
        evidence.intake(self.c, evidence.synthetic_case("F"))
        other = m.freeze_roster(self.c, "F", "study", feature_id="toe_exposure",
                                rule_revision=self.rules["toe_exposure"], scope="test", level="test", **META)
        for bad in (2, True, "2", dict(count, namespace="unknown"), dict(count, revision=True),
                    dict(count, revision=2.0), dict(count, event_id="F"), dict(count, kind="roster"),
                    dict(count, kind=None), dict(count, typo="extra"), dep.population("E", other),
                    dep.observation("E", 1, kind="finding"), {"revision": 1},
                    dep.order("F", "pair", 1), dep.match("E", "missing", 1)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.finding("wrong", bad)
        with self.assertRaises(ValueError):
            obs.derive(self.c, "E", "finding", "mixed", inputs=[count], challenges=[1], **FIELDS)
        self.assertEqual(obs.history(self.c, "E", kind="finding"), [])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM result_dependencies").fetchone()[0], 0)

    def test_population_change_transitive_even_with_current_readings(self):
        roster = self.roster(self.sides("a", "b"), unit="appearance")
        reading = self.judge()
        count = self.count(roster)
        base = self.finding("prevalence", count)
        derived = dep.derive(self.c, "E", "measurement", "external", inputs=[base],
                             **dict(FIELDS, payload=dict(value=1, unit="case", denominator="fixed",
                                                         calculation="synthetic", uncertainty="open")))
        child = self.finding("discussion", derived)
        self.finding("example", dep.observation("E", reading))
        self.assertTrue(self.item(child)["current"])
        self.register(["third"])
        self.assertTrue(obs.detail(self.c, "E", reading)["current"])
        self.assertEqual(self.current(), ["example"])
        self.assertEqual({r["object_id"] for r in obs.stale(self.c, "E")},
                         {"prevalence", "external", "discussion"})
        self.assertEqual(self.item(child)["invalid"], [dict(cause_id=base["revision"],
                             cause="measurement.parent.population", pin=count)])
        self.assertEqual([r["current"] for r in obs.history(self.c, "E", kind="finding")], [0, 0, 1])
        self.assertFalse(self.trace(child)[-1]["current"])
        self.assertIn(dep.observation("E", reading), [r["pin"] for r in self.trace(child)])
        with self.assertRaises(ValueError):
            self.finding("bad", child)
        with self.assertRaises(ValueError):
            obs.derive(self.c, "E", "finding", "bad", inputs=[child["revision"]], **FIELDS)
        with self.assertRaises(ValueError):
            self.finding("bad", count)

    def test_newly_answered_cell_classification_and_explicit_recalculation(self):
        roster = self.roster(self.targets(target("a")))
        frame = dep.population("E", roster)
        first = self.count(roster)
        old = self.finding("bound", first)
        self.finding("population", frame)
        reading = self.judge(status="indeterminate")
        self.assertEqual(self.current(), ["population"])
        second = dep.recalculate(self.c, "E", previous=first, roster=frame, **META)
        self.assertFalse(self.item(old)["current"])
        new = self.finding("bound", second, previous=old, payload=dict(FINDING, statement="Reassessed"))
        self.assertEqual(self.item(new)["previous"], old["revision"])
        self.assertEqual(self.item(old)["superseded_by"], new["revision"])
        self.assertEqual(self.detail(second["revision"])["parent_pin"], frame)
        self.assertEqual(self.item(old)["payload"], FINDING)
        self.assertEqual(self.detail(first["revision"])["superseded_by"], second["revision"])
        self.assertEqual(self.detail(first["revision"])["payload"]["inputs"][0]["source"], "missing")
        with self.assertRaises(ValueError):
            dep.recalculate(self.c, "E", previous=first, roster=frame, **META)
        with self.assertRaises(ValueError):
            dep.recalculate(self.c, "E", previous=new, roster=frame, **META)
        for prior in (old, new["revision"], second, dict(new, event_id="F")):
            with self.assertRaises(ValueError):
                self.finding("bound", second, previous=prior)
        self.assertTrue(self.item(new)["current"])
        blind = obs.detail(self.c, "E", reading)["inputs"][0]
        self.read(stage="adjudication", status="absent", previous=reading, inputs=[blind])
        self.assertFalse(self.item(new)["current"])
        self.assertEqual(self.current(), ["population"])
        self.assertEqual([r["pin"] for r in self.trace(new) if r["kind"] == "observation"],
                         [dep.observation("E", blind), dep.observation("E", reading)])

    def test_order_revision_invalidates_sequence_and_challenges_only(self):
        frame = self.roster(unit="appearance")
        count = self.count(frame)
        order = self.order()
        example = dep.observation("E", self.read())
        standalone = self.finding("frequency", count)
        sequence = self.finding("direction", order, example, count)
        counter = self.finding("discussion", standalone, challenges=[sequence])
        self.finding("timing", standalone, references=[order])
        edges = self.item(sequence)["dependencies"]
        self.assertEqual([(e["pin"], e["position"]) for e in edges], [(order, 0), (example, 1), (count, 2)])
        self.order(key="other")
        self.assertTrue(self.item(counter)["current"])
        self.order(previous=1)
        self.assertEqual(self.current(), ["frequency"])
        old = next(r for r in self.trace(counter) if r["pin"] == order)
        self.assertFalse(old["current"])
        self.assertEqual(old["payload"]["order"]["before_view"], "v-a")
        self.assertEqual(old["payload"]["matches"][1]["appearance_id"], "b")
        self.assertTrue(self.detail(count["revision"])["current"])
        with self.assertRaises(ValueError):
            self.finding("old", order)

    def test_order_endpoint_and_match_change_without_revised_order(self):
        direction = self.finding("order", self.order())
        self.finding("first", dep.match("E", "v-a", 1))
        self.finding("second", dep.match("E", "v-b", 1))
        self.match("b", "disputed", 1)
        self.assertEqual(self.current(), ["first"])
        self.match("b", "matched", 2)
        self.assertFalse(self.item(direction)["current"])
        with self.assertRaises(ValueError):
            self.finding("old", dep.order("E", "pair", 1))
        disputed = self.order(status="disputed", key="other")
        with self.assertRaises(ValueError):
            self.finding("unsupported", disputed)
        self.finding("alternative", dep.match("E", "v-b", 3), challenges=[disputed])

    def test_rule_match_and_coverage(self):
        roster = self.roster(self.targets(target("a")))
        self.judge()
        def assess(previous):
            return evidence.assess(self.c, "E", "a-left", "v-a", visibility="clear", adequate=True,
                                   reviewer="fixture", cue="Synthetic edge", expected_revision=previous)

        coverage = dep.assessment("E", "a-left", "v-a", assess(0))
        self.finding("coverage", coverage)
        count = self.count(roster)
        measure = self.finding("measurement", count)
        self.finding("opportunities", dep.population("E", roster))
        self.c.execute("BEGIN")
        assess(1)
        self.assertEqual(self.current(), ["opportunities"])
        self.c.rollback()
        self.assertTrue(self.item(measure)["current"])
        self.c.execute("BEGIN")
        self.match("a", "disputed", 1)
        self.assertEqual(self.current(), ["opportunities"])
        self.c.rollback()
        previous = obs.rule(self.c, "toe_exposure")
        obs.define_rule(self.c, "toe_exposure", dict(previous["definition"], question="New question?"),
                        previous=previous["rule_revision"], **META)
        self.assertEqual(self.current(), ["coverage"])
        self.assertEqual(self.item(measure)["invalid"][0]["cause"], "measurement.parent.rule")

    def test_family_scope_and_unresolved_candidate(self):
        for name in ("F1", "F2"):
            obs.add_family(self.c, "E", name, scope="synthetic shoe", principle="Synthetic landmarks")
        slots = self.targets(*(target(k, feature="family_membership", region="whole", side="unspecified",
                                      unit="candidate") for k in ("a", "b")))
        props = dict(feature_id="family_membership", family_id="F1")
        args = dict(props, region="whole", side="unspecified")
        prior = self.judge("a", **args)
        uncertain = self.judge("b", "indeterminate", **args)
        family = self.count(self.roster(slots, **props))
        group = dep.family(self.c, "E", "F1", family["revision"])
        self.assertEqual(group, family)
        with self.assertRaises(ValueError):
            dep.family(self.c, "E", "F2", family["revision"])
        summary = self.finding("group", group)
        self.finding("candidate", dep.observation("E", prior))
        self.judge("b", **dict(args, family_id="F2"))
        self.assertTrue(self.item(summary)["current"])
        blind = obs.detail(self.c, "E", uncertain)["inputs"][0]
        self.judge("b", previous=uncertain, prior_review=blind, **args)
        self.assertEqual(self.current(), ["candidate"])
        saved = next(row for row in self.trace(summary) if row["pin"] == family)
        self.assertEqual(saved["payload"]["inputs"][1]["status"], "indeterminate")

    def test_immutable_role_order_savepoint_and_cyclic_revision(self):
        frame = self.roster()
        count = self.count(frame)
        self.c.execute("BEGIN")
        pin = self.finding("trial", count)
        with self.assertRaises(ValueError):
            self.finding("trial", count, previous=pin, references=[dep.observation("E", 5555)])
        self.assertEqual(self.current(), ["trial"])
        self.assertTrue(self.c.in_transaction)
        self.c.rollback()
        self.assertEqual(self.current(), [])
        pin = self.finding("trial", count)
        child = self.finding("child", pin)
        with self.assertRaises(ValueError):
            self.finding("trial", child, previous=pin)
        with self.assertRaises(ValueError):
            self.finding("duplicate", count, challenges=[count])
        self.assertEqual(self.current(), ["trial", "child"])
        for sql in ("DELETE FROM result_dependencies", "UPDATE result_dependencies SET revision=1",
                    "INSERT OR REPLACE INTO result_dependencies SELECT * FROM result_dependencies",
                    """INSERT INTO result_dependencies (event_id,revision_id,role,position,namespace,
                        kind,revision,snapshot_name) VALUES ('E',1,'reference',0,'measurement','roster',1,'study')"""):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.c.execute(sql)
        self.assertEqual(self.item(pin)["pins"], [count])

    def test_selective_procedure_pins(self):
        frame = self.roster()
        count = self.count(frame)
        result = self.finding("summary", count)
        self.finding("roster", dep.population("E", frame))
        with patch.dict(storage.METHODS, audit="changed"):
            self.assertTrue(self.item(result)["current"])
        with patch.dict(storage.METHODS, measurement="changed"):
            self.assertEqual(self.current(), ["roster"])
            self.assertEqual(self.item(result)["invalid"][0]["cause"], "measurement.method")
        with patch.dict(storage.METHODS, roster="changed"):
            self.assertEqual(self.current(), [])
            self.assertEqual(self.item(result)["invalid"][0]["cause"], "measurement.parent.method")

    def test_pinned_source_version_and_order_alternative(self):
        order = self.order()
        result = self.finding("sequence", order, references=[dep.match("E", "v-b", 1)])
        self.intake(sources=[dict(source_id="studio", medium="photo", locator="urn:example",
                                  version="version newly identified")])
        self.assertFalse(self.item(result)["current"])
        old = next(r for r in self.trace(result) if r["pin"] == order)
        self.assertIsNone(old["payload"]["source"]["version"])

    def test_review_snapshot_ancestry_and_frozen_draft(self):
        from tests.test_phase5a_review import assignment, workload
        frame = self.roster(self.targets(target("a"), target("b")))
        split = m.freeze_split(self.c, "E", "plan", roster_revision=frame,
                                assignments={k: assignment(k) for k in ("a", "b")},
                                selection="targeted", method="cue-test", **META)
        evidence.set_permission(self.c, "E", "studio", "evaluation", "allowed",
                                reviewer="fixture", basis="test", expected_revision=0)
        draft = self.read()
        lock = m.freeze_predictions(self.c, "E", split, partition="blind", **META)
        self.judge()
        audit = m.save_audit(self.c, "E", "checks", predictions_revision=lock,
                             workload=workload("a-left", "b-left"), **META)
        result = self.finding("audit", dep.measurement("E", audit, kind="audit"))
        self.read(previous=draft)
        self.assertTrue(self.item(result)["current"])
        visited = self.trace(result)
        self.assertEqual([x["revision"] for x in visited if x["pin"]["namespace"] == "measurement"],
                         [frame, split, lock, audit])
        self.assertIn(dep.observation("E", draft), [x["pin"] for x in visited])
        evidence.set_permission(self.c, "E", "studio", "evaluation", "denied",
                                reviewer="fixture", basis="test", expected_revision=1)
        self.assertEqual(self.item(result)["invalid"][0]["cause"], "audit.parent.evaluation_permission")

    def test_late_source_version_only_invalidates_the_citing_snapshot(self):
        roster = self.roster(self.targets(target("a")))
        self.judge()
        count = self.count(roster)
        linked = self.finding("count", count)
        self.finding("roster", dep.population("E", roster))
        unused = self.count(self.roster(name="other", feature_id="toe_division"), name="unrelated")
        self.finding("other", unused)
        self.intake(sources=[dict(source_id="studio", medium="photo", locator="urn:example", version="v1")])
        self.assertEqual(self.current(), ["roster", "other"])
        self.assertEqual(self.item(linked)["invalid"][0]["cause"], "measurement.source_version")
        self.assertEqual(self.detail(count["revision"])["source_versions"], {"studio": None})
        replacement = dep.recalculate(self.c, "E", previous=count,
                                      roster=dep.population("E", roster), **META)
        self.assertEqual(self.detail(replacement["revision"])["source_versions"], {"studio": "v1"})

    def test_recalculation_cannot_change_the_question(self):
        first = self.count(self.roster())
        unrelated = self.roster(name="other", feature_id="toe_division")
        with self.assertRaisesRegex(ValueError, "same question"):
            dep.recalculate(self.c, "E", previous=first, roster=dep.population("E", unrelated), **META)
        self.assertTrue(self.detail(first["revision"])["current"])

    def test_same_kind_and_number_in_both_ledgers(self):
        draft = self.read()
        supplied = dep.derive(self.c, "E", "measurement", "external", inputs=[dep.observation("E", draft)],
                              **dict(FIELDS, payload=dict(value=1, unit="case", denominator="fixed",
                                                          calculation="synthetic", uncertainty="open")))
        snapshot = self.count(self.roster())
        self.assertEqual(supplied["revision"], snapshot["revision"])
        self.assertEqual(supplied["kind"], snapshot["kind"])
        pin = self.finding("both", supplied, snapshot)
        self.assertEqual(self.item(pin)["pins"], [supplied, snapshot])
        copied = obs.derive(self.c, "E", "finding", "also both", inputs=self.item(pin)["inputs"], **FIELDS)
        self.assertEqual(obs.detail(self.c, "E", copied)["pins"], [supplied, snapshot])
        self.read(previous=draft)
        self.assertFalse(self.item(supplied)["current"])
        self.assertFalse(self.item(pin)["current"])
        self.assertTrue(self.detail(snapshot["revision"])["current"])
