"""Real synthetic review → measurement → family analysis → evidence replay (D169–174)."""

from runway_core import collection, dependencies as dep, families, measurement, observations, styling, synthesis
from tests.test_phase4e_store import tracks
from tests.test_phase5a_measurement import META, target
from tests.test_phase6e_families import FamilyFixture, link
from tests.test_phase6g_synthesis import notes


class FamilyIntegration(FamilyFixture):
    def verify(self, data, request):
        row = self.run_request(request, data)
        submitted = dict(results=[row], challenges={row["id"]: notes()})
        packet = synthesis.verify(self.c, data, submitted)
        result, = packet["results"]
        self.assertEqual(result["replay"]["status"], "matched")
        self.assertEqual(result["status"], "bounded_draft")
        draft, = packet["sections"]["variation_and_transformation"]
        self.assertEqual(draft["source_id"], row["id"])
        return submitted, packet, draft

    def assert_withheld(self, data, submitted):
        replay = synthesis.verify(self.c, data, submitted)
        result, = replay["results"]
        self.assertEqual(result["status"], "provisional")
        self.assertEqual(result["replay"]["status"], "unverified")
        self.assertEqual(replay["sections"]["variation_and_transformation"], [])
        return result["replay"]["issues"]

    def test_regrouping_and_revised_variant_replay(self):
        self.group("whole", "+++", "base_design")
        self.group("upper", "++-", "base_design")
        self.group("lower", "--+", "base_design")
        self.group("v1", "++-", "variant", parent="whole")
        self.group("v2", "--+", "variant", parent="whole")
        self.stage("open", "toe_exposure", dict(a="+", b="+", c="-"))
        request = dict(kind="families", memberships=[key for key in self.pins if key != "open"],
                       groupings={"one": {"whole": ["v1", "v2"]}, "split": {"upper": [], "lower": []}},
                       trait="open")
        original = collection.build(self.c, "E", self.pins)
        submitted, first, draft = self.verify(original, request)
        change, = draft["sensitivity"]
        self.assertEqual(change["design_count_change"], 1)
        self.assertEqual(change["split_pairs"], [["ua", "uc"], ["ub", "uc"]])
        self.assertTrue(change["same_covered_appearances"])
        groups = draft["groupings"]
        self.assertEqual(groups["one"]["supported_design_count"], 1)
        self.assertEqual(groups["split"]["supported_design_count"], 2)

        # A changed attribution removes the only counterexample to the all-variant claim.
        prior, = observations.current(self.c, "E", stage="adjudication", feature_id="family_membership",
                                      family_id="v2", appearance_id="c")
        previous = prior["revision_id"]
        review, = observations.detail(self.c, "E", previous)["inputs"]
        self.judge("c", "indeterminate", feature_id="family_membership", family_id="v2",
                   previous=previous, prior_review=review)
        self.assert_withheld(original, submitted)
        old = self.pins["v2"]
        population = dep.population("E", self.detail(old["revision"])["parent"])
        self.pins["v2"] = dep.recalculate(self.c, "E", previous=old, roster=population, **META)
        _, second, revised = self.verify(self.dataset(), request)
        design = revised["groupings"]["one"]["designs"]["whole"]
        self.assertEqual(design["unassigned"], ["uc"])
        self.assertEqual(design["all"], "indeterminate")
        self.assertEqual(groups["one"]["designs"]["whole"]["all"], "absent")
        delta = synthesis.changes(first, second, reason="Variant attribution now uncertain")
        self.assertEqual(delta["changed_questions"], ["v2"])
        self.assertEqual(delta["withdrawn"], [draft["source_id"]])
        self.assertEqual(delta["added"], [revised["source_id"]])

    def measure_states(self):
        tracks(self.c)
        readings = {}
        for feature, values in (("styling_edges", dict(start="meeting", end="separated")),
                                ("styling_action", dict(adjust="unfastening"))):
            targets = [target("a", feature=feature, target_id=state, unit="front " + state,
                              region="waist", side="unspecified") for state in values]
            slots = [dict(binding, state_id=binding["target_id"]) for binding in self.targets(*targets)]
            for state, value in values.items():
                evidence = dict(view_id=state, match_revision=1, visibility="clear", clue="synthetic " + state)
                args = dict(feature_id=feature, state_id=state, region="waist", side="unspecified",
                            value=value, evidence=[evidence])
                review = self.read(stage="assisted", unproposed=True, **args)
                readings[state] = self.read(stage="adjudication", inputs=[review], **args)
            roster = self.roster(slots, name=feature, feature_id=feature)
            revision = measurement.measure(self.c, "E", feature, roster_revision=roster, **META)
            self.pins[feature] = dep.measurement("E", revision)
        return readings

    def test_witnessed_action_revision_then_cut_preserves_only_state_comparison(self):
        readings = self.measure_states()
        base = collection.build(self.c, "E", self.pins)
        request = dict(kind="transformations", axes={"styling_edges": "presentation"},
                       nodes={state: {"styling_edges": state} for state in ("start", "end")})

        def transition(alternative, previous=None):
            revision = styling.derive_transformation(
                self.c, "E", "opening", author="test", reference="start", reference_kind="earlier_state",
                target=readings["end"], baseline=readings["start"], transition=readings["adjust"],
                selection="first matched state", alignment="waist", start="meeting", retained="edging",
                change="separated", effect="inner layer visible", alternative=alternative,
                dimension="presentation", direction="apart", magnitude="qualitative", previous=previous)
            pin = dep.observation("E", revision, kind="transformation")
            data = families.with_transitions(self.c, base, [pin])
            step = link("start", "end", transition=dict(pin=pin, axis="styling_edges", action="styling_action"))
            submitted, packet, draft = self.verify(data, dict(request, links={"step": step}))
            result = draft["measure"]["step"]
            self.assertEqual(result["relationship"], "demonstrated_reconfiguration")
            source = submitted["results"][0]["summary"]["links"]["step"]
            self.assertEqual(result["direction_basis"], source["direction_basis"])
            self.assertEqual(result["transition"]["pin"], pin)
            self.assertEqual(result["transition"]["action"], dep.observation("E", readings["adjust"]))
            self.assertEqual(result["transition"]["stage"], "draft")
            return data, submitted, packet, revision

        original, submitted, first, revision = transition("pose")
        updated, replacement, second, _ = transition("projection", previous=revision)
        self.assert_withheld(original, submitted)
        delta = synthesis.changes(first, second, reason="Reassessed alternative explanation")
        self.assertEqual(delta["changed_questions"], [])
        self.assertEqual(delta["withdrawn"], [submitted["results"][0]["id"]])
        self.assertEqual(delta["added"], [replacement["results"][0]["id"]])

        self.intake(slots=[dict(slot_id="cut", source_id="video", capture_id="walk",
                                locator="urn:synthetic:cut", kind="frame", start_ms=950, edit="cut",
                                views=[dict(view_id="splice", subject_id="one", usable=True)])])
        issues = self.assert_withheld(updated, replacement)
        self.assertTrue(any("cut" in issue for issue in issues))
        comparison = dict(request, links={"step": link("start", "end")})
        _, _, draft = self.verify(self.dataset(), comparison)
        result = draft["measure"]["step"]
        self.assertEqual(result["relationship"], "analytical_comparison")
        self.assertNotIn("transition", result)
