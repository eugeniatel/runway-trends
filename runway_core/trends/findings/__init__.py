"""Draft findings for one checked historical panel (D38, D44, D63–68, D175–180).

    from runway_core.trends import findings, history, robustness, spread
    from tests.phase9_panel import panel

    data = panel({"H": ["10", "00", "11"], "J": ["11", "10", "10"]})
    draft = findings.summarize(data, history.analyze(data), spread.analyze(data),
                               robustness.analyze(data, {}), {})
    house, peer, breadth = draft["findings"]
    assert house["pattern"] == "returning"
    assert house["events"][1]["cases"]["absent"][0]["appearance_id"] == "a"
    assert breadth["periods"][1]["present"] == ["J"]

Use a freshly enriched panel and its corresponding results. Omit request for
the same result as {}. No free text, custom conclusions or filters are accepted.
House findings follow the declared order. The panel finding comes last.
Pattern and assessment identify the producer's reading. Status and statement
qualify that reading. Event counts and unit cases refer to the selected roster.
Scenarios give the separate counts. Bounds and contrasts cover all assignments.
Exceptions point into the selected event cases by year, event ID and state.
These include solitary positive witnesses and contrary units on each side
of a strict share change. A lower share can still have positive units.
Follow event_id, alias, scenario and pin into the operator packet for each
member's slots, inputs and evidence. Flag indices are zero-based references
into robustness.flags, including the original explanation and assumptions.
Review source limitations and the full search record together. Only the
operator can recheck currency and replay the draft before reuse.
"""

import json

from ._checks import check, sources

__all__ = ["summarize"]

_LIMITS = (
    "Exploratory draft for the named season, line, positioning, houses and years only.",
    "Counts describe selected eligible units. Bounds cover unresolved classifications and "
    "submitted eligibility scenarios. They exclude omitted looks and errors in accepted labels.",
    "Each house contributes at most once per year to breadth. Repeated designs, linked views and "
    "successive seasons cannot be assumed independent.",
    "Read event cautions, robustness flags, search history and evidence before reuse. "
    "Independent accuracy, reviewer independence and design relevance remain unverified.",
    "These observations establish no origin, influence, meaningful stability, wider trend, "
    "consumer adoption or forecast.",
)

_UNITS = {"appearance": "appearances", "physical_item": "items", "component": "components",
          "visible_form": "visible forms", "layer": "layers", "assembly": "assemblies",
          "pair": "pairs", "side": "sides", "region": "regions", "target": "targets"}


def _label(key, fallback):
    # Longer names and prose remain opaque references, never sentence fragments.
    return json.dumps(key, ensure_ascii=False) if all(
        c.isalnum() or c in "-_." for c in key) else fallback


def _coverage(event):
    if "registered" not in event:
        return ""
    n, total = event["registered"], event["verified_total"]
    if total is None:
        return f" The full look count is unknown ({n} registered)."
    if n < total:
        return f" Only {n}/{total} looks are registered ({total - n} missing)."
    if n > total:
        return f" The {n} registered looks exceed the verified total of {total}."
    return ""


def _event(event):
    year = event["year"]
    if event["status"] == "missing":
        return f"{year} has no measurement."
    title = f"{year} ({_label(event['event_id'], 'named event')})"
    if event["status"] == "blocked":
        return f"{title} is blocked from comparison." + _coverage(event)
    counts = event["counts"]
    if counts["withheld"]:
        return f"{title} has no estimate for the selected population." + _coverage(event)
    details = [f"{counts['absent']} negative", f"{counts['unresolved']} unresolved"]
    if counts["not_examined"]:
        details[-1] += f" including {counts['not_examined']} unexamined"
    details.append(f"{counts['not_applicable']} excluded")
    text = f"{title} records {counts['present']}/{counts['eligible']} positive ({', '.join(details)})."
    if event["presence"] == "withheld":
        text += " An alternative has no estimate."
    elif event["presence"] == "unresolved":
        text += " Presence remains unresolved."
    if (counts["unresolved"] or len(event["scenarios"]) > 1) and event["bounds_pct"] is not None:
        lo, hi = event["bounds_pct"]
        text += (f" The share ranges from {lo:.6g}% to {hi:.6g}% across the submitted scenarios."
                 if lo != hi else f" The share is {lo:.6g}% across the submitted scenarios.")
    return text + _coverage(event)


def _change(step):
    title = f"From {step['earlier']} to {step['later']}"
    direction = step["direction"]
    lo, hi = step["bounds_pp"]
    if direction == "equal":
        return f"{title}, the measured shares are equal."
    values = [f"{v:+.6g}" if v else "0" for v in (lo, hi)]
    if lo != hi and values[0] == values[1]:
        values = [str(lo), str(hi)]
    size = values[0] if lo == hi else " to ".join(values)
    reading = {"higher": "the share is higher", "lower": "the share is lower",
               "unresolved": "direction remains unresolved"}[direction]
    text = f"{title}, {reading} ({size} percentage points)."
    if direction == "unresolved":
        if lo == 0:
            text += " The later share can be equal or higher."
        elif hi == 0:
            text += " The later share can be lower or equal."
        else:
            text += " Both increases and decreases remain possible."
    return text


def _exceptions(rows, steps):
    """Index cases by their specific role without counting them again."""
    events = {r["year"]: r for r in rows}
    refs = []

    def cite(event, state, role, comparison=None):
        cases = event["cases"][state]
        if cases:
            refs.append(dict(year=event["year"], event_id=event["event_id"], scenario=event["scenario"],
                             state=state, role=role, count=len(cases), compared_with=comparison))

    for r in rows:
        if r["counts"] and not r["counts"]["withheld"] and r["counts"]["present"] == 1:
            cite(r, "present", "sole_positive")
    for step in steps:
        if step["direction"] in ("higher", "lower"):
            low, high = step["earlier"], step["later"]
            if step["direction"] == "lower":
                low, high = high, low
            cite(events[low], "present", "positive_at_lower_share", high)
            cite(events[high], "absent", "negative_at_higher_share", low)
    return refs


_READINGS = {
    "persistent": "The trait is present in every measured season. Its distinctiveness remains open.",
    "returning": "The measured sequence shows a return after an observed absence.",
    "emerging_candidate": "Initial absence is followed by repeated presence.",
    "isolated": "The sighting is isolated to one season in this window.",
    "absent": "All eligible units are negative across the submitted scenarios.",
    "mixed": "Presence varies across the named seasons.",
    "unchanged": "The same houses show the trait each year. Their shares can still vary.",
    "broadening_candidate": "The observations suggest possible broadening within this panel.",
    "narrowing_candidate": "The observations suggest possible narrowing within this panel.",
}

_CONCERNS = {
    "short_history": "At most two usable events are available.",
    "single_show": "Recurrence remains unestablished.",
    "baseline_change": "The final comparison depends on the choice of baseline.",
    "show_influence": "Removing a show changes the comparison.",
    "weighting_change": "Pooling units and weighting shows equally give different readings.",
    "unresolved_change": "At least one comparison with the last year has unresolved direction.",
    "family_presence": "A proposed design omission changes the evidence for presence.",
    "family_influence": "A proposed design omission affects the final comparison.",
    "family_panel": "A proposed design omission affects the panel comparison.",
    "assessment_gap": "Some resolved units lack documented inspection or adequate evidence.",
    "participation_change": "The set of measured houses changes.",
    "limited_overlap": "Too few houses have measurements at both endpoints.",
    "composition_change": "The panel reading depends on which houses are included.",
    "house_influence": "Removing one house changes the panel reading.",
}

_CHALLENGES = {
    "persistent": (
        "A convention shared by other houses could explain repeated presence.",
        "Before considering a signature, compare matched peers in every year and independently "
        "check distinctiveness across designs and additional comparable collections."),
    "returning": (
        "Reduced visibility during the intervening seasons could mimic an interruption.",
        "Independently inspect negative seasons for quieter occurrences at the same resolution "
        "and compare the earlier and later executions."),
    "emerging_candidate": (
        "A repeated design or an earlier occurrence outside this window could explain the pattern.",
        "Check earlier comparable collections for prior instances and test recurrence on reserved "
        "later collections with repeated designs grouped."),
    "isolated": (
        "The one positive season may reflect a single design repeated across looks.",
        "Reconstruct the positive units independently, group related designs and inspect nearby "
        "seasons for missed instances."),
    "absent": (
        "Shared framing or a narrow definition could conceal qualifying cases.",
        "Audit negatives on complete looks using independently matched complementary views."),
    "mixed": (
        "Shifts in the mix of eligible garments could change the observed shares.",
        "Recount comparable garment groups independently and repeat the comparison by design."),
    "open": (
        "A gap in coverage or a change in eligibility could alter the reading.",
        "Reconcile missing looks, inspect unresolved units independently and recalculate under "
        "each eligible population before interpreting recurrence."),
    "panel": (
        "Participation, common styling conventions or changes in visibility could shape breadth.",
        "Independently reconstruct the house lists on matched coverage, repeat without each house "
        "and compare other preselected houses and like seasons outside this search."),
}


def _assess(reading, flags, rows, years, panel=False):
    if not any(r["presence"] != "withheld" for r in rows):
        return "withheld", "No comparable estimate is available."
    concerns = []
    if any(_coverage(r) for r in rows):
        concerns.append("Look coverage leaves the broader reading inconclusive.")
    if any(r["presence"] in ("unresolved", "withheld") for r in rows) or any(
            b != a + 1 for a, b in zip(years, years[1:])):
        concerns.append("Gaps or unresolved evidence leave the full window open.")
    if reading == "insufficient" or len(years) <= 2 or (panel and len(rows) == len(years)):
        concerns.append("These fixed comparisons are insufficient for a historical pattern.")
    if reading == "unresolved" and not concerns:
        concerns.append("The historical pattern remains unresolved.")
    material = [f for f in flags if f["material"]]
    if material:
        if panel and any(f["house"] is not None for f in material):
            concerns.append("At least one house has a material limitation. Check its separate finding.")
        local = [f["code"] for f in material if not panel or f["house"] is None]
        concerns.extend(_CONCERNS[code] for code in dict.fromkeys(local) if code in _CONCERNS)
        if not concerns:
            concerns.append("The robustness checks leave the broader interpretation inconclusive.")
    if concerns:
        return "inconclusive", " ".join(concerns)
    if panel and reading == "mixed":
        return "descriptive", "Some houses gain the trait and others lose it, or a change reverses."
    if reading == "emerging_candidate":
        return "exploratory", "Repeated presence after initial absence suggests possible emergence here."
    status = "exploratory" if reading.endswith("_candidate") else "descriptive"
    return status, _READINGS[reading]


def _house(panel, house, position, pattern, rows, steps, flags):
    years = panel["years"]
    status, reading = _assess(pattern, flags, rows, years)
    complete = (len(years) > 2 and len(steps) == len(years) - 1
                and all(r["presence"] in ("present", "absent") and not _coverage(r) for r in rows))
    key = pattern if complete and pattern in _CHALLENGES else "open"
    alternative, audit = _CHALLENGES[key]
    label = _label(house, f"house {position}")
    question = _label(panel["question"], "the named question")
    units = next((_UNITS.get(r["unit"], "units") for r in rows if r["counts"]), "units")
    text = [f"At {label}, counts for {question} cover eligible {units} in the selected rosters."]
    text.extend(_event(r) for r in rows)
    text.extend(_change(step) for step in steps if step["direction"] != "withheld")
    if status == "inconclusive" and key != "open":
        text.append(_READINGS[key])
    text.append(reading)
    if any(r["counts"] and r["counts"]["unresolved"] for r in rows) and key != "open":
        audit += " Reinspect unresolved units and recompute the share limits."
    if any(f["material"] and f["code"] in ("baseline_change", "show_influence", "weighting_change")
           for f in flags):
        audit += " Reconstruct the final contrast against each earlier year and baseline window."
    if any(f["material"] and f["code"] in ("family_presence", "family_influence") for f in flags):
        audit += " Verify design memberships independently and repeat with disputed groups excluded."
    if any(f["material"] and f["code"] == "assessment_gap" for f in flags):
        audit += " Verify inspection and evidence adequacy for the flagged units."
    return dict(scope="house", house=house, status=status, pattern=pattern, statement=" ".join(text),
                events=rows, contrasts=steps, exceptions=_exceptions(rows, steps), flags=flags,
                alternative=alternative, independent_check=audit)


def _breadth(panel, assessment, evidence, periods, flags):
    rows = [r for group in evidence.values() for r in group]
    status, reading = _assess(assessment, flags, rows, panel["years"], panel=True)
    names = {h: _label(h, f"house {i}") for i, h in enumerate(evidence, 1)}
    question = _label(panel["question"], "the named question")
    text = [f"Breadth counts houses with evidence for {question} among all target houses."]
    for period in periods:
        n, year = period["houses"], period["year"]
        present, absent = len(period["present"]), len(period["absent"])
        unresolved, unavailable = len(period["unresolved"]), len(period["unavailable"])
        text.append(f"In {year}, the counts were {present}/{n} positive, {absent} negative, "
                    f"{unresolved} unresolved and {unavailable} unavailable.")
        if unresolved or unavailable:
            low, high = period["bounds"]
            text.append(f"That leaves {low} to {high} possible positive houses in the target panel.")
    changes = []
    for earlier, later in zip(periods, periods[1:]):
        if later["year"] != earlier["year"] + 1:
            continue
        for before, after in (("present", "absent"), ("absent", "present")):
            opposite = set(later[after])
            affected = [h for h in earlier[before] if h in opposite]
            if affected:
                changes.append(dict(earlier=earlier["year"], later=later["year"], before=before,
                                    after=after, houses=affected))
                labels = ", ".join(names[h] for h in affected)
                text.append(f"From {earlier['year']} to {later['year']}, the reading changed "
                            f"from {before} to {after} for {labels}.")
    text.append(reading)
    alternative, audit = _CHALLENGES["panel"]
    return dict(scope="panel", house=None, assessment=assessment, status=status,
                statement=" ".join(text), periods=periods, changes=changes, flags=flags,
                alternative=alternative, independent_check=audit)


def summarize(panel, history, spread, robustness, request=None):
    """Return a detached, finite JSON draft. Reject inconsistent inputs with ValueError."""
    try:
        check(request is None or isinstance(request, dict) and not request, "Expected an empty request")
        rows, steps, periods, flags = sources(panel, history, spread, robustness)
        findings = [_house(panel, h, i, history["houses"][h]["pattern"], rows[h], steps[h],
                           [f for f in flags if f["house"] == h])
                    for i, h in enumerate(rows, 1)]
        findings.append(_breadth(panel, spread["assessment"], rows, periods, flags))
        frame = {k: panel[k] for k in ("question", "houses", "years", "season", "line", "positioning")}
        result = dict(status="draft", findings=findings, limitations=list(_LIMITS), **frame)
        return json.loads(json.dumps(result, allow_nan=False))
    except (TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed trend inputs") from exc
