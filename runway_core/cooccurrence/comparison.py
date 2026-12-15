"""D44 conjunctions and contrasts. Cells describe the two individual decisions.

A narrower conjunction may remain open even when both decisions are present.
Views, slots and endpoints provide witnesses, never weights.
"""

from collections import Counter
from itertools import product


BINARY = ("present", "absent")
CELLS = {("present", "present"): "both", ("present", "absent"): "left_only",
         ("absent", "present"): "right_only", ("absent", "absent"): "neither"}


def _views(slot):
    # Capture alone is insufficient in a multi-wearer frame. An assessment,
    # a contextual image and a challenge cannot supply the positive witness.
    return {(e["view_id"], e["match_revision"], e["capture_id"], e["state_id"])
            for e in slot["evidence"] if e["role"] == "support" and e["visibility"] == "clear"
            and (slot["state_id"] is None or slot["state_id"] == e["state_id"])}


def _witnesses(left, right, same_view, same_region):
    for x, y in product(left, right):
        if same_region and (x["region"] in ("whole", "unspecified") or x["region"] != y["region"]
                            or x["side"] != y["side"]):
            continue
        a, b = _views(x), _views(y)
        views = sorted(v[0] for v in a & b)
        states = sorted((set(v[3] for v in a) & set(v[3] for v in b)) - {None})
        if not views and (same_view or not states):
            continue
        yield dict(left=x["slot_id"], right=y["slot_id"], views=views, states=states,
                   sides=[x["side"], y["side"]])


def case(left, right, identity, a, b, participants, request, timed):
    from research.metrics import Reading, conjunction

    statuses = a["status"], b["status"]
    joint = conjunction(identity, [Reading(identity, s, negative_supported=s == "absent")
                                   for s in statuses]).status
    result = dict(appearance_id=a["appearance_id"], key=identity, left=a, right=b,
                  participants=participants, cell=CELLS.get(statuses), co_presence=joint,
                  status=joint, witnesses=[], side_pair=None)
    if joint != "present":
        return result
    exclusive = (left.payload["feature_id"] == right.payload["feature_id"]
                 and left.policy["test"] == right.policy["test"] == "exclusive_value"
                 and left.policy["value"] != right.policy["value"])
    if not timed and not exclusive:
        return result
    positive_a, positive_b = left.supporting(a), right.supporting(b)
    if exclusive:
        # Opposite shoulders may differ. One shoulder in one configuration
        # cannot be both fully covered and uncovered.
        for w in _witnesses(positive_a, positive_b, False, False):
            if left.slots[w["left"]]["opportunity_key"] == right.slots[w["right"]]["opportunity_key"]:
                raise ValueError("Exclusive values conflict on the same opportunity")
        if not timed:
            return result
    matches = list(_witnesses(positive_a, positive_b, request.get("same_view"), request.get("same_region")))
    result["witnesses"] = matches
    if not matches:
        result.update(status="indeterminate", gap="No common support for the specified context")
    elif "side" in request:
        # One declared pair can have several corroborating views. Do not
        # select a favorable orientation if its placement varies or is open.
        placements = {tuple(w["sides"]) for w in matches}
        if len(placements) != 1 or not set(matches[0]["sides"]) <= {"left", "right"}:
            result.update(status="indeterminate", gap="Side comparison unresolved")
        else:
            x, y = result["side_pair"] = matches[0]["sides"]
            if (x == y) != (request["side"] == "same"):
                result["status"] = "absent"
    return result


def ratio(a, b):
    return a / b if b else None


def counts(values):
    c = Counter(values)
    present, absent = c["present"], c["absent"]
    resolved = present + absent
    n = sum(c.values()) - c["not_applicable"]
    return dict(eligible=n, excluded=c["not_applicable"], present=present, absent=absent,
                unresolved=n - resolved, resolved=resolved, statuses=dict(c),
                minimum=ratio(present, n), maximum=ratio(n - absent, n),
                resolved_share=ratio(present, resolved), coverage=ratio(resolved, n))


def _contrast(rows, given, response, blockers):
    yes, no = [counts(r[response]["status"] for r in rows if r[given]["status"] == status)
               for status in BINARY]
    delta = None
    if not blockers:
        delta = yes["resolved_share"] - no["resolved_share"]
    return dict(given_present=yes, given_absent=no,
                conditioning_unknown=len(rows) - yes["eligible"] - no["eligible"],
                resolved_difference=delta)


def _sides(rows, side):
    table = Counter(tuple(r["side_pair"]) for r in rows if r["side_pair"])
    comparable = sum(table.values())
    same = sum(n for (x, y), n in table.items() if x == y)
    opposite = comparable - same
    constant = [k for i, k in enumerate(("left", "right"))
                if len({pair[i] for pair in table}) == 1]
    return dict(requested=side, comparable=comparable, same=same, opposite=opposite,
                opposite_share=ratio(opposite, comparable), constant_marginals=constant,
                placements=[dict(left=x, right=y, count=table[x, y]) for x, y in sorted(table)])


def summarize(cases, request, dependencies):
    eligible = [r for r in cases if r["status"] != "not_applicable"]
    resolved = [r for r in eligible if r["cell"]]
    n = len(eligible)
    cells = Counter(r["cell"] for r in resolved)
    marginal = {k: counts(r[k]["status"] for r in eligible) for k in ("left", "right")}
    constant = [k for k in marginal if len({r[k]["status"] for r in resolved}) == 1]
    blockers = list(dependencies)
    if not resolved:
        blockers.append("No jointly classified units")
    if any("gap" in r for r in eligible):
        blockers.append("Some co-present traits lack evidence for the narrower comparison")
    if constant:
        blockers.append("Constant binary marginal among complete cases on " + " and ".join(constant))
    if "side" in request:
        sides = _sides(eligible, request["side"])
        if not sides["comparable"]:
            blockers.append("No comparable side placements")
        if sides["constant_marginals"]:
            blockers.append("Constant placement on " + " and ".join(sides["constant_marginals"]))
    else:
        sides = None
    joint = counts(r["status"] for r in cases)
    participants = Counter(v for r in eligible for v in r["participants"])
    return dict(
        cells={name: cells[name] for name in CELLS.values()}, marginals=marginal,
        cell_unresolved=n - len(resolved), classified=len(resolved),
        cell_coverage=ratio(len(resolved), n), constant_marginals=constant,
        observable=sum(all(r[k]["status"] not in ("not_examined", "not_observable")
                           for k in marginal) for r in eligible),
        assessed=sum(r["left"]["inspected"] and r["right"]["inspected"] for r in eligible),
        adequate=sum(r["left"]["adequate"] and r["right"]["adequate"] for r in eligible),
        co_presence=counts(r["co_presence"] for r in cases), joint=joint,
        joint_share=ratio(joint["present"], n) if not joint["unresolved"] else None,
        right_given_left=_contrast(eligible, "left", "right", blockers),
        left_given_right=_contrast(eligible, "right", "left", blockers),
        side_comparison=sides, contrast_limits=blockers,
        participants=sorted(participants),
        repeated_participants={k: n for k, n in participants.items() if n > 1},
        eligible_appearances=sorted({r["appearance_id"] for r in eligible}))
