"""Edition 5 discovery within one event (D163–168, D175–177, D63–68).

    from runway_core import discovery
    result = discovery.analyze(dataset, {
        "questions": ["opening", "division"], "mode": "screened",
        "resolution": "footwear traits per look", "allocation": "equal_look",
        "dimensions": {"toe treatment": ["opening", "division"]},
        "search": {"widths": [2]},
    })["results"][0]

Use a fresh collection.build snapshot. Only visual appearance measurements
supply statuses. Each question is one trait at its measured scope. A result
contains the entire search, including failures, to keep selection auditable.
Use placement_reference separately for a hypothetical single-width D177
check. No inference is attached to a discovered pattern.

Required fields are questions (distinct aliases), resolution (what counts
as different), allocation ("occurrence" for one per category per look or
"equal_look" to split one unit among supported categories), and mode ("fixed"
for specified questions or "screened" for exploration). Optional fields:

* categories maps names to a partition of aliases. Each category is a union
  of the eligible constituent traits. Without it the aliases are distinct.
* population lists the registered appearances to examine. Defaults to all.
  groups and families map analytical group names to lists in population.
  Membership is a supplied scenario, never an inferred design identity.
  An overlap enters each local distribution and only once in the union.
  effort={"looks": 2, "max_subsets": 500} compares group richness for
  uniformly selected subsets of complete looks without replacement.
* For a fixed question only, stability={"first": "early", "second": "late",
  "category": "opening", "bounds_pp": [-5, 5], "prespecified": True,
  "justification": "..."} compares the change in look prevalence to supplied
  limits in percentage points. The example limits are purely hypothetical.
* dimensions maps a named comparable scope to category names. Jaccard
  compares appearance-level propositions at the same measurement scope.
  Declare only comparable dimensions. No image-region matching is inferred.
* order accepts a named sequence.orders.scenario without assignments after
  sequence.with_orders. Only a full untied order supports first occurrences.
* search={"combinations": [["A","B"], ["A","C"]]} asks about specified
  conjunctions. Screened searches also accept {"widths":[2,3]} instead.
  Record known dependencies=[{"traits":["A","B"], "reason":"..."}].
  They block missing-combination leads and flag observed combinations.
* alternatives is a list of {"name": ..., "reason": ..., "changes": {...}}.
  Each changes the base settings independently, replacing complete fields
  except questions, mode, stability, history and alternatives. history records earlier
  result IDs and reasons as [{"id": ..., "reason": ...}]. Use screened mode
  for changes informed by previous results. For other eligibility choices
  rebuild the dataset with those explicit scenarios and keep both outputs.
"""

from hashlib import sha256
import json
from pathlib import Path

from .diversity import describe, groups
from .evidence import fields, label, merge, names, snapshot
from .search import placement_reference, search

__all__ = ["analyze", "placement_reference"]
METHOD = "discovery-v1/sha256:" + sha256(b"".join(
    path.read_bytes() for path in sorted(Path(__file__).parent.glob("*.py")))).hexdigest()
SETTINGS = {"categories", "population", "resolution", "allocation", "groups", "families",
            "dimensions", "order", "effort", "search", "dependencies"}
LIMITS = [
    "One event and declared appearances only. No census, causal interpretation or generalization.",
    "Supported category appearances supply mass. Empty and unresolved-only looks supply none. "
    "Visibility and classification errors may change concentration, contributions and rankings.",
    "Look shares may overlap. Bounds cover unresolved labels under the selected eligibility scenario only.",
    "Simpson concentration compares independent draws with replacement from allocated mass.",
    "Groups, families and comparable dimensions are analytical assumptions. Similarity cannot establish identity.",
    "Candidate leads only. Statistical inference and meaningful stability are withheld. The search history "
    "and independence of evidence require separate review. No calibration or design importance is inferred.",
]


def _order(dataset, spec, population):
    if "order" not in spec:
        return None
    from ..sequence.orders import context_of, scenario

    if set(population) != set(dataset["appearances"]):
        raise ValueError("Sequence contributions need the full registered population")
    if "assignments" in spec["order"]:
        raise ValueError("Use measured statuses only for first occurrences")
    context = context_of(dataset)
    selected = scenario(spec["order"], context)
    selected["context_digest"] = context["digest"]
    if selected["positions"] is not None and any(not isinstance(x, str) for x in selected["positions"]):
        selected["withheld_reason"] = "Gaps or ties preclude first occurrence comparisons."
    return selected


def _categories(spec, aliases):
    supplied = spec.get("categories", {a: [a] for a in aliases})
    if not isinstance(supplied, dict):
        raise ValueError("Expected categories mapped to aliases")
    result = {label(t): names(items, aliases) for t, items in sorted(supplied.items())}
    if sorted(a for items in result.values() for a in items) != sorted(aliases):
        raise ValueError("Declare each alias in exactly one category")
    return result


def _validate(spec, population, categories):
    label(spec["resolution"])
    if spec["allocation"] not in ("occurrence", "equal_look"):
        raise ValueError("Choose occurrence or equal_look allocation")
    for key in ("groups", "families"):
        if key in spec:
            groups(spec[key], population)
    dimensions = spec.get("dimensions", {})
    if not isinstance(dimensions, dict):
        raise ValueError("Expected named dimensions")
    for key, traits in dimensions.items():
        label(key)
        names(traits, categories)
    if "effort" in spec:
        fields(spec["effort"], {"looks", "max_subsets"})
        if not spec.get("groups") or any(type(v) is not int or v <= 0 for v in spec["effort"].values()):
            raise ValueError("Matched effort needs groups, a positive subset size and enumeration budget")
    if "stability" in spec:
        check = spec["stability"]
        fields(check, {"first", "second", "category", "bounds_pp", "prespecified", "justification"})
        names([check["first"], check["second"]], spec.get("groups", {}))
        names([check["category"]], categories)
        label(check["justification"])
        bounds = check["bounds_pp"]
        if (spec["mode"] != "fixed" or check["prespecified"] is not True
                or not isinstance(bounds, list) or len(bounds) != 2
                or any(type(v) not in (int, float) for v in bounds)
                or not -100 <= bounds[0] < 0 < bounds[1] <= 100):
            raise ValueError("Use fixed, justified, prespecified limits around zero in percentage points")


def _run(dataset, columns, evidence, spec):
    categories = _categories(spec, evidence)
    registered = dataset["appearances"]
    population = sorted(names(spec.get("population", registered), registered, empty=True))
    _validate(spec, population, categories)
    selected = _order(dataset, spec, population)
    withheld = {a: v["withheld_reason"] for a, v in evidence.items() if v["withheld_reason"]}
    matrix = {trait: {look: merge([columns[a][look] for a in aliases]) for look in population}
              for trait, aliases in categories.items() if withheld.keys().isdisjoint(aliases)}
    summary = dict(unit="appearance", mode=spec["mode"], population=population,
                   outside_population=sorted(set(registered) - set(population)),
                   categories=categories, resolution=spec["resolution"], order=selected,
                   settings=spec, withheld=withheld, diversity=None)
    if not withheld:
        order = selected["positions"] if selected and not selected["withheld_reason"] else None
        summary["diversity"] = describe(matrix, population, spec, order)
    if "search" in spec:
        summary["search"] = search(spec, categories, matrix, population, evidence)
    elif "dependencies" in spec:
        raise ValueError("Declare a search for the dependency check")
    return summary


def _read(dataset, aliases):
    event = label(dataset["event_id"])
    looks = names(dataset["appearances"], empty=True)
    evidence, columns, signatures, assignments = {}, {}, set(), {}
    for alias in aliases:
        info, column = snapshot(event, looks, dataset["questions"][alias])
        signature = tuple(info[k] for k in ("feature_id", "basis", "unit", "qualifier", "family_id", "value"))
        if signature in signatures:
            raise ValueError("Repeated measurement proposition under different aliases")
        signatures.add(signature)
        for target, value in info["assignments"][info["scenario"]].items():
            if assignments.setdefault(target, value) != value:
                raise ValueError("Conflicting eligibility across measurements")
        evidence[alias], columns[alias] = info, column
    return evidence, columns


def _highlights(run):
    result = {}
    if run["diversity"]:
        d = run["diversity"]
        result["leaders"] = (d["distribution"]["metrics"] or {}).get("leaders")
        result["closest"] = {key: v["closest"] for key, v in d["similarity"].items()}
        if "groups" in d:
            local = d["groups"]["local"]
            result["group_richness"] = {k: (v["metrics"] or {}).get("richness") for k, v in local.items()}
    if "search" in run:
        result["trials"] = [dict(traits=v["traits"], outcome=v["outcome"], rank=v.get("rank"))
                            for v in run["search"]["trials"]]
    return result


def _analyze(dataset, request):
    from ..observations.storage import dump

    fields(request, {"questions", "resolution", "mode", "allocation"},
           SETTINGS | {"alternatives", "history", "stability"})
    if request["mode"] not in ("fixed", "screened"):
        raise ValueError("Declare fixed questions or screened hypotheses")
    if not isinstance(request.get("history", []), list) or not isinstance(request.get("alternatives", []), list):
        raise ValueError("Expected lists of history and alternatives")
    for item in request.get("history", []):
        fields(item, {"id", "reason"})
        label(item["id"])
        label(item["reason"])
    aliases = names(request["questions"], dataset["questions"])
    evidence, columns = _read(dataset, aliases)
    spec = {k: v for k, v in request.items() if k in SETTINGS or k in ("mode", "stability")}
    summary = _run(dataset, columns, evidence, spec)
    summary.update(evidence=evidence, alternatives=[], highlights=_highlights(summary),
                   registered=len(dataset["appearances"]), status="candidate_only",
                   inference=None, scenarios={k: v["scenario"] for k, v in evidence.items()})
    pins = [evidence[a]["pin"] for a in aliases]
    seen = set()
    for alt in request.get("alternatives", []):
        fields(alt, {"name", "reason", "changes"})
        fields(alt["changes"], set(), SETTINGS)
        name = label(alt["name"])
        if name in seen or not alt["changes"]:
            raise ValueError("Supply distinct alternative names and explicit changes")
        seen.add(name)
        run = _run(dataset, columns, evidence, dict(spec, **alt["changes"]))
        run.update(name=name, reason=label(alt["reason"]), highlights=_highlights(run))
        summary["alternatives"].append(run)
    for run in [summary] + summary["alternatives"]:
        if run["order"]:
            pins.extend(p for p in run["order"]["pins"] if p not in pins)
    d = summary["diversity"]
    summary["case_scope"] = ("Contributors to the base diversity allocation, eligible looks with no positive "
                             "or open category, and looks with any open category. Each combination has "
                             "its own appearance pointers in search.trials[].counts.")
    support = d["distribution"]["contributors"] if d else []
    unresolved = d["unresolved"] if d else summary["population"]
    counter = sorted(set(d["eligible"]) - set(support) - set(unresolved)) if d else []
    limits = list(LIMITS)
    if summary["withheld"]:
        limits.append("Diversity withheld. Only combinations independent of withheld questions can be assessed.")
    if summary["order"] and summary["order"]["withheld_reason"]:
        limits.append(summary["order"]["withheld_reason"])
    event = dataset["event_id"]
    result = dict(module="discovery", kind="discovery" if "search" in spec else "diversity",
                  method=METHOD, event_id=event, request=request, question_ids=aliases, pins=pins,
                  support=support, counterexamples=counter, unresolved=unresolved, summary=summary,
                  limitations=limits)
    result["id"] = "discovery:" + sha256(dump(result).encode()).hexdigest()
    return dict(event_id=event, results=[result], limitations=limits)


def analyze(dataset, request):
    """Return a detached replayable analysis. Recheck live inputs before reuse."""
    from ..observations.storage import dump

    try:
        # Sorting keys here also makes trial and group output independent of
        # insertion order after storage and replay.
        data, config = json.loads(dump([dataset, request]))
        if [data, config] != [dataset, request]:
            raise ValueError("Expected finite JSON with string keys")
        return _analyze(data, config)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("Malformed measurement dataset or discovery request") from exc
