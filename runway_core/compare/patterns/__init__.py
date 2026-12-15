"""D133–152, D169–180. Compare evidence from two aligned, fixed events.

Pass analyze(pair, request) a freshly built alignment. One row preserves the
request, typed pins, separate case ledgers and both Phase 6 results under
summary.within. Appearance, target, family, node and link IDs are local.

    {"kind":"cooccurrence","questions":["skirt","coat"],"unit":"appearance"}

Question order fixes the two trait roles inside each event. The outer left
and right refer to events. The only cross-event rate contrast is right minus
left in percentage points. Phase 6 options same_view, same_state, same_region,
side and dependency apply to both. For unit="participant_pair", pass separate
opportunity lists, e.g. "pairs":{"left":[["a","b"]],"right":[["x","y"]]}.
Conditional rates concern the constituent predicates. The joint counts also
require any requested placement and timing restrictions. contrast describes
the selected populations. envelope spans all compatible pairs of submitted
eligibility scenarios, whose cases and conflicts appear in joint_scenarios.

    {"kind":"designs","trait":"split","mode":"any",
     "reference":"forked front","alignment":"same component and depth",
     "alternative":"shared trim on different cuts",
     "left":{"base":["v1","v2"]},"right":{"other":["v3"]}}

Only the trait is aligned. Each plan names its own local base_design and
variant membership aliases. They supply context within that event only.
Any/all refers to eligible executions of each supported named base. The
appearance pointers identify contributing trait readings including contrary
executions. They are not the design denominator.

    {"kind":"transformations","axes":{"front":"presentation"},
     "left":{"nodes":{"A":{"front":"ea"},"B":{"front":"eb"}},
             "links":{"ab":{"reference":"A","target":"B",
               "selection":"first example","alignment":"front waist",
               "alternative":"pose"}}},
     "right":{"nodes":{"X":{"front":"ex"},"Y":{"front":"ey"}},
              "links":{"xy":{"reference":"X","target":"Y",
                "selection":"matched example","alignment":"front waist",
                "alternative":"pose"}}},
     "correspondences":{"opening":{"left":"ab","right":"xy",
       "reference":"meeting fronts","alignment":"same waist landmarks",
       "alternative":"camera angle"}}}

Use common question names for axes, node fields, and optional Phase 6
transition axis and action. Only a checked local transition can describe a
witnessed action. Name each link in a correspondence. For participant relations
also give each correspondence "roles" mapping left and right to local
participant ID -> common role, in each event. Reference descriptions must
agree independently of names. Compare each axis separately. An unchanged
positive can show resemblance. A shared D16 operation requires adjudicated
operation evidence on both targets. Case pointers cover both endpoints and
can overlap across axes, units or links. No joint configuration, prevalence,
design identity or chronology follows from these selected contrasts.

Optional purpose is systematic or exploratory. Co-occurrence defaults to
systematic, selected comparisons to exploratory. Rebuild and replay via
compare before reuse. Nothing here establishes completeness or performance.
"""

from hashlib import sha256
import json
from pathlib import Path


__all__ = ["analyze"]
METHOD = "patterns-v1/sha256:" + sha256(b"".join(
    path.read_bytes() for path in sorted(Path(__file__).parent.glob("*.py")))).hexdigest()
SIDES = ("left", "right")
CASES = ("support", "counterexamples", "unresolved")


def _alignment(pair, questions):
    from ...styling.checks import names

    aliases = {side: {} for side in SIDES}
    cautions = []
    for name in names(questions):
        match = pair["matches"][name]
        if match["status"] != "comparable":
            raise ValueError("Blocked match " + name + ". " + " ".join(match.get("reasons", [])))
        cautions.extend(name + ". " + item for item in match.get("cautions", []))
        for side in SIDES:
            aliases[side][name] = match[side]
        a, b = (pair[side]["questions"][match[side]]["payload"] for side in SIDES)
        if any(a[k] != b[k] for k in ("feature_id", "unit", "level", "basis", "qualifier", "value",
                                     "methodology", "target_unit")):
            raise ValueError("Incompatible measurement definitions for " + name)
        if a["family_id"] or b["family_id"]:
            raise ValueError("Family membership is local to each event")
    for mapping in aliases.values():
        names(list(mapping.values()))
    return aliases, cautions


def _joint(pair, request, aliases):
    from ..joint import alternatives
    from ... import cooccurrence
    from ...styling.checks import fields

    fields(request, ("kind", "questions", "unit"),
           ("purpose", "same_state", "same_view", "same_region", "dependency", "pairs", "side"))
    if len(request["questions"]) != 2:
        raise ValueError("Specify two distinct common questions")
    if "pairs" in request:
        fields(request["pairs"], SIDES)
    within = {}
    for side in SIDES:
        a, b = (aliases[side][q] for q in request["questions"])
        spec = {k: v for k, v in request.items() if k not in ("kind", "questions", "pairs")}
        if "pairs" in request:
            spec["pairs"] = request["pairs"][side]
        row, = cooccurrence.analyze(pair[side], dict(spec, left=a, right=b))["results"]
        within[side] = row
    a, b = (within[side]["summary"] for side in SIDES)
    if any(a[k] != b[k] for k in ("grain", "unit", "timing")):
        raise ValueError("Different participant or timing scopes")
    counts = {side: row["summary"]["joint"] for side, row in within.items()}
    cases = {key: {side: row[key] for side, row in within.items()} for key in CASES}
    summary = dict(counts, unit=a["unit"], grain=a["grain"], timing=a["timing"],
                   question_roles=dict(zip(SIDES, request["questions"])), **alternatives(pair, within))
    limits = ["Compare joint shares on the eligible units of each event. "
              "Cells and conditional rates concern the two traits in request order. "
              "Differences in joint share do not measure dependence."]
    if len(summary["alternatives"]) > 1:
        limits.append("The selected contrast is conditional. Use the envelope across compatible "
                      "eligibility assignments for conclusions spanning the submitted alternatives.")
    return within, summary, cases, limits


def _analyze(pair, request):
    from ..contract import contrast
    from ...observations.storage import dump

    canonical = json.loads(dump(request))
    if not isinstance(request, dict) or canonical != request:
        raise ValueError("Expected a finite JSON object")
    request = canonical
    if pair["left"]["event_id"] == pair["right"]["event_id"]:
        raise ValueError("Compare two distinct events")
    kind = request["kind"]
    purpose = request.get("purpose", "systematic" if kind == "cooccurrence" else "exploratory")
    if purpose not in ("systematic", "exploratory"):
        raise ValueError("Choose systematic or exploratory")
    if kind == "cooccurrence":
        questions, run = request["questions"], _joint
    elif kind == "designs":
        from .designs import designs
        questions, run = [request["trait"]], designs
    elif kind == "transformations":
        from .transformations import axes_and_actions, transformations
        questions, run = axes_and_actions(request), transformations
    else:
        raise ValueError("Choose cooccurrence, designs or transformations")
    aliases, cautions = _alignment(pair, questions)
    within, summary, cases, limits = run(pair, request, aliases)
    if kind == "transformations":
        withheld = not summary["assessed_axes"]
    else:
        summary["contrast"] = contrast(*(summary[s] or {"withheld_reason": "No estimate"} for s in SIDES))
        summary["order"] = "right minus left"
        withheld = summary.get("envelope", summary["contrast"])["direction"] == "withheld"
        limits.append("Bounds cover missing classifications in the selected populations only.")
    summary.update(within=within, purpose=purpose)
    limits.extend(pair.get("limitations", []))
    limits.extend(cautions)
    pins = {}
    for side in SIDES:
        for alias in aliases[side].values():
            pin = pair[side]["questions"][alias]["pin"]
            pins[dump(pin)] = pin
        for pin in within[side]["pins"]:
            pins[dump(pin)] = pin
        limits.extend(side + " event. " + item for item in within[side]["limitations"])
    limits = list(dict.fromkeys(limits))
    status = "withheld" if withheld else "exploratory" if purpose == "exploratory" else "descriptive"
    row = dict(module="patterns", method=METHOD, kind=kind, request=request, question_ids=questions,
               status=status, pins=list(pins.values()), summary=summary, limitations=limits, **cases)
    row["id"] = "patterns-" + sha256(dump(row).encode()).hexdigest()
    return json.loads(dump(dict(results=[row], limitations=limits)))


def analyze(pair, request):
    """Return one deterministic JSON result. Reject blocked or incompatible requests."""
    try:
        return _analyze(pair, request)
    except (TypeError, KeyError, AttributeError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("Incomplete or incompatible pattern request. " + str(exc)) from exc
