"""D153–162 with disposable Phase 2, 3 and 5 inputs. All review roles are synthetic."""

from copy import deepcopy
import json
import sqlite3
import unittest

from runway_core import db, dependencies as dep, evidence, measurement, observations as obs, sequence

META = dict(author="fixture", reason="Synthetic setup")
WALK = dict(name="walk", kind="reconciled")


def hypothesis(name, positions, **kwargs):
    return dict(name=name, kind="hypothetical", basis="Explicit synthetic alternative",
                positions=list(positions), **kwargs)


def first_span(result):
    return result["summary"]["scenarios"][0]["spans"][0]


def find_pair(span, a, b, lag=1):
    return next(row for row in span["transitions"]
                if (row["source"], row["destination"], row["lag"]) == (a, b, lag))


class Fixture(unittest.TestCase):
    def prepare(self, looks="abcde", *, gaps=0, total=None):
        self.looks = list(looks)
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        db.migrate(self.c)
        self.rules = obs.install_rules(self.c)
        event = dict(event_id="E", scope="Synthetic event")
        if gaps is not None:
            event.update(sequence_gaps=gaps, gap_basis="Synthetic fixture")
        if total is not None:
            event.update(verified_total=total, total_basis="Synthetic fixture")
        packet = dict(event=event, sources=[dict(source_id="studio", medium="photo",
                      locator="urn:synthetic", version="v1")], appearances=[], slots=[])
        for i, look in enumerate(looks, 1):
            packet["appearances"].append(dict(appearance_id=look, walk_id="walk-" + look,
                                               basis="Synthetic walk"))
            packet["slots"].append(dict(slot_id="slot-" + look, source_id="studio", kind="photo",
                                        capture_id="capture-" + look, locator="urn:synthetic:" + look,
                                        ordinal=i, position=str(i),
                                        views=[dict(view_id="v-" + look, subject_id="model", usable=True)]))
        evidence.intake(self.c, packet)
        for look in looks:
            evidence.review(self.c, "E", "v-" + look, "matched", look, reviewer="fixture",
                            basis="Synthetic match", expected_revision=0)
            obs.add_entity(self.c, "E", look, "model-" + look, "subject", "Synthetic wearer")
            obs.add_entity(self.c, "E", look, "shoe-" + look, "physical_item", "Synthetic shoe",
                           subject_id="model-" + look)
        self.questions = {}

    def edge(self, key, a, b, *, kind="reconciled", status="supported", previous=0):
        revision = evidence.record_order(self.c, "E", key, before_view="v-" + a, after_view="v-" + b,
            source_id="studio", locator="urn:synthetic", kind=kind, status=status,
            basis="Test precedence", reviewer="fixture", expected_revision=previous)
        return dep.order("E", key, revision)

    def chain(self, looks=None, kind="reconciled"):
        looks = looks or self.looks
        return [self.edge(kind + a + b, a, b, kind=kind) for a, b in zip(looks, looks[1:])]

    def adjudicate(self, look, feature, status, *, side="left", entity=None, value=None,
                   region="toe", origin="human", reviewer="reader"):
        args = dict(rule_revision=self.rules[feature], region=region, side=side, method="fixture",
                    reason="Synthetic test", value=value,
                    evidence=[dict(view_id="v-" + look, match_revision=1,
                                   visibility="clear", clue="Synthetic boundary")])
        if status == "absent":
            args["negative_coverage"] = "Complete synthetic enclosure"
        fields = (self.c, "E", entity or "shoe-" + look, feature, status)
        review = obs.record(*fields, author=reviewer, origin="human", stage="assisted",
                            unproposed=True, **args)
        if reviewer != "reader":
            return review
        return obs.record(*fields, author="adjudicator", origin=origin, stage="adjudication",
                          inputs=[review], **args)

    def measure(self, key, feature, bindings, unit="appearance", scenarios=None, selected="fixed"):
        roster = measurement.freeze_roster(self.c, "E", key, feature_id=feature, bindings=bindings,
                  rule_revision=self.rules[feature], scope="Synthetic registered looks",
                  level="attribute", unit=unit, **META)
        revision = measurement.measure(self.c, "E", key, roster_revision=roster, scenarios=scenarios, **META)
        self.questions[key] = dict(measurement.detail(self.c, "E", revision), scenario=selected)

    def binary(self, pattern, key="open", *, origin="human"):
        feature = {"open": "toe_exposure", "split": "toe_division"}[key]
        self.assertEqual(len(pattern), len(self.looks))
        bindings = []
        for look, bit in zip(self.looks, pattern):
            for side in ("left", "right"):
                bindings.append(dict(appearance_id=look, side=side, entity_id="shoe-" + look))
                if bit != "?":
                    self.adjudicate(look, feature, "present" if bit == "1" else "absent",
                                    side=side, origin=origin)
        self.measure(key, feature, bindings)

    def numeric(self, values):
        from runway_core import styling
        feature = "styling_extension"
        self.rules[feature] = obs.define_rule(self.c, feature, styling.FEATURES[feature], **META)
        bindings, targets = [], []
        for look, value in zip(self.looks, values):
            obs.add_entity(self.c, "E", look, "edge-" + look, "component", "fixture",
                           subject_id="model-" + look)
            entity = obs.add_relationship(self.c, "E", "pair-" + look, feature,
                                          ["shoe-" + look, "edge-" + look])
            bindings.append(dict(target_id=look, entity_id=entity))
            targets.append(dict(target_id=look, appearance_id=look, region="hem", side="left",
                                feature=feature, unit="interface", eligibility="eligible",
                                basis="Synthetic pair", requirement="Comparable endpoints"))
            if value:
                self.adjudicate(look, feature, "present", entity=entity, region="hem", value=value)
        evidence.intake(self.c, dict(event=dict(event_id="E"), targets=targets))
        self.measure("hem", feature, bindings, unit="target")

    def base(self):
        return dict(event_id="E", appearances=sorted(self.looks), questions=self.questions)

    def data(self):
        return sequence.with_orders(self.c, self.base())

    def result(self, *specs, **fields):
        request = {"questions": list(self.questions), "scenarios": list(specs) or [WALK], **fields}
        output = sequence.analyze(self.data(), request)
        self.assertEqual(output["event_id"], "E")
        self.assertEqual(json.loads(json.dumps(output, allow_nan=False)), output)
        result, = output["results"]
        self.assertEqual(result["request"], request)
        return result


class OrderContext(Fixture):
    def test_partial_precedence_and_new_path_rechecked_even_if_old_pin_valid(self):
        self.prepare("cab")
        self.binary("101")
        pin = self.edge("ac", "a", "c")
        old = self.result()
        self.assertIn(pin, old["pins"])
        record, = old["summary"]["scenarios"]
        self.assertEqual(record["registered_rank_ranges"], {"a": [1, 2], "b": [1, 3], "c": [2, 3]})
        self.assertIsNone(record["positions"])
        self.assertEqual(record["spans"], [])
        self.assertTrue(sequence.recheck(self.c, old))
        self.edge("ab", "a", "b")
        self.edge("bc", "b", "c")
        self.assertFalse(sequence.recheck_orders(self.c, old))
        self.assertFalse(sequence.recheck(self.c, old))
        fresh = self.result()
        self.assertIn(pin, fresh["pins"])
        self.assertNotEqual(old["id"], fresh["id"])
        self.assertEqual(first_span(fresh)["positions"], ["a", "b", "c"])
        self.assertEqual(first_span(fresh)["features"]["open"]["occurrences"], [2, 3])

    def test_no_order_from_numbering_or_ids_and_order_sources_do_not_mix(self):
        self.prepare("cba")
        self.binary("101")
        self.edge("planned", "a", "b", kind="planned")
        self.edge("edited", "b", "c", kind="edited")
        self.edge("observed", "a", "c", kind="observed")
        specs = [dict(name=k, kind=k, source_id="studio") for k in ("edited", "observed", "planned")]
        result = self.result(WALK, *specs)
        for row in result["summary"]["scenarios"]:
            self.assertIsNone(row["positions"])
        self.chain()
        self.assertEqual(first_span(self.result())["positions"], ["c", "b", "a"])

    def test_source_reversal_and_hypothetical_preserve_prevalence_change_direction(self):
        self.prepare("ab")
        self.binary("10")
        self.binary("01", "split")
        self.chain()
        self.chain("ba", "published")
        result = self.result(WALK, dict(name="published", kind="published", source_id="studio"),
                             hypothesis("reversed", "ba"))
        walk, gallery, trial = result["summary"]["scenarios"]
        self.assertEqual(trial["conflicts"], [["a", "b"]])
        self.assertEqual(gallery["source_id"], "studio")
        self.assertEqual(gallery["spans"], trial["spans"])
        for record, expected in ((walk, 1), (gallery, 0)):
            span, = record["spans"]
            self.assertEqual(span["features"]["open"]["counts"]["present"], 1)
            self.assertEqual(find_pair(span, "open", "split")["count"], expected)
            self.assertEqual(find_pair(span, "split", "open")["count"], 1-expected)
        self.assertIn(["open", "present"], result["summary"]["stability"]["invariant"])
        self.assertIn(["transitions"], result["summary"]["stability"]["changed"])

    def test_dispute_cycle_rejection_and_rematching(self):
        self.prepare("abc")
        self.binary("???")
        self.chain()
        old = self.data()
        self.edge("ca", "c", "a")
        self.assertFalse(sequence.recheck_orders(self.c, old["orders"]))
        cycle = self.result()
        self.assertEqual(cycle["order_context"]["pins"], [])
        self.assertEqual(len(cycle["order_context"]["tracks"][0]["disputed"]), 3)
        self.edge("ca", "c", "a", status="rejected", previous=1)
        self.assertEqual(first_span(self.result())["positions"], self.looks)
        self.edge("ab", "a", "b", status="disputed")
        self.assertIn("Contested", self.result()["summary"]["scenarios"][0]["withheld_reason"])
        evidence.review(self.c, "E", "v-c", "disputed", "c", reviewer="recheck",
                        basis="Synthetic dispute", expected_revision=1)
        edges = self.data()["orders"]["edges"]
        self.assertFalse(next(e["current"] for e in edges if e["order_id"] == "reconciledbc"))

    def test_unsupported_adjacency_with_unknown_gap_count(self):
        self.prepare("abc", gaps=None)
        self.binary("111")
        self.chain()
        result = self.result(WALK, hypothesis("uncertain", ["a", {"gap": "unknown"}, "b", "c"]))
        walk, assumed = result["summary"]["scenarios"]
        self.assertIn("coverage", walk["withheld_reason"])
        self.assertEqual(walk["spans"], [])
        self.assertEqual([s["positions"] for s in assumed["spans"]], [["a"], ["b", "c"]])
        self.assertEqual([s["features"]["open"]["runs"][0]["length"] for s in assumed["spans"]], [1, 2])
        self.assertEqual(result["summary"]["stability"]["omitted"], ["walk", "uncertain"])

    def test_known_missing_position_retains_distance(self):
        self.prepare("ab", gaps=1, total=3)
        self.binary("11")
        self.chain()
        result = self.result(hypothesis("between", ["a", None, "b"]), WALK, lags=[1, 2])
        span = first_span(result)
        adj = find_pair(span, "open", "open")
        self.assertEqual(adj["missing"], [[1, 2], [2, 3]])
        self.assertIsNone(adj["conditional"])
        self.assertEqual(find_pair(span, "open", "open", 2)["hits"], [[1, 3]])
        gap, = span["features"]["open"]["spacing"]
        self.assertEqual((gap["distance"], gap["kind"]), (2, "separated_sightings"))
        self.assertIsNone(result["summary"]["scenarios"][1]["positions"])
        with self.assertRaises(ValueError):
            self.result(hypothesis("compress", "ab"))
        with self.assertRaises(ValueError):
            self.result(hypothesis("ignore verified count", ["a", {"gap": "unknown"}, "b"]))

    def test_redundant_edge_still_changes_reproducible_context(self):
        self.prepare("abc")
        self.binary("100")
        self.chain()
        old = self.result()
        self.edge("ac", "a", "c")
        updated = self.result()
        self.assertFalse(sequence.recheck_orders(self.c, old))
        self.assertNotEqual(updated["id"], old["id"])
        self.assertEqual(first_span(old), first_span(updated))
        self.assertTrue(set(pin.get("order_id") for pin in old["pins"]).issubset(
            {pin.get("order_id") for pin in updated["pins"]}))

    def test_ties_preserved_and_not_broken_by_ids(self):
        self.prepare("abcde")
        self.binary("11111")
        result = self.result(hypothesis("tie", ["a", ["c", "b"], "d", "e"]), intervals=[[1, 2]])
        row, = result["summary"]["scenarios"]
        self.assertEqual(row["positions"][1], ["c", "b"])
        self.assertEqual([span["positions"] for span in row["spans"]], [["a"], ["d", "e"]])
        self.assertEqual(result["unresolved"], ["b", "c"])
        self.assertIn("intervals_withheld", row)
        self.assertEqual(row["spans"][1]["entry_start"], 3)

    def test_explicit_complete_scenarios_required(self):
        self.prepare("abc")
        self.binary("1?0")
        data = self.data()
        for specs in ([], [WALK, WALK], [dict(WALK, positions=["a", "b", "c"])],
                      [hypothesis("omitted", "ab")], [hypothesis("repeated", "aabc")],
                      [hypothesis("foreign", "abd")], [hypothesis("unsupported", ["a", ["b"], "c"])],
                      [hypothesis("contradict", "abc", assignments={"open": {"a": "absent"}})],
                      [dict(name="unattributed", kind="published")]):
            with self.subTest(specs=specs), self.assertRaises(ValueError):
                sequence.analyze(data, dict(questions=["open"], scenarios=specs))
        with self.assertRaises(ValueError):
            sequence.analyze(self.base(), dict(questions=["open"], scenarios=[WALK]))

    def test_replay_detached_json_and_reopened_review(self):
        self.prepare("ab")
        self.binary("10")
        self.chain()
        raw = self.base()
        original = deepcopy(raw)
        data = sequence.with_orders(self.c, raw)
        self.assertEqual(raw, original)
        data_before = deepcopy(data)
        request = dict(questions=["open"], scenarios=[WALK])
        result = sequence.analyze(data, request)["results"][0]
        self.assertTrue(sequence.recheck(self.c, json.loads(json.dumps(result))))
        self.assertEqual(result, sequence.analyze(data, request)["results"][0])
        self.assertEqual(data, data_before)
        self.assertEqual(result["pins"][0]["namespace"], "measurement")
        case = result["summary"]["measures"]["open"]["cases"]["a"]
        self.assertEqual(case["slots"][0]["observation"]["namespace"], "observation")
        result["request"]["windows"] = [3]
        self.assertNotIn("windows", request)
        self.assertFalse(sequence.recheck(self.c, result))
        result = self.result()
        self.adjudicate("a", "toe_exposure", "present", reviewer="additional")
        self.assertTrue(sequence.recheck_orders(self.c, result))
        self.assertFalse(sequence.recheck(self.c, result))
        with self.assertRaises(ValueError):
            sequence.with_orders(self.c, raw)

    def test_altered_payload_or_pin_cannot_ground_result(self):
        self.prepare("ab")
        self.binary("10")
        data = self.data()
        q = data["questions"]["open"]
        q["payload"]["reports"]["fixed"]["members"][0]["status"] = "absent"
        with self.assertRaises(ValueError):
            sequence.analyze(data, dict(questions=["open"], scenarios=[WALK]))
        self.questions["open"]["pin"]["namespace"] = "observation"
        with self.assertRaises(ValueError):
            self.data()


class Rhythm(Fixture):
    def test_same_frequency_different_rhythm_concentration_and_windows(self):
        self.prepare()
        self.binary("11100")
        self.binary("10101", "split")
        self.chain()
        result = self.result(windows=[1, 2, 4], intervals=[[1, 3], [1, 5]])
        span = first_span(result)
        grid, crosses = (span["features"][k] for k in ("open", "split"))
        self.assertEqual(grid["counts"], crosses["counts"])
        self.assertEqual(grid["counts"]["present"], 3)
        self.assertEqual([r["length"] for r in grid["runs"]], [3])
        self.assertEqual([r["length"] for r in crosses["runs"]], [1, 1, 1])
        self.assertEqual([r["start"] for r in crosses["runs"]], [1, 3, 5])
        self.assertEqual(len(crosses["returns"]), 2)
        first_return, second_return = span["dimensions"]["return_comparisons"]
        self.assertEqual(first_return["retained"], ["open", "split"])
        self.assertEqual(second_return["changes"],
                         [dict(question="open", earlier="present", later="absent")])
        self.assertEqual([s["distance"] for s in crosses["spacing"]], [2, 2])
        first, all_looks = crosses["concentrations"]
        self.assertEqual(first["inside"]["resolved_share"], 2/3)
        self.assertEqual(first["outside"]["resolved_share"], 1/2)
        self.assertEqual(first["fraction_of_known_occurrences"], 2/3)
        self.assertIsNone(all_looks["outside"]["resolved_share"])
        self.assertIsNone(all_looks["inside_minus_outside_limits"])
        self.assertEqual(span["overlaps"][0]["intersection"], [1, 3])
        self.assertEqual(span["overlaps"][0]["union"], [1, 2, 3, 5])
        self.assertEqual(crosses["sections"]["alternating_spans"], [[1, 5]])
        self.assertTrue(grid["sections"]["adjacent_changes"][0]["persists_on_both_sides"])
        scans = crosses["sections"]["scans"]
        self.assertEqual([s["width"] for s in scans], [None, 1, 2, 4])
        self.assertEqual(scans[1]["strongest"], [1, 2, 3, 4])
        self.assertEqual(scans[2]["strongest"], [])
        self.assertEqual(scans[3]["comparable"], 0)
        comparison = result["summary"]["stability"]["boundaries"]
        self.assertFalse(comparison["split"]["same_candidates"])
        self.assertTrue(comparison["open"]["same_candidates"])
        self.assertEqual(comparison["open"]["shared_strongest_edges"], [["c", "d"]])

    def test_terminal_positions_not_in_conditional_denominator(self):
        self.prepare("abcd")
        self.binary("1011")
        self.binary("0101", "split")
        self.chain()
        span = first_span(self.result(lags=[1, 2, 4]))
        outgoing = find_pair(span, "open", "split")
        self.assertEqual((outgoing["known_starts"], outgoing["eligible"]), (2, 3))
        self.assertEqual(outgoing["hits"], [[1, 2], [3, 4]])
        self.assertEqual(outgoing["conditional"], 1)
        self.assertEqual(outgoing["share"], 2/3)
        self.assertEqual(outgoing["terminal_positions"], [4])
        persistence = find_pair(span, "open", "open")
        self.assertEqual(persistence["conditional"], 1/2)
        self.assertEqual(find_pair(span, "open", "open", 2)["hits"], [[1, 3]])
        no_pairs = find_pair(span, "open", "open", 4)
        self.assertEqual(no_pairs["eligible"], 0)
        self.assertIsNone(no_pairs["count"])
        self.assertIsNone(no_pairs["share"])
        self.assertIsNone(no_pairs["conditional"])

    def test_terminal_positive_only_and_no_occurrences(self):
        self.prepare("abc")
        self.binary("001")
        self.binary("000", "split")
        self.chain()
        span = first_span(self.result(intervals=[[1, 1]]))
        last, = span["features"]["open"]["runs"]
        self.assertEqual((last["start"], last["end"], last["right"]), (3, 3, "span_end"))
        self.assertIsNone(find_pair(span, "open", "open")["conditional"])
        self.assertIsNone(span["features"]["split"]["concentrations"][0]["fraction_of_known_occurrences"])

    def test_unknown_gap_and_observed_absence_and_joint_alternatives(self):
        self.prepare("abc")
        self.binary("1?1")
        self.chain()
        result = self.result(WALK, *[
            hypothesis(value, "abc", assignments={"open": {"b": value}})
            for value in ("present", "absent")])
        uncertain, full, gap = [s["spans"][0] for s in result["summary"]["scenarios"]]
        self.assertEqual(result["support"], ["a", "c"])
        self.assertEqual(result["unresolved"], ["b"])
        self.assertEqual(result["counterexamples"], [])
        feature = uncertain["features"]["open"]
        self.assertEqual(feature["returns"], [])
        self.assertEqual(feature["spacing"][0]["kind"], "separated_sightings")
        self.assertEqual(feature["spacing"][0]["longest_absence_limits"], [0, 1])
        self.assertTrue(feature["runs"][0]["open_right"])
        self.assertEqual(feature["counts"]["unresolved"], 1)
        self.assertIsNone(find_pair(uncertain, "open", "open")["conditional"])
        self.assertIsNone(find_pair(uncertain, "open", "open")["count"])
        self.assertEqual(find_pair(uncertain, "open", "open")["unresolved"], [[1, 2], [2, 3]])
        self.assertEqual([r["length"] for r in full["features"]["open"]["runs"]], [3])
        self.assertEqual(find_pair(full, "open", "open")["count"], 2)
        self.assertEqual(find_pair(gap, "open", "open")["count"], 0)
        returned, = gap["features"]["open"]["returns"]
        self.assertEqual((returned["earlier"], returned["appearances"], returned["later"]), ("a", ["b"], "c"))
        self.assertEqual(returned["longest_absence_limits"], [1, 1])

    def test_bridges_require_both_flanks_and_joint_evidence(self):
        self.prepare("abcdef")
        self.binary("111100")
        self.binary("001111", "split")
        self.chain()
        span = first_span(self.result())
        overlap, = span["overlaps"]
        self.assertEqual(overlap["intersection"], [3, 4])
        bridge, = overlap["bridge_candidates"]
        offset, = span["dimensions"]["single_change_offsets"]
        self.assertEqual(offset["signed_offset"], -2)
        self.assertEqual((bridge["earlier"], bridge["later"]), ("open", "split"))
        self.assertEqual((bridge["before"], bridge["appearances"], bridge["after"]), ("b", ["c", "d"], "e"))
        self.assertTrue(bridge["joint_slots"])
        reverse = first_span(self.result(hypothesis("reverse", "fedcba")))
        self.assertEqual(reverse["overlaps"][0]["bridge_candidates"][0]["earlier"], "split")
        unsupported = first_span(self.result(hypothesis("neither side", "cdabef")))
        self.assertEqual(unsupported["overlaps"][0]["bridge_candidates"], [])

    def test_boundary_interval_around_unresolved_position(self):
        self.prepare()
        self.binary("11?00")
        self.chain()
        span = first_span(self.result())
        full, narrow, broad = span["features"]["open"]["sections"]["scans"]
        self.assertEqual(full["strongest"], [2, 3])
        self.assertEqual(narrow["strongest"], [])
        self.assertEqual(broad["strongest"], [2, 3])
        for row in broad["comparisons"]:
            self.assertEqual((row["last_earlier"], row["first_later"]), (2, 4))
            self.assertEqual(row["eligible_shift_limits"], [-1, -0.5])
        self.assertEqual(span["features"]["open"]["sections"]["adjacent_changes"], [])

    def test_undivided_constant_passage(self):
        self.prepare("abc")
        self.binary("111")
        self.chain()
        sections = first_span(self.result())["features"]["open"]["sections"]
        self.assertTrue(all(not scan["strongest"] for scan in sections["scans"]))
        self.assertEqual(sections["undivided"]["resolved_share"], 1)

    def test_unknown_in_both_scenarios_cannot_establish_stability(self):
        self.prepare("abc")
        self.binary("???")
        self.chain()
        result = self.result(WALK, hypothesis("reverse", "cba"))
        stability = result["summary"]["stability"]
        self.assertEqual(stability["invariant"], [])
        self.assertIn(["open", "run_lengths"], stability["uncertain"])
        self.assertIn(["transitions"], stability["uncertain"])

    def test_assumption_cannot_supply_bridge_or_erase_gap_from_record(self):
        self.prepare("abc")
        self.binary("1?0")
        self.binary("011", "split")
        self.chain()
        overlap = first_span(self.result(WALK))["overlaps"][0]
        self.assertEqual(overlap["unresolved_intersection"], [2])
        self.assertEqual(overlap["union"], [1, 2, 3])
        assumed = self.result(hypothesis("trial", "abc", assignments={"open": {"b": "present"}}))
        overlap = first_span(assumed)["overlaps"][0]
        self.assertEqual(overlap["intersection"], [2])
        self.assertEqual(overlap["bridge_candidates"], [])
        self.assertEqual(overlap["shared_view_or_state"], [])
        self.assertIn("b", assumed["unresolved"])
        self.assertTrue(assumed["summary"]["measures"]["open"]["cases"]["b"]["members"][0]["missing"])

    def test_nonhuman_adjudication_does_not_resolve_positives(self):
        self.prepare("ab")
        self.binary("11", origin="machine")
        self.chain()
        result = self.result()
        self.assertEqual(result["support"], [])
        self.assertEqual(result["unresolved"], ["a", "b"])
        measure = result["summary"]["measures"]["open"]
        self.assertEqual(measure["gaps"]["nonhuman_adjudication"], 4)
        data = first_span(result)["features"]["open"]
        self.assertIsNone(data["counts"]["resolved_share"])
        self.assertEqual(data["runs"], [])

    def test_disputed_target_is_not_appearance_prevalence(self):
        self.prepare("ab")
        self.chain()
        self.adjudicate("a", "toe_exposure", "present")
        evidence.intake(self.c, dict(event=dict(event_id="E"), targets=[
            dict(target_id="t", appearance_id="a", region="toe", side="left", feature="toe_exposure",
                 unit="side", eligibility="unknown", basis="Synthetic", requirement="Inspect toe")]))
        self.measure("open", "toe_exposure", [dict(target_id="t", entity_id="shoe-a")], unit="target",
                     scenarios={"out": {"t": False}, "in": {"t": True}}, selected="out")
        result = self.result()
        measure = result["summary"]["measures"]["open"]
        self.assertEqual(measure["assignment"], {"t": False})
        self.assertEqual(measure["alternatives"], ["in", "out"])
        self.assertEqual(measure["exclusions"], {"scenario": 1})
        self.assertEqual(measure["coverage"]["eligible"], 0)
        self.assertIsNone(measure["coverage"]["minimum"])
        self.assertEqual(first_span(result)["features"], {})
        self.assertEqual(result["support"], [])
        self.assertTrue(measure["withheld_reason"])

    def test_validation_of_setting_types(self):
        self.prepare("ab")
        self.binary("10")
        data = self.data()
        for field, value in [("lags", [True]), ("windows", [0]), ("intervals", [[2, 1]]),
                             ("windows", [1.5]), ("threshold", 0.1), ("lags", []),
                             ("intervals", [[1, float("inf")]])]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                sequence.analyze(data, dict(questions=["open"], scenarios=[WALK], **{field: value}))


class Quantities(Fixture):
    spec = {"hem": dict(unit="px", dimension="below", comparability="Matched endpoints and scale",
                        precision="Recorded to one pixel")}

    def test_numeric_direction_plateaus_and_reversal_without_prevalence(self):
        self.prepare()
        self.numeric(["5 px below", "4 px below", "4 px below", "6 px below", "7 px below"])
        self.chain()
        withheld = self.result()
        self.assertEqual(first_span(withheld)["features"], {})
        self.assertEqual(withheld["support"], [])
        result = self.result(questions=[], progressions=self.spec)
        info = result["summary"]["measures"]["hem"]
        self.assertTrue(info["prevalence_withheld"])
        self.assertIsNone(info["coverage"]["minimum"])
        span = first_span(result)
        self.assertEqual(span["features"], {})
        direction = span["progressions"]["hem"]
        self.assertEqual(direction["direction"], "mixed")
        self.assertEqual(direction["plateaus"], [[2, 3]])
        self.assertEqual(direction["reversals"], [[3, 4]])
        self.assertEqual(direction["values"], ["5", "4", "4", "6", "7"])

    def test_missing_or_incomparable_intermediate_stops_direction(self):
        self.prepare("abc")
        self.numeric(["5 px below", "6 cm below", "7 px below"])
        self.chain()
        result = self.result(questions=[], progressions=self.spec)
        self.assertEqual(result["unresolved"], ["b"])
        direction = first_span(result)["progressions"]["hem"]
        self.assertIsNone(direction["direction"])
        self.assertEqual(direction["values"], ["5", None, "7"])
        self.assertTrue(all(s["direction"] is None for s in direction["steps"]))

    def test_two_endpoints_only_establish_difference(self):
        self.prepare("ab")
        self.numeric(["1 px below", "2 px below"])
        self.chain()
        result = self.result(questions=[], progressions=self.spec)
        direction = first_span(result)["progressions"]["hem"]
        self.assertIsNone(direction["direction"])
        self.assertEqual(direction["steps"][0]["direction"], "increase")

    def test_resumption_after_plateau_and_order_sensitivity(self):
        self.prepare("abcd")
        self.numeric(["1 px below", "3 px below", "3 px below", "4 px below"])
        self.chain()
        result = self.result(WALK, hypothesis("reverse", "dcba"), questions=[], progressions=self.spec)
        p = first_span(result)["progressions"]["hem"]
        self.assertEqual(p["direction"], "increase")
        self.assertEqual(p["resumptions"][0]["interruption"]["direction"], "plateau")
        self.assertEqual(p["resumptions"][0]["resumed_at"], 3)
        self.assertIn(["progression"], result["summary"]["stability"]["changed"])
