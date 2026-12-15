"""D178 rehearsal, wholly synthetic. See PhaseSix for a concrete replay projection."""

from copy import deepcopy
import json
import unittest

from runway_core import synthesis
from runway_core.evaluation import comparison
from tests import test_phase6g_synthesis as phase6

ROSTER = [str(i) for i in range(1, 13)]
Q = dict(definition="synthetic foreground/v1", unit="appearance")


def plan(*levels, **settings):
    scope = dict(Q, levels=list(levels), **settings)
    if set(levels).intersection(("positions", "boundaries")):
        scope.update(order=ROSTER)
    return dict(event_id="E", roster=ROSTER, method="v1", matching="exact_ids", scopes={"q": scope})


def record(source, complete=None, **evidence):
    scope = dict(Q, trace={"source": source}, complete=list(evidence) if complete is None else complete,
                 **evidence)
    if evidence.keys() & {"positions", "boundaries"}:
        scope["order"] = ROSTER
    return dict(event_id="E", roster=ROSTER, method="v1", scopes={"q": scope})


def result(out, key, pair="frozen_vs_independent"):
    return out["comparisons"][pair]["q"][key]["result"]


def statuses(indices):
    return ["present" if n in indices else "absent" for n in range(1, 13)]


def count(p, n=12, u=0):
    return dict(present=p, eligible=n, unresolved=u)


def claim(key, **values):
    return dict(dict(key=key, status="supported", scope="observed", claim_type="description",
                     wording="This appears in the selected fronts.", support=["1"],
                     qualifiers=["frontal"], counterexamples=[], material=[]), **values)


class Comparison(unittest.TestCase):
    def test_d178_identical_totals_lost_closing_run_and_separate_replay(self):
        p = plan("counts", "positions", "observations")
        def version(source, indices, total):
            states = statuses(indices)
            return record(source, observations=dict(zip(ROSTER, states)),
                          positions=states, counts=count(total))
        f = version("proposals", {2, 8, 10, 12}, 4)
        a = version("replay", {2, 10, 11, 12}, 3)  # separate arithmetic mistake
        r = version("worksheet", {2, 10, 11, 12}, 4)
        r["method"] = "worksheet-v1"
        args = (f, a, r, p)
        old = deepcopy(args)
        out = comparison.compare(*args)
        self.assertEqual(args, old)
        self.assertEqual(out, json.loads(json.dumps(out, allow_nan=False)))
        self.assertEqual(out, comparison.compare(*old))
        self.assertEqual((out["event_id"], out["status"], out["independence"]),
                         ("E", "rehearsal", "unverified"))
        self.assertTrue(all(isinstance(v, str) for v in out["limitations"]))
        self.assertEqual(result(out, "observations")["outcomes"]["false_absence"], ["11"])
        self.assertEqual(result(out, "observations")["outcomes"]["false_positive"], ["8"])
        self.assertEqual(result(out, "counts")["delta"], count(0, 0))
        self.assertEqual(result(out, "counts", "frozen_vs_adjudicated")["delta"]["present"], 1)
        self.assertEqual(result(out, "counts", "adjudicated_vs_independent")["delta"]["present"], -1)
        self.assertEqual(out["coverage"]["adjudicated"]["q"]["checks"]["observations"]
                         ["reported_minus_readings"]["present"], -1)
        seq = result(out, "positions")
        self.assertEqual((seq["missed"], seq["extra"]), ([11], [8]))
        self.assertTrue(seq["closing_run_lost"])
        self.assertEqual(seq["lost_runs"][0]["appearances"], ["10", "11", "12"])
        self.assertFalse(result(out, "positions", "adjudicated_vs_independent")["closing_run_lost"])
        f["scopes"]["q"]["counts"]["present"] = 0
        self.assertEqual(out["trace"]["frozen"]["scopes"]["q"]["counts"]["present"], 4)

    def test_unexamined_gap_withholds_run_and_return(self):
        p = plan("positions")
        states = statuses([10, 12])
        states[10] = "not_examined"
        f = record("prediction", positions=states)
        a = record("worksheet", positions=statuses([10, 11, 12]))
        checks = result(comparison.compare(f, a, a, p), "positions")
        self.assertEqual(checks["candidate"]["returns"], [])
        self.assertEqual(checks["unresolved"], [11])
        self.assertIsNone(checks["closing_run_lost"])
        self.assertEqual(len(checks["unconfirmed_runs"]), 1)

    def test_incomplete_and_absent_reference(self):
        p = plan("observations", "counts", "claims")
        f = record("f", observations={"1": "present", "2": "absent"}, claims={"p": claim("p")})
        r = record("r", complete=[], observations={"1": "present"},
                   claims={"a": claim("p"), "b": claim("new")})
        out = comparison.compare(f, f, r, p)
        self.assertEqual(result(out, "observations")["outcomes"]["no_reference"], ["2"])
        self.assertIsNone(result(out, "observations")["recall"])
        self.assertIsNone(result(out, "claims")["key_recall"])
        self.assertEqual(result(out, "claims")["missed"], ["new"])
        self.assertIsNone(result(out, "counts"))
        self.assertEqual(out["coverage"]["independent"]["q"]["partial"], ["observations", "claims"])
        out = comparison.compare(f, f, None, p)
        self.assertIsNone(result(out, "claims"))
        self.assertIsNone(out["trace"]["independent"])
        self.assertEqual(out["coverage"]["independent"]["q"]["missing"], p["scopes"]["q"]["levels"])

    def test_reference_roster_gaps_override_supplied_coverage(self):
        p = plan("observations", population=["1", "2"])
        f = record("f", observations={"1": "present"})
        r = record("r", observations={"1": "present"})
        out = comparison.compare(f, f, r, p)
        self.assertIsNone(result(out, "observations")["recall"])
        self.assertEqual(out["coverage"]["independent"]["q"]["checks"]["observations"]["unlisted"], ["2"])
        r["scopes"]["q"]["observations"]["2"] = "present"
        full = result(comparison.compare(f, f, r, p), "observations")
        self.assertEqual(full["recall"], 1/2)
        self.assertEqual(full["outcomes"]["missed_positive"], ["2"])

    def test_relationship_direction_omission_and_unknown_values(self):
        def present(value):
            return dict(status="present", value=value)
        p = plan("relationships")
        f = record("f", relationships={"s": present(["B", "A"]), "z": "not_observable",
                   "k": present(True), "x": "absent", "m": present(None), "y": "present"})
        a = record("a", relationships={"s": present(["A", "B"]), "z": "present",
                   "k": present(1), "x": "present", "m": present("dry"), "u": "present",
                   "y": "conflicting"})
        scores = result(comparison.compare(f, a, a, p), "relationships")
        self.assertEqual(scores["outcomes"], dict(different_value=["k", "s"], missed_positive=["u"],
                         false_absence=["x"], withheld_positive=["z"], unresolved_value=["m"],
                         unresolved_reference=["y"]))
        self.assertIsNone(scores["precision"])
        # Explicit accepted and rejected pairs, plus one silent omission.
        f = record("f", relationships={"ab": "present", "bc": "present"})
        a = record("r", relationships={"ab": "present", "bc": "absent", "cd": "present"})
        scores = result(comparison.compare(f, a, a, p), "relationships")
        self.assertEqual(scores["omitted_ids"], ["cd"])
        self.assertEqual((scores["precision"], scores["recall"]), (1/2, 1/2))

    def test_denominators_bounds_and_zero(self):
        p = plan("counts")
        f = record("f", counts=count(3, 6))
        r = record("r", counts=count(3, 12))
        a = record("a", counts=count(3, 6, 1))
        out = comparison.compare(f, a, r, p)
        self.assertEqual(result(out, "counts")["delta"]["eligible"], -6)
        self.assertEqual(result(out, "counts")["percentage_points"], 25)
        uncertain = result(out, "counts", "adjudicated_vs_independent")
        self.assertIsNone(uncertain["percentage_points"])
        self.assertEqual(uncertain["percentage_point_bounds"], [25, 125/3])
        empty = record("empty", counts=count(0, 0))
        delta = result(comparison.compare(f, f, empty, p), "counts")
        self.assertIsNone(delta["percentage_point_bounds"])
        self.assertIsNone(delta["reference"]["minimum"])

    def test_exact_supported_interval_and_predeclared_tolerance(self):
        f = record("f", boundaries=[2, 3, 7, 9])
        r = record("r", boundaries=[3, 4, [6, 8], 11])
        p = plan("boundaries", boundary_tolerance=1)
        out = result(comparison.compare(f, f, r, p), "boundaries")
        self.assertEqual(len(out["exact"]["matches"]), 1)
        self.assertEqual(out["nonpoint_counts"], [0, 1])
        self.assertEqual(len(out["supported_intervals"]["matches"]), 2)
        # A greedy exact-first match (3,3) would prevent (2,3), (3,4).
        relaxed = out["relaxed"]
        self.assertEqual([m["displacement"] for m in relaxed["matches"]], [-1, -1, 0])
        self.assertEqual((relaxed["missed"], relaxed["extra"]), ([[11, 11]], [[9, 9]]))
        r = record("r", boundaries=[2])
        out = result(comparison.compare(f, f, r, p), "boundaries")
        self.assertEqual(len(out["relaxed"]["matches"]), 1)
        self.assertEqual(out["relaxed"]["matches"][0]["displacement"], 0)
        self.assertIsNone(result(comparison.compare(f, f, r, plan("boundaries")), "boundaries")["relaxed"])

    def test_splits_merges_shared_members_and_unresolved(self):
        p = plan("groups")
        f = record("f", groups={"a": ["1"], "b": ["2", "3"], "c": ["3", "4"]})
        r = record("r", groups={"a": ["1", "2"], "b": ["3"], "c": ["3", "4"]})
        data = result(comparison.compare(f, f, r, p), "groups")
        self.assertEqual(data["splits"]["a"]["separated_pairs"], [["1", "2"]])
        self.assertEqual(data["merges"]["b"]["separated_pairs"], [["2", "3"]])
        self.assertNotIn("c", data["splits"])
        self.assertEqual(data["candidate"]["overlap"], {"3": ["b", "c"]})
        self.assertEqual(data["membership_changes"]["a"]["missing"], ["2"])
        r["scopes"]["q"]["groups"]["d"] = None
        self.assertIsNone(result(comparison.compare(f, f, r, p), "groups")["merges"])

    def test_selections_duplicates_exception_and_unsupported_scope(self):
        p = plan("claims", "rankings", cutoffs=[1, 2])
        f = record("f", claims={"p": claim("grid", wording="Across the entire industry.",
                       scope="industry", qualifiers=[]), "dup": claim("grid", duplicate_of="p"),
                       "q": claim("rare"), "z": claim("cause", claim_type="causal")},
                   rankings={"synthesis": [["p", "dup"], ["q"]], "investigation": [["p"], ["q"]]})
        r = record("r", claims={"a": claim("grid", scope="selected", counterexamples=["7"], material=["7"]),
                       "b": claim("rare"), "d": claim("closing", counterexamples=["8"], material=["8"]),
                       "c": claim("cause", status="unsupported")},
                   rankings={"synthesis": [["b"], ["a"], ["d"]], "investigation": [["b"], ["a"]]})
        out = comparison.compare(f, f, r, p)
        c = result(out, "claims")
        self.assertEqual(c["candidate"]["duplicates"], {"grid": ["dup", "p"]})
        self.assertEqual(c["candidate"]["flags"]["p"], ["unsupported_generalization"])
        self.assertEqual(c["candidate"]["flags"]["z"], ["unsupported_explanation_or_inference"])
        self.assertEqual(c["explicitly_unsupported"], ["cause"])
        self.assertEqual(c["missed"], ["closing"])
        self.assertEqual(c["key_recall"], 2/3)  # correspondence only
        self.assertEqual(c["omitted_material"], {"grid": ["7"], "closing": ["8"]})
        self.assertEqual(c["matches"]["grid"]["omitted"]["qualifiers"], ["frontal"])
        self.assertTrue(c["matches"]["grid"]["wording_changed"])
        ranks = result(out, "rankings")
        self.assertEqual(ranks["investigation"]["tier_delta"], {"grid": -1, "rare": 1})
        self.assertEqual(ranks["synthesis"]["candidate"]["duplicates"], ["grid"])
        first, second = ranks["synthesis"]["cutoffs"]
        self.assertTrue(first["candidate"]["splits_tie"])
        self.assertEqual(second["supported_reference_keys"], ["grid"])
        self.assertEqual(second["missed"], ["rare"])

    def test_no_prose_matching_or_arbitrary_tie_break(self):
        f = record("f", claims={"x": claim("k"), "y": claim("k"), "z": claim(None)})
        r = record("r", claims={"x": claim("k"), "z": claim("other"), "u": claim("u", status="unresolved")})
        data = result(comparison.compare(f, f, r, plan("claims")), "claims")
        self.assertEqual(data["matches"], {})
        self.assertEqual(data["unresolved_reference"], ["u"])
        self.assertEqual(data["candidate"]["ambiguous"], ["k"])
        self.assertEqual(data["candidate"]["unlinked"], ["z"])
        self.assertIsNone(data["key_recall"])

    def test_reject_incompatible_or_malformed_inputs(self):
        p = plan("positions", "counts", "boundaries")
        f = record("f", counts=count(1), positions=statuses([1]), boundaries=[2])
        for data in (dict(event_id="other"), dict(method="v2"), dict(roster=ROSTER[:-1]),
                     dict(roster=ROSTER + ["1"])):
            with self.subTest(data=data), self.assertRaises(ValueError):
                comparison.compare(f, dict(f, **data), f, p)
        for data in (dict(unit="item"), dict(order=ROSTER[::-1]), dict(definition="other"),
                     dict(trace={}), dict(positions=["present"]), dict(counts=count(True)),
                     dict(counts=count(4, 2)), dict(boundaries=[0]), dict(boundaries=[12]),
                     dict(boundaries=[2, 2]), dict(boundaries=[[1, 4], 3]), dict(extra=float("nan"))):
            wrong = deepcopy(f)
            wrong["scopes"]["q"].update(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                comparison.compare(f, f, wrong, p)
        for bad in (dict(p, matching="similar wording"), plan("boundaries", boundary_tolerance=True),
                    plan("boundaries", boundary_tolerance=-1), plan("rankings")):
            with self.assertRaises(ValueError):
                comparison.compare(f, f, f, bad)


class PhaseSix(phase6.Fixture):
    pin = phase6.Synthesis.pin

    def test_projection_from_synthesis_verify(self):
        """Adapt a current Phase 6 result immediately. Never fabricate a reference from its cases."""
        data, row = phase6.Synthesis.sample(self)
        spec = dict(results=[row], challenges={row["id"]: phase6.notes(nearest_counterexample="b")})
        changes = self.c.total_changes
        draft = synthesis.verify(self.c, data, spec)
        finding, = draft["results"]
        self.assertEqual(finding["status"], "bounded_draft")
        profile = draft["profiles"]["toe"]
        self.assertFalse(profile["withheld_reason"])
        question = draft["context"]["questions"]["toe"]
        report = question["payload"]["reports"][profile["scenario"]]
        exception, = draft["sections"]["exceptions"]
        self.assertEqual(exception["finding_id"], finding["id"])
        definition = dict(unit=profile["unit"], definition="toe_exposure/left/fixed")
        levels = ["observations", "counts", "claims", "rankings"]
        protocol = dict(event_id="E", roster=["a", "b"], method=draft["method"], matching="exact_ids",
                        scopes={"toe": dict(definition, levels=levels, cutoffs=[1])})
        scope = dict(definition, complete=levels,
                     trace=dict(source=draft["revision"], pin=profile["pin"], scenario=profile["scenario"],
                                result=finding["source_id"], priorities=draft["priorities"]),
                     observations={m["unit_id"]: m["status"] for m in report["members"]},
                     counts={k: profile["counts"][k] for k in ("present", "eligible", "unresolved")},
                     claims={finding["id"]: claim("left-opening", status="proposed",
                             wording=finding["draft"]["statement"], support=finding["support"],
                             counterexamples=exception["appearance_ids"], qualifiers=["left"])},
                     rankings={q: [[rows[0]["id"]]] for q, rows in draft["priorities"].items()})
        replay = dict(event_id=draft["event_id"], method=draft["method"],
                      roster=draft["context"]["appearances"], scopes={"toe": scope})
        # Separate records. The real Phase 6 packet here supplies only the adjudicated role.
        prediction = dict(event_id="E", roster=["a", "b"], method=draft["method"],
                          scopes={"toe": dict(definition, complete=["observations", "counts"],
                              trace={"source": "prediction"}, observations={"a-left": "absent",
                              "b-left": "absent"}, counts=count(0, 2))})
        reference = dict(event_id="E", roster=["a", "b"], method="worksheet",
                         scopes={"toe": dict(definition, complete=levels, trace={"source": "worksheet"},
                             observations={"a-left": "present", "b-left": "absent"}, counts=count(1, 2),
                             claims={"f": claim("left-opening", wording="One visible left toe opening.",
                                 support=["a"], counterexamples=["b"], material=["b"], qualifiers=["left"])},
                             rankings={"synthesis": [["f"]], "investigation": [["f"]]})})
        out = comparison.compare(prediction, replay, reference, protocol)
        self.assertEqual(changes, self.c.total_changes)
        frozen = out["comparisons"]["frozen_vs_independent"]["toe"]
        self.assertEqual(frozen["counts"]["result"]["delta"]["present"], -1)
        self.assertEqual(out["trace"]["adjudicated"]["scopes"]["toe"]["trace"]["pin"], question["pin"])
        checks = out["comparisons"]["adjudicated_vs_independent"]["toe"]
        self.assertEqual(checks["claims"]["result"]["omitted_material"], {})
        self.assertEqual(checks["rankings"]["result"]["synthesis"]["tier_delta"], {"left-opening": 0})
        self.assertIsNone(frozen["claims"]["result"])
