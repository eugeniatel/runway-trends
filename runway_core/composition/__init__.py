"""Systematic descriptions of one collection, one measurement per request.

    from runway_core import collection, composition, dependencies
    data = collection.build(db, "E", {"q": dependencies.measurement("E", revision)})
    result = composition.analyze(data, {"question": "q"})["results"][0]
    counts = result["summary"]["counts"]

The default kind is "prevalence". The selected Phase 5 policy defines
what qualifies, the counting unit and the denominator. Use separate pins
for different opportunities (e.g. all appearances versus sleeve sides).
Select a disputed scenario in collection.build. Never pool scenarios.
Recheck the base dataset with collection.recheck before reusing a snapshot.

Optional kinds answer separate questions at direct member grain. They
retain the original prevalence decision, including any withholding.

* {"question":"q", "kind":"categorical"} describes controlled terms,
  including ordinals. For garments_identity also give integer "depth".
* {"question":"q", "kind":"multilabel"} describes supported label sets.
  In summary.description, distribution shares condition on described
  members. Look shares use contributing looks. Label-look occurrences
  weight distinct labels equally across the corresponding pairs. Equal-look
  shares divide each contributing look's weight among its distinct labels.
* {"question":"q", "kind":"numeric", "dimension":"width", "scale":"cm"}
  describes attributed bag measures. For projections give "dimension"
  "below" or "outward", the original "scale", "matched_endpoints":true
  and a "protocol" naming the shared projection, endpoints and reference.
  Only recorded ratios in reference spans enter projected summaries.
  Original strings stay in evidence. Numerical summaries use floats.
* {"question":"q", "kind":"visual_coverage", "protocol":"full front",
   "projections":[...]} uses a binary visual surface measurement by
  appearance. Each projection supplies appearance_id, view_id,
  match_revision, state_id, protocol, comparable (boolean), domain
  (binary raster) and masks keyed by every active slot_id in that look.
  Each entry is {"confirmed":[...], "possible":[...]} with lists of
  binary rasters on the same grid. An empty possible list asserts complete
  tracing. Use one clear common matched view per look. Omit a projection
  without common evidence. It remains missing. summary.visual_coverage
  separates equal_look, pooled and eligible_sensitivity bounds.

summary.unit, counts and coverage always describe the original measurement.
summary.conditional separates the resolved share from the visual bounds
among observable members (including ambiguous or conflicting readings).
Empty or withheld populations have no conditional estimate.
The requested calculation has its own analysis_unit and denominator.
Case lists point to appearances, never unit counts. A look can contribute
several roles. Excluded member IDs and slot reasons stay in the summary.
No design identity, family, state transition or diversity measure is inferred.
"""

from hashlib import sha256
import json
from pathlib import Path

from ._area import measure_area
from ._descriptions import describe
from ._frame import require, select

__all__ = ["analyze"]
METHOD = "composition-v1/sha256:" + sha256(b"".join(
    path.read_bytes() for path in sorted(Path(__file__).parent.glob("*.py")))).hexdigest()


def _prevalence(frame, request):
    require(set(request) <= {"question", "kind"},
            "Use the frozen counting unit. Further grouping or design prevalence is unsupported.")
    members = frame.eligible()
    if frame.report["withheld_reason"]:
        return [], [], members
    return ([m for m in members if m["status"] == "present"],
            [m for m in members if m["status"] == "absent"],
            [m for m in members if m["status"] not in ("present", "absent")])


def _analyze(dataset, request):
    from ..observations.storage import dump

    require(isinstance(request, dict) and request.get("question")
            and json.loads(dump(request)) == request, "Expected a JSON request naming one question")
    alias = request["question"]
    kind = request.get("kind", "prevalence")
    frame = select(dataset, alias)
    summary = frame.summary()
    summary["analysis_unit"] = summary["grain"]
    counts = summary["counts"]
    limits = [summary["population_basis"], summary["uncertainty"],
              "Systematic description within this event only. Review records do not establish "
              "independent accuracy, design identity or generalization."]
    if summary["assignment"]:
        limits.append("Eligibility is conditional on the selected scenario. Other assignments "
                      "require separate denominators.")
    if summary["basis"] == "claim":
        limits.append("Attributed source statements only. Visual evidence coverage is undefined.")
    if summary["conditional"] and counts["unresolved"]:
        limits.append("Conditional shares may reflect selective visibility or resolution.")
    if summary["withheld_reason"]:
        limits.append("Prevalence withheld. " + summary["withheld_reason"])
    if not counts["eligible"]:
        limits.append("No eligible units. Rates are undefined.")
    if summary["coverage"]["no_member"]:
        limits.append("Some registered appearances have no member on this roster. "
                      "Their lack of opportunities cannot establish absence.")
    pins = [frame.question["pin"]]
    if kind == "prevalence":
        cases = _prevalence(frame, request)
    elif kind in ("categorical", "multilabel", "numeric"):
        summary["description"], cases = describe(frame, request, limits)
    elif kind == "visual_coverage":
        summary["analysis_unit"] = "projected_pixel"
        summary["visual_coverage"], cases = measure_area(frame, request, limits, pins)
    else:
        raise ValueError("Unsupported analysis or grain. Distinct designs require reconciled identities.")
    result = dict(module="composition", kind=kind, event_id=frame.event, method=METHOD,
                  request=request, question_ids=[alias], pins=pins, scenarios={alias: summary["scenario"]},
                  summary=summary, limitations=limits)
    for key, rows in zip(("support", "counterexamples", "unresolved"), cases):
        result[key] = sorted({r["appearance_id"] for r in rows})
    result["id"] = "composition:" + sha256(dump(result).encode("utf-8")).hexdigest()
    # A finite JSON round trip detaches the result from both inputs.
    return json.loads(dump(dict(event_id=frame.event, results=[result], limitations=limits)))


def analyze(dataset, request):
    """Return one reproducible result or raise ValueError for unsupported inputs."""
    try:
        return _analyze(dataset, request)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("Malformed composition request or measurement snapshot") from exc
