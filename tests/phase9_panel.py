"""Lightweight descriptive panel for unit tests. No claims of actual ledger replay."""

from string import ascii_lowercase

from runway_core import dependencies
from runway_core.measurement.counts import _summary


def report(marks, question="skirt"):
    states = {"1": "present", "0": "absent", "?": "indeterminate",
              "-": "not_examined", "x": "not_applicable"}
    members = []
    for i, mark in enumerate(marks):
        look = ascii_lowercase[i] if i < 26 else f"z-{i:05}"
        members.append(dict(unit_id=look, appearance_id=look, status=states[mark],
                            slots=[look], missing=mark == "-", adequate=mark not in "-x",
                            inspected=mark not in "-x"))
    counts = _summary(members, "Synthetic appearances", "form_presence")
    counts.update(unit="appearance", qualifier=question, value=None,
                  opportunity="appearance", denominator="eligible appearances")
    return dict(assignment={}, members=members, counts=counts, withheld_reason=None,
                exclusions={}, opportunities=[], gaps=[])


def panel(histories, *, question="skirt", start=2023):
    """One string of marks per house and year, e.g. panel({"H": ["00", None, "11"]})."""
    houses = list(histories)
    years = list(range(start, start + len(histories[houses[0]])))
    group = dict(season="PF", line="RTW", positioning="women")
    data = dict(question=question, houses=houses, years=years, selection="Synthetic panel",
                aliases={}, gaps=[], cells={}, limitations=[], **group)
    for house in houses:
        if len(histories[house]) != len(years):
            raise ValueError("Make every synthetic gap explicit")
        cells = data["cells"][house] = {}
        for year, marks in zip(years, histories[house]):
            cell = cells[str(year)] = dict(house=house, year=year, reasons=[], cautions=[])
            if marks is None:
                data["gaps"].append(dict(house=house, year=year, reason="No coverage"))
                cell.update(event_id=None, status="missing", reasons=["No coverage"])
                continue
            event = f"{house}-{year}"
            data["aliases"][event] = question
            metadata = dict(event_id=event, house=house, year=year, verified_total=len(marks),
                            format="runway", creative_direction="Synthetic", sequence_gaps=0,
                            expected=len(marks), scope="Synthetic appearances", **group)
            cell.update(event_id=event, status="usable", alias=question, scenario="fixed",
                        pin=dependencies.measurement(event, 2), unit="appearance",
                        registered=len(marks), verified_total=len(marks), event=metadata,
                        sources=[dict(source_id="studio", medium="photo", version="v1",
                                      locator="urn:synthetic:" + event, availability="available")],
                        reports={"fixed": report(marks, question)}, inputs=[])
    return data
