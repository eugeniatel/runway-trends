"""D44, D63–68 and D175–180. Draft a description of exactly two named events.

    from runway_core.compare import findings
    draft = findings.summarize(pair, results, {})
    selected = findings.summarize(pair, results, {"exploratory": ["skirt"]})

Pass a freshly aligned pair and the list of rows replayed by compare. Omit
the request for the same result as {}. Optional exploratory names matches
selected after inspection. It can only add a qualification. No supplied prose
or proposed conclusions are accepted. Use compare.recheck on the entire
packet before reuse. This projection has no database access or replay power.

Returned keys
* status, request, events and questions identify the draft, named populations,
  match status, local aliases, scenarios and measurement pins. Follow each
  alias into the side's dataset for scope, members, exclusions and slot links
  to inputs, views and review revisions. Check pair.matches for the original
  alignment reasons and cautions. blocked_questions includes unrequested ones.
* evidence indexes distinct source rows by ID. Its appearance references are
  local to each event and can overlap across units. Follow the ID into results
  for the exact request, pins, search settings, limits and full unit ledgers.
  repeats counts extra copies of identical IDs. Incompatible reuse is an error.
* findings contains one statement per comparison. id names its primary source.
  row_ids includes all contributing rows. counts and selected_presence describe
  the selected rosters. contrast covers the outer limits across any submitted
  eligibility checks, in percentage points, right minus left. sensitivity_ids
  index those checks. family_omissions identifies the cases omitted from
  each conditional check. Joint counts use only the declared joint opportunities.
  Design comparisons count named local bases, distinguishing any vs all eligible
  variants. Their appearance references describe executions and coverage gaps.
* sections indexes finding IDs. shared, neither and one_sided require consistent
  evidence across the reported assignments. A shared feature can differ in share.
  Exploratory selections have their own section. exceptions retains contrary
  cases and any positives on the lower-share side. hypotheses are questions.
  alternatives are untested mechanisms and independent checks.
* priorities separates synthesis readiness and investigation, with ties by ID.
  limitations applies to the whole draft. No independent performance is inferred.
"""

from collections import defaultdict
import json

from . import _checks as checks
from . import _draft as draft
from ._checks import ROLES, SIDES, check, dump

__all__ = ["summarize"]

LIMITS = (
    "Only the two registered event populations and declared opportunities are compared.",
    "Bounds cover missing classifications and the indicated assignments, conditional on accepted "
    "labels. Intermediate values may be unattainable. Omitted looks and measurement errors remain open.",
    "Check the referenced alignment and row limitations. Repeated designs, aliases and linked "
    "analyses supply no independent replications. Case references can overlap across units.",
    "Only submitted analyses and selection flags are known. Independent accuracy and design "
    "relevance remain unassessed. No wider population, time series or causal claim is evaluated.",
)


def _group(row, questions):
    """Identify the proposition without relying on local names or the row ID."""
    names = row["question_ids"]
    if any(questions[n]["status"] == "blocked" for n in names):
        return "blocked", row["id"]
    pins = sorted(tuple(questions[n][s]["pin"]["revision"] for s in SIDES) for n in names)
    if (row["module"], row["kind"]) in (("measures", "prevalence"), ("sensitivity", "sensitivity")):
        return "prevalence", dump(pins)
    if (row["module"], row["kind"]) == ("patterns", "cooccurrence"):
        request = row["request"]
        scope = {k: request.get(k) for k in ("unit", "side", "pairs")}
        scope.update({k: request.get(k, False) for k in ("same_region", "same_state", "same_view")})
        return "joint", dump([pins, scope])
    if (row["module"], row["kind"]) == ("patterns", "designs"):
        request = row["request"]
        return "designs", dump([pins, request["mode"], request["left"], request["right"]])
    return "specialized", dump({k: v for k, v in row.items() if k != "id"})


def _rate(item, group, questions, pair):
    from ..contract import outer_limits

    measure = item["measure"]
    validate = {"joint": checks.joint, "designs": checks.designs, "prevalence": checks.prevalence}[measure]
    row = group[0]
    contrasts, omissions = [], []
    populations = {s: [] for s in SIDES}
    selected = None
    for source in group:
        counts = validate(source, pair)
        c = checks.comparison(source, counts)
        check(selected is None or dump(counts) == dump(selected), "Conflicting counts for one comparison")
        selected = counts
        contrasts.append(c)
        summary = source["summary"]
        if source["kind"] == "sensitivity" or "envelope" in summary:
            item["sensitivity_ids"].append(source["id"])
            contrasts.append(draft.envelope(summary))
            for side in SIDES:
                if "joint_scenarios" in summary:
                    ledgers = summary["joint_scenarios"][side]["cases"]
                else:
                    ledgers = summary.get("ledgers", {}).get(side, {}).values()
                populations[side].extend(r["counts"] for r in ledgers)
            for _, alternative in sorted(summary.get("families", {}).get("alternatives", {}).items()):
                omitted = alternative["omitted"]
                check(set(omitted) <= set(SIDES) and all(
                    checks.ids(omitted[s]) <= set(pair[s]["appearances"]) for s in omitted),
                    "Family omission outside the named events")
                omissions.append(dict(row_id=source["id"], omitted=omitted,
                                      contrast=draft.envelope(alternative)))
            if "orders" in summary:
                item["cautions"].append("Position and run checks are separate from prevalence.")
        if source["status"] == "withheld":
            contrasts.append(draft.withheld())

    item["contrast"] = result = outer_limits([dict(contrast=c) for c in contrasts])
    item["counts"] = {s: draft.project(selected[s]) if selected[s] else None for s in SIDES}
    item["selected_presence"] = draft.presence({s: [selected[s]] for s in SIDES})
    for s in SIDES:
        populations[s].append(selected[s])
    item["presence"] = draft.presence(populations)
    if item["presence"] != item["selected_presence"]:
        item["cautions"].append("The support for presence or absence depends on eligibility.")
    if omissions:
        item["family_omissions"] = omissions
    if result["direction"] == "withheld":
        item["status"] = "withheld"
        item["cautions"].append("At least one comparison is unavailable. Retain each roster separately.")
        return
    item["status"] = {"higher": "differences", "lower": "differences", "equal": "equal_shares",
                      "unresolved": "inconclusive"}[result["direction"]]
    profiles = [questions[n][s] for n in row["question_ids"] for s in SIDES]
    bases = {p["basis"] for p in profiles}
    item["basis"] = next(iter(bases)) if len(bases) == 1 else "mixed"
    if measure == "designs":
        item.update(unit="base_design", mode=row["summary"]["mode"])
        item["cautions"].append("Base and variant groupings are local assumptions. The case lists "
                                "identify appearances of executions and gaps.")
    elif measure == "joint":
        summary = row["summary"]
        item.update(unit=summary["unit"], timing=summary["timing"])
        item["same_region"] = row["request"].get("same_region", False)
        item["side"] = row["request"].get("side")
        item["cautions"].append("Joint support alone cannot establish dependence or intent.")
        if item["timing"] == "across_states":
            item["cautions"].append("The two traits can occur in different states or views.")
        if item["unit"] == "participant_pair":
            item["cautions"].append("Only the declared participant pairs enter each event's count.")
    else:
        item["unit"] = profiles[0]["unit"]
    if any(len(p["scenarios"]) > 1 for p in profiles) and not item["sensitivity_ids"]:
        item["status"], item["presence"], item["contrast"] = "withheld", "withheld", draft.withheld()
        item["cautions"].append("Other eligibility scenarios exist. Supply the sensitivity comparison.")
    if any(c["unresolved"] for c in item["counts"].values()):
        item["cautions"].append("Unresolved eligible units remain in each denominator.")
    if omissions:
        item["cautions"].append("Family omissions change the populations and use assumed groupings.")
        if any(c["contrast"]["direction"] != result["direction"] for c in omissions):
            item["status"] = "inconclusive"
            item["family_sensitive"] = True
            item["cautions"].append("A family omission changes or removes the direction.")


def _finding(measure, group, questions, pair, events, exploratory):
    group.sort(key=lambda r: (r["kind"] == "sensitivity", r["id"]))
    row = group[0]
    names = sorted({n for r in group for n in r["question_ids"]})
    searched = any(r["status"] == "exploratory" or r["request"].get("purpose") == "exploratory"
                   for r in group) or bool(exploratory.intersection(names))
    item = dict(id=row["id"], row_ids=[r["id"] for r in group], question_ids=names,
                measure=measure, selection="exploratory" if searched else "descriptive",
                status="scoped_evidence", contrast=None, sensitivity_ids=[], cautions=[])
    if measure == "blocked":
        item["status"] = "blocked"
    elif measure in ("prevalence", "joint", "designs"):
        _rate(item, group, questions, pair)
    elif row["status"] == "withheld":
        item["status"] = "withheld"
    else:
        item["cautions"].append("Keep the original units and scope. Case pointers cannot supply a rate.")
    if searched:
        item["cautions"].append("Selection was exploratory. Confirmation needs independent evidence.")
    if any(questions[n]["caution_count"] for n in names):
        item["cautions"].append("Check the alignment cautions for these questions.")
    item["cautions"] = list(dict.fromkeys(item["cautions"]))
    item["statement"] = draft.statement(item, row, events)
    return item


def _organize(items, evidence):
    sections = {s: [] for s in ("shared", "neither", "one_sided", "differences", "equal_shares",
                                "inconclusive", "blocked", "withheld", "scoped_evidence", "exploratory")}
    exceptions, hypotheses, alternatives = [], [], []
    readiness, investigation = [], []
    for item in items:
        key, status = item["id"], item["status"]
        held = status in ("blocked", "withheld")
        exploratory = item["selection"] == "exploratory"
        sections["exploratory" if exploratory and not held else status].append(key)
        if not (exploratory or held):
            presence = item.get("presence")
            if presence in ("both", "neither", "left_only", "right_only"):
                section = {"both": "shared", "neither": "neither"}.get(presence, "one_sided")
                sections[section].append(key)
        if not held:
            cases = evidence[key]
            lower = {"higher": "left", "lower": "right"}.get((item["contrast"] or {}).get("direction"))
            positive = {}
            if item["measure"] != "designs" and lower and cases["support"][lower]:
                positive[lower] = cases["support"][lower]
            if positive or any(cases["counterexamples"].values()):
                exceptions.append(dict(id=key, counterexamples=cases["counterexamples"],
                                       positives_on_lower_side=positive))
        hypothesis, mechanism, test = draft.challenge(item["measure"], status)
        hypotheses.append(dict(id=key, question=hypothesis))
        alternatives.append(dict(id=key, possible_explanation=mechanism, independent_check=test))
        tier = ("hold" if held else "qualified" if item["cautions"] or status == "inconclusive"
                else "descriptive")
        readiness.append(dict(id=key, tier=tier, reason=status))
        action = ("reconcile" if held else "check_direction" if status == "inconclusive" else
                  "check_cases" if item["cautions"] else "routine_audit")
        investigation.append(dict(id=key, tier=action, reason=test))
    readiness.sort(key=lambda r: ("descriptive", "qualified", "hold").index(r["tier"]))
    investigation.sort(key=lambda r: ("reconcile", "check_direction", "check_cases",
                                     "routine_audit").index(r["tier"]))
    return dict(sections=sections, exceptions=exceptions, hypotheses=hypotheses, alternatives=alternatives,
                priorities=dict(synthesis=readiness, investigation=investigation))


def summarize(pair, results, request=None):
    """Return a detached, finite JSON draft. Raise ValueError on incompatible inputs."""
    try:
        request = {} if request is None else request
        check(isinstance(request, dict) and set(request) <= {"exploratory"},
              "Only exploratory selection flags are supported")
        events, questions = checks.populations(pair)
        exploratory = checks.ids(request.get("exploratory", []))
        check(exploratory <= questions.keys(), "Unknown exploratory question")
        rows, repeats = checks.rows(results, pair)
        evidence, groups = {}, defaultdict(list)
        for row in rows:
            groups[_group(row, questions)].append(row)
            evidence[row["id"]] = dict(module=row["module"], kind=row["kind"], status=row["status"],
                                       question_ids=row["question_ids"], limitation_count=len(row["limitations"]),
                                       **{role: row[role] for role in ROLES})
        items = [_finding(kind, group, questions, pair, events, exploratory)
                 for (kind, _), group in groups.items()]
        items.sort(key=lambda f: f["id"])
        output = dict(status="draft", request=request, events=events, questions=questions,
                      blocked_questions=[n for n in questions if questions[n]["status"] == "blocked"],
                      findings=items, evidence=evidence, repeats=repeats,
                      limitations=list(LIMITS), **_organize(items, evidence))
        return json.loads(dump(output))
    except (KeyError, AttributeError, TypeError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed comparison inputs") from exc
