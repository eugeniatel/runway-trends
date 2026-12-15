"""D44/D64. Identically named eligibility choices belong to separate shows."""

from copy import deepcopy
from string import ascii_lowercase

from runway_core import compare, dependencies, evidence, measurement, observations
from .phase8_fixture import FEATURE, META, SCOPE, PairFixture


class EligibilityContrast(PairFixture):
    def disputed_event(self, event_id, marks, alias):
        """Only look b has disputed eligibility. Its reviewed answer remains fixed."""
        looks = ascii_lowercase[:len(marks)]
        source = "urn:synthetic:" + event_id
        evidence.intake(self.c, dict(
            event=dict(event_id=event_id, scope=SCOPE, verified_total=len(looks),
                       total_basis="Synthetic census", sequence_gaps=0, gap_basis="Complete walk"),
            sources=[dict(source_id="studio", medium="photo", locator=source, version="v1")],
            appearances=[dict(appearance_id=k, walk_id="walk-" + k, basis="Synthetic appearance")
                         for k in looks],
            slots=[dict(slot_id="slot-" + k, source_id="studio", kind="photo", locator=source + ":" + k,
                        capture_id="capture-" + k,
                        views=[dict(view_id="v-" + k, subject_id="wearer", usable=True)]) for k in looks],
            targets=[dict(target_id=k, appearance_id=k, feature=FEATURE, unit="appearance",
                          region="whole", side="unspecified", basis="Synthetic roster",
                          requirement="Inspect all regions for visible forms",
                          eligibility="unknown" if k == "b" else "eligible") for k in looks]))
        for look, mark in zip(looks, marks):
            evidence.review(self.c, event_id, "v-" + look, "matched", look, reviewer="alignment",
                            basis="Synthetic walk match", expected_revision=0)
            observations.add_entity(self.c, event_id, look, "look-" + look, "appearance", "Whole look")
            evidence.assess(self.c, event_id, look, "v-" + look, visibility="clear", adequate=True,
                            reviewer="coverage", cue="All synthetic regions visible")
            self.revise(event_id, "skirt", look, mark)
        roster = measurement.freeze_roster(self.c, event_id, "skirt", feature_id=FEATURE,
            qualifier="skirt", rule_revision=self.rule_revision, scope=SCOPE, level="attribute",
            unit="appearance", bindings=[dict(target_id=k, entity_id="look-" + k) for k in looks], **META)
        revision = measurement.measure(self.c, event_id, "skirt", roster_revision=roster,
            scenarios={"include": {"b": True}, "exclude": {"b": False}}, **META)
        return dict(event_id=event_id, measurements={alias: dependencies.measurement(event_id, revision)},
                    scenarios={alias: "include"})

    def plan(self, right):
        return dict(left=self.disputed_event("A", "01", "first"),
                    right=self.disputed_event("B", right, "second"),
                    matches={"skirt": dict(left="first", right="second")},
                    analyses=[dict(module=m, request=dict(question="skirt"))
                              for m in ("measures", "sensitivity")])

    def check_contrast(self, plan, direction, selected, limits):
        packet = compare.analyze(self.c, plan)
        result, = [r for r in packet["results"] if r["kind"] == "sensitivity"]
        summary = result["summary"]
        self.assertEqual(summary["contrast"]["direction"], direction)
        self.assertEqual(summary["contrast"]["bounds_pp"], [selected, selected])
        self.assertEqual(summary["envelope"]["direction"], "unresolved")
        self.assertEqual(summary["envelope"]["bounds_pp"], limits)
        measure, = [r for r in packet["results"] if r["module"] == "measures"]
        self.assertEqual(measure["summary"]["contrast"], summary["contrast"])

    def test_same_scenario_names_must_not_force_paired_choices(self):
        # Include both: 1/4 - 1/2. Exclude both: 0/3 - 0/1.
        # Only the two mixed choices reveal the endpoints, including the reversal.
        plan = self.plan("0100")
        self.check_contrast(plan, "lower", -25, [-50, 25])
        plan["left"]["scenarios"]["first"] = "exclude"
        self.check_contrast(plan, "higher", 25, [-50, 25])

    def test_equality_at_one_endpoint_precludes_a_strict_lead(self):
        # Selected: 1/2 - 0/1. Including both gives a tie. Excluding both gives 1/1 - 0/1.
        plan = self.plan("10")
        # A prevalence-only request must still expose the alternative denominators.
        plan["analyses"] = [dict(module="measures", request=dict(question="skirt"))]
        plan["left"]["scenarios"]["first"] = "exclude"
        self.check_contrast(plan, "higher", 50, [0, 100])
        plan["left"]["scenarios"]["first"] = "include"
        self.check_contrast(plan, "equal", 0, [0, 100])

    def test_each_disputed_event_requires_its_own_explicit_choice(self):
        plan = self.plan("0100")
        for side in ("left", "right"):
            missing = deepcopy(plan)
            del missing[side]["scenarios"]
            with self.subTest(side=side), self.assertRaisesRegex(ValueError, "scenario"):
                compare.analyze(self.c, missing)
