"""Descriptive D38 and D44 bounds. Only current, scoped adjudications can resolve a unit."""

from collections import Counter, defaultdict

from research import metrics

from .. import observations as obs
from ..observations.storage import atomic, dump, rows, text
from ..values import validate_answer
from .roster import current_reviews, review_gap
from .storage import append, require
from .units import classify, validate_units


def _heads(db, event_id, roster, stage):
    # Keep invalid heads for diagnosis only, never fall back to older answers.
    readings = rows(db, """SELECT r.*,h.valid
        FROM obs_heads h JOIN obs_readings r USING(event_id,revision_id)
        WHERE r.event_id=? AND r.feature_id=? AND r.stage=? AND r.basis=?
          AND r.qualifier=? AND r.family_id IS ? ORDER BY r.revision_id""",
        (event_id, roster["feature_id"], stage, roster["basis"], roster["qualifier"], roster["family_id"]))
    return {(r["appearance_id"], r["entity_id"], r["region"], r["side"], r["state_id"]): r
            for r in readings}


def _assessments(db, event_id, feature):
    checks = defaultdict(list)
    for row in rows(db, """SELECT a.target_id,a.view_id,a.match_revision,a.revision,
                a.visibility,a.adequate,a.measurable,m.capture_id,s.source_id,r.state_id
            FROM evidence_assessments a JOIN evidence_targets t USING(event_id,target_id)
            JOIN evidence_current_matches m USING(event_id,appearance_id,view_id,match_revision)
            JOIN evidence_reviews r USING(event_id,appearance_id,view_id,match_revision)
            JOIN evidence_views v USING(event_id,view_id,capture_id)
            JOIN evidence_slots s USING(event_id,slot_id,capture_id)
            WHERE a.event_id=? AND t.feature=? AND NOT EXISTS (
                SELECT 1 FROM evidence_assessments n WHERE n.event_id=a.event_id
                AND n.target_id=a.target_id AND n.view_id=a.view_id AND n.revision>a.revision)
            ORDER BY a.target_id,a.view_id""", (event_id, feature)):
        checks[row["target_id"]].append(row)
    return checks


def inputs(db, event_id, roster, stage="adjudication"):
    """Pin missing cells as well as revisions so a newly answered question invalidates a result."""
    if stage not in ("draft", "adjudication"):
        raise ValueError("Choose drafts for review or adjudications for descriptive measurement")
    validate_units(roster, roster["slots"])
    heads = _heads(db, event_id, roster, stage)
    checks = (_assessments(db, event_id, roster["feature_id"])
              if stage == "adjudication" and roster["basis"] == "visual" else {})
    result = []
    for slot in roster["slots"]:
        key = tuple(slot[k] for k in ("appearance_id", "entity_id", "region", "side", "state_id"))
        head = heads.get(key)
        assessments = [item for item in checks.get(slot["target_id"], [])
                       if slot["state_id"] is None or item["state_id"] == slot["state_id"]]
        row = dict(slot, revision_id=None, status="not_examined", assessments=assessments,
                   evidence=[], review_pins=[], claim_pins=[], value=None, alternatives=[],
                   uncertainty=None, run_id=None, feature_id=roster["feature_id"], stage=stage,
                   qualifier=roster["qualifier"], family_id=roster["family_id"], basis=roster["basis"])
        if stage == "adjudication":
            # New reviewer streams need not supersede an existing revision.
            # Pin their membership so even an unanswered cell can become stale.
            reviews = current_reviews(db, event_id, row) if slot["entity_id"] else {}
            row["current_review_pins"] = sorted(reviews)
        if not slot["entity_id"]:
            row["source"] = "unmapped"
        elif not head:
            row["source"] = "missing"
        else:
            # Always use the pinned observation revision. A snapshot token
            # with the same integer belongs to a different namespace.
            item = obs.detail(db, event_id, head["revision_id"])
            for field in ("revision_id", "rule_revision", "author", "origin", "method", "methodology",
                          "run_id", "value", "alternatives", "uncertainty", "missing", "reason",
                          "negative_coverage"):
                row[field] = item[field]
            row["recorded_status"] = item["status"]
            row["review_pins"] = [d["input_id"] for d in item["dependencies"] if d["role"] == "review"]
            row["claim_pins"] = [d["input_id"] for d in item["dependencies"] if d["role"] == "attribution"]
            row["evidence"] = [{k: e[k] for k in ("revision_id", "view_id", "match_revision",
                               "capture_id", "side", "visibility", "role", "state_id", "source_id",
                               "clue", "limitation")} for e in item["evidence"]]
            if (not head["valid"] or not item["current"]
                    or head["rule_revision"] != roster["rule_revision"]):
                row["source"] = "stale"
            elif stage == "adjudication" and item["origin"] != "human":
                row["source"] = ("unspecified_adjudication" if item["origin"] == "unspecified"
                                 else "nonhuman_adjudication")
            elif stage == "adjudication" and (gap := review_gap(row["review_pins"], reviews)):
                row["source"] = gap
            else:
                try:
                    validate_answer(item["feature_id"], item["qualifier"], item["status"], item["value"])
                except ValueError as exc:
                    row.update(source="invalid_answer", issue=str(exc))
                else:
                    row.update(status=item["status"], source=stage)
        result.append(row)
    return result


def _scenarios(data, assignments):
    disputed = {s["target_id"] for s in data if s["eligibility"] == "unknown"}
    if not disputed:
        if assignments is not None:
            raise ValueError("Only disputed eligibility takes scenario assignments")
        return {"fixed": {}}
    if not isinstance(assignments, dict) or not assignments:
        raise ValueError(f"Supply named eligibility scenarios for {sorted(disputed)}")
    for name, values in assignments.items():
        text(name)
        if (not isinstance(values, dict) or set(values) != disputed
                or any(type(v) is not bool for v in values.values())):
            raise ValueError("Assign a boolean to every disputed target and no other targets")
    return assignments


def _opportunity(roster, row, assignment):
    reason = None
    if row["eligibility"] == "excluded":
        reason = "roster"
    elif not assignment.get(row["target_id"], True):
        reason = "scenario"
    elif row["status"] == "not_applicable":
        if row["eligibility"] == "unknown":
            raise ValueError("Cannot include an inapplicable reading without a conditional answer")
        reason = "adjudication"
    status = "not_applicable" if reason else row["status"]
    clear = {e["side"] for e in row["evidence"] if e["role"] == "support" and e["visibility"] == "clear"}
    whole_support = (row["basis"] == "claim" or bool(clear & {"both", "unspecified"})
                     or {"left", "right"} <= clear)
    fields = ("slot_id", "appearance_id", "target_id", "entity_id", "entity_kind", "subject_id",
              "owner_id", "participants", "predicate", "region", "side", "state_id", "revision_id",
              "independence_revision", "source", "opportunity_key", "value", "qualifier", "run_id",
              "uncertainty", "alternatives", "missing", "negative_coverage")
    return dict({k: row[k] for k in fields if k in row}, status=status, exclusion=reason,
                whole_support=whole_support,
                trait_status="not_applicable" if reason else classify(roster["policy"], row),
                adequate=any(c["adequate"] for c in row["assessments"]),
                inspected=any(c["visibility"] != "unexamined" for c in row["assessments"]),
                states=sorted({e["state_id"] for e in row["evidence"] if e["state_id"] is not None}))


def _unresolved(statuses):
    for state in ("conflicting", "indeterminate", "not_observable", "not_examined"):
        if state in statuses:
            return state
    return "indeterminate"


def _bilateral(sides, field, feature):
    """D20/D28. An excluded or unseen side cannot prove a look negative."""
    if len(sides) != 2 or {s["side"] for s in sides} != {"left", "right"}:
        raise ValueError("Need exactly one opportunity per wearer side")
    statuses = {s[field] for s in sides}
    if "present" in statuses:
        return "present"
    if (statuses == {"absent"} and sides[0]["states"] == sides[1]["states"]
            and (feature != "garments_side_presence" or sides[0]["region"] == sides[1]["region"])):
        return "absent"
    return _unresolved(statuses)


def _direct(group, field):
    """Repeated evidence for one proposition. Never vote across disagreements."""
    statuses = {s[field] for s in group}
    if statuses == {"not_applicable"}:
        return "not_applicable"
    if "conflicting" in statuses or {"present", "absent"} <= statuses:
        return "conflicting"
    if "present" in statuses:
        return "present"
    if statuses == {"absent"} and all(s["states"] == group[0]["states"] for s in group):
        return "absent"
    return _unresolved(statuses)


def _rollup(roster, group, field):
    rollup = roster["policy"]["rollup"]
    if rollup == "both_sides":
        return _bilateral(group, field, roster["feature_id"])
    if rollup == "direct":
        return _direct(group, field)
    # Existential presence on a broader unit. Partial inventories cannot
    # prove absence, even if every listed participant is a reviewed negative.
    whole, local = [], defaultdict(list)
    for s in group:
        direct = (s.get("entity_kind") == "appearance" if rollup == "any_in_appearance"
                  else s.get("owner_id") and s["entity_id"] == s["owner_id"])
        if (direct and s["region"] == "whole" and s["side"] in ("unspecified", "both")
                and (s[field] != "absent" or s["whole_support"])):
            whole.append(s)
        # Resolve multiple traces of the same unit before asking whether
        # *any* independently qualifying unit exists. Distinct forms can
        # coexist on the same appearance, even with the same qualifier.
        if roster["feature_id"] == "form_presence":
            local[s["slot_id"]].append(s)
        else:
            local[s["opportunity_key"] or s["slot_id"]].append(s)
    statuses = {_direct(g, field) for g in local.values()}
    if statuses == {"not_applicable"}:
        return ("not_examined" if roster["unit"] == "appearance" and not whole
                else "not_applicable")
    if whole and _direct(whole, field) == "conflicting":
        return "conflicting"
    if "present" in statuses:
        return "conflicting" if any(s[field] == "absent" for s in whole) else "present"
    if (whole and _direct(whole, field) == "absent" and "conflicting" not in statuses
            and all(s["state_id"] == whole[0]["state_id"] and s["states"] == whole[0]["states"]
                    for s in group if not s["exclusion"])):
        return "absent"
    return _unresolved(statuses)


def _members(roster, opportunities):
    groups = defaultdict(list)
    rollup = roster["policy"]["rollup"]
    scenarios = {}
    for slot in opportunities:
        if slot["exclusion"] == "scenario" or not slot["exclusion"]:
            identity = slot["opportunity_key"]
            if rollup == "any_on_owner":
                identity = slot.get("owner_id")
            included = slot["exclusion"] != "scenario"
            if (identity and (rollup == "any_on_owner" or roster["feature_id"] != "form_presence")
                    and scenarios.setdefault(identity, included) != included):
                raise ValueError("Assign the same eligibility to all targets for one opportunity")
        if rollup in ("any_in_appearance", "both_sides"):
            key = dump([slot["appearance_id"]])
        elif rollup == "any_on_owner" and slot.get("owner_id"):
            key = dump([slot["appearance_id"], slot["owner_id"]])
        else:
            key = slot["opportunity_key"]
        groups[key or slot["slot_id"]].append(slot)
    members = []
    for key, group in groups.items():
        first = group[0]
        # Keep public target IDs for the review ledger. The representative
        # ID is deterministic and never defines equivalence.
        unit_id = first["appearance_id"] if roster["unit"] == "appearance" else first["target_id"]
        status = _rollup(roster, group, "status")
        trait = _rollup(roster, group, "trait_status")
        active = group if rollup == "both_sides" else [s for s in group if not s["exclusion"]]
        states = sorted({s["state_id"] for s in group if s["state_id"] is not None})
        members.append(dict(unit_id=unit_id, semantic_key=key, appearance_id=first["appearance_id"],
                            status=trait, description_status=status, slots=[s["slot_id"] for s in group],
                            owner_id=first.get("owner_id"), state_ids=states,
                            revisions=[s["revision_id"] for s in group if s["revision_id"] is not None],
                            missing=all(s["source"] in ("missing", "unmapped") for s in group),
                            adequate=bool(active) and all(s["adequate"] for s in active),
                            inspected=bool(active) and all(s["inspected"] for s in active)))
    return members


def _summary(members, scope, feature):
    ids = [m["unit_id"] for m in members]
    readings = [metrics.Reading(m["unit_id"], m["status"], negative_supported=m["status"] == "absent")
                for m in members if not (m["missing"] and m["status"] == "not_examined")]
    result = metrics.prevalence(ids, readings, scope=scope, feature=feature).as_dict()
    result["missing_ids"] = list(result["missing_ids"])
    eligible = [m for m in members if m["status"] != "not_applicable"]
    n = len(eligible)
    result.update(resolved=result["present"] + result["absent"],
                  observable=sum(m["status"] in ("present", "absent", "indeterminate", "conflicting")
                                 for m in eligible),
                  unresolved_share=result["unresolved"] / n if n else None,
                  inspection_completion=sum(m["status"] != "not_examined" for m in eligible) / n if n else None,
                  adequate=sum(m["adequate"] for m in eligible),
                  assessed=sum(m["inspected"] for m in eligible))
    result["evidence_coverage"] = result["adequate"] / n if n else None
    return result


def _report(roster, data, assignment):
    # Reviews select whole appearances. Do not let a partial or repeated
    # slot list silently change the question or manufacture another unit.
    looks = {row["appearance_id"] for row in data}
    expected = {s["slot_id"]: s for s in roster["slots"] if s["appearance_id"] in looks}
    if len(data) != len(expected) or {s["slot_id"] for s in data} != set(expected):
        raise ValueError("Expected every frozen slot exactly once for these appearances")
    if len({row["stage"] for row in data}) > 1:
        raise ValueError("Keep proposed and adjudicated answers separate")
    for row in data:
        if (any(row.get(k) != v for k, v in expected[row["slot_id"]].items())
                or any(row[k] != roster[k] for k in ("feature_id", "qualifier", "family_id", "basis"))):
            raise ValueError("Answer outside frozen scope")
        if row["source"] == "adjudication" and (row.get("origin") != "human" or not row["review_pins"]):
            raise ValueError("Expected an explicitly reviewed human adjudication")
        if row["status"] != "not_examined" and (
                row["source"] != row["stage"] or row["stage"] not in ("adjudication", "draft")
                or row["rule_revision"] != roster["rule_revision"] or not row["revision_id"]
                or (row["status"] == "absent" and not row.get("negative_coverage"))):
            raise ValueError("Unsupported reading for this question")
    validate_units(roster, data)
    _scenarios(data, {"report": assignment} if assignment else None)
    opportunities = [_opportunity(roster, row, assignment) for row in data]
    members = _members(roster, opportunities)
    withheld = roster["policy"]["withheld_reason"]
    if any(row["stage"] == "draft" for row in data):
        withheld = "Drafts are for review only."
        # Keep the proposed member answers for the frozen prediction ledger.
        # No draft or proposed exclusion can supply a descriptive count.
        descriptive = [dict(m, status="not_examined") for m in members]
    else:
        descriptive = members
    counts = _summary(descriptive, roster["scope"], roster["feature_id"])
    unmapped = [s["target_id"] for s in opportunities if not s["exclusion"]
                and s["opportunity_key"] is None and roster["unit"] != "appearance"]
    if unmapped:
        withheld = "Unmapped targets need reconciliation before estimating distinct units."
        counts.update(unmapped_targets=unmapped, population_status="unreconciled")
    if withheld:
        counts.update(minimum=None, maximum=None, resolved_share=None, withheld_reason=withheld)
    counts.update(value=roster["value"], qualifier=roster["qualifier"], unit=roster["unit"],
                  opportunity=roster["policy"]["opportunity"],
                  denominator=roster["policy"]["denominator"])
    if roster["basis"] != "visual":
        # A D37 visibility check cannot assess the adequacy of a source claim.
        counts.update(adequate=None, assessed=None, evidence_coverage=None)
    report = dict(assignment=assignment, counts=counts, members=members, opportunities=opportunities,
                  withheld_reason=withheld,
                  target_descriptions=dict(Counter(s["value"] for s in opportunities
                                            if s["status"] == "present" and s["source"] == "adjudication"
                                            and s["value"] is not None)),
                  exclusions=dict(Counter(s["exclusion"] for s in opportunities if s["exclusion"])),
                  gaps=dict(Counter(s["source"] for s in opportunities if not s["exclusion"]
                                    and s["source"] != "adjudication")))
    if roster["policy"]["rollup"] == "both_sides":
        # These are inspection opportunities, including unseen sides. No
        # physical shoe count or assumption about pairing follows from them.
        report["side_opportunity_status"] = dict(Counter(s["status"] for s in opportunities))
    return report


@atomic
def calculate(db, event_id, roster_revision, *, scenarios=None):
    """Preview D44 counts and provenance. Supply {name: {disputed_target_id: bool}} if needed."""
    roster = require(db, event_id, roster_revision, "roster")
    data = inputs(db, event_id, roster)
    assignments = _scenarios(data, scenarios)
    reports = {name: _report(roster, data, values) for name, values in assignments.items()}
    return dict(event_id=event_id, roster_revision=roster_revision,
                **{k: roster[k] for k in ("question", "feature_id", "rule_revision", "methodology",
                      "scope", "level", "unit", "target_unit", "qualifier", "family_id", "basis",
                      "policy", "value")},
                inputs=data, reports=reports, stage="adjudication",
                uncertainty="Missing classifications within each frozen population only. "
                            "No allowance for misclassification, omitted looks or sampling.",
                coverage_basis="Resolved share is conditional on reviewed positives and negatives. "
                               "Observable includes indeterminate and conflicting readings. Visual evidence "
                               "coverage requires documented Phase 2 adequacy for constituent targets. "
                               "It is undefined for source claims.",
                description_basis="Target descriptions are recorded values before grouping. "
                                  "Only member status answers the selected prevalence question.",
                population_basis="Registered appearances or declared opportunities only. No census inferred.")


@atomic
def measure(db, event_id, result_id, *, roster_revision, author, reason, scenarios=None, previous=None):
    """Persist a calculated snapshot and return its revision for detail or history."""
    payload = calculate(db, event_id, roster_revision, scenarios=scenarios)
    return append(db, event_id, "measurement", result_id, previous, roster_revision, author, reason, payload)
