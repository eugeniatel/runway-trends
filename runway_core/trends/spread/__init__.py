"""Breadth in a named historical panel, for one aligned binary question.

Use the checked, enriched panel from the trends workflow. Synthetic examples::

    from tests.phase9_panel import panel
    from runway_core.trends import spread

    data = panel({"H": ["00", "10", "11"], "J": ["0", "1", "1"]})
    result = spread.analyze(data)
    assert result["assessment"] == "broadening_candidate"
    assert result["periods"][1]["newly_observed"] == ["H", "J"]
    assert result["periods"][2]["continuing"] == ["H", "J"]

    data = panel({"H": ["1", None, "1"], "J": ["0", "?", "0"]})
    result = spread.analyze(data)
    assert result["periods"][1]["frame"]["bounds"] == [0, 2]
    assert result["periods"][2]["separated_sightings"] == ["H"]
    assert result["balanced_houses"] == ["J"]

Each year counts distinct houses once. Frame bounds leave unavailable
cells open. Measured houses have a rate under every submitted assignment.
Balanced houses meet this condition every year. Matched houses meet it
at both ends of a comparison. All three sets retain unresolved presence.

Transitions compare consecutive years. Endpoints compare the first and
last requested years even across a gap. Counts and percentage points are
later minus earlier. The matched gain and loss bounds count houses with
rates at both ends, including those with uncertain presence. Each interval
is marginal. Shared years must retain the same assignment when reading
several contrasts together.

Assessment describes the whole frame. A candidate requires one-way
membership changes and a repeat of the changed state at multiple distinct
houses. A final-year change alone lacks that repeat. This is a conservative
description for a synthetic rehearsal, with no fitted decision boundary.
"""

from collections import Counter

from ._weighting import matched_weighting, weighting

__all__ = ["analyze"]

_KNOWN = ("present", "absent")


def _panel(panel):
    """Protect frame and unit identity. Selection owns the alignment checks."""
    from ..contract import describe

    houses, years = panel["houses"], panel["years"]
    if not houses or len(houses) != len(set(houses)) or set(houses) != set(panel["cells"]):
        raise ValueError("Expected one series per named house")
    if not years or any(type(y) is not int for y in years) or years != sorted(set(years)):
        raise ValueError("Expected distinct years in increasing order")
    rows, states = {}, {}
    events, units = set(), set()
    for year in years:
        row, state = {}, {}
        for h in houses:
            cell = panel["cells"][h].get(str(year))
            if not cell or cell["house"] != h or cell["year"] != year:
                raise ValueError("Supply the corresponding house-year cell or explicit gap")
            event = cell["event_id"]
            if (event is None) != (cell["status"] == "missing") or event in events:
                raise ValueError("Each covered house-year needs a distinct event")
            if event is not None:
                events.add(event)
            row[h] = cell
            state[h] = describe(cell)["presence"]
            if state[h] != "withheld":
                units.add(cell["unit"])
                if any(r["counts"].get("unit", cell["unit"]) != cell["unit"]
                       for r in cell["reports"].values()):
                    raise ValueError("Report and cell units disagree")
        rows[year], states[year] = row, state
    if len(units) > 1:
        raise ValueError("Align the measured unit before comparing houses or years")
    return rows, states


def _breadth(houses, state):
    n = len(houses)
    counts = Counter(state[h] for h in houses)
    p, a = counts["present"], counts["absent"]
    return dict(n=n, present=p, absent=a, unresolved=counts["unresolved"],
                unavailable=counts["withheld"], bounds=[p, n - a] if n else None,
                bounds_pct=[100 * p / n, 100 * (n - a) / n] if n else None,
                coverage_pct=100 * (p + a) / n if n else None,
                among_resolved_pct=100 * p / (p + a) if p + a else None)


def _change(houses, left, right):
    n = len(houses)
    if not n:
        return dict(n=0, earlier_bounds=None, later_bounds=None, direction="withheld",
                    bounds=None, bounds_pp=None, difference=None)
    earlier, later = _breadth(houses, left), _breadth(houses, right)
    lo = later["bounds"][0] - earlier["bounds"][1]
    hi = later["bounds"][1] - earlier["bounds"][0]
    direction = ("higher" if lo > 0 else "lower" if hi < 0 else
                 "equal" if lo == hi == 0 else "unresolved")
    return dict(n=n, earlier_bounds=earlier["bounds"], later_bounds=later["bounds"],
                direction=direction, bounds=[lo, hi], bounds_pp=[100 * lo / n, 100 * hi / n],
                difference=lo if lo == hi else None)


def _series(rows, states, balanced):
    """D155 and D161. Break continuity whenever an intervening state is open."""
    periods = []
    seen, gaps = set(), set()
    previous, prior = None, {}
    for year, state in states.items():
        row = rows[year]
        adjacent = previous is not None and year == previous + 1
        if not adjacent and previous is not None:
            gaps.update(state)
        available = [h for h in state if state[h] != "withheld"]
        groups = {key: [] for key in ("present", "absent", "unresolved", "unavailable",
                                     "missing", "blocked", "withheld", "first_observed",
                                     "newly_observed", "first_after_gap", "continuing",
                                     "returning", "separated_sightings", "lost")}
        for h, value in state.items():
            if value == "withheld":
                groups["unavailable"].append(h)
                status = row[h]["status"]
                groups["withheld" if status == "usable" else status].append(h)
            else:
                groups[value].append(h)
            if value not in _KNOWN:
                gaps.add(h)
            elif value == "absent":
                if adjacent and prior[h] == "present":
                    groups["lost"].append(h)
            else:
                if h not in seen:
                    groups["first_observed"].append(h)
                    if previous is not None:
                        groups["first_after_gap" if h in gaps else "newly_observed"].append(h)
                elif h in gaps:
                    groups["separated_sightings"].append(h)
                elif prior[h] == "present":
                    groups["continuing"].append(h)
                else:
                    groups["returning"].append(h)
                seen.add(h)
                gaps.discard(h)
        measured = dict(houses=available, breadth=_breadth(available, state),
                        weighting=weighting([row[h] for h in available], show_weights=True))
        periods.append(dict(year=year, frame=_breadth(state, state), **groups, measured=measured,
                            balanced=dict(breadth=_breadth(balanced, state),
                                          weighting=weighting([row[h] for h in balanced]))))
        previous, prior = year, state
    return periods


def _conditional(count, opportunities):
    return dict(count=count, opportunities=opportunities,
                pct=100 * count / opportunities if opportunities else None)


def _comparison(start, end, rows, states, balanced):
    from ..contract import contrast

    left, right = states[start], states[end]
    first, last = rows[start], rows[end]
    groups = {key: [] for key in ("entered_coverage", "left_coverage", "neither_available",
                                  "matched", "unresolved", "resolved", "gains", "losses",
                                  "present_both", "absent_both")}
    directions = {key: [] for key in ("higher", "lower", "equal", "unresolved", "withheld")}
    pairs = {("absent", "present"): "gains", ("present", "absent"): "losses",
             ("present", "present"): "present_both", ("absent", "absent"): "absent_both"}
    for h in left:
        a, b = left[h], right[h]
        if "withheld" in (a, b):
            key = ("neither_available" if a == b else
                   "entered_coverage" if a == "withheld" else "left_coverage")
            groups[key].append(h)
            directions["withheld"].append(h)
            continue
        groups["matched"].append(h)
        directions[contrast(first[h], last[h])["direction"]].append(h)
        if "unresolved" in (a, b):
            groups["unresolved"].append(h)
        else:
            groups["resolved"].append(h)
            groups[pairs[a, b]].append(h)

    matched = groups["matched"]
    gains, losses = len(groups["gains"]), len(groups["losses"])
    uncertain = groups["unresolved"]
    possible_gains = sum(left[h] != "present" and right[h] != "absent" for h in uncertain)
    possible_losses = sum(left[h] != "absent" and right[h] != "present" for h in uncertain)
    return dict(earlier=start, later=end, adjacent=end == start + 1, **groups,
                frame_change=_change(left, left, right),
                balanced_change=_change(balanced, left, right),
                matched_change=_change(matched, left, right),
                resolved_change=_change(groups["resolved"], left, right),
                matched_gain_bounds=[gains, gains + possible_gains] if matched else None,
                matched_loss_bounds=[losses, losses + possible_losses] if matched else None,
                gain_among_resolved=_conditional(gains, gains + len(groups["absent_both"])),
                loss_among_resolved=_conditional(losses, losses + len(groups["present_both"])),
                within_house_prevalence=directions,
                matched_weighting=matched_weighting([first[h] for h in matched],
                                                    [last[h] for h in matched]))


def _assess(houses, periods, transitions):
    """Apply the same repeat criterion to gains and losses."""
    if len(houses) < 2 or len(periods) < 2:
        return "insufficient", "Comparing breadth requires multiple houses and years."
    if len(transitions) != len(periods) - 1 or any(
            p["unresolved"] or p["unavailable"] for p in periods):
        return "unresolved", "The full frame has gaps or unresolved house presence."
    gains = {h for step in transitions for h in step["gains"]}
    losses = {h for step in transitions for h in step["losses"]}
    if gains and losses:
        return "mixed", "Gains and losses both occur. Net counts can hide turnover or reversals."
    if not gains and not losses:
        return "unchanged", "House presence is identical each year. Unit prevalence can still vary."
    if len(gains | losses) == 1:
        return "insufficient", "Only one house changes membership."
    # No opposite step anywhere. Each non-final change therefore persists
    # into at least one more measured year at that same house.
    key = "gains" if gains else "losses"
    repeated = {h for step in transitions[:-1] for h in step[key]}
    if len(repeated) < 2:
        return "insufficient", "The changed state lacks follow-up at multiple houses."
    if gains:
        return "broadening_candidate", "Multiple houses gain and repeat presence without any losses."
    return "narrowing_candidate", "Multiple houses lose presence and repeat absence without any gains."


def analyze(panel):
    """Return a detached, descriptive record. The caller owns verification and replay."""
    houses, years = panel["houses"], panel["years"]
    rows, states = _panel(panel)
    balanced = [h for h in houses if all(state[h] != "withheld" for state in states.values())]
    periods = _series(rows, states, balanced)
    transitions = [_comparison(a, b, rows, states, balanced)
                   for a, b in zip(years, years[1:]) if b == a + 1]
    endpoints = (_comparison(years[0], years[-1], rows, states, balanced)
                 if len(years) > 1 else None)
    assessment, reason = _assess(houses, periods, transitions)
    limits = list(panel["limitations"]) + [
        "Each house counts once per year for this question on its measured units. "
        "Repeated designs, show size and evidence coverage can affect detection.",
        "Frame bounds allow either outcome for unresolved and unavailable houses. "
        "Unavailable houses supply no measured rate. Balanced coverage requires a defined "
        "rate every year and can select a different group of houses.",
        "First observed means first documented in this window. Newly observed requires all "
        "earlier years absent. A return requires a fully observed interval of absence.",
        "Matched gain and loss bounds are separate ranges of house counts. Conditional rates "
        "use pairs with resolved presence at both ends. Endpoint contrasts leave intervening states open.",
        "The equal-house mean gives each measured house the same weight. Pooled prevalence "
        "gives eligible looks equal weight and is withheld for other units. Compare the same houses over time.",
        "Selected counts and selected bounds use each event's chosen scenario. Other ranges "
        "allow all combinations of submitted local assignments and unresolved labels. "
        "They exclude omitted units, classification errors and shared bias.",
        "Candidate labels require repeated one-way membership changes at multiple houses. "
        "No inference of origin, influence, stability, wider trend, adoption or forecast follows.",
    ]
    return dict(question=panel["question"], season=panel["season"], line=panel["line"],
                positioning=panel["positioning"], selection=panel["selection"],
                houses=list(houses), years=list(years), balanced_houses=balanced,
                periods=periods, transitions=transitions, endpoints=endpoints,
                assessment=assessment, reason=reason, limitations=limits)
