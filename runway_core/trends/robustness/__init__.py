"""Descriptive sensitivity checks for one historical panel (D35–46, D63–68, D151–180).

Use the enriched panel in the operator's current draft. For a synthetic
example, suppose H has three measured seasons and appearances a and b in
H-2025 are proposed as related::

    from runway_core.trends import robustness
    from tests.phase9_panel import panel
    data = panel({"H": ["100", "100", "110"], "J": ["000", "000", "000"]})
    checks = robustness.analyze(data)
    assert checks["houses"]["H"]["each_prior"][0]["direction"] == "higher"
    trial = robustness.analyze(data, {"families": {"related": {"H-2025": ["a", "b"]}}})
    reduced = trial["families"]["related"]["houses"]["H"]
    assert reduced["each_prior"][0]["direction"] == "lower"

Windows are all suffixes of the requested years before the final year.
The first includes the whole requested baseline. Each compares an equal
mean of show shares and, separately, the pooled eligible units against
the final share. Missing or unavailable seasons withhold affected windows.
Available_prior uses only the explicitly listed usable earlier shows.
Omit_show challenges this latter reading. Omitting the endpoint withholds
that comparison and separately tests the series ending one year earlier.

Panel comparisons show the change in mean prevalence (one vote per house)
and the change in the fraction of houses with any positive unit. Available
uses each year's coverage, paired holds both endpoints in common, balanced
holds all years in common. Omit_house drops one paired house at a time.
The result is descriptive, including changes that depend on the roster.

Each family assumption is a separate hypothetical exclusion. A single
assumption can omit groups in several events. Overlap across assumptions
is allowed. Only affected event ledgers and house comparisons are repeated.
Omitted units and retained members trace to the original reports and pins.
No matching, distinct-design count, or independent replication is inferred.

Material flags identify specific obstacles or contradictions in the named
reading. They are neither tests of significance nor judgments of importance.
Source, method and visibility changes prompt review. A different recording
date, locator or local source ID alone is not a change in evidence quality.
"""

from functools import partial

from ...synthesis.replay import distinct_ids, snapshot
from . import _checks, _evidence, _families
from ._ranges import Season, house_readings, panel_readings

__all__ = ["analyze"]

_DEFAULT = object()


def _series(panel):
    houses, years, cells = panel["houses"], panel["years"], panel["cells"]
    if not houses or distinct_ids(houses) != cells.keys():
        raise ValueError("Supply each target house once")
    if (not isinstance(years, list) or not years or any(type(y) is not int for y in years)
            or years != sorted(set(years))):
        raise ValueError("Supply distinct, ordered target years")
    series, events, units = {}, set(), set()
    for h in houses:
        if cells[h].keys() != {str(y) for y in years}:
            raise ValueError("Keep a cell for every year, including gaps")
        series[h] = []
        for y in years:
            cell = cells[h][str(y)]
            event = cell["event_id"]
            if cell["house"] != h or cell["year"] != y:
                raise ValueError("Misplaced historical event")
            if (cell["status"] == "missing") != (event is None) or event in events:
                raise ValueError("Supply distinct events or explicit gaps")
            if event is not None:
                events.add(event)
            if cell["status"] == "usable":
                units.add(cell["unit"])
            series[h].append(Season(cell))
    if len(units) > 1:
        raise ValueError("Compare a common unit")
    return series


def _analyze(panel, request):
    series = _series(panel)
    result = {key: panel[key] for key in ("question", "season", "line", "positioning", "years",
                                          "selection")}
    result.update(flags=[], houses={}, panel=panel_readings(series, omissions=True),
                  families=_families.alternatives(series, request))

    def flag(code, reason, *, house=None, material=True, **context):
        result["flags"].append(dict(code=code, house=house, reason=reason, material=material,
                                    **context))

    for house, shows in series.items():
        record = result["houses"][house] = house_readings(shows)
        details = [_evidence.detail(s) for s in shows]
        record["cells"] = {str(r["year"]): r for r in details}
        report = partial(flag, house=house)
        _evidence.inspect(details, report)
        _checks.challenge_history(shows, record, report)
    _checks.challenge_panel(result["panel"], flag)
    for name, trial in result["families"].items():
        _checks.challenge_family(name, trial, result, flag)

    result["limitations"] = [
        *panel["limitations"],
        "Later minus earlier in percentage points. Classification bounds cover only submitted "
        "eligibility scenarios and unresolved units. They exclude missed shows and label errors.",
        "Only the listed years contribute. A comparison across a gap cannot establish continuity.",
        "Equal-show means differ in weighting from pooled units. House presence and mean "
        "within-house prevalence answer separate questions.",
        "The offset to zero is the hypothetical differential correction that would remove "
        "a strict direction at its nearest bound. Shared bias and precision are unknown.",
        "Evidence changes compare recorded conditions for the selected scenario and the "
        "source registry. Identical metadata cannot establish comparable views or independence.",
        "Omissions change the population. No origin, influence, meaningful stability, wider "
        "trend, adoption, forecast, approval or independent validation follows.",
        ("Families are supplied appearance omissions. Their membership remains hypothetical."
         if result["families"] else "Repeated-design sensitivity was not tested.")
    ]
    return snapshot(result)


def analyze(panel, request=_DEFAULT):
    """Analyze a checked, enriched panel. Omit request for the default empty object."""
    try:
        return _analyze(panel, {} if request is _DEFAULT else snapshot(request))
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed historical panel or omission request") from exc
