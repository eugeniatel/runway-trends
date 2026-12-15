"""D44/D148/D152/D176 on simulated review streams and disposable SQLite only."""

from copy import deepcopy
import json

from runway_core import dependencies, evidence, measurement, observations as obs, visual
from runway_core.cooccurrence import analyze
from tests.test_phase5a_measurement import Fixture, META, target


def link(view, **overrides):
    return dict(dict(view_id=view, match_revision=1, visibility="clear", clue="Fixture"), **overrides)


def request(unit="appearance", **options):
    return dict(left="a", right="b", unit=unit, **options)


class Cooccurrence(Fixture):
    def setUp(self):
        super().setUp()
        self.rules.update(visual.install_rules(self.c)["revisions"])
        self.looks = ["a", "b"]
        self.counts = {}

    def add_looks(self, *names):
        self.register(names)
        self.looks.extend(names)

    def measure(self, name, feature, unit, rows, *, scenarios=None, qualifier="", value=None):
        # Rows contain one synthetic target and an optional simulated observation.
        targets, bindings = [], []
        for tid, entity, region, side, status, *extras in rows:
            kwargs = dict(extras[0]) if extras else {}
            look = obs.entity(self.c, "E", entity)["appearance_id"]
            targets.append(target(look, side, kwargs.pop("eligibility", "eligible"), feature=feature,
                                  target_id=tid, unit="fixture " + tid, region=region))
            if kwargs.pop("bind", True):
                bindings.append(dict(target_id=tid, entity_id=entity, state_id=kwargs.get("state_id")))
            if status:
                self.review(look, entity, feature, region, side, status, qualifier=qualifier, **kwargs)
        if targets:
            self.intake(targets=targets)
        r = self.roster(bindings, name=name, feature_id=feature, unit=unit,
                        qualifier=qualifier, value=value)
        self.counts[name] = measurement.measure(self.c, "E", name, roster_revision=r,
                                                scenarios=scenarios, **META)

    def review(self, look, entity, feature, region, side, status, origin="human", **kwargs):
        options = dict(feature_id=feature, entity_id=entity, region=region, side=side, **kwargs)
        review = self.read(look, status, stage="assisted", unproposed=True, **options)
        return self.read(look, status, stage="adjudication", origin=origin, inputs=[review], **options)

    def dataset(self, **scenarios):
        questions = {}
        for name, rev in self.counts.items():
            q = measurement.detail(self.c, "E", rev)
            self.assertTrue(q["current"], q["invalid"])
            questions[name] = dict(q, scenario=scenarios.get(name, "fixed"))
        return dict(event_id="E", appearances=sorted(self.looks), questions=questions)

    def compare(self, unit="appearance", **options):
        return analyze(self.dataset(), request(unit, **options))["results"][0]

    def toes(self, a, b, unit="appearance"):
        for name, feature, statuses in (("a", "toe_exposure", a), ("b", "toe_division", b)):
            rows = [(name + look + s, "shoe-" + look, "toe", s, status)
                    for look, status in zip(self.looks, statuses) for s in ("left", "right")]
            self.measure(name, feature, unit, rows)

    def test_all_cells_replay_and_directional_contrasts(self):
        self.add_looks("c", "d", "e")
        self.toes(["present", "present", "absent", "absent", "present"],
                  ["present", "absent", "present", "absent", "present"])
        data, req = self.dataset(), request()
        original = deepcopy((data, req))
        output = analyze(data, req)
        self.assertEqual((data, req), original)
        self.assertEqual(output, json.loads(json.dumps(analyze(data, req), allow_nan=False)))
        item, = output["results"]
        self.assertEqual(item["pins"], [dependencies.measurement("E", r) for r in self.counts.values()])
        self.assertEqual(item["support"], ["a", "e"])
        self.assertEqual(item["counterexamples"], ["b", "c", "d"])
        s = item["summary"]
        self.assertEqual(s["cells"], dict(both=2, left_only=1, right_only=1, neither=1))
        self.assertEqual(s["joint_share"], 2 / 5)
        self.assertAlmostEqual(s["right_given_left"]["resolved_difference"], 1 / 6)
        self.assertEqual(s["right_given_left"]["given_present"]["eligible"], 3)
        self.assertEqual(s["left_given_right"]["given_absent"]["resolved_share"], 0.5)
        self.assertEqual(s["joint"]["eligible"], 5)
        slot = s["slots"]["left"][s["cases"][0]["left"]["slots"][0]]
        self.assertEqual(slot["observation_pin"]["namespace"], "observation")
        self.assertEqual(slot["evidence"][0]["view_id"], "v-a")
        self.assertNotEqual(item["id"], self.compare(same_view=True)["id"])
        item["summary"]["slots"].clear()
        self.assertEqual((data, req), original)

    def test_joint_absence_partial_information_and_missing(self):
        self.add_looks("c", "d")
        self.toes(["absent", "present", "present"], [None, None, "present", "not_observable"])
        item = self.compare()
        s = item["summary"]
        self.assertEqual(item["counterexamples"], ["a"])
        self.assertEqual(item["unresolved"], ["b", "d"])
        self.assertEqual((s["joint"]["present"], s["joint"]["absent"], s["joint"]["unresolved"]),
                         (1, 1, 2))
        self.assertIsNone(s["joint_share"])
        self.assertEqual((s["joint"]["minimum"], s["joint"]["maximum"]), (0.25, 0.75))
        self.assertEqual((s["cell_unresolved"], s["observable"], s["joint"]["coverage"]), (3, 1, 0.5))
        self.assertEqual(s["right_given_left"]["given_present"]["minimum"], 0.5)
        self.assertEqual(s["right_given_left"]["conditioning_unknown"], 1)

    def test_different_rosters_missing_unpaired_excluded_and_no_estimate(self):
        self.measure("a", "toe_exposure", "side", [
            ("foo", "shoe-a", "toe", "left", "present"),
            ("bar", "shoe-a", "toe", "right", "absent"),
            ("tail", "shoe-b", "toe", "left", "present")])
        self.measure("b", "toe_division", "side", [
            ("other", "shoe-a", "toe", "right", None),
            ("skip", "shoe-b", "toe", "left", None, dict(eligibility="excluded"))])
        item = self.compare("side")
        s = item["summary"]
        self.assertEqual((s["joint"]["eligible"], s["joint"]["excluded"], s["joint"]["absent"]),
                         (1, 1, 1))
        self.assertEqual(s["unmatched"]["left"][0]["unit_id"], "foo")
        self.assertEqual(item["unresolved"], ["a"])
        self.assertEqual(item["counterexamples"], ["a"])
        self.assertIsNone(s["right_given_left"]["resolved_difference"])

    def test_empty_and_withheld_never_become_zero_estimates(self):
        self.measure("a", "toe_exposure", "side", [])
        self.measure("b", "toe_division", "side", [])
        s = self.compare("side")["summary"]
        self.assertEqual(s["joint"]["eligible"], 0)
        self.assertIsNone(s["joint"]["minimum"])
        self.assertIsNone(s["joint_share"])
        self.measure("c", "garments_shoulder_coverage", "side", [
            ("x", "shoe-a", "shoulder", "left", "present", dict(value="full"))])
        req = dict(request("side"), right="c")
        item = analyze(self.dataset(), req)["results"][0]
        self.assertIsNone(item["summary"]["cells"])
        self.assertIsNone(item["summary"]["joint"])
        self.assertTrue(item["summary"]["withheld_reason"]["c"])
        self.assertFalse(item["support"])

    def test_nonhuman_answer_is_a_gap(self):
        self.measure("a", "toe_exposure", "side", [
            ("x", "shoe-a", "toe", "left", "present", dict(origin="software"))])
        self.measure("b", "toe_division", "side", [("y", "shoe-a", "toe", "left", "present")])
        item = self.compare("side")
        self.assertEqual(item["unresolved"], ["a"])
        self.assertFalse(item["support"])
        self.assertEqual(item["summary"]["questions"]["left"]["gaps"], {"nonhuman_adjudication": 1})

    def test_disputed_scenarios_and_semantic_contradiction(self):
        for name, f in (("a", "toe_exposure"), ("b", "toe_division")):
            self.measure(name, f, "side", [(name, "shoe-a", "toe", "left", "present",
                                            dict(eligibility="unknown"))],
                         scenarios={"include": {name: True}, "omit": {name: False},
                                    "conflict": {name: name == "a"}})
        for a, b in (("include", "omit"), ("conflict", "conflict")):
            with self.assertRaisesRegex(ValueError, "scenario"):
                analyze(self.dataset(a=a, b=b), request("side"))
        keep, skip = [analyze(self.dataset(a=s, b=s), request("side"))["results"][0]
                      for s in ("include", "omit")]
        another = analyze(self.dataset(a="conflict", b="include"), request("side"))["results"][0]
        self.assertEqual(another["support"], keep["support"])
        self.assertNotEqual(another["id"], keep["id"])
        self.assertNotEqual(keep["id"], skip["id"])
        self.assertEqual(keep["support"], ["a"])
        self.assertEqual(skip["summary"]["joint"]["excluded"], 1)
        self.assertIsNone(skip["summary"]["joint_share"])

    def test_block_forged_inputs_incompatible_units_and_unsupported_requests(self):
        self.toes(["present"], ["present"])
        data = self.dataset()
        for k, v in (("current", False), ("pin", dependencies.observation("E", 1)), ("event_id", "foreign")):
            changed = deepcopy(data)
            changed["questions"]["a"][k] = v
            with self.assertRaises(ValueError):
                analyze(changed, request())
        for req in (request("target"), request("other"), request(same_view=1), request(unknown=True),
                    dict(request(), left="b"), request(side="opposite"), request(purpose="confirmed")):
            with self.assertRaises(ValueError):
                analyze(data, req)
        changed = deepcopy(data)
        changed["questions"]["b"]["payload"]["inputs"][0]["origin"] = "machine"
        with self.assertRaises(ValueError):
            analyze(changed, request())
        data["questions"]["b"] = data["questions"]["a"]
        with self.assertRaises(ValueError):
            analyze(data, request())

    def test_definitional_link_suppresses_contrast(self):
        self.toes(["present", "absent"], ["present", "absent"])
        result = self.compare(dependency="Synthetic definitional overlap")
        s = result["summary"]
        self.assertEqual(s["joint_share"], 0.5)
        self.assertIn("Synthetic definitional overlap", s["contrast_limits"])
        self.assertIsNone(s["right_given_left"]["resolved_difference"])

    def test_two_wearers_share_capture_not_appearance(self):
        self.intake(slots=[dict(slot_id="group", source_id="studio", kind="photo", locator="urn:group",
                                capture_id="group", views=[
                                    dict(view_id="group-" + k, subject_id=k, usable=True) for k in "ab"])])
        for k, f in (("a", "toe_exposure"), ("b", "toe_division")):
            view = "group-" + k
            evidence.review(self.c, "E", view, "matched", k, reviewer="fixture", basis="synthetic",
                            expected_revision=0)
            self.measure(k, f, "appearance", [(k, "shoe-" + k, "toe", "left", "present",
                                               dict(evidence=[link(view)]))])
        item = self.compare(same_view=True)
        self.assertEqual(item["unresolved"], ["a", "b"])
        self.assertFalse(item["support"])
        self.assertEqual(item["summary"]["cells"]["both"], 0)

    def test_reconfiguration_and_same_state_different_view(self):
        self.intake(states=[dict(appearance_id="a", state_id=s, description=s) for s in ("before", "after")],
                    slots=[dict(slot_id=s, source_id="studio", kind="photo", locator="urn:" + s,
                                views=[dict(view_id=s, subject_id="wearer", usable=True)])
                           for s in ("front", "back", "change")])
        for v, s in (("front", "before"), ("back", "before"), ("change", "after")):
            evidence.review(self.c, "E", v, "matched", "a", reviewer="fixture",
                            basis="synthetic", expected_revision=0, state_id=s)
        self.measure("a", "toe_exposure", "appearance", [
            ("x", "shoe-a", "toe", "left", "present", dict(evidence=[link("front")]))])
        self.measure("b", "toe_division", "appearance", [
            ("y", "shoe-a", "toe", "left", "present", dict(evidence=[link("back")]))])
        self.measure("c", "bag_support", "appearance", [
            ("z", "shoe-a", "strap", "left", "present", dict(evidence=[link("change")]))])
        data = self.dataset()
        self.assertEqual(self.compare(same_state=True)["support"], ["a"])
        self.assertFalse(self.compare(same_view=True)["support"])
        self.assertEqual(analyze(data, dict(request(), right="c"))["results"][0]["support"], ["a"])
        item = analyze(data, dict(request(same_state=True), right="c"))["results"][0]
        self.assertFalse(item["support"])
        self.assertEqual(item["summary"]["co_presence"]["present"], 1)
        self.assertEqual(item["summary"]["joint"]["unresolved"], 2)

    def test_opposition_constant_placements_no_dependence(self):
        self.add_looks("c", "d", "e")
        for look in self.looks:
            self.entity(look, "end-" + look, "component")
            self.entity(look, "bag-" + look, "visible_form")
        self.measure("a", "form_presence", "component", [
            ("end" + k, "end-" + k, "waist origin", "left", "present", dict(value="pale end"))
            for k in self.looks], qualifier="pale end")
        self.measure("b", "garments_bag_placement", "target", [
            ("bag" + k, "bag-" + k, "hip", "right", "present", dict(value="hip"))
            for k in self.looks], value="hip")
        pairs = [["end" + k, "bag" + k] for k in self.looks]
        data = self.dataset()
        req = request("participant_pair", side="opposite", pairs=pairs, same_view=True)
        item = analyze(data, req)["results"][0]
        s = item["summary"]
        self.assertEqual(item["support"], self.looks)
        self.assertEqual((s["joint"]["present"], s["joint"]["eligible"]), (5, 5))
        self.assertEqual(s["side_comparison"]["placements"], [dict(left="left", right="right", count=5)])
        self.assertEqual(s["side_comparison"]["opposite"], 5)
        self.assertCountEqual(s["side_comparison"]["constant_marginals"], ["left", "right"])
        self.assertIsNone(s["right_given_left"]["resolved_difference"])
        self.assertEqual(s["dependence"], "not_tested")
        self.assertEqual(analyze(data, dict(req, side="same"))["results"][0]["counterexamples"], self.looks)
        for invalid in (pairs + pairs[:1], [["enda", "bagb"]], [["enda", "missing"]]):
            with self.assertRaises(ValueError):
                analyze(data, dict(req, pairs=invalid))

    def test_component_identity_does_not_follow_shared_appearance_or_label(self):
        for node in ("panel", "trim", "insert"):
            self.entity("a", node, "component")
        self.measure("a", "surfaces_motif", "component", [
            ("alpha", "panel", "front", "left", "present"),
            ("beta", "trim", "front", "left", "present")])
        self.measure("b", "surfaces_structural_pattern", "component", [
            ("one", "panel", "back", "left", "present"),
            ("two", "insert", "front", "left", "present")])
        item = self.compare("component")
        s = item["summary"]
        self.assertEqual(s["joint"]["eligible"], 1)
        self.assertEqual(s["cases"][0]["right"]["owner_id"], "panel")
        self.assertEqual([s["unmatched"][k][0]["owner_id"] for k in ("left", "right")],
                         ["trim", "insert"])
        self.assertFalse(self.compare("component", same_region=True)["support"])
        self.assertEqual(item["support"], ["a"])

    def test_multiple_relationships_preserve_direction_and_exact_location(self):
        self.entity("a", "hair", "region")
        for part in ("collar", "scarf"):
            self.entity("a", part, "component")
        for k, f in (("a", "beauty_overlap"), ("b", "styling_contact")):
            rows = []
            for part in ("collar", "scarf"):
                rid = k + part
                pair = ["hair", part]
                obs.add_relationship(self.c, "E", rid, f, pair if k == "a" else pair[::-1])
                rows.append((rid, rid, "neck", "left", "present"))
                if part == "collar":
                    rows.append((rid + "-tip", rid, "tip", "left", "present" if k == "a" else "absent"))
            self.measure(k, f, "pair", rows, qualifier="v-a" if k == "a" else "")
        item = self.compare("pair", same_view=True)
        s = item["summary"]
        self.assertEqual(s["joint"]["eligible"], 3)
        self.assertEqual(s["joint"]["present"], 2)
        self.assertEqual(s["participants"], ["collar", "hair", "scarf"])
        self.assertEqual(s["repeated_participants"], {"hair": 3, "collar": 2})
        self.assertEqual((item["support"], item["counterexamples"]), (["a"], ["a"]))
        for r in s["cases"]:
            self.assertEqual(r["participants"][0], "hair")
            self.assertEqual(s["slots"]["right"][r["right"]["slots"][0]]["participants"][1], "hair")

    def test_symmetric_pair_and_duplicate_inverse(self):
        self.entity("a", "patch", "region")
        self.entity("a", "strap", "component")
        for k, f, qualifier in (("a", "styling_color_match", "family"), ("b", "styling_contrast", "hue")):
            pair = ["patch", "strap"]
            obs.add_relationship(self.c, "E", k, f, pair if k == "a" else pair[::-1])
            self.measure(k, f, "pair", [(k, k, "torso", "left", "present")], qualifier=qualifier)
        item = self.compare("pair")
        self.assertEqual(item["summary"]["joint"]["eligible"], 1)
        self.assertEqual(item["summary"]["cases"][0]["participants"], ["patch", "strap"])
        data = self.dataset()
        p = data["questions"]["a"]["payload"]
        report = p["reports"]["fixed"]
        # Simulate a malformed ledger with the same relationship reversed.
        for group in (p["inputs"], report["opportunities"]):
            old = group[0]
            group.append(dict(old, target_id="x", slot_id="extra", entity_id="inverse",
                              participants=old["participants"][::-1]))
        report["members"].append(dict(report["members"][0], unit_id="x", slots=["extra"]))
        with self.assertRaisesRegex(ValueError, "inverse"):
            analyze(data, request("pair"))

    def test_self_and_reversed_declared_pair_are_not_more_opportunities(self):
        for node in ("p", "q"):
            self.entity("a", node, "component")
        for k, f in (("a", "surfaces_motif"), ("b", "surfaces_structural_pattern")):
            self.measure(k, f, "component", [(k + n, n, "front", "left", "present") for n in ("p", "q")])
        for pairs in ([["ap", "bp"]], [["ap", "bq"], ["aq", "bp"]]):
            with self.assertRaises(ValueError):
                self.compare("participant_pair", pairs=pairs)
        item = self.compare("participant_pair", pairs=[["ap", "bq"]])
        self.assertEqual(item["summary"]["joint"]["eligible"], 1)

    def test_different_layers_at_same_region_keep_ownership_separate(self):
        for n in ("outer", "inner"):
            self.entity("a", n, "layer")
            obs.add_entity(self.c, "E", "a", n + "-part", "component", "panel",
                           subject_id="subject-a", parent_id=n)
        self.measure("a", "surfaces_openwork", "layer", [
            ("o", "outer-part", "waist", "left", "present")])
        self.measure("b", "surfaces_floral", "layer", [
            ("i", "inner-part", "waist", "left", "present")])
        self.assertEqual(self.compare("layer")["summary"]["joint"]["eligible"], 0)
        item = self.compare("participant_pair", pairs=[["o", "i"]], same_region=True)
        self.assertEqual(item["summary"]["cases"][0]["participants"], ["outer", "inner"])
        self.assertEqual(item["support"], ["a"])

    def test_local_conflict_cannot_witness_same_projection(self):
        self.entity("a", "other-bag")
        self.intake(slots=[dict(slot_id="extra", source_id="studio", kind="photo", locator="urn:extra",
                                views=[dict(view_id="other-view", subject_id="wearer", usable=True)])])
        evidence.review(self.c, "E", "other-view", "matched", "a", reviewer="fixture",
                        basis="synthetic", expected_revision=0)
        self.measure("a", "bag_support", "appearance", [
            ("strap", "shoe-a", "strap", "left", "present"),
            ("body", "shoe-a", "body", "left", "absent"),
            ("other", "other-bag", "strap", "right", "present", dict(evidence=[link("other-view")]))])
        self.measure("b", "toe_division", "appearance", [
            ("toe", "shoe-a", "toe", "left", "present")])
        self.assertEqual(self.compare()["support"], ["a"])
        joint = self.compare(same_view=True)
        self.assertFalse(joint["support"])
        self.assertEqual(joint["summary"]["cases"][0]["witnesses"], [])

    def test_context_is_not_a_shared_supporting_view(self):
        self.intake(slots=[dict(slot_id="detail", source_id="studio", kind="photo", locator="urn:detail",
                                views=[dict(view_id="detail", subject_id="wearer", usable=True)])])
        evidence.review(self.c, "E", "detail", "matched", "a", reviewer="fixture",
                        basis="synthetic", expected_revision=0)
        self.measure("a", "toe_exposure", "appearance", [
            ("x", "shoe-a", "toe", "left", "present",
             dict(evidence=[link("detail"), link("v-a", role="context")]))])
        self.measure("b", "toe_division", "appearance", [
            ("y", "shoe-a", "toe", "left", "present")])
        self.assertEqual(self.compare()["support"], ["a"])
        self.assertFalse(self.compare(same_view=True)["support"])

    def test_impossible_pair_across_declared_states(self):
        self.intake(states=[dict(appearance_id="a", state_id=s, description=s) for s in ("walk", "change")])
        self.entity("a", "bag")
        self.measure("a", "bag_support", "target", [
            ("bag", "bag", "strap", "right", None, dict(state_id="walk"))])
        self.measure("b", "toe_exposure", "side", [
            ("toe", "shoe-a", "toe", "left", None, dict(state_id="change"))])
        with self.assertRaisesRegex(ValueError, "states"):
            self.compare("participant_pair", pairs=[["bag", "toe"]])
        with self.assertRaisesRegex(ValueError, "opposite"):
            self.compare("participant_pair", pairs=[["bag", "toe"]], side="opposite", same_region=True)

    def test_exclusive_variants_cannot_coexist_on_one_side_in_one_view(self):
        f = "garments_shoulder_coverage"
        self.measure("a", f, "side", [("shoulder", "shoe-a", "shoulder", "left", "present",
                                      dict(value="full"))], qualifier="full", value="full")
        self.review("a", "shoe-a", f, "shoulder", "left", "present", qualifier="none", value="none")
        r = self.roster([dict(target_id="shoulder", entity_id="shoe-a")], name="b", feature_id=f,
                        qualifier="none", value="none", unit="side")
        self.counts["b"] = measurement.measure(self.c, "E", "b", roster_revision=r, **META)
        with self.assertRaisesRegex(ValueError, "Exclusive"):
            self.compare("side")
