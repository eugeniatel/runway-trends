"""D44/D64/D152. Equal marginals can conceal a reversal in joint prevalence."""

from runway_core import collection, compare, cooccurrence, dependencies, evidence, measurement, observations
from .phase8_fixture import FEATURE, META, SCOPE, PairFixture


class JointEligibility(PairFixture):
    def plan(self):
        # The left event has one of each combination. In the right event either
        # a–d or e–h are eligible, with the same choice required for both traits.
        left = self.event("A", dict(skirt="1100", coat="1010"))
        looks = "abcdefgh"
        evidence.intake(self.c, dict(
            event=dict(event_id="B", scope=SCOPE, verified_total=len(looks),
                       total_basis="Synthetic census", sequence_gaps=0, gap_basis="Complete walk"),
            sources=[dict(source_id="studio", medium="photo", locator="urn:synthetic:B", version="v1")],
            appearances=[dict(appearance_id=k, walk_id="walk-" + k, basis="Synthetic walk") for k in looks],
            slots=[dict(slot_id="slot-" + k, source_id="studio", kind="photo", locator="urn:synthetic:B:" + k,
                        capture_id="capture-" + k,
                        views=[dict(view_id="v-" + k, subject_id="wearer", usable=True)]) for k in looks],
            targets=[dict(target_id=k, appearance_id=k, feature=FEATURE, unit="appearance", region="whole",
                          side="unspecified", basis="Synthetic roster", eligibility="unknown",
                          requirement="Inspect all regions for visible forms") for k in looks]))
        for k in looks:
            evidence.review(self.c, "B", "v-" + k, "matched", k, reviewer="alignment",
                            basis="Synthetic walk match", expected_revision=0)
            observations.add_entity(self.c, "B", k, "look-" + k, "appearance", "Whole look")
            evidence.assess(self.c, "B", k, "v-" + k, visibility="clear", adequate=True,
                            reviewer="coverage", cue="All synthetic regions visible")

        pins = {}
        for name, marks in (("skirt", "11001100"), ("coat", "11000011")):
            roster = measurement.freeze_roster(self.c, "B", name, feature_id=FEATURE,
                qualifier=name, rule_revision=self.rule_revision, scope=SCOPE, level="attribute",
                unit="appearance", bindings=[dict(target_id=k, entity_id="look-" + k) for k in looks], **META)
            for look, mark in zip(looks, marks):
                self.revise("B", name, look, mark)
            # Local scenario names differ. Shared target assignments determine compatibility.
            scenarios = {name + "-first": {k: k in "abcd" for k in looks},
                         name + "-last": {k: k in "efgh" for k in looks}}
            revision = measurement.measure(self.c, "B", name, roster_revision=roster, scenarios=scenarios, **META)
            pins[name] = dependencies.measurement("B", revision)
        return dict(left=dict(event_id="A", measurements={k: v["pin"] for k, v in left["questions"].items()}),
                    right=dict(event_id="B", measurements=pins, scenarios={k: k + "-first" for k in pins}),
                    matches={k: dict(left=k, right=k) for k in pins},
                    analyses=[dict(module="patterns", request=dict(kind="cooccurrence",
                                    questions=["skirt", "coat"], unit="appearance"))])

    def test_selected_joint_reverses_while_each_marginal_stays_at_half(self):
        plan = self.plan()
        for choice, positives, delta, direction in (("first", 2, 25.0, "higher"), ("last", 0, -25.0, "lower")):
            with self.subTest(choice=choice):
                plan["right"]["scenarios"] = {name: name + "-" + choice for name in plan["matches"]}
                for side, expected in (("left", 1), ("right", positives)):
                    dataset = collection.build(self.c, **plan[side])
                    for q in dataset["questions"].values():
                        counts = q["payload"]["reports"][q["scenario"]]["counts"]
                        self.assertEqual((counts["present"], counts["eligible"], counts["unresolved"]), (2, 4, 0))
                    req = dict(left="skirt", right="coat", unit="appearance")
                    joint = cooccurrence.analyze(dataset, req)["results"][0]["summary"]["joint"]
                    self.assertEqual((joint["present"], joint["eligible"], joint["unresolved"]), (expected, 4, 0))

                packet = compare.analyze(self.c, plan)
                row = packet["results"][0]
                self.assertEqual(row["summary"]["contrast"],
                                 dict(direction=direction, bounds_pp=[delta, delta], difference_pp=delta))
                self.assertEqual(row["summary"]["envelope"],
                                 dict(direction="unresolved", bounds_pp=[-25.0, 25.0], difference_pp=None))
                self.assertEqual(len(row["summary"]["alternatives"]), 2)
                self.assertEqual(len(row["summary"]["joint_scenarios"]["right"]["conflicts"]), 2)
                finding, = packet["findings"]["findings"]
                self.assertEqual(finding["status"], "inconclusive")
                self.assertEqual(finding["contrast"], row["summary"]["envelope"])
                self.assertIn("unresolved", finding["statement"])

    def test_opposite_assignments_for_one_shared_target_are_not_joint_scenarios(self):
        plan = self.plan()
        plan["right"]["scenarios"]["coat"] = "coat-last"
        with self.assertRaisesRegex(ValueError, "scenario"):
            compare.analyze(self.c, plan)
