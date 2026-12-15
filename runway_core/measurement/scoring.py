"""Descriptive D42/D62 comparisons on one frozen proposition at a time.

Status describes evidence. Only a usable value answers a variant question.
No fitted tolerance, automatic acceptance, equivalence or inference.
"""

from collections import Counter, defaultdict
from decimal import Decimal
from math import isfinite
from statistics import mean, pstdev

from research import benchmark

from ..values import compare_answers

_RESOLVED = ("present", "absent")


def compare(prediction, reference, *, matched_endpoints=None):
    """A discrepancy on the same scoped proposition. Never threshold a distance."""
    choice, ref = prediction["decision"], reference["decision"]
    if reference["status"] == "not_applicable":
        return dict(error="inapplicable")
    if choice == "not_examined":
        return dict(error="missed_positive" if ref == "present" else "not_examined")
    if choice == "abstain":
        return dict(error="withheld_positive" if ref == "present" else "withheld")
    if choice == "unscorable" or ref == "unscorable":
        return dict(error="unscorable")
    if ref not in _RESOLVED:
        return dict(error="unverifiable")
    if choice != ref:
        return dict(error="false_absence" if choice == "absent" else "false_positive")
    kind = prediction["kind"]
    if kind == "binary":
        p, r = prediction["value"], reference["value"]
        if p and r and p != r and prediction["native_kind"] == "binary":
            return dict(error="conflicting_variant", variant_agreement=False)
        comparable = p and r and not prediction["partial"] and not reference["partial"]
        return dict(error="agreement", variant_agreement=p == r if comparable else None)
    if ref == "absent":
        return dict(error="both_absent")
    p, r = prediction["normalized"], reference["normalized"]
    if prediction["native_kind"] != "unknown":
        comparison = compare_answers(dict(prediction, kind="observation"),
                                     dict(reference, kind="observation"),
                                     matched_endpoints=matched_endpoints)
        if comparison.equal is None:
            return dict(error="incomparable", reason=comparison.reason)
        if comparison.difference is not None:
            difference = float(comparison.difference)
            if not isfinite(difference):
                return dict(error="unscorable")
            return dict(error="measured", difference=difference, unit=comparison.unit,
                        dimension=prediction["dimension"])
        return dict(error="agreement" if comparison.equal else "different_value",
                    reason=comparison.reason)
    if kind == "numeric":
        if matched_endpoints is not True:
            return dict(error="unverified_endpoints" if matched_endpoints is None else "wrong_endpoints")
        delta = float(Decimal(p) - Decimal(r))
        if not isfinite(delta):
            return dict(error="unscorable")
        return dict(error="measured", difference=delta, unit=prediction["unit"])
    return dict(error="agreement" if p == r else "different_value")


def _rate(a, b):
    return a / b if b else None


def _label_scores(kind, pairs):
    """Label recall includes all reference labels missed or withheld."""
    predicted, expected, overlap = Counter(), Counter(), Counter()
    jaccard = []

    def labels(a):
        if a["decision"] != "present":
            return set()
        return set(a["normalized"]) if kind == "multilabel" else {a["normalized"]}

    for p, r in pairs:
        if r["decision"] not in _RESOLVED:
            continue
        draft, truth = labels(p), labels(r)
        predicted.update(draft)
        expected.update(truth)
        overlap.update(draft & truth)
        if draft and truth:
            jaccard.append(len(draft & truth) / len(draft | truth))
    result = dict(per_label={
        k: dict(predicted=predicted[k], reference=expected[k], correct=overlap[k],
                precision=_rate(overlap[k], predicted[k]), recall=_rate(overlap[k], expected[k]))
        for k in sorted(predicted.keys() | expected.keys())})
    if kind == "multilabel":
        result.update(mean_jaccard=mean(jaccard) if jaccard else None,
                      micro_precision=_rate(sum(overlap.values()), sum(predicted.values())),
                      micro_recall=_rate(sum(overlap.values()), sum(expected.values())))
    return result


def _quantities(spec, outcomes):
    """Never pool unlike units, dimensions or unmatched endpoints."""
    groups = defaultdict(list)
    for c in outcomes:
        if c["error"] == "measured":
            groups[c.get("dimension"), c["unit"]].append(c["difference"])
    summaries = []
    for (dimension, unit), differences in sorted(groups.items()):
        summaries.append(dict(dimension=dimension, unit=unit, compared=len(differences),
                              bias=mean(differences), mean_absolute_error=mean(map(abs, differences)),
                              max_absolute_error=max(map(abs, differences)), spread=pstdev(differences)))
    total = sum(s["compared"] for s in summaries)
    overall = summaries[0] if len(groups) == 1 else dict(
        unit=spec.get("unit"), compared=total, bias=None, mean_absolute_error=None,
        max_absolute_error=None, spread=None)
    return dict(overall, by_quantity=summaries)


def _value_scores(spec, pairs, outcomes):
    kind = spec["kind"]
    paired = [(p["normalized"], r["normalized"]) for (p, r), c in zip(pairs, outcomes)
              if c["error"] in ("agreement", "different_value", "measured")]
    count = sum(r["decision"] == "present" for _, r in pairs)
    result = dict(accuracy=None, recall=None, precision=None, paired=len(paired),
                  reference_values=count, coverage_of_reference_values=_rate(len(paired), count))
    if kind == "numeric":
        return dict(result, **_quantities(spec, outcomes))
    if kind == "unknown":
        return result
    exact = sum(c["error"] == "agreement" for c in outcomes)
    result.update(correct=exact, accuracy=_rate(exact, len(paired)),
                  exact_reference_share=_rate(exact, count), **_label_scores(kind, pairs))
    if kind != "multilabel":
        result["confusion"] = [dict(predicted=p, reference=r, count=n)
                               for (p, r), n in sorted(Counter(paired).items())]
    if kind == "ordinal" and "order" in spec:
        rank = spec["order"].index
        steps = [rank(p) - rank(r) for p, r in paired]
        result.update(order=spec["order"], mean_absolute_steps=mean(map(abs, steps)) if steps else None,
                      higher=sum(v > 0 for v in steps), lower=sum(v < 0 for v in steps))
    return result


def score(plan, frozen, ids, references, answers_by_id, comparisons):
    """Compare drafts only. Every stratum uses the same predeclared procedure."""
    spec = frozen["procedure"]["scoring"]
    pairs = [(frozen["answers"][i], answers_by_id[i]) for i in ids]
    outcomes = [comparisons[i] for i in ids]
    errors = Counter(c["error"] for c in outcomes)
    work = {i: references[i] for i in ids}
    n = len(ids)
    resolved = sum(r["decision"] in _RESOLVED for _, r in pairs)
    choices = Counter(p["decision"] for p, _ in pairs)
    statuses = Counter(r["status"] for _, r in pairs)
    if spec["kind"] == "binary":
        # Preserve the D20 prototype's binary denominators, even when an
        # optional, finer variant differs. Report that disagreement separately.
        cases = tuple(benchmark.Case(**c) for c in plan["cases"])
        predictions = tuple((k, "abstain" if (frozen["decisions"][k] == "unscorable"
                                              or comparisons[k]["error"] == "conflicting_variant")
                             else frozen["decisions"][k]) for k in ids)
        sample = benchmark.Frozen(plan["method"], plan["feature_id"], plan["selection"], cases, predictions)
        result = benchmark.score(sample, work)
        result["draft_answer_coverage"] = result.pop("automated_coverage")
        result["variant_disagreements"] = sum(c.get("variant_agreement") is False for c in outcomes)
    else:
        answered = choices["present"] + choices["absent"]
        adequate = sum(r.adequate_evidence for r in work.values())
        false_absences = errors["false_absence"]
        result = dict(method=plan["method"], feature=plan["feature_id"], selection=plan["selection"],
                      eligible=n, decisions=dict(choices), references=dict(statuses),
                      contradicted_absences=false_absences, false_positive=errors["false_positive"],
                      false_absence=_rate(false_absences, errors["both_absent"] + false_absences),
                      unverifiable_absences=sum(p["decision"] == "absent" and r["decision"] not in _RESOLVED
                                                for p, r in pairs),
                      missed_positives=sum(r["decision"] == "present" and p["decision"] != "present"
                                           for p, r in pairs),
                      inspection_completion=_rate(n - choices["not_examined"], n),
                      adequate_evidence=adequate, evidence_coverage=_rate(adequate, n),
                      draft_answer_coverage=_rate(answered, n),
                      audit_minutes=sum(r.audit_minutes for r in work.values()),
                      owner_minutes=sum(r.owner_minutes for r in work.values()),
                      owner_cases=sum(r.owner_minutes > 0 for r in work.values()),
                      **_value_scores(spec, pairs, outcomes))
    result.update(kind=spec["kind"], automated_coverage=None, resolved_references=resolved,
                  reference_coverage=_rate(resolved, n), prediction_statuses=dict(Counter(
                      p["status"] for p, _ in pairs)), unscorable_predictions=choices["unscorable"],
                  unscorable_references=sum(r["decision"] == "unscorable" for _, r in pairs),
                  qualified_predictions=sum(p["qualified"] for p, _ in pairs),
                  qualified_references=sum(r["qualified"] for _, r in pairs),
                  partial_predictions=sum(p["partial"] for p, _ in pairs),
                  partial_references=sum(r["partial"] for _, r in pairs),
                  unresolved_share=_rate(n - resolved, n), errors=dict(errors),
                  reference_statuses=dict(statuses), incomplete=choices["not_examined"],
                  abstentions=choices["abstain"], unverifiable_answers=sum(
                      p["decision"] in _RESOLVED and r["decision"] not in _RESOLVED for p, r in pairs))
    return result
