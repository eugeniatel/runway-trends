"""Within-house histories of one binary question in like seasons and lines.

Pass the enriched, checked panel from the trends workflow. Synthetic examples::

    from tests.phase9_panel import panel
    from runway_core.trends import history

    data = panel({"H": ["100", "000", "110", "100"]})
    h = history.analyze(data)["houses"]["H"]
    assert h["pattern"] == "returning"
    assert h["returns"][0]["absent_years"] == [2024]
    assert h["steps"][-1]["direction"] == "lower"
    assert h["baseline_changes"][-1]["difference_pp"] == 0

    data = panel({"H": ["111", "110", "100"]})
    h = history.analyze(data)["houses"]["H"]
    assert (h["pattern"], h["prevalence_path"]) == ("persistent", "decreasing")

Each period links to the event, alias, measurement pin and local scenario.
The selected ledger retains D44 fractions and denominators. bounds_pct and
changes in percentage points cover all submitted assignments. Baseline
comparisons use the first requested year, even when unavailable. Only steps
between consecutive years can contribute to a path. A strict rate contrast
can survive uncertainty about presence, so transitions are separate.

The presence label covers the full target window. Fewer than three seasons
are insufficient. A gap or unresolved presence leaves the label open.
One sighting is isolated even at the edge. An emerging candidate has an
initial absence followed by a single run through the end of the window
lasting at least two seasons. A returning trait ends present after an
observed interruption. If it disappears again the history is mixed and
retains the completed return. Runs may extend beyond an open edge.
"""

from ...synthesis.replay import snapshot

__all__ = ["analyze"]

_RESOLVED = ("present", "absent")


def _period(cell):
    from ..contract import describe

    fields = ("year", "event_id", "reasons", "cautions", "alias", "pin", "scenario",
              "unit", "registered", "verified_total", "basis", "feature_id", "level")
    period = {k: cell[k] for k in fields if k in cell}
    period.update(describe(cell))
    alternatives = {}
    if cell["status"] == "usable":
        for name, report in sorted(cell["reports"].items()):
            if name == cell["scenario"]:
                continue
            counts = dict(report["counts"])
            if report.get("withheld_reason"):
                counts["withheld_reason"] = report["withheld_reason"]
            alternatives[name] = counts
    return dict(period, alternatives=alternatives)


def _change(earlier, later):
    from ..contract import contrast

    return dict(earlier=earlier["year"], later=later["year"], **contrast(earlier, later))


def _recurrence(years, states):
    """D154–155 and D161. A run can have an open edge on either side."""
    runs, returns, separated = [], [], []
    last = None
    for i, (year, state) in enumerate(zip(years, states)):
        if state != "present":
            continue
        if last is not None and year == years[last] + 1:
            runs[-1]["end"] = year
            runs[-1]["length"] += 1
        else:
            if last is not None:
                gap = _gap(years, states, last, i)
                if len(gap["absent_years"]) == gap["intervening"]:
                    returns.append(gap)
                else:
                    separated.append(gap)
            closed = i > 0 and years[i - 1] == year - 1 and states[i - 1] == "absent"
            runs.append(dict(start=year, end=year, length=1, open_left=not closed))
        closed = i + 1 < len(years) and years[i + 1] == year + 1 and states[i + 1] == "absent"
        runs[-1]["open_right"] = not closed
        last = i
    return dict(runs=runs, returns=returns, separated_sightings=separated)


def _gap(years, states, earlier, later):
    """Conservative limits on the longest absence, leaving unknown seasons open."""
    absent, unknown = [], []
    longest = streak = 0
    for i in range(earlier + 1, later):
        year = years[i]
        if states[i] == "absent":
            streak = streak + 1 if absent and year == absent[-1] + 1 else 1
            longest = max(longest, streak)
            absent.append(year)
        else:
            unknown.append(year)
    distance = years[later] - years[earlier]
    return dict(earlier=years[earlier], later=years[later], distance=distance,
                intervening=distance - 1, absent_years=absent, unresolved_years=unknown,
                unlisted_count=distance - (later - earlier),
                longest_absence_limits=[longest, distance - 1])


def _pattern(states, runs, consecutive):
    """Classify the whole window. More local evidence stays in the run and gap records."""
    if len(states) < 3:
        return "insufficient"
    if not consecutive or any(s not in _RESOLVED for s in states):
        return "unresolved"
    if not runs:
        return "absent"
    if len(runs) == 1:
        if runs[0]["length"] == len(states):
            return "persistent"
        if runs[0]["length"] == 1:
            return "isolated"
        if states[-1] == "present":
            return "emerging_candidate"
    elif states[-1] == "present":
        return "returning"
    return "mixed"


def _movement(steps):
    """D156. Exact plateaus preserve a turn. Uncertain links break the chain."""
    reversals, plateaus = [], []
    previous = last_year = None
    for step in steps:
        direction = step["direction"]
        if last_year != step["earlier"]:
            previous = None
        last_year = step["later"]
        if not step["presence_transition"] or direction in ("unresolved", "withheld"):
            previous = None
        elif direction == "equal":
            plateaus.append([step["earlier"], step["later"]])
        else:
            if previous and previous["direction"] != direction:
                reversals.append(dict(kind="peak" if direction == "lower" else "trough",
                                      start=previous["earlier"], end=step["later"],
                                      turn_start=previous["later"], turn_end=step["earlier"]))
            previous = step
    return dict(reversals=reversals, plateaus=plateaus)


def _prevalence_path(pattern, steps):
    if pattern in ("insufficient", "unresolved"):
        return pattern
    directions = {s["direction"] for s in steps}
    if directions & {"unresolved", "withheld"}:
        return "unresolved"
    if {"higher", "lower"} <= directions:
        return "mixed"
    if "higher" in directions:
        return "nondecreasing" if "equal" in directions else "increasing"
    if "lower" in directions:
        return "nonincreasing" if "equal" in directions else "decreasing"
    return "equal"


def _house(panel, house):
    years, cells = panel["years"], panel["cells"][house]
    ordered = []
    for year in years:
        cell = cells.get(str(year))
        if not cell or cell["house"] != house or cell["year"] != year:
            raise ValueError("Expected a matching cell or explicit gap for each house and year")
        if "event" in cell:
            event = cell["event"]
            if (any(event[k] != cell[k] for k in ("house", "year", "event_id"))
                    or any(event[k] != panel[k] for k in ("season", "line", "positioning"))):
                raise ValueError("Registered event falls outside this house or comparison")
        ordered.append(cell)
    periods = [_period(cell) for cell in ordered]
    states = [p["presence"] for p in periods]
    recurrence = _recurrence(years, states)
    baseline_changes = [_change(ordered[0], cell) for cell in ordered[1:]]
    steps = []
    for i, (earlier, later) in enumerate(zip(ordered, ordered[1:])):
        if later["year"] != earlier["year"] + 1:
            continue
        pair = states[i:i+2]
        transition = pair if all(s in _RESOLVED for s in pair) else None
        steps.append(dict(_change(earlier, later), presence_transition=transition))

    consecutive = len(steps) == len(years) - 1
    pattern = _pattern(states, recurrence["runs"], consecutive)
    path = _prevalence_path(pattern, steps)
    limitations = []
    if len(years) < 3:
        limitations.append("Fewer than three target seasons cannot establish a history pattern.")
    if not consecutive:
        limitations.append("Unlisted years interrupt the sequence of like seasons.")
    if any(s not in _RESOLVED for s in states):
        limitations.append("Presence is unresolved or unavailable in part of this window.")
    if pattern == "persistent":
        limitations.append("Repeated presence can prompt investigation of a house signature. "
                           "It cannot establish one.")
    if pattern == "isolated":
        limitations.append("Only one target season has a sighting. Other windows could differ.")
    if any(s["direction"] == "unresolved" for s in steps):
        limitations.append("At least one adjacent rate comparison has an unresolved direction.")
    return dict(years=list(years), periods=periods, pattern=pattern, presence_path=states,
                baseline_year=years[0], baseline_changes=baseline_changes, steps=steps,
                prevalence_path=path, limitations=limitations, **_movement(steps), **recurrence)


def analyze(panel):
    """Describe each house separately in a checked, enriched single-question panel."""
    years = panel["years"]
    if (not years or any(type(y) is not int for y in years)
            or any(a >= b for a, b in zip(years, years[1:]))):
        raise ValueError("Expected distinct target years in increasing order")
    houses = {h: _house(panel, h) for h in panel["houses"]}
    limitations = list(panel["limitations"]) + [
        "Presence concerns at least one eligible unit under every submitted scenario. "
        "Patterns describe only the named seasons and measured populations.",
        "Bounds cover unresolved classifications and submitted eligibility choices. "
        "Omitted looks, shared bias and label errors need separate checks.",
        "Baseline changes compare endpoints only. Repeated designs may drive appearance rates.",
        "These histories cannot establish origin, influence, meaningful stability, a wider trend, "
        "consumer adoption or a forecast.",
    ]
    return snapshot(dict(question=panel["question"], season=panel["season"], line=panel["line"],
                         positioning=panel["positioning"], selection=panel["selection"],
                         houses=houses, limitations=limitations))
