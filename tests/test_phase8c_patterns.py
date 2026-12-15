"""Paired Edition 5 relationships, design exposures and contrasts on work ledgers."""

from copy import deepcopy
import json

from runway_core import collection, cooccurrence, dependencies, evidence, measurement, observations, visual
from runway_core.compare import patterns
from tests.phase8_fixture import META, PairFixture


def joint(unit="appearance", **options):
    return dict(kind="cooccurrence", questions=["skirt", "coat"], unit=unit, **options)


def paired(left, right, *names, **matches):
    from runway_core.compare.alignment import align
    return align(left, right, dict({k: dict(left=k, right=k) for k in names}, **matches))


class Comparison(PairFixture):
    def check(self, pair, request):
        before = deepcopy((pair, request))
        out = patterns.analyze(pair, request)
        self.assertEqual((pair, request), before)
        self.assertEqual(out, json.loads(json.dumps(out, allow_nan=False)))
        self.assertEqual(out, patterns.analyze(pair, json.loads(json.dumps(request, sort_keys=True))))
        row, = out["results"]
        self.assertEqual(row["request"], request)
        self.assertEqual(row["module"], "patterns")
        self.assertEqual(row["limitations"], out["limitations"])
        self.assertTrue(row["id"])
        for side in ("left", "right"):
            for name in row["question_ids"]:
                self.assertIn(pair[side]["questions"][pair["matches"][name][side]]["pin"], row["pins"])
            for role in ("support", "counterexamples", "unresolved"):
                cases = row[role][side]
                self.assertEqual(cases, sorted(set(cases)))
                self.assertTrue(set(cases) <= set(pair[side]["appearances"]))
        original_request = dict(row["request"])
        row["request"].clear()
        self.assertEqual((pair, request), before)
        row["request"] = original_request
        return row


class Joint(Comparison):
    def test_event_local_aliases_counts_conditional_rates_and_cells(self):
        left = self.event("L", {"skirt": "11100", "coat": "10110"})
        right = self.event("R", {"skirt": "0111", "coat": "0111"})
        pins = {"bottom": right["questions"]["skirt"]["pin"], "outer": right["questions"]["coat"]["pin"]}
        pair = paired(left, collection.build(self.c, "R", pins),
                      skirt=dict(left="skirt", right="bottom"), coat=dict(left="coat", right="outer"))
        row = self.check(pair, joint())
        self.assertEqual(row["status"], "descriptive")
        self.assertEqual(row["support"], dict(left=["a", "c"], right=["b", "c", "d"]))
        self.assertEqual(row["counterexamples"], dict(left=["b", "d", "e"], right=["a"]))
        self.assertEqual(row["question_ids"], ["skirt", "coat"])
        self.assertEqual(len(row["pins"]), 4)
        s = row["summary"]
        self.assertEqual(s["contrast"], dict(direction="higher", difference_pp=35, bounds_pp=[35, 35]))
        for side, a, b in (("left", "skirt", "coat"), ("right", "bottom", "outer")):
            original, = cooccurrence.analyze(pair[side], dict(left=a, right=b, unit="appearance"))["results"]
            self.assertEqual(s["within"][side], original)
            self.assertEqual(s[side], original["summary"]["joint"])
        local = s["within"]["left"]["summary"]
        self.assertEqual(local["cells"], dict(both=2, left_only=1, right_only=1, neither=1))
        self.assertEqual(local["right_given_left"]["given_present"]["resolved_share"], 2/3)
        self.assertEqual(local["right_given_left"]["given_absent"]["resolved_share"], 1/2)
        self.assertIsNone(local["left_given_right"]["resolved_difference"])
        self.assertTrue(local["contrast_limits"])
        self.assertEqual(s["timing"], "across_states")

    def test_constant_marginals_and_unresolved_direction(self):
        pair = paired(self.event("L", {"skirt": "11100", "coat": "1?-?-"}),
                      self.event("R", {"skirt": "11111", "coat": "11000"}), "skirt", "coat")
        row = self.check(pair, joint(purpose="exploratory"))
        self.assertEqual(row["status"], "exploratory")
        self.assertEqual(row["unresolved"]["left"], ["b", "c"])
        self.assertEqual(row["counterexamples"]["left"], ["d", "e"])
        s = row["summary"]
        self.assertEqual(s["contrast"], dict(direction="unresolved", difference_pp=None, bounds_pp=[-20, 20]))
        self.assertEqual(s["within"]["left"]["summary"]["cell_unresolved"], 4)
        local = s["within"]["right"]["summary"]
        self.assertEqual(local["constant_marginals"], ["left"])
        self.assertIsNone(local["right_given_left"]["resolved_difference"])
        self.assertEqual(local["dependence"], "not_tested")
        self.assertTrue(any("Constant binary marginal" in msg for msg in row["limitations"]))

    def test_blocked_bad_role_self_comparison_and_malformed_requests(self):
        pair = paired(self.event("L", {"skirt": "11", "coat": "01"}),
                      self.event("R", {"skirt": "11", "coat": "01"}),
                      "skirt", "coat", wrong=dict(left="coat", right="skirt"))
        self.assertEqual(pair["matches"]["wrong"]["status"], "blocked")
        for req in (dict(joint(), questions=["skirt", "wrong"]), dict(joint(), questions=["skirt"]),
                    dict(joint(), questions=["coat", "coat"]), joint("pair"), joint(purpose="confirmed"),
                    joint(same_view=1), joint(same_state=[]), joint(allow_partial=True),
                    joint(pairs=[]), {"kind": "influence"}, {"kind": "cooccurrence"}, []):
            with self.subTest(req=req), self.assertRaises(ValueError):
                patterns.analyze(pair, req)
        with self.assertRaises(ValueError):
            patterns.analyze(dict(pair, right=pair["left"]), joint())


class Scoped(Comparison):
    """Additional real measurements of the same synthetic event-local entities."""

    def setUp(self):
        super().setUp()
        self.rules = visual.install_rules(self.c, ["garments", "styling"])["revisions"]
        self.pins = {"L": {}, "R": {}}
        self.bindings = {}
        for event in self.pins:
            self.event(event, {"skirt": "111"})
            for look in "abc":
                person = "person-" + look
                observations.add_entity(self.c, event, look, person, "subject", "wearer")
                for name in ("front", "edge"):
                    observations.add_entity(self.c, event, look, name + look, "component", name,
                                            subject_id=person)

    def measure(self, event, alias, feature, marks, *, qualifier="", family=None, parent=None,
                side="unspecified", owner="front", region="waist", unit="target",
                excluded=(), views=None, reverse=False, scenarios=None, states=None):
        level = "attribute"
        if family:
            level = "variant" if parent else "base_design"
            observations.add_family(self.c, event, family, level=level, parent_id=parent,
                                    scope="front", principle="synthetic " + family)
        targets, bindings, readings = [], [], []
        for key, mark in zip(states or "abc", marks):
            look, state = ("a", key) if states else (key, None)
            entity = owner + look
            if unit == "pair":
                parts = ["edge" + look, "front" + look]
                entity = observations.add_relationship(self.c, event, alias + look, feature,
                                                         parts[::-1] if reverse else parts)
            target = ("member" if family else alias) + key
            eligibility = "unknown" if scenarios else "excluded" if look in excluded else "eligible"
            targets.append(dict(appearance_id=look, target_id=target, feature=feature,
                                unit="candidate " + state if state else "candidate",
                                region=region, side=side, eligibility=eligibility,
                                basis="synthetic", requirement="check front"))
            bindings.append(dict(target_id=target, entity_id=entity, state_id=state))
            if mark == "-":
                continue
            status = {"1": "present", "0": "absent", "?": "indeterminate"}.get(mark, "present")
            args = self.c, event, entity, feature, status
            info = dict(origin="human", qualifier=qualifier, family_id=family, state_id=state,
                        rule_revision=self.rules[feature], region=region, side=side,
                        method="fixture", reason="synthetic front",
                        evidence=[dict(view_id=state or (views or {}).get(look, "v-" + look), match_revision=1,
                                       visibility="clear", clue="synthetic front")])
            if status == "absent":
                info.update(negative_coverage="examined entire front")
            elif status == "indeterminate":
                info.update(missing="fastening", alternatives=["joint", "fold"])
            elif mark != "1":
                info.update(value=mark)
            review = observations.record(*args, stage="assisted", author="reader", unproposed=True, **info)
            readings.append(observations.record(*args, stage="adjudication", author="reviewer",
                                                inputs=[review], **info))
        if (event, feature) not in self.bindings:
            evidence.intake(self.c, dict(event=dict(event_id=event), targets=targets))
            self.bindings[event, feature] = bindings
        roster = measurement.freeze_roster(self.c, event, alias, feature_id=feature,
            rule_revision=self.rules[feature], scope="synthetic fronts", level=level,
            qualifier=qualifier, family_id=family, unit=unit, bindings=bindings, **META)
        rev = measurement.measure(self.c, event, alias, roster_revision=roster, scenarios=scenarios, **META)
        self.pins[event][alias] = dependencies.measurement(event, rev)
        return readings

    def datasets(self, *questions, **matches):
        return paired(*(collection.build(self.c, event, pins) for event, pins in self.pins.items()),
                      *questions, **matches)


class Relationships(Scoped):
    def test_joint_eligibility_uses_matched_units_without_crossing_contradictory_assignments(self):
        for alias, feature, marks in (("contact", "styling_contact", "110"),
                                      ("frame", "styling_framing", "101")):
            self.measure("L", alias, feature, marks, unit="pair")
            scenarios = {group: {alias + look: look in group for look in "abc"} for group in ("a", "bc")}
            self.measure("R", alias, feature, marks, unit="pair", scenarios=scenarios)
        left = collection.build(self.c, "L", self.pins["L"])
        right = collection.build(self.c, "R", self.pins["R"], scenarios=dict(contact="a", frame="a"))
        req = dict(joint("pair"), questions=["contact", "frame"])
        row = self.check(paired(left, right, "contact", "frame"), req)
        summary = row["summary"]
        self.assertEqual(summary["contrast"]["direction"], "higher")
        self.assertEqual(summary["envelope"]["direction"], "unresolved")
        self.assertEqual(len(summary["alternatives"]), 2)
        ledger = summary["joint_scenarios"]["right"]
        self.assertEqual(len(ledger["conflicts"]), 2)
        self.assertEqual([record["counts"]["eligible"] for record in ledger["cases"]], [1, 2])
        self.assertEqual(ledger["cases"][1]["counterexamples"], ["b", "c"])

    def test_same_appearance_across_changes_does_not_establish_simultaneity(self):
        for event in self.pins:
            evidence.intake(self.c, dict(event=dict(event_id=event),
                states=[dict(appearance_id="a", state_id=s, description=s) for s in ("before", "after")],
                slots=[dict(slot_id=s, source_id="studio", kind="photo", locator="urn:" + s,
                            views=[dict(view_id=s, subject_id="wearer", usable=True)])
                       for s in ("front", "back", "later")]))
            for view, state in (("front", "before"), ("back", "before"), ("later", "after")):
                evidence.review(self.c, event, view, "matched", "a", reviewer="fixture",
                                basis="synthetic", expected_revision=0, state_id=state)
            self.measure(event, "skin", "styling_direct_skin", "111", views={"a": "front"},
                         unit="appearance", side="left", region="sleeve")
            self.measure(event, "folds", "styling_scrunching", "111", side="left", region="sleeve",
                         views={"a": "back" if event == "L" else "later"}, unit="appearance")
        pair = self.datasets("skin", "folds")
        req = dict(joint(), questions=["skin", "folds"])
        broad = self.check(pair, req)
        self.assertEqual(broad["support"], dict(left=list("abc"), right=list("abc")))
        by_state = self.check(pair, dict(req, same_state=True))
        self.assertEqual(by_state["unresolved"], dict(left=[], right=["a"]))
        self.assertEqual(by_state["summary"]["within"]["right"]["summary"]["cells"]["both"], 3)
        self.assertEqual(by_state["summary"]["right"]["present"], 2)
        self.assertEqual(by_state["summary"]["contrast"]["direction"], "unresolved")
        by_view = self.check(pair, dict(req, same_view=True))
        self.assertEqual(by_view["unresolved"], dict(left=["a"], right=["a"]))

    def test_constant_sides_and_local_participant_pair_lists(self):
        pairs = {}
        for event in self.pins:
            self.measure(event, "end", "styling_direct_skin", "111", owner="edge", side="left")
            key = event + "scrunch"
            self.measure(event, key, "styling_scrunching", "111", side="right")
            pairs["left" if event == "L" else "right"] = [["end"+k, key+k] for k in "abc"]
        pair = self.datasets("end", fold=dict(left="Lscrunch", right="Rscrunch"))
        req = dict(kind="cooccurrence", questions=["end", "fold"], unit="participant_pair",
                   same_view=True, side="opposite", pairs=pairs)
        row = self.check(pair, req)
        self.assertEqual(row["summary"]["contrast"]["direction"], "equal")
        for side in ("left", "right"):
            s = row["summary"]["within"][side]["summary"]
            self.assertEqual(s["side_comparison"]["constant_marginals"], ["left", "right"])
            self.assertEqual(s["joint"]["present"], 3)
            self.assertEqual(s["timing"], "same_view")
            self.assertTrue(s["cases"][0]["witnesses"])
            self.assertIsNone(s["left_given_right"]["resolved_difference"])
        with self.assertRaises(ValueError):
            patterns.analyze(pair, dict(req, pairs=dict(pairs, right=pairs["left"])))

    def test_reversed_pair_roles_do_not_align(self):
        for event in self.pins:
            self.measure(event, "tuck", "styling_tuck", "101", unit="pair")
            self.measure(event, "partial", "styling_partial_tuck", "100", unit="pair", reverse=event == "R")
        with self.assertRaisesRegex(ValueError, "roles"):
            patterns.analyze(self.datasets("tuck", "partial"),
                dict(kind="cooccurrence", questions=["tuck", "partial"], unit="pair"))

    def test_excluded_zero_and_withheld_joint_rates(self):
        for event in self.pins:
            self.measure(event, "skin", "styling_direct_skin", "111", excluded="abc" if event == "R" else "c")
            self.measure(event, "frame", "styling_framing", "111", unit="pair")
            self.measure(event, "contact", "styling_contact", "111", unit="pair",
                         excluded="abc" if event == "R" else "c")
            self.measure(event, "worn", "styling_edges", ["meeting"]*3)
        pair = self.datasets("skin", "frame", "contact", "worn")
        row = self.check(pair, dict(joint("target"), questions=["skin", "worn"]))
        self.assertEqual(row["status"], "withheld")
        self.assertIsNone(row["summary"]["left"])
        self.assertIsNone(row["summary"]["contrast"]["bounds_pp"])
        empty = self.check(pair, dict(joint("pair"), questions=["contact", "frame"]))
        self.assertEqual(empty["status"], "withheld")
        self.assertEqual(empty["summary"]["left"]["excluded"], 1)
        self.assertEqual(empty["summary"]["right"]["eligible"], 0)
        self.assertEqual(empty["summary"]["right"]["excluded"], 3)
        self.assertIsNone(empty["summary"]["contrast"]["bounds_pp"])


def design_plan(left, right, **options):
    return dict(dict(kind="designs", trait="fold", mode="any", left=left, right=right,
                     reference="sleeve folds", alignment="matched left cuffs at one depth",
                     alternative="worn configuration"), **options)


class Designs(Scoped):
    def trait(self, event, marks):
        self.measure(event, "fold", "styling_scrunching", marks, side="left", region="sleeve")

    def group(self, event, name, signs, parent=None):
        self.measure(event, name, "family_membership", signs, family=name, parent=parent,
                     side="left", region="sleeve")

    def test_same_base_label_different_plans_repeated_execution_and_conditional_counts(self):
        for event in self.pins:
            self.trait(event, "110")
            self.group(event, "base", "111" if event == "L" else "110")
            self.group(event, "first", "110", "base")
        self.group("L", "last", "001", "base")
        self.group("R", "other", "001")
        self.group("R", "last", "001", "other")
        pair = self.datasets("fold", "base")
        self.assertEqual(pair["matches"]["base"]["status"], "blocked")
        req = design_plan({"base": ["first", "last"]}, {"base": ["first"], "other": ["last"]})
        row = self.check(pair, req)
        self.assertEqual(row["question_ids"], ["fold"])
        self.assertEqual(row["status"], "exploratory")
        self.assertEqual(row["support"], dict(left=["a", "b"], right=["a", "b"]))
        self.assertEqual(row["counterexamples"], dict(left=["c"], right=["c"]))
        self.assertEqual(len(row["pins"]), 9)
        s = row["summary"]
        self.assertEqual((s["left"]["eligible"], s["right"]["eligible"]), (1, 2))
        self.assertEqual(s["contrast"]["difference_pp"], -50)
        design = s["within"]["left"]["summary"]["groupings"]["selected"]["designs"]["base"]
        self.assertEqual(design["variants"]["first"]["appearances"], ["a", "b"])
        self.assertEqual(design["supported_variant_count"], 2)
        self.assertEqual(self.check(pair, dict(req, mode="all"))["summary"]["contrast"]["difference_pp"], 50)
        with self.assertRaisesRegex(ValueError, "Blocked"):
            patterns.analyze(pair, dict(req, trait="base"))

    def test_contradictory_repeats_and_unresolved_membership(self):
        for event in self.pins:
            self.trait(event, "101" if event == "L" else "111")
            self.group(event, "base", "111")
            self.group(event, "v", "111" if event == "L" else "11?", "base")
        local = {"base": ["v"]}
        row = self.check(self.datasets("fold"), design_plan(local, local, mode="all"))
        self.assertEqual(row["summary"]["contrast"]["bounds_pp"], [-100, 100])
        self.assertEqual(row["summary"]["left"]["unresolved"], 1)
        self.assertEqual(row["unresolved"], dict(left=["a", "b", "c"], right=["c"]))
        self.assertFalse(row["support"]["left"])

    def test_overlapping_assignments_and_malformed_groupings(self):
        for event in self.pins:
            self.trait(event, "111")
            self.group(event, "base", "111")
            self.group(event, "v", "111", "base")
        self.group("L", "alt", "110")
        self.group("L", "v2", "110", "alt")
        pair = self.datasets("fold")
        req = design_plan({"base": ["v"], "alt": ["v2"]}, {"base": ["v"]})
        row = self.check(pair, req)
        self.assertEqual(row["status"], "withheld")
        self.assertIsNone(row["summary"]["contrast"]["bounds_pp"])
        self.assertIsNone(row["summary"]["left"])
        self.assertFalse(row["support"]["left"])
        for change in (dict(mode="average"), dict(left={"base": []}), dict(left={"v": ["base"]}),
                       dict(reference=""), dict(influence=True)):
            with self.assertRaises(ValueError):
                patterns.analyze(pair, dict(req, **change))


def contrast_request(axes, *, reference="meeting front", extra=False):
    def spec(name):
        edges = {"a": "b"}
        if extra:
            edges["b"] = "c"
        return dict(nodes={n: {q: q + n for q in axes} for n in ("abc" if extra else "ab")},
                    links={name+x: dict(reference=x, target=y, selection="selected front",
                                        alignment="same frontal projection", alternative="pose")
                           for x, y in edges.items()})
    matches = {k: dict(left="L"+k, right="R"+k, reference=reference,
                       alignment="same waist landmarks", alternative="angle")
               for k in ("ab" if extra else "a")}
    return dict(kind="transformations", axes=axes, left=spec("L"), right=spec("R"),
                correspondences=matches)


def axis(row, name="edge", link="a"):
    return row["summary"]["correspondences"][link]["axes"][name]


class Transformations(Scoped):
    def edges(self, left, right):
        self.measure("L", "edge", "styling_edges", left)
        self.measure("R", "edge", "styling_edges", right)

    def test_local_witness_requires_transition_pin_and_never_supplies_the_other_event(self):
        from runway_core import families, styling

        states = ("a", "adjust", "b")
        for event in self.pins:
            evidence.intake(self.c, dict(event={"event_id": event},
                sources=[dict(source_id="video", medium="video", locator="urn:synthetic:walk")],
                states=[dict(appearance_id="a", state_id=s, description=s, ordinal=i+1)
                        for i, s in enumerate(states)],
                slots=[dict(slot_id=s, source_id="video", capture_id="walk", locator="urn:fixture:" + s,
                            kind="clip", start_ms=i*1000, end_ms=i*1000+900, edit="continuous",
                            views=[dict(view_id=s, subject_id="one", usable=True)])
                       for i, s in enumerate(states)]))
            for state in states:
                evidence.review(self.c, event, state, "matched", "a", reviewer="test", state_id=state,
                                expected_revision=0, basis="synthetic walk")
            start, end = self.measure(event, "edge", "styling_edges", ["meeting", "separated"], states="ab")
            action, = self.measure(event, "action", "styling_action", ["unfastening"], states=["adjust"])
            if event == "L":
                revision = styling.derive_transformation(self.c, event, "opened", author="test",
                    reference="a", reference_kind="earlier_state", target=end, baseline=start,
                    transition=action, selection="first matched state", alignment="front waist",
                    start="meeting", retained="edging", change="separated", effect="reveal",
                    alternative="pose", dimension="presentation", direction="apart", magnitude="qualitative")
                pin = dependencies.observation(event, revision, kind="transformation")
        left, right = (collection.build(self.c, event, pins) for event, pins in self.pins.items())
        req = contrast_request({"edge": "presentation"})
        req["left"]["links"]["La"]["transition"] = dict(pin=pin, axis="edge", action="action")
        with self.assertRaisesRegex(ValueError, "with_transitions"):
            patterns.analyze(paired(left, right, "edge", "action"), req)
        checked = families.with_transitions(self.c, left, [pin])
        row = self.check(paired(checked, right, "edge", "action"), req)
        self.assertIn(pin, row["pins"])
        self.assertEqual(row["question_ids"], ["action", "edge"])
        self.assertEqual(row["support"], dict(left=["a"], right=["a"]))
        local = row["summary"]["within"]
        self.assertEqual(local["left"]["summary"]["links"]["La"]["transition"]["stage"], "draft")
        self.assertEqual(local["right"]["summary"]["links"]["Ra"]["relationship"], "analytical_comparison")
        self.assertEqual(axis(row)["outcome"], "shared_change")

    def test_shared_measured_operation_separate_from_styling_resemblance(self):
        self.edges(["meeting", "separated"], ["meeting", "separated"])
        for event in self.pins:
            self.measure(event, "op", "styling_operation", ["integration", "integration"],
                         qualifier="meeting front")
        pair = self.datasets("op", "edge")
        req = contrast_request({"op": "component", "edge": "presentation"})
        row = self.check(pair, req)
        self.assertEqual(row["status"], "exploratory")
        self.assertEqual(row["support"], dict(left=["a", "b"], right=["a", "b"]))
        self.assertEqual(axis(row)["outcome"], "shared_change")
        self.assertEqual(axis(row)["dimension"], "presentation")
        self.assertEqual(axis(row, "op")["outcome"], "shared_operation")
        self.assertEqual(axis(row, "op")["operation"], "integration")
        self.assertEqual(axis(row, "op")["contribution"], "built_in")
        for side in ("left", "right"):
            local = row["summary"]["within"][side]["summary"]
            self.assertEqual(local["recorded_operations"][0]["contribution"], "built_in")
            self.assertTrue(local["recorded_operations"][0]["repeated_across_members"])
            self.assertTrue(local["evidence"]["op"]["withheld_reason"])
            self.assertEqual(local["links"][side[0].upper()+"a"]["relationship"], "analytical_comparison")
        self.assertNotIn("contrast", row["summary"])
        req["correspondences"]["a"]["reference"] = "another reference"
        unresolved = self.check(pair, req)
        self.assertEqual(axis(unresolved, "op")["outcome"], "unassessable")

    def test_one_missing_axis_preserves_other_axes_and_named_aliases(self):
        self.edges(["meeting", "separated"], ["meeting", "-"])
        for event in self.pins:
            self.measure(event, event + "description", "styling_operation",
                         ["integration", "inversion"], qualifier="conventional join")
        pair = self.datasets("edge", op=dict(left="Ldescription", right="Rdescription"))
        req = contrast_request({"edge": "presentation", "op": "component"}, reference="conventional join")
        for side, tag in (("left", "L"), ("right", "R")):
            for look, node in req[side]["nodes"].items():
                node["op"] = tag + "description" + look
        row = self.check(pair, req)
        self.assertEqual(axis(row)["outcome"], "unassessable")
        self.assertEqual(axis(row, "op")["outcome"], "shared_operation")
        self.assertEqual(axis(row, "op")["contribution"], "unresolved")
        self.assertEqual(row["summary"]["assessed_axes"], 1)
        self.assertEqual(row["unresolved"]["right"], ["a", "b"])
        self.assertEqual(row["support"]["right"], ["a", "b"])

    def test_surface_resemblance_does_not_establish_shared_construction(self):
        for event in self.pins:
            self.measure(event, "op", "styling_operation",
                         ["surface_resemblance", "surface_resemblance"], qualifier="ribbing")
        row = self.check(self.datasets("op"), contrast_request({"op": "execution"}, reference="ribbing"))
        self.assertEqual(axis(row, "op")["outcome"], "resemblance")
        self.assertNotIn("contribution", axis(row, "op"))

    def test_resemblance_and_counterexamples_under_explicit_links(self):
        self.edges(["meeting", "meeting", "separated"], ["meeting", "meeting", "crossed"])
        req = contrast_request({"edge": "presentation"}, extra=True)
        pair = self.datasets("edge")
        row = self.check(pair, req)
        self.assertEqual(axis(row)["outcome"], "resemblance")
        self.assertEqual(axis(row, link="b")["outcome"], "different_targets")
        self.assertEqual(row["counterexamples"]["right"], ["b", "c"])
        self.assertEqual(row["support"]["right"], ["a", "b"])
        self.assertEqual(row["summary"]["assessed_axes"], 2)
        self.assertEqual(row["unresolved"]["left"], [])
        req["left"]["links"]["Lb"]["disputed"] = "angle"
        row = self.check(pair, req)
        self.assertEqual(axis(row, link="b")["outcome"], "unassessable")
        self.assertEqual(row["unresolved"]["left"], ["b", "c"])

    def test_different_references_same_local_names_and_identical_ends(self):
        self.edges(["meeting", "separated"], ["crossed", "separated"])
        pair = self.datasets("edge")
        req = contrast_request({"edge": "presentation"})
        row = self.check(pair, req)
        self.assertEqual(row["status"], "withheld")
        self.assertEqual(axis(row)["alignment"]["start"]["outcome"], "unequal")
        self.assertEqual(axis(row)["alignment"]["end"]["outcome"], "equal")
        self.assertEqual(row["support"], dict(left=[], right=[]))
        self.assertEqual(row["unresolved"], dict(left=["a", "b"], right=["a", "b"]))

    def test_missing_unresolved_and_absent_targets_are_not_operations(self):
        self.edges(["meeting", "-", "?"], ["meeting", "meeting", "separated"])
        req = contrast_request({"edge": "presentation"}, extra=True)
        row = self.check(self.datasets("edge"), req)
        self.assertEqual(row["status"], "withheld")
        self.assertEqual(row["unresolved"]["left"], ["a", "b", "c"])
        for event in self.pins:
            self.measure(event, "skin", "styling_direct_skin", "10")
        req = contrast_request({"skin": "presentation"}, reference="exposed region")
        row = self.check(self.datasets("skin"), req)
        self.assertEqual(axis(row, "skin")["outcome"], "both_absent")
        self.assertFalse(row["support"]["right"])
        self.assertEqual(row["counterexamples"]["right"], ["a", "b"])

    def test_pair_roles_require_explicit_event_local_correspondence(self):
        for event in self.pins:
            self.measure(event, "tuck", "styling_tuck", "01", unit="pair", reverse=event == "R")
        req = contrast_request({"tuck": "presentation"}, reference="outside")
        pair = self.datasets("tuck")
        with self.assertRaisesRegex(ValueError, "role"):
            patterns.analyze(pair, req)
        roles = {part+n: part for n in "ab" for part in ("edge", "front")}
        req["correspondences"]["a"]["roles"] = dict(left=roles, right=roles)
        row = self.check(pair, req)
        self.assertEqual(row["status"], "withheld")
        self.assertIn("roles", axis(row, "tuck")["reason"])

    def test_projected_extensions_require_projection_alignment_within_and_across_events(self):
        for event in self.pins:
            self.measure(event, "span", "styling_extension", ["10 px below", "20 px below"], unit="pair")
        req = contrast_request({"span": "presentation"}, reference="lower edge")
        roles = {part+n: part for n in "ab" for part in ("edge", "front")}
        req["correspondences"]["a"]["roles"] = dict(left=roles, right=roles)
        pair = self.datasets("span")
        self.assertEqual(self.check(pair, req)["status"], "withheld")
        for side, link in (("left", "La"), ("right", "Ra")):
            req[side]["links"][link]["matched_endpoints"] = True
        self.assertEqual(self.check(pair, req)["status"], "withheld")
        req["correspondences"]["a"]["matched_endpoints"] = True
        row = self.check(pair, req)
        self.assertEqual(axis(row, "span")["outcome"], "shared_change")
        self.assertEqual(axis(row, "span")["direction"], "increase")

    def test_unpaired_links_wrong_dimension_and_incompatible_reference(self):
        self.edges(["meeting", "separated"], ["meeting", "separated"])
        pair = self.datasets("edge")
        req = contrast_request({"edge": "presentation"})
        for changes in (dict(axes={"edge": "execution"}), dict(correspondences={}),
                        dict(correspondences={"a": dict(req["correspondences"]["a"], right="La")}),
                        dict(correspondences={"a": dict(req["correspondences"]["a"], reference="")}),
                        dict(correspondences=dict.fromkeys("ab", req["correspondences"]["a"]))):
            with self.assertRaises(ValueError):
                patterns.analyze(pair, dict(req, **changes))
        for event in self.pins:
            self.measure(event, "op", "styling_operation", ["integration", "inversion"],
                         qualifier="normal" if event == "L" else "reversed")
        with self.assertRaisesRegex(ValueError, "Blocked"):
            patterns.analyze(self.datasets("op"), contrast_request({"op": "component"}))
