"""D44, D63–66 and D151 descriptions of two fixed, aligned populations.

Use a fresh pair from compare.alignment.align and common question names.
Every request returns one row. Examples for separate aligned questions::

    from runway_core.compare import measures
    row = measures.analyze(pair, {"question": "skirt"})["results"][0]
    change = row["summary"]["contrast"]  # right minus left, percentage points
    measures.analyze(pair, {"question": "size", "kind": "categorical"})
    measures.analyze(pair, {"question": "garment", "kind": "categorical", "depth": 3})
    measures.analyze(pair, {"question": "load", "kind": "multilabel"})
    measures.analyze(pair, {"question": "width", "kind": "numeric",
                            "dimension": "width", "scale": "cm"})
    measures.analyze(pair, {"question": "hem", "kind": "numeric", "dimension": "below",
                            "scale": "px", "matched_endpoints": True,
                            "protocol": "front hem to ankle, cuff span"})

For prevalence (default), summary.left and .right are the selected count
ledgers. summary.conditional separates resolved and observable contrasts.
For other kinds, left and right describe usable records at the direct
measurement grain, contrast compares those distributions and prevalence
retains the separate binary question, including any withholding.
coverage_contrast compares records used over all eligible members. A
label's share compares its incidence among described members. Look
incidence, occurrence and equal-look allocation have separate contrasts.
Only labels recorded on both sides get differences. Numeric differences
use value_unit, including reference spans for projections. Spread includes
the range and unscaled median absolute deviation from the median.

For every kind, summary.composition preserves each side's member-to-slot
and evidence links, exclusions, coverage and scenario. Join by unit_id
within that side only. Row case lists index appearances, which can have
multiple roles across units. For distributions they index usable values,
confirmed absences and unresolved descriptions respectively. The caller
owns currency checks and replay. No cross-event matching of individuals.
"""

from hashlib import sha256
import json
from pathlib import Path
from statistics import median

__all__ = ["analyze"]

METHOD = "measures-v1/sha256:" + sha256(Path(__file__).read_bytes()).hexdigest()
_SIDES = ("left", "right")


def _counts(present, denominator, unresolved=0):
    return dict(present=present, eligible=denominator, unresolved=unresolved)


def _prevalence(left, right):
    from ..contract import contrast

    def counts(base):
        if base is None:
            return {"withheld_reason": "Unavailable conditional estimate"}
        return _counts(base["present"], base["denominator"], base.get("unresolved", 0))

    conditional = {}
    for name in ("resolved", "observable"):
        a, b = ((side["conditional"] or {}).get(name) for side in (left, right))
        conditional[name] = dict(left=a, right=b, contrast=contrast(counts(a), counts(b)))
    a, b = left["counts"], right["counts"]
    return dict(left=a, right=b, contrast=contrast(a, b), conditional=conditional)


def _label_members(description):
    members = {}
    for record in description["records"]:
        value = record["value"]
        for label in value if description["overlapping"] else [value]:
            members.setdefault(label, []).append(record["unit_id"])
    return members


def _mix(left, right, limits):
    """Preserve each Phase 6 allocation. A missing term has no share contrast."""
    from ..contract import contrast

    def compare(label, numerator, denominator):
        def counts(side):
            term = side["distribution"].get(label)
            if term is None:
                return {"withheld_reason": "Unavailable label"}
            return _counts(term[numerator], side[denominator])

        return contrast(counts(left), counts(right))

    members = [_label_members(side) for side in (left, right)]
    result = {}
    for label in sorted(members[0].keys() | members[1].keys()):
        a, b = (side["distribution"].get(label) for side in (left, right))
        result[label] = dict(
            unit_ids={key: index.get(label) for key, index in zip(_SIDES, members)},
            share=compare(label, "count", "used"),
            share_of_contributing_looks=compare(label, "looks", "contributing_looks"),
            occurrence_share=compare(label, "looks", "label_look_pairs"),
            equal_look_difference_pp=100 * (b["equal_look_share"] - a["equal_look_share"])
            if a and b else None)
    if left["distribution"].keys() != right["distribution"].keys():
        limits.append("A label recorded on only one side has no contrast. Its absence from a "
                      "distribution cannot establish absence of the trait.")
    comparable = bool(left["distribution"].keys() & right["distribution"].keys())
    if not comparable:
        limits.append("No label has usable descriptions on both sides.")
    return result, comparable


def _numeric(left, right, limits):
    """Compare the observed center, extremes and spread in the recorded value unit."""
    for side in (left, right):
        side["range"] = side["median_absolute_deviation"] = None
        if side["used"]:
            side["range"] = side["maximum"] - side["minimum"]
            side["median_absolute_deviation"] = median(
                abs(record["value"] - side["median"]) for record in side["records"])
    if 1 in (left["used"], right["used"]):
        limits.append("A single observed value has zero observed spread and supplies no "
                      "information about variation across other units.")
    limits.append("Differences describe the recorded values only. They exclude missing amounts "
                  "and do not account for viewpoint bias or measurement error.")
    comparable = bool(left["used"] and right["used"])
    fields = ("mean", "median", "minimum", "maximum", "range", "median_absolute_deviation")
    return {key: right[key] - left[key] if comparable else None for key in fields}, comparable


def _check_scope(left, right):
    # Alignment owns population comparability. Also check the actual grain
    # and definition consumed by composition before subtracting anything.
    if left["family_id"] is not None or right["family_id"] is not None:
        raise ValueError("Family membership is event-local")
    # Alignment compares the actual rules. Local revision numbers can differ.
    for key in ("feature_id", "question", "methodology", "measurement_method",
                "level", "basis", "qualifier", "value", "policy", "unit", "target_unit", "grain"):
        if left[key] != right[key]:
            raise ValueError("Different measurement definitions for " + key)
    if "description" in left and left["grain"] in ("regional", "interface"):
        regions = {(slot["entity_kind"], slot["region"]) for side in (left, right)
                   for slot in side["evidence"].values() if slot["exclusion"] is None
                   and slot.get("entity_kind")}
        if len(regions) > 1:
            raise ValueError("Separate unlike regions or interfaces before comparing descriptions")


def _summary(kind, rows, limits):
    from ..contract import contrast

    left, right = (rows[side]["summary"] for side in _SIDES)
    _check_scope(left, right)
    prevalence = _prevalence(left, right)
    if kind == "prevalence":
        summary = prevalence
        comparable = summary["contrast"]["direction"] != "withheld"
    else:
        a, b = dict(left["description"]), dict(right["description"])
        coverage = contrast(_counts(a["used"], a["eligible"]), _counts(b["used"], b["eligible"]))
        compare = _numeric if kind == "numeric" else _mix
        difference, comparable = compare(a, b, limits)
        summary = dict(left=a, right=b, contrast=difference, coverage_contrast=coverage,
                       prevalence=prevalence)

    summary.update(unit=left["unit"], grain=left["grain"], basis=left["basis"],
                   order="right minus left", composition={})
    for side, row in rows.items():
        # The estimates and records already appear above. Keep the remaining
        # frozen ledger once, including evidence for excluded opportunities.
        ledger = {k: v for k, v in row["summary"].items()
                  if k not in ("counts", "conditional", "description")}
        ledger.update(event_id=row["event_id"], alias=row["request"]["question"],
                      id=row["id"], method=row["method"])
        summary["composition"][side] = ledger
    return summary, comparable


def _analyze(pair, request):
    from ... import composition
    from ...observations.storage import dump, text

    if not isinstance(request, dict) or json.loads(dump(request)) != request:
        raise ValueError("Supply a JSON object naming one aligned question")
    name = request.get("question")
    text(name)
    kind = request.get("kind", "prevalence")
    if kind not in ("prevalence", "categorical", "multilabel", "numeric"):
        raise ValueError("Unsupported measures kind")
    if pair["left"]["event_id"] == pair["right"]["event_id"]:
        raise ValueError("Expected two different events")
    match = pair["matches"].get(name)
    if not match:
        raise ValueError("Unknown aligned question " + name)
    if match["status"] != "comparable" or match["reasons"]:
        raise ValueError("Blocked match " + name + ". " + " ".join(match["reasons"]))
    rows = {}
    limits = ["Fixed events only. Each population uses its own measured units and denominator. "
              "Repeated appearances need not represent independent designs.",
              *pair["limitations"], *match["cautions"]]
    for side in _SIDES:
        local = dict(request, question=match[side])
        rows[side], = composition.analyze(pair[side], local)["results"]
        limits.extend(rows[side]["limitations"])
    summary, comparable = _summary(kind, rows, limits)
    limits = list(dict.fromkeys(limits))
    result = dict(module="measures", method=METHOD, kind=kind, request=request,
                  question_ids=[name], status="descriptive" if comparable else "withheld",
                  pins=[pin for row in rows.values() for pin in row["pins"]],
                  summary=summary, limitations=limits)
    for role in ("support", "counterexamples", "unresolved"):
        result[role] = {side: row[role] for side, row in rows.items()}
    result["id"] = "measures:" + sha256(dump(result).encode("utf-8")).hexdigest()
    return json.loads(dump(dict(results=[result], limitations=limits)))


def analyze(pair, request):
    """Compare one aligned question. Blocked or incompatible requests raise ValueError."""
    try:
        return _analyze(pair, request)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("Malformed measures request or aligned snapshot") from exc
