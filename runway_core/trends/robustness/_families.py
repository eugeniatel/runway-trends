"""D167 and D169–174. Omit all units within each named appearance."""

from collections import Counter

from ...measurement.counts import _summary
from ...observations.storage import text
from ._ranges import Season, house_readings, panel_readings


def _without(report, omitted):
    base = report["counts"]
    members = [m for m in report["members"] if m["appearance_id"] not in omitted]
    counts = _summary(members, "Measured units remaining after omission", base["feature"])
    counts.update({k: base[k] for k in ("unit", "qualifier", "value", "opportunity", "denominator")})
    if base["adequate"] is None:
        counts.update(adequate=None, assessed=None, evidence_coverage=None)
    reason = report["withheld_reason"] or base.get("withheld_reason")
    if reason:
        counts.update(minimum=None, maximum=None, resolved_share=None, withheld_reason=reason)
    slots = [s for s in report["opportunities"] if s["appearance_id"] not in omitted]
    return dict(counts=counts, members=members, withheld_reason=reason,
                assignment=report["assignment"],
                exclusions=dict(Counter(s["exclusion"] for s in slots if s["exclusion"])),
                gaps=dict(Counter(s["source"] for s in slots if not s["exclusion"]
                                  and s["source"] != "adjudication")),
                omitted_units=[m["unit_id"] for m in report["members"] if m["appearance_id"] in omitted])


def _omit(show, members):
    cell = show.cell
    if not isinstance(members, list) or not members:
        raise ValueError("List appearances to omit in each named event")
    text(*members)
    omitted = set(members)
    known = {m["appearance_id"] for r in cell["reports"].values() for m in r["members"]}
    if len(members) != len(omitted) or omitted - known:
        raise ValueError("Name distinct measured appearances from this event")
    reports = {}
    for name, report in sorted(cell["reports"].items()):
        reports[name] = _without(report, omitted)
    changed = Season(dict(cell, reports=reports))
    # The central panel holds the original ledgers. Retain the keys to each
    # remaining unit and its D38 state, including exclusions and missed units.
    ledgers = {}
    for name, report in reports.items():
        pointers = [{k: m[k] for k in ("unit_id", "appearance_id", "status")}
                    for m in report["members"]]
        ledgers[name] = dict(report, members=pointers)
    return changed, dict(house=cell["house"], year=cell["year"], unit=cell["unit"],
                         pin=cell["pin"], scenario=cell["scenario"], omitted=sorted(omitted),
                         presence=changed.description["presence"],
                         bounds_pct=changed.description["bounds_pct"], scenarios=ledgers)


def _alternative(series, spec, events):
    if not isinstance(spec, dict) or not spec or spec.keys() - events.keys():
        raise ValueError("Key each group by an in-panel usable event")
    alternative = {house: list(shows) for house, shows in series.items()}
    details = {}
    for event in sorted(spec):
        house, index = events[event]
        show = series[house][index]
        alternative[house][index], details[event] = _omit(show, spec[event])
    houses = {house: house_readings(alternative[house])
              for house in sorted({d["house"] for d in details.values()})}
    return dict(events=details, houses=houses, panel=panel_readings(alternative, omissions=False))


def alternatives(series, request):
    if not isinstance(request, dict) or request.keys() - {"families"}:
        raise ValueError("Expected an object with optional families")
    if "families" not in request:
        return {}
    groups = request["families"]
    if not isinstance(groups, dict) or not groups:
        raise ValueError("Name at least one family omission")
    text(*groups)
    events = {s.cell["event_id"]: (h, i) for h, shows in series.items()
              for i, s in enumerate(shows) if s.cell["status"] == "usable"}
    return {name: _alternative(series, groups[name], events) for name in sorted(groups)}
