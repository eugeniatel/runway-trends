"""Conditional distributions of comparable, recorded descriptions."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import isfinite
from statistics import mean

from ._frame import ratio, require


def _reader(frame, request):
    from ..observations.storage import text
    from ..values import feature_spec, interpret

    p, report, kind = frame.payload, frame.report, request["kind"]
    feature = p["feature_id"]
    spec = feature_spec(feature)
    require(p["policy"]["rollup"] == "direct",
            "Use direct measured units for descriptions. An existential rollup has no single value.")
    require(not report["counts"].get("unmapped_targets"),
            "Reconcile unmapped targets before describing distinct units")
    # Only Phase 5's missing binary comparison leaves a separately usable
    # descriptive question. Other withholding causes require reconciliation.
    require(p["policy"]["value_kind"] == spec.kind and p["basis"] in spec.bases
            and report["withheld_reason"] == p["policy"]["withheld_reason"]
            and report["withheld_reason"] in (
                None, "This description needs a supported value-specific counting rule.",
                "No value comparison is defined for this question.",
                "No prevalence test for numeric answers.", "No prevalence test for multilabel answers."),
            "Unreconciled recording definition")
    fields = {"question", "kind"}
    metadata = {}
    if kind == "categorical":
        require((spec.kind in ("categorical", "ordinal") or feature == "bag_support")
                and not spec.multiple, "No single categorical value at this grain")
        if feature == "garments_identity":
            fields.add("depth")
            depth = request.get("depth")
            require(type(depth) is int and depth > 0, "Select a positive identity path depth")
            metadata["depth"] = depth
        if spec.kind == "ordinal":
            metadata["term_order"] = list(spec.terms)
    elif kind == "multilabel":
        require(spec.multiple, "Only controlled label sets support multilabel summaries")
    else:
        require(spec.kind == "numeric", "Expected a numeric measurement")
        fields.update(("dimension", "scale"))
        text(request.get("dimension"), request.get("scale"))
        projected = feature in ("styling_extension", "styling_bag_projection")
        if projected:
            fields.update(("matched_endpoints", "protocol"))
            text(request.get("protocol"))
            require(request.get("matched_endpoints") is True,
                    "Declare matched projection, landmarks and reference span")
            require(request["dimension"] == ("below" if feature == "styling_extension" else "outward"),
                    "Incompatible projection direction")
            metadata["protocol"] = request["protocol"]
        else:
            from ..garments import question
            require(feature == "garments_bag_dimension" and p["basis"] == "claim"
                    and request["dimension"] in question(feature)["fields"]["dimension"]
                    and p["qualifier"] in ("", request["dimension"]),
                    "Select one attributed dimension at its recorded scope")
        metadata.update(dimension=request["dimension"], source_unit=request["scale"],
                        value_unit="reference spans" if projected else request["scale"])
    require(set(request) == fields, "Unexpected or incomplete description request")

    def read(row):
        answer = interpret(row)
        if answer.unsupported or answer.value is None:
            return None
        if feature == "garments_identity":
            # A missing subtype does not revoke support for the recorded
            # parent. Alternatives never supply additional path elements.
            path = answer.path[:depth]
            return " > ".join(path) if len(path) == depth and "shirt or blouse" not in path else None
        if answer.partial:
            return None
        if kind == "multilabel":
            return tuple(sorted(answer.labels)) or None
        if kind == "categorical":
            return answer.value if answer.value in spec.terms else None
        quantity = answer.quantity
        require((quantity.dimension, quantity.unit) == (request["dimension"], request["scale"]),
                "Cannot combine different dimensions or units")
        amount = quantity.reference_spans if projected else quantity.amount
        if amount is None:
            return None
        require(isfinite(float(amount)) and float(amount) > 0,
                "Amount outside the finite positive output range")
        return amount

    return read, metadata


def _value(member, rows, read):
    status = member["description_status"]
    if status != "present":
        return None, status
    present = [r for r in rows if r["status"] == "present"]
    require(present and all(r["source"] == "adjudication" for r in present),
            "Missing adjudicated description")
    # A positive status can be settled while competing subtypes, reference
    # quantities or configurations remain open. Never vote across traces.
    states = {e["state_id"] for r in present for e in r["evidence"]}
    values = {read(r) for r in present}
    if len(states) > 1 or len(values) != 1:
        return None, "unreconciled_descriptions"
    value = values.pop()
    return (None, "incomplete_or_unsupported_value") if value is None else (value, "described")


def _frequencies(records, multiple):
    """D163. Keep unit shares, distinct label-look incidence and allocations apart."""
    by_look = defaultdict(set)
    counts, combinations = Counter(), Counter()
    for rec in records:
        labels = rec["value"] if multiple else [rec["value"]]
        counts.update(labels)
        by_look[rec["appearance_id"]].update(labels)
        if multiple:
            combinations[tuple(labels)] += 1
    incidence, weights = Counter(), Counter()
    for labels in by_look.values():
        incidence.update(labels)
        for label in labels:
            weights[label] += Fraction(1, len(labels))
    n, looks, pairs = len(records), len(by_look), sum(incidence.values())
    distribution = {
        label: dict(count=counts[label], share=counts[label] / n,
                    looks=incidence[label], share_of_contributing_looks=incidence[label] / looks,
                    occurrence_share=incidence[label] / pairs, equal_look_share=float(weights[label] / looks))
        for label in sorted(counts)}
    result = dict(distribution=distribution, contributing_looks=looks, label_look_pairs=pairs,
                  overlapping=multiple,
                  allocation="Each distinct label counts once per described unit and once per look "
                             "for look incidence. Equal-look shares divide one unit of weight among "
                             "distinct recorded labels in each contributing look. Empty looks have no weight.")
    if multiple:
        result["label_sets"] = [dict(labels=list(key), count=count, share=count / n)
                                for key, count in sorted(combinations.items())]
    return result


def _numeric(records):
    values = sorted(r["value"] for r in records)
    if not values:
        return dict(mean=None, median=None, minimum=None, maximum=None)
    n = len(values)
    middle = values[(n - 1) // 2:n // 2 + 1]
    return dict(mean=mean(values), median=mean(middle), minimum=values[0], maximum=values[-1])


def describe(frame, request, limitations):
    read, metadata = _reader(frame, request)
    numeric = request["kind"] == "numeric"
    records, gaps, scopes = [], [], set()
    for m in frame.eligible():
        rows = frame.active(m)
        if frame.payload["policy"]["opportunity"] in ("regional", "interface"):
            scopes.update((row["entity_kind"], row["region"]) for row in rows)
        value, reason = _value(m, rows, read)
        entry = dict(unit_id=m["unit_id"], appearance_id=m["appearance_id"])
        if value is None:
            gaps.append(dict(entry, reason=reason))
        else:
            records.append(dict(entry, value=float(value) if numeric else
                                list(value) if isinstance(value, tuple) else value))
    require(len(scopes) <= 1, "Separate unlike regions or interface types before combining descriptions")
    used, eligible = len(records), len(records) + len(gaps)
    absent = sum(g["reason"] == "absent" for g in gaps)
    result = dict(metadata, eligible=eligible, used=used, absent=absent,
                  unresolved=len(gaps) - absent, coverage=ratio(used, eligible),
                  records=records, gaps=gaps,
                  denominator="Eligible members with comparable positive descriptions, one per member.")
    result.update(_numeric(records) if numeric else _frequencies(records, request["kind"] == "multilabel"))
    limitations.append("Descriptions are conditional on usable values. Absences and unresolved values "
                       "are outside the distribution. Its shares do not estimate prevalence.")
    if not used:
        limitations.append("No comparable descriptions. Shares and numerical summaries are undefined.")
    if request["kind"] == "multilabel":
        limitations.append("Label shares can overlap. Exact sets describe recorded labels only.")
    if "protocol" in metadata:
        limitations.append("Projection and landmark comparability are supplied assumptions. "
                           "Only recorded reference-span ratios contribute.")
    return result, (records, [g for g in gaps if g["reason"] == "absent"],
                    [g for g in gaps if g["reason"] != "absent"])
