"""Synthetic D38/D40/D42 checks. No photographs, files, providers or database."""

from copy import deepcopy
import json
import unittest

from runway_core import gallery
from runway_core.gallery import evaluation, families
from runway_core.gallery.inputs import normalize, normalize_plan
from runway_core.photo import quality
from runway_core.visual.adapters import digest


def packet_for(*groups):
    features = ["arc", "fleck"]
    packet = dict(version=1, features=features,
                  definitions={"arc": "Curved outline", "fleck": "Small mark"}, galleries=[])
    for group_index, group in enumerate(groups):
        name = "set" + str(group_index)
        rows = []
        for n, codes in enumerate(group, 1):
            rows.append(dict(number=n, sha256=digest([name, n]), source=name + "-" + str(n),
                             lower="other", tests=dict(zip(features, codes)), conflicts=[], regions={}))
        packet["galleries"].append(dict(id=name, rows=rows))
    return packet


def inputs(packet, **choices):
    data, _ = normalize(packet)
    plan = normalize_plan(dict(pairs=[["arc", "fleck"]], **choices), data)
    context = dict(plan=plan, notes={}, metadata={},
                   baseline=dict(evaluation=evaluation.analyze(data, plan),
                                 families=families.analyze(data, plan)))
    stages = {"components": dict(components=[], relations=[]),
              "extraction": dict(proposals={"arc": "0"}),
              "regions": dict(regions={}), "views": dict(alternatives={})}
    for stage, template in stages.items():
        context[stage] = dict(rows=[dict(deepcopy(template), gallery=g["id"], number=r["number"],
                                         sha256=r["sha256"])
                                    for g in packet["galleries"] for r in g["rows"]])
    return context


def reference(packet, context):
    return dict(synthetic=True, quality_sha256=quality.analyze(packet, context)["sha256"],
                rows=[dict(gallery=g["id"], number=r["number"], sha256=r["sha256"],
                           tests=dict(r["tests"]))
                      for g in packet["galleries"] for r in g["rows"]])


class QueueTests(unittest.TestCase):
    def test_real_gallery_interface_deterministic_detached_json(self):
        packet = packet_for(["11", "x?"], ["0u", "u1"])
        context = inputs(packet)
        context["baseline"] = gallery.analyze(packet, context["plan"])["results"]
        context["components"]["rows"].reverse()
        context["matches"] = {"ignored": True}
        before = deepcopy((packet, context))
        audit = quality.analyze(packet, context)
        self.assertEqual(before, (packet, context))
        self.assertEqual(quality.analyze(packet, context), json.loads(json.dumps(audit, allow_nan=False)))
        self.assertEqual(audit["sha256"], digest({k: v for k, v in audit.items() if k != "sha256"}))
        self.assertEqual([(r["gallery"], r["number"]) for r in audit["rows"]],
                         [("set0", 1), ("set0", 2), ("set1", 1), ("set1", 2)])
        self.assertEqual(audit["counts"]["claims"], 8)
        audit["definitions"]["arc"] = "changed"
        audit["exposure"]["galleries"][0]["exposed"].clear()
        self.assertEqual(before, (packet, context))

    def test_unknown_reasons_dispute_and_decisive_negative(self):
        packet = packet_for(["u0", "x1", "?1", "11", "01", "uu"])
        packet["galleries"][0]["rows"][3]["conflicts"] = ["arc"]
        audit = quality.analyze(packet, inputs(packet))
        self.assertEqual(audit["counts"]["raw"], {"1": 5, "0": 2, "?": 1, "x": 1, "u": 3})
        self.assertEqual(audit["counts"]["unresolved"], 6)
        rows = audit["rows"]
        self.assertEqual([r["claims"]["arc"]["still"] for r in rows], list("ux??0u"))
        self.assertEqual(rows[3]["claims"]["arc"]["raw"], "1")
        self.assertEqual(rows[3]["claims"]["arc"]["issues"], ["disputed"])
        batches = {b["issue"]: b["positions"] for b in audit["queue"] if b["feature"] == "arc"}
        self.assertEqual(batches, dict(unexamined=[1, 6], insufficient=[2], uncertain=[3],
                                       disputed=[4], negative_audit=[5]))
        pair = audit["coverage"][0]["pairs"][0]
        self.assertEqual(pair["examined_all"], 4)
        self.assertEqual(pair["raw"]["count_bounds"], [1, 4])
        self.assertEqual(pair["still"]["count_bounds"], [0, 4])
        self.assertEqual(pair["still"]["positions"]["0"], [1, 5])
        self.assertEqual(pair["still"]["positions"]["?"], [2, 3, 4, 6])

    def test_alternative_is_separate_and_never_fills_a_blank(self):
        packet = packet_for(["11", "u1", "0?", "x1"])
        packet["galleries"][0]["rows"][2]["conflicts"] = ["arc"]
        context = inputs(packet)
        for row, code in zip(context["views"]["rows"], "0101"):
            row["alternatives"]["arc"] = code
        audit = quality.analyze(packet, context)
        traces = [r["claims"]["arc"] for r in audit["rows"]]
        self.assertEqual([c["alternative"] for c in traces], list("0101"))
        self.assertEqual([c["still"] for c in traces], list("1u?x"))
        self.assertEqual(audit["counts"]["issues"]["different_view_reading"], 3)
        self.assertEqual(audit["coverage"][0]["pairs"][0]["sensitivity"]["count_bounds"], [0, 4])
        self.assertEqual(audit["coverage"][0]["features"][0]["still"]["count_bounds"], [1, 4])
        self.assertIsNone(audit["evaluation"]["measured_errors"])

    def test_proxy_names_do_not_supply_or_contradict_semantic_answers(self):
        packet = packet_for(["11", "uu"])
        context = inputs(packet)
        first = quality.analyze(packet, context)
        context["extraction"]["definitions"] = {"arc": "Photographic measure", "noise": "Texture"}
        context["extraction"]["rows"][0]["proposals"] = {"arc": "1", "noise": "x"}
        context["extraction"]["rows"][1]["proposals"] = {}
        second = quality.analyze(packet, context)
        self.assertEqual([r["claims"] for r in first["rows"]], [r["claims"] for r in second["rows"]])
        self.assertEqual(second["coverage"][0]["proxies"]["noise"], {"codes": {"x": 1}, "missing": 1})
        self.assertIn("proxy_gap", second["rows"][1]["issues"])
        self.assertIn("proxy_abstention", second["rows"][0]["issues"])
        self.assertNotEqual(first["sha256"], second["sha256"])

    def test_withheld_negative_is_not_an_alternative(self):
        packet = packet_for(["u1"])
        context = inputs(packet)
        answer = dict(record=1, code="0", withheld=["incomplete_negative"])
        context["views"]["rows"][0]["readings"] = dict(arc=dict(answers=[answer]))
        audit = quality.analyze(packet, context)
        claim = audit["rows"][0]["claims"]["arc"]
        self.assertIsNone(claim["alternative"])
        self.assertEqual(claim["view_answers"], [answer])
        self.assertEqual(claim["issues"], ["unexamined", "withheld_answer"])
        self.assertEqual(claim["still"], "u")

    def test_localization_component_relation_and_duplicate_gaps(self):
        packet = packet_for(["11", "01"])
        packet["galleries"][0]["rows"][0]["regions"] = {"arc": ["whole"], "fleck": ["foot"]}
        context = inputs(packet)
        a, b = context["components"]["rows"]
        part = dict(kind="visible panel", cue="distinct outline", features=["arc"], regions=["hip"])
        a["components"] = [part, deepcopy(part)]
        a["relations"] = [dict(features=["fleck"])]
        b["components"] = [dict(part, features=["arc", "unplanned"], cue="")]
        context["regions"]["rows"][0]["regions"] = {"fleck": ["hip"]}
        context["regions"]["rows"][1]["regions"] = {"fleck": ["unspecified"]}
        audit = quality.analyze(packet, context)
        first, second = audit["rows"]
        self.assertEqual(first["possible_duplicate_indices"], [[1, 2]])
        self.assertEqual(first["claims"]["arc"]["component_indices"], [1, 2])
        self.assertEqual(first["claims"]["arc"]["issues"], ["no_region"])
        self.assertEqual(first["claims"]["fleck"]["issues"], ["location_difference"])
        self.assertEqual(first["claims"]["fleck"]["relation_indices"], [1])
        self.assertIn("unresolved_link", second["claims"]["arc"]["issues"])
        self.assertEqual(second["claims"]["fleck"]["issues"], ["no_component", "no_region"])
        self.assertEqual(second["outside_questions"], ["unplanned"])
        self.assertEqual(second["component_gaps"], [1])
        self.assertEqual(audit["coverage"][0]["features"][0]["still"]["count_bounds"], [1, 1])
        self.assertEqual(audit["coverage"][0]["features"][1]["visible_links"],
                         dict(positives=2, component_or_relation=1, located=1, both=1))

    def test_exposure_closure_preserves_unexamined_and_singletons(self):
        packet = packet_for(["uu"] * 4, ["uu"] * 3)
        packet["galleries"][1]["rows"][0]["source"] = "set0-3"
        context = inputs(packet, families={"one": {"set0": [[1, 2]]}, "two": {"set0": [[2, 3]]}})
        for i in [4, 5]:
            context["views"]["rows"][i]["records"] = [dict(group=7, withheld=["uncertain"])]
        result = quality.analyze(packet, context)
        exposure = result["exposure"]
        self.assertEqual(exposure["independent_eligible"], 0)
        self.assertEqual(exposure["holdout"], [])
        self.assertEqual(exposure["galleries"][0]["scenario_blocks"], [[1, 2, 3]])
        self.assertEqual(exposure["potential_leakage_groups"],
                         [{"set0": [1, 2, 3], "set1": [1, 2]}, {"set0": [4]}, {"set1": [3]}])
        self.assertIn("family_challenge", result["rows"][0]["issues"])
        self.assertIn("reused_source", result["rows"][4]["issues"])
        self.assertIn("withheld_view", result["rows"][5]["issues"])
        self.assertEqual(result["counts"]["issues"]["unexamined"], 14)
        self.assertFalse(result["evaluation"]["independent_evaluation_run"])

    def test_screened_pairs_are_only_possible_leakage(self):
        packet = packet_for(["11", "00", "11"])
        result = quality.analyze(packet, inputs(packet))
        exposure = result["exposure"]
        self.assertEqual(exposure["galleries"][0]["scenario_blocks"], [])
        self.assertEqual(exposure["potential_leakage_groups"], [{"set0": [1, 3]}, {"set0": [2]}])


class EvidenceTests(unittest.TestCase):
    def test_reject_missing_extra_duplicate_or_misidentified_stream_positions(self):
        packet = packet_for(["01", "10"])
        for stage in ["components", "views", "regions", "extraction"]:
            for field, bad in [("gallery", "other"), ("number", True), ("sha256", digest("bad"))]:
                context = inputs(packet)
                context[stage]["rows"][0][field] = bad
                with self.subTest(stage=stage, field=field), self.assertRaises(ValueError):
                    quality.analyze(packet, context)
            for change in ("missing", "duplicate", "extra"):
                context = inputs(packet)
                rows = context[stage]["rows"]
                if change == "missing":
                    rows.pop()
                else:
                    rows.append(dict(rows[0], number=1 if change == "duplicate" else 3))
                with self.subTest(stage=stage, change=change), self.assertRaises(ValueError):
                    quality.analyze(packet, context)

    def test_reject_stale_packet_plan_and_stage_states(self):
        packet = packet_for(["01", "10"])
        context = inputs(packet)
        for field, value in [("source", "other"), ("tests", {"arc": "1", "fleck": "0"}),
                             ("sha256", digest("different")), ("conflicts", ["arc"])]:
            changed = deepcopy(packet)
            changed["galleries"][0]["rows"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                quality.analyze(changed, context)
        changed = deepcopy(packet)
        changed["definitions"]["arc"] = "Changed boundary"
        with self.assertRaises(ValueError):
            quality.analyze(changed, context)
        for edit in [lambda c: c["plan"]["pairs"].clear(),
                     lambda c: c["baseline"]["families"]["galleries"].clear(),
                     lambda c: c["views"].update(definitions_sha256=digest("different")),
                     lambda c: c["regions"]["rows"][0].update(tests={}),
                     lambda c: c["views"]["rows"][0].update(original={}),
                     lambda c: c["views"]["rows"][0].update(alternatives={"arc": 1}),
                     lambda c: c["components"]["rows"][0].update(components=[{}]),
                     lambda c: c["extraction"]["rows"][0].update(proposals={"p": None})]:
            changed = deepcopy(context)
            edit(changed)
            with self.assertRaises(ValueError):
                quality.analyze(packet, changed)

    def test_original_domain_history_source_and_definition_checks(self):
        packet = packet_for(["11"])
        r = packet["galleries"][0]["rows"][0]
        r["conflicts"] = ["arc"]
        identity = dict(gallery="set0", number=1, sha256=r["sha256"])
        context = inputs(packet)
        context["metadata"] = dict(integrated=dict(questions=dict(garments=["arc", "fleck"],
                                                                   evidence=["extra"])),
                                   garments=dict(definitions=dict(packet["definitions"])))
        notes = context["notes"][r["sha256"]] = dict(
            integrated=dict(identity, capture_id=r["source"], tests=dict(r["tests"], extra="0"),
                            conflicts={"arc": "difference"}, previous={"arc": "x"}),
            garments=dict(identity, tests=dict(r["tests"])),
            evidence=dict(identity, capture_id=r["source"], tests={"extra": "0"}))
        audit = quality.analyze(packet, context)
        self.assertEqual(audit["rows"][0]["claims"]["arc"]["prior"], {"previous": "x"})
        self.assertEqual(audit["counts"]["claims"], 2)
        notes["evidence"]["capture_id"] = "wrong"
        with self.assertRaises(ValueError):
            quality.analyze(packet, context)
        notes["evidence"]["capture_id"] = r["source"]
        context["metadata"]["garments"]["definitions"]["fleck"] = "another question"
        with self.assertRaises(ValueError):
            quality.analyze(packet, context)


class OmissionTests(unittest.TestCase):
    def test_same_positive_total_different_positions(self):
        packet = packet_for(["10", "01"])
        context = inputs(packet)
        ref = reference(packet, context)
        ref["rows"][0]["tests"]["arc"] = "0"
        ref["rows"][1]["tests"]["arc"] = "1"
        a = quality.rehearse(packet, context, ref)["galleries"][0]["features"][0]
        self.assertEqual(a["outcomes"]["false_positive"], [1])
        self.assertEqual(a["outcomes"]["contradicted_negative"], [2])
        self.assertEqual(a["recall"], 0)
        self.assertEqual(a["precision"], 0)

    def test_recall_counts_missed_withheld_and_unexamined(self):
        packet = packet_for(["11", "10", "00", "00", "u0", "x0", "?0", "10"])
        packet["galleries"][0]["rows"][-1]["conflicts"] = ["arc"]
        context = inputs(packet)
        ref = reference(packet, context)
        for r, code in zip(ref["rows"], "10101111"):
            r["tests"]["arc"] = code
        report = quality.rehearse(packet, context, ref)
        self.assertEqual(report["status"], "synthetic_rehearsal")
        arc = report["galleries"][0]["features"][0]
        self.assertEqual(arc["known_positive_misses"], 5)
        self.assertEqual(arc["recall"], 1/6)
        self.assertEqual(arc["precision"], .5)
        self.assertEqual(arc["false_absence"], .5)
        self.assertEqual(arc["outcomes"]["false_positive"], [2])
        self.assertEqual(arc["outcomes"]["contradicted_negative"], [3])
        self.assertEqual(arc["outcomes"]["unexamined_positive"], [5])
        self.assertEqual(arc["outcomes"]["withheld_positive"], [6, 7, 8])

    def test_missing_and_unresolved_references_remain_distinct(self):
        packet = packet_for(["01", "01", "11", "11", "11"])
        context = inputs(packet)
        ref = reference(packet, context)
        ref["rows"][0]["tests"]["arc"] = "1"
        del ref["rows"][1]["tests"]["arc"]
        ref["rows"][2]["conflicts"] = ["arc"]
        ref["rows"][3]["tests"]["arc"] = "u"
        ref["rows"].pop()
        a, b = quality.rehearse(packet, context, ref)["galleries"][0]["features"]
        self.assertEqual(a["positions"], 5)
        self.assertEqual(a["known_positive_misses"], 1)
        self.assertEqual(a["outcomes"]["missing_reference_row"], [5])
        self.assertEqual(a["outcomes"]["missing_reference_cell"], [2])
        self.assertEqual(a["outcomes"]["unresolved_reference"], [3, 4])
        self.assertEqual(b["reference_resolved"], 4)
        for feature in (a, b):
            for metric in ("precision", "recall", "false_absence"):
                self.assertIsNone(feature[metric])

    def test_empty_denominators_and_misbound_references(self):
        packet = packet_for(["00"])
        context = inputs(packet)
        ref = reference(packet, context)
        a = quality.rehearse(packet, context, ref)["galleries"][0]["features"][0]
        self.assertIsNone(a["precision"])
        self.assertIsNone(a["recall"])
        self.assertEqual(a["false_absence"], 0)
        row = ref["rows"][0]
        for bad in [dict(ref, synthetic=1), dict(ref, rows=[row, row]),
                    dict(ref, rows=[dict(row, sha256=digest("elsewhere"))]),
                    dict(ref, rows=[dict(row, tests={"unknown": "1"})]),
                    dict(ref, rows=[dict(row, number=True)]), dict(ref, reviewed=True)]:
            with self.assertRaises(ValueError):
                quality.rehearse(packet, context, bad)
        context["views"]["rows"][0]["alternatives"]["arc"] = "0"
        with self.assertRaises(ValueError):
            quality.rehearse(packet, context, ref)
