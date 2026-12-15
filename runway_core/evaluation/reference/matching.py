"""D42 reconciliation. A link is a matcher's claim, never a new reference."""

from collections import defaultdict

from ... import dependencies as dep
from ...measurement.procedures import answer
from ...measurement.units import opportunity_key
from ...observations.storage import dump, text
from .coverage import expect
from .ledger import ATTACHMENT, LOCATION, OBJECT, TASK, fields, revision


def index_links(event, links, tasks):
    expect(links, ["matcher", "method", "basis", "matches"])
    text(links["matcher"], links["method"], links["basis"])
    if not isinstance(links["matches"], list):
        raise ValueError("List the independent matching decisions")
    result = defaultdict(dict)
    for link in links["matches"]:
        expect(link, ["prediction", "unit_id", "reference", "reason"])
        key = revision(link["prediction"], event, True)
        unit = link["unit_id"]
        text(unit, link["reason"])
        if key not in tasks or unit not in tasks[key]["frozen"]["decisions"] or unit in result[key]:
            raise ValueError("Unknown or repeated prediction unit")
        ref = link["reference"]
        result[key][unit] = revision(ref, event) if ref is not None else None
    return result


def _key(roster, case):
    # The opportunity key already collapses multiple regions of an independent
    # object. For attachment it retains the junction and canonical endpoint pair.
    return opportunity_key(roster["policy"], dict(case, predicate=case["feature_id"]))


def _compatible(roster, case, slots, decision, anchors):
    for slot in slots:
        if fields(slot, LOCATION) == fields(case, LOCATION):
            return True
        if fields(slot, ("appearance_id", "region", "side", "state_id")) != fields(
                case, ("appearance_id", "region", "side", "state_id")):
            continue
        if roster["feature_id"] == ATTACHMENT:
            if sorted(slot.get("participants", [])) == sorted(case["participants"]):
                return True
        # An independent matcher may reconcile separate candidate IDs for the
        # same object, but cannot override a reference on an existing anchor.
        if (roster["feature_id"] == OBJECT and decision == "present" and slot["entity_id"]
                and (slot["appearance_id"], slot["entity_id"]) not in anchors):
            return True
    return False


def _scope(roster, frozen):
    feature, policy = roster["feature_id"], roster["policy"]
    if (policy["rollup"] != "direct" or policy["withheld_reason"] or roster.get("value") is not None
            or policy["test"] != "presence"):
        return None
    if feature == OBJECT and not roster["qualifier"]:
        return "independent_physical_item"
    if feature == ATTACHMENT:
        return "attachment_junction"
    if (frozen["procedure"]["scoring"]["kind"] == "binary"
            and policy["opportunity"] != "bag_in_state"):
        return policy["opportunity"]
    return None


def reconcile_task(task, references, links, coverage, records):
    roster, frozen = task["roster"], task["frozen"]
    decisions = frozen["decisions"]
    inputs = {s["slot_id"]: s for s in frozen["inputs"]}
    mapped = {fields(s, LOCATION): s["eligibility"] for s in inputs.values()}
    grain = _scope(roster, frozen)
    cases, by_pin, issues, positives, anchors = [], {}, [], {}, set()
    reviewed = set()
    statuses = defaultdict(set)
    if not coverage["complete"]:
        issues.append(dict(issue="inventory_gaps"))
    if grain is None:
        issues.append(dict(issue="unsupported_presence_scope"))

    for ref in references:
        if fields(ref, TASK) != fields(roster, TASK):
            continue
        eligibility = mapped.get(fields(ref, LOCATION))
        key = _key(roster, ref) if grain else dump(fields(ref, LOCATION))
        case = dict(ref, on_roster=eligibility is not None, roster_eligibility=eligibility, key=key)
        cases.append(case)
        if eligibility == "excluded":
            continue
        anchors.add((ref["appearance_id"], ref["entity_id"]))
        pin = ref["adjudication"]
        if pin:
            by_pin[pin["revision"]] = case
        issue = ref["issue"]
        if not issue and ref["status"] not in ("present", "absent"):
            issue = ref["status"]
        if not issue and grain:
            reading = records[pin["revision"]]
            resolved = answer(frozen["procedure"], reading)
            if resolved["decision"] == "unscorable":
                issue = "unscorable_reference"
        if not issue and grain == "independent_physical_item" and ref["status"] == "present":
            if ref["entity_kind"] != "physical_item":
                issue = "unresolved_physical_anchor"
        if issue:
            case["issue"] = issue
            issues.append(dict(issue=issue, readings=ref["readings"]))
            continue
        reviewed.add(fields(ref, LOCATION))
        statuses[key].add(ref["status"])
        if ref["status"] == "present":
            positives.setdefault(key, []).append(pin)
    for key, states in statuses.items():
        if len(states) != 1:
            issues.append(dict(issue="conflicting_reference", key=key))
            positives.pop(key, None)

    matches, detected, duplicates, unsupported, missed_absences = [], {}, [], [], []
    for unit, decision in sorted(decisions.items()):
        prediction = frozen["answers"][unit]
        slots = [inputs[k] for k in prediction["slots"]]
        linked = links.get(unit)
        case = by_pin.get(linked)
        if linked is not None and (not case or not _compatible(roster, case, slots, decision, anchors)):
            raise ValueError("Need a current adjudication for the same task, appearance and scope")
        outcome = decision
        if grain is None or decision == "unscorable" or any(s["source"] == "stale" for s in slots):
            outcome = "unscorable"
            issues.append(dict(unit_id=unit, issue=outcome))
        elif decision in ("abstain", "not_examined"):
            # Even a complete sweep cannot stand in for checking a specific
            # bound candidate. Its positive, if any, stays in the denominator.
            if not case and not any(fields(s, LOCATION) in reviewed for s in slots):
                issues.append(dict(unit_id=unit, issue="unreviewed_candidate"))
        elif decision in ("present", "absent"):
            if not case or case["issue"] or len(statuses[case["key"]]) != 1:
                outcome = "unsupported_negative" if decision == "absent" else "unverified_proposal"
                if decision == "absent":
                    unsupported.append(unit)
                issues.append(dict(unit_id=unit, issue=outcome))
            elif decision == "absent":
                if case["status"] == "present":
                    missed_absences.append(unit)
                    outcome = "false_absence"
                else:
                    outcome = "supported_negative"
            elif case["status"] == "absent":
                outcome = "wrong_attachment" if roster["feature_id"] == ATTACHMENT else "false_detection"
            elif case["key"] in detected:
                duplicates.append(dict(unit_id=unit, counted_unit=detected[case["key"]]))
                outcome = "duplicate"
            else:
                detected[case["key"]] = unit
                outcome = "detected"
        pins = [dep.observation(task["pin"]["event_id"], i) for i in prediction["revisions"]]
        matches.append(dict(unit_id=unit, appearance_id=prediction["appearance_id"], decision=decision,
                            prediction_observations=pins, outcome=outcome,
                            reference=case["adjudication"] if case else None))
    hits = len(detected)
    proposals = sum(d == "present" for d in decisions.values())
    n = len(positives)
    roster_keys = {c["key"] for c in cases if c["on_roster"]}
    unmatched = [dict(key=k, evidence=pins, off_roster=k not in roster_keys)
                 for k, pins in positives.items() if k not in detected]
    return dict(prediction=task["pin"], measurement_method=task["method"], split=task["split"],
                draft_method=frozen["method"], draft_version=frozen["draft_procedure"]["version_sha256"],
                proposition=frozen["procedure"]["proposition"], phase5=dict(
                    decisions=decisions, roster_revision=frozen["roster_revision"], units=len(decisions)),
                cases=cases, off_roster=[c["readings"] for c in cases if not c["on_roster"]],
                matching=matches, duplicate_proposals=duplicates, unsupported_negatives=unsupported,
                contradicted_negatives=missed_absences, unmatched_references=unmatched,
                missed=unmatched if not issues else [], issues=issues,
                complete_scope=dict(unit=grain, proposed_positives=proposals,
                                    reference_positives=n, detected=hits, complete=not issues,
                                    precision=hits / proposals if proposals and not issues else None,
                                    recall=hits / n if n and not issues else None))
