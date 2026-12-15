"""Cross-phase pilot questions using invented views, supplied cues and simulated reviews."""

from runway_core import evidence, measurement, observations as obs, styling
from .test_phase4a_visual import EVENT, VisualCase
from .test_phase5a_measurement import META, target


class PilotWorkflow(VisualCase):
    def roster(self, feature, targets, bindings, unit="target"):
        evidence.intake(self.db, dict(event=dict(event_id=EVENT), targets=targets))
        return measurement.freeze_roster(
            self.db, EVENT, feature, feature_id=feature, rule_revision=self.versions[feature],
            unit=unit, level="attribute", scope="synthetic pilot", bindings=bindings, **META)

    def counts(self, roster):
        report = measurement.calculate(self.db, EVENT, roster)["reports"]["fixed"]
        return report["counts"]

    def review(self, draft, entity, feature, status, region, **kwargs):
        # These roles only exercise the assisted and adjudication streams.
        args = dict(origin="human", method="simulated role", reason="synthetic check",
                    rule_revision=self.versions[feature], region=region, **kwargs)
        pin = obs.record(self.db, EVENT, entity, feature, status, stage="assisted",
                         author="reviewer", inputs=[] if draft is None else [draft],
                         unproposed=draft is None, **args)
        return obs.record(self.db, EVENT, entity, feature, status, stage="adjudication",
                          author="judge", inputs=[pin], **args)

    def test_exposure_from_two_views_to_appearance_bounds(self):
        self.extra("other", appearance="b", data=b"synthetic second look")
        other = self.plan["views"].pop()
        self.extra("detail")
        obs.add_entity(self.db, EVENT, "b", "person-b", "subject", "wearer")
        obs.add_entity(self.db, EVENT, "b", "shoe-b", "physical_item", "shoe", subject_id="person-b")
        shoes = {"a": "shoe", "b": "shoe-b"}
        targets = [target(look, side) for look in shoes for side in ("left", "right")]
        bindings = [dict(target_id=t["target_id"], entity_id=shoes[t["appearance_id"]]) for t in targets]
        roster = self.roster("toe_exposure", targets, bindings, unit="appearance")

        # Two perspectives, one opening. A replay must reuse the same draft.
        response = self.fixture["features/left"]
        response["evidence"].append(dict(response["evidence"][0], view="v2", clue="Opening detail"))
        fresh = self.fixture["verification"]["readings"]
        fresh.append(dict(fresh[0], view="v2"))
        run = self.execute()
        self.assertEqual(self.execute()["run_id"], run["run_id"])

        self.plan.update(appearance_id="b", views=[other])
        self.plan["questions"][0]["entity_id"] = "shoe-b"
        response.update(cues=dict(visibility="clear", front="closed", edge_traced=True,
                                  enclosure_inspected=True), inspected="Entire left front",
                        evidence=[dict(response["evidence"][0], clue="Enclosed front")])
        for step in ("sweep", "boundaries", "verification"):
            scan = self.fixture[step]["readings"]
            scan[:] = [dict(scan[0], clue="Enclosed front", proposals=[])]
        self.fixture["check/left"]["reason"] = "Enclosed on the same side"
        self.execute()
        drafts = obs.current(self.db, EVENT)
        self.assertCountEqual([(r["entity_id"], r["status"]) for r in drafts],
                              [("shoe", "present"), ("shoe-b", "absent")])
        self.assertEqual(self.counts(roster)["unresolved"], 2)

        for row in drafts:
            shoe = row["entity_id"]
            views = ["front", "detail"] if shoe == "shoe" else ["other"]
            clue = "Visible opening" if shoe == "shoe" else "Enclosed front"
            links = [dict(view_id=v, match_revision=1, side="left", visibility="clear", clue=clue)
                     for v in views]
            self.review(row["revision_id"], shoe, "toe_exposure", row["status"], "toe",
                        side="left", evidence=links, negative_coverage=row["negative_coverage"])
            self.review(None, shoe, "toe_exposure", "not_observable", "toe",
                        side="right", missing="Hidden by hem")
        snapshot = measurement.measure(self.db, EVENT, "exposure", roster_revision=roster, **META)
        result = measurement.detail(self.db, EVENT, snapshot)
        self.assertTrue(result["current"])
        counts = result["payload"]["reports"]["fixed"]["counts"]
        self.assertEqual((counts["eligible"], counts["present"], counts["absent"],
                          counts["unresolved"], counts["minimum"], counts["maximum"]),
                         (2, 1, 0, 1, 0.5, 1))
        self.match("front", rev=1, decision="disputed")
        self.assertFalse(measurement.detail(self.db, EVENT, snapshot)["current"])
        self.assertEqual(self.counts(roster)["unresolved"], 2)

    def plan_state(self):
        evidence.intake(self.db, dict(event=dict(event_id=EVENT), states=[
            dict(appearance_id="a", state_id="walk", description="Walking")]))
        self.match("front", rev=1, state_id="walk")
        self.plan.update(state_id="walk", views=[dict(view_id="front", match_revision=2)], questions=[])
        self.fixture = {name: dict(readings=[]) for name in (
            "inventory", "sweep", "boundaries", "relationships", "composition", "verification")}

    def inspect(self, domain, feature, entity, region, zone, cues, clue, step="features"):
        self.plan["questions"].append(dict(
            key=feature, domain=domain, feature_id=feature, entity_id=entity,
            rule_revision=self.versions[feature], region=region, zone=zone, side="left"))
        link = dict(view="v1", side="left", visibility="clear", clue=clue)
        for scan in ("sweep", "boundaries", "verification"):
            self.fixture[scan]["readings"].append(dict(link, zone=zone))
        self.fixture[step + "/" + feature] = dict(cues=cues, evidence=[dict(link, role="support")])
        self.fixture["check/" + feature] = dict(verdict="consistent", reason=clue)

    def test_bag_placement_does_not_settle_support(self):
        self.plan_state()
        self.add("bag", "physical_item")
        bag = target("a", feature="bag_support", region="underarm", unit="bag",
                     requirement="Trace the load path")
        roster = self.roster("bag_support", [bag], [
            dict(target_id=bag["target_id"], entity_id="bag", state_id="walk")])
        placement = dict(visibility="clear", placement="underarm", body_located=True)
        self.inspect("garments", "garments_bag_placement", "bag", "underarm", "hands_carried",
                     placement, "Bag body under arm")
        self.inspect("garments", "bag_support", "bag", "underarm", "hands_carried",
                     placement, "Route hidden")
        self.execute()
        rows = {r["feature_id"]: r for r in obs.current(self.db, EVENT)}
        self.assertEqual(rows["garments_bag_placement"]["value"], "underarm")
        self.assertEqual(rows["bag_support"]["status"], "indeterminate")
        self.review(rows["bag_support"]["revision_id"], "bag", "bag_support", "indeterminate",
                    "underarm", side="left", state_id="walk", missing="Load path",
                    alternatives=["Arm pressure", "Shoulder load"], evidence=[
                        dict(view_id="front", match_revision=2, visibility="partial", side="left",
                             limitation="Strap hidden", clue="Bag body visible")])
        counts = self.counts(roster)
        self.assertEqual((counts["present"], counts["absent"], counts["unresolved"]), (0, 0, 1))

    def test_tied_form_preserves_uncertain_origin_and_evidence_history(self):
        self.plan_state()
        for name in ("sleeve", "waist"):
            self.add(name, "visible_form")
        styling.add_pair(self.db, EVENT, "tie", "styling_tied", ["sleeve", "waist"])
        self.inspect("styling", "styling_tied", "tie", "waist", "waist_hips",
                     dict(visibility="clear", path_traced=True, path="knot"),
                     "Interlaced ends", step="relationships")
        self.inspect("styling", "styling_role", "sleeve", "waist", "waist_hips",
                     dict(visibility="clear", reference="shirt sleeve", conventional_role="arm covering",
                          observed_role="waist tie", resemblance="cuff", use_cue="knot at waist"),
                     "Cuff-like end with origin hidden")
        self.execute()
        rows = {r["feature_id"]: r for r in obs.current(self.db, EVENT)}
        self.assertEqual(rows["styling_role"]["status"], "indeterminate")
        revision = styling.derive_transformation(
            self.db, EVENT, "change", author="fixture", target=rows["styling_tied"]["revision_id"],
            reference="extended sleeve", reference_kind="archetype", selection="synthetic reference",
            alignment="terminal shape", start="cuffed form at wrist", retained="cuff-like end",
            change="end tied at waist", effect="waist emphasis", alternative="purpose-built sash",
            dimension="presentation", direction="toward waist", magnitude="qualitative",
            challenges=[rows["styling_role"]["revision_id"]], unassessable=["component origin"])
        result = obs.detail(self.db, EVENT, revision)
        self.assertTrue(result["current"])
        self.assertEqual(result["payload"]["origin"], ["unresolved"])
        self.assertEqual(result["payload"]["stage"], "draft")
        self.match("front", rev=2, decision="disputed")
        history = obs.detail(self.db, EVENT, revision)
        self.assertFalse(history["current"])
        self.assertEqual(history["payload"], result["payload"])
