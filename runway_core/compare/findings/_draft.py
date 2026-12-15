"""D63–68. Project only known quantities. Use IDs for links and keep prose local."""

import json

from ._checks import SIDES, ROLES, check


def _label(key, fallback):
    # Long-form scope, request, title, notes, margin justification and other
    # user-supplied prose never enter a generated assertion.
    if all(ch.isalnum() or ch in "-_." for ch in key):
        return json.dumps(key, ensure_ascii=False)
    return fallback


def _bounds(c):
    lo, hi = c
    check(all(type(v) in (float, int) and -100 <= v <= 100 for v in c) and lo <= hi,
          "Invalid percentage point bounds")
    direction = ("higher" if lo > 0 else "lower" if hi < 0 else
                 "equal" if lo == hi == 0 else "unresolved")
    return dict(bounds_pp=[lo, hi], difference_pp=lo if lo == hi else None, direction=direction)


def envelope(summary):
    from ..contract import outer_limits

    value = summary["envelope"]
    bounds = value["bounds_pp"]
    check(bounds is None or isinstance(bounds, list), "Invalid sensitivity envelope")
    expected = withheld() if bounds is None else _bounds(bounds)
    check(all(value[k] == v for k, v in expected.items()) and
          type(value["difference_pp"]) is not bool, "Contradictory sensitivity envelope")
    if "alternatives" in summary:
        check(outer_limits(summary["alternatives"]) == expected,
              "Sensitivity envelope disagrees with the alternatives")
    return expected


def withheld():
    return dict(bounds_pp=None, difference_pp=None, direction="withheld")


def project(c):
    """Typed count fields only. The source row retains the entire ledger."""
    keys = ("eligible", "present", "absent", "unresolved", "not_examined", "not_observable",
            "indeterminate", "conflicting", "not_applicable", "excluded", "adequate", "assessed")
    out = {k: c[k] for k in keys if k in c}
    check(all(type(v) is int and v >= 0 or v is None and k in ("adequate", "assessed")
              for k, v in out.items()), "Invalid count field")
    out["excluded"] = out.get("excluded", out.get("not_applicable"))
    for state in ("not_examined", "not_observable", "indeterminate", "conflicting"):
        if "statuses" in c and state not in c:
            out[state] = c["statuses"].get(state, 0)
    out["withheld"] = bool(c.get("withheld_reason") or not c["eligible"])
    return out


def presence(populations):
    """Presence needs a positive witness. Absence needs a resolved nonempty roster."""
    if any(not c or c.get("withheld_reason") or not c["eligible"]
           for choices in populations.values() for c in choices):
        return "withheld"
    positive = []
    for side, choices in populations.items():
        if all(c["present"] for c in choices):
            positive.append(side)
        elif any(c["present"] or c["unresolved"] for c in choices):
            return "unresolved"
    if len(positive) == 2:
        return "both"
    return positive[0] + "_only" if positive else "neither"


def _side(name, c, units):
    if c["withheld"]:
        return f"{name} has no estimate"
    detail = f"{c['absent']} negative, {c['unresolved']} unresolved"
    if c["excluded"] is not None:
        detail += f", {c['excluded']} excluded"
    if c["eligible"] == 1:
        units = "assembly" if units == "assemblies" else units.removesuffix("s")
    return f"{name} has {c['present']}/{c['eligible']} eligible {units} meeting the criterion ({detail})."


def _delta(c, sensitivity, family_sensitive):
    if c["direction"] == "withheld":
        return "The comparison is withheld."
    lo, hi = c["bounds_pp"]
    if lo == hi:
        magnitude = f"{lo:+.6g}" if lo else "0"
    else:
        low, high = (f"{v:+.6g}" if v else "0" for v in (lo, hi))
        if low == high:
            low, high = str(lo), str(hi)
        magnitude = f"from {low} to {high}"
    scope = "Across the named eligibility assignments, " if sensitivity else "For these rosters, "
    conclusion = {"higher": "The right share is higher.", "lower": "The right share is lower.",
                  "unresolved": "Direction remains unresolved.",
                  "equal": "The two measured shares are equal."}[c["direction"]]
    if family_sensitive:
        conclusion = "The comparison changes or becomes unavailable after a proposed family omission."
    return f"{scope}right minus left is {magnitude} percentage points. {conclusion}"


def statement(item, row, events):
    q = " and ".join(_label(n, f"question {i + 1}") for i, n in enumerate(row["question_ids"]))
    names = {s: _label(events[s]["event_id"], s + " event") for s in SIDES}
    prefix = "Exploratory comparison" if item["selection"] == "exploratory" else "Comparison"
    header = f"{prefix} of {names['left']} (left) and {names['right']} (right) for {q}."
    if item["status"] == "blocked":
        return header + " The question definitions do not support this comparison."
    if item["status"] == "withheld":
        return header + " The available evidence does not support a comparison."
    if item["status"] == "scoped_evidence":
        phrases = []
        for side in SIDES:
            pos, neg, unknown = (len(row[r][side]) for r in ROLES)
            phrases.append(f"{names[side]} has {pos} supporting, {neg} contrary and "
                           f"{unknown} unresolved appearance references")
        return header + " " + " and ".join(phrases) + ". These references can overlap."
    units = {"appearance": "appearances", "physical_item": "items", "component": "components",
             "visible_form": "visible forms", "layer": "layers", "side": "sides", "pair": "pairs",
             "participant_pair": "participant pairs", "assembly": "assemblies", "region": "regions",
             "target": "targets", "base_design": "named base designs"}.get(item["unit"], "units")
    basis = {"claim": "attributed claims", "visual": "visual readings",
             "mixed": "visual and attributed readings"}[item["basis"]]
    criterion = f"The selected rosters use {basis} of the trait."
    if item["measure"] == "designs":
        criterion = f"A base design qualifies if {basis} support the trait in "
        criterion += {"any": "at least one eligible variant.",
                      "all": "every eligible variant."}[item["mode"]]
    elif item["measure"] == "joint":
        criterion = f"The joint condition requires {basis} supporting both traits"
        if item["same_region"]:
            criterion += " in the same region"
        if item["side"]:
            criterion += {"same": " on the same side", "opposite": " on opposite sides"}[item["side"]]
        criterion += {"same_view": " in the same view.", "same_state_or_view": " in a shared state or view.",
                      "across_states": ", allowing different states."}[item["timing"]]
    detail = " ".join(_side(names[s], item["counts"][s], units) for s in SIDES)
    delta = _delta(item["contrast"], item["sensitivity_ids"], item.get("family_sensitive"))
    return " ".join((header, criterion, detail, delta))


def challenge(measure, status):
    """Separate testable questions, competing mechanisms and next evidence."""
    if status in ("withheld", "blocked"):
        return ("Can both events answer the same question on defined opportunities?",
                "Different eligibility or evidence requirements may change who enters each count.",
                "Reconcile the definitions, missing evidence and excluded cases on both sides.")
    if measure == "joint":
        return ("Does the combination recur beyond what its individual traits would suggest?",
                "Common traits, shared ownership or limited opportunities can produce overlap.",
                "Check the participants, states, feasible pairings and variation in each trait.")
    if measure == "designs":
        return ("Does the comparison depend on which variants qualify a base design?",
                "Styling differences or another grouping of executions could change the count.",
                "Review disputed assignments and compare any and all eligible variants separately.")
    if measure == "prevalence":
        return ("Do comparable groups within each event give the same reading as the full rosters?",
                "Garment mix, repeated designs or unequal visibility could shape the shares.",
                "Check contrary and missing cases independently, then compare like groups and designs.")
    return ("Does the reading persist under other defensible definitions of the same cases?",
            "Order, grouping or selective coverage may account for the observed arrangement.",
            "Check the source analysis, alternative orders and memberships against the original cases.")
