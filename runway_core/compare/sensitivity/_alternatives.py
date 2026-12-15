"""Sensitivity checks with different populations or sequence outcomes."""

from itertools import product

from ...observations.storage import text
from ._ranges import SIDES, summarize


def _without(report, omitted):
    from ...measurement.counts import _summary

    base = report["counts"]
    if not omitted:
        return base
    kept = [m for m in report["members"] if m["appearance_id"] not in omitted]
    counts = _summary(kept, "Remaining units after the declared family omission", base["feature"])
    counts.update({key: base[key] for key in ("unit", "opportunity", "value", "qualifier")})
    if base["adequate"] is None:
        counts.update(adequate=None, assessed=None, evidence_coverage=None)
    # Removing appearances alone cannot authorize an unsupported prevalence test.
    if report["withheld_reason"]:
        counts.update(withheld_reason=report["withheld_reason"], minimum=None,
                      maximum=None, resolved_share=None)
    return counts


def families(pair, specs, reports, selected):
    """One independent omission per named hypothesis. Never infer a partition."""
    if not isinstance(specs, dict) or not specs:
        raise ValueError("Name at least one family membership assumption")
    results = {}
    for name in sorted(specs):
        text(name)
        groups = specs[name]
        if not isinstance(groups, dict) or not groups or set(groups) - set(SIDES):
            raise ValueError("Declare family members by event side")
        counts = {}
        for side in SIDES:
            ids = groups.get(side, [])
            if not isinstance(ids, list) or (side in groups and not ids):
                raise ValueError("List the registered appearances assumed to share a family")
            text(*ids)
            omitted = set(ids)
            if len(omitted) != len(ids) or omitted.difference(pair[side]["appearances"]):
                raise ValueError("Family membership requires distinct, registered appearances")
            counts[side] = {key: _without(report, omitted)
                            for key, report in reports[side].items()}
        results[name] = dict(omitted=groups, counts=counts, **summarize(counts, selected))
    return dict(estimand="Prevalence among units remaining after omitting all appearances "
                         "in each named assumption separately. Original member ledgers minus "
                         "the listed appearances define each population.", alternatives=results)


def _placement(record, alias, reason):
    """Project Phase 6 sequence results without creating any new adjacency."""
    result = {k: v for k, v in record.items() if k != "spans"}
    spans = []
    for span in record["spans"]:
        if alias not in span["features"]:
            continue
        feature = span["features"][alias]
        spans.append(dict(entry_start=span["entry_start"], positions=span["positions"],
                          states=span["states"][alias], counts=feature["counts"],
                          occurrences=feature["occurrences"], runs=feature["runs"],
                          returns=feature["returns"], transition=span["transitions"][0]))
    reason = reason or record["withheld_reason"]
    if not reason:
        if len(spans) != 1 or spans[0]["positions"] != record["positions"]:
            reason = "No single intact order"
        else:
            counts = spans[0]["counts"]
            if (not counts["eligible"] or counts["missing_positions"] or counts["excluded"]
                    or counts["unresolved"]):
                reason = "Whole-order comparison requires a resolved eligible reading at each position"
    return dict(result, spans=spans, comparison_withheld=reason,
                run_lengths=None if reason else [r["length"] for r in spans[0]["runs"]])


def _compare_orders(left, right):
    reason = left["comparison_withheld"] or right["comparison_withheld"]
    hypothetical = "hypothetical" in (left["kind"], right["kind"])
    if not reason and left["kind"] != right["kind"] and not hypothetical:
        reason = "Different kinds of order evidence"
    comparison = dict(left=left["name"], right=right["name"], withheld_reason=reason,
                      hypothetical=hypothetical, counterfactual=bool(
                          left.get("conflicts") or right.get("conflicts")),
                      run_count_difference=None, same_occurrence_positions=None)
    if not reason:
        comparison["run_count_difference"] = len(right["run_lengths"]) - len(left["run_lengths"])
        if len(left["positions"]) == len(right["positions"]):
            comparison["same_occurrence_positions"] = (
                left["spans"][0]["occurrences"] == right["spans"][0]["occurrences"])
    return comparison


def orders(pair, specs, match, pins):
    """Use only selected, pinned Phase 6 questions with their current order snapshots."""
    from ... import sequence

    if not isinstance(specs, dict) or set(specs) != set(SIDES):
        raise ValueError("List order scenarios for each event")
    results = {}
    for side in SIDES:
        alias = match[side]
        request = dict(questions=[alias], scenarios=specs[side])
        row = sequence.analyze(pair[side], request)["results"][0]
        for pin in row["pins"]:
            if pin not in pins:
                pins.append(pin)
        summary = row["summary"]
        reason = summary["measures"][alias]["withheld_reason"]
        results[side] = dict(sequence_id=row["id"], order_digest=row["order_context"]["digest"],
                             scenarios=[_placement(s, alias, reason) for s in summary["scenarios"]],
                             limitations=row["limitations"])
    comparisons = [_compare_orders(a, b) for a, b in product(
        results["left"]["scenarios"], results["right"]["scenarios"])]
    return dict(estimand="Runs and positions for the selected eligibility scenarios only. "
                         "Run counts are raw totals. Position equality requires equal lengths. "
                         "Source order measures registered ranks. Hypotheses are conditional.",
                comparisons=comparisons, **results)
