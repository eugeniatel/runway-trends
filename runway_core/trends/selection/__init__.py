"""Select a fixed panel for one binary prevalence question (D35–38, D44, D63–66).

For example, given two current synthetic collection.build datasets::

    from runway_core.trends import selection
    datasets = {"H-2023": first, "H-2025": last}
    panel = selection.prepare(datasets, {
        "question": "skirt", "houses": ["H"], "years": [2023, 2024, 2025],
        "season": "PF", "line": "RTW", "positioning": "women",
        "selection": "Follow the same synthetic line across the declared period.",
        "aliases": {"H-2023": "skirt", "H-2025": "visible_skirt"},
        "gaps": [{"house": "H", "year": 2024, "reason": "No coverage"}]})
    assert panel["cells"]["H"]["2024"]["status"] == "missing"
    pin = panel["cells"]["H"]["2025"]["pin"]

The question is a display key. Each alias selects the actual proposition in
one event. Registered metadata locates that event in the grid. A malformed
frame or snapshot raises ValueError. An unavailable estimate blocks its own
cell. An alignment conflict blocks both endpoints, even if one has another
block already. There is no preferred event or majority definition.

This panel compares visual prevalence with identical event and measurement
scope wording across events. It withholds whole-event comparisons for
unverified or conflicting totals, recorded gaps in the sequence, incomplete
rosters and empty or withheld scenarios. Unexamined and indeterminate
members remain eligible under D44. No minimum resolved share is imposed.

The caller rebuilds measurements, checks permissions and enriches the panel
with the original scenario ledgers and evidence before any analysis.
"""

from itertools import combinations
import re

from ... import collection
from ...compare import alignment
from ...compare.alignment._snapshot import snapshot as check_dataset
from ...measurement.counts import _report
from ...measurement.storage import METHODS
from ...observations.definitions import EDITION
from ...observations.storage import dump, text
from ...synthesis.replay import distinct_ids, snapshot
from ...visual.adapters import fields

__all__ = ["prepare"]

_GROUP = ("season", "line", "positioning")


def _frame(datasets, request):
    fields(request, {"question", "houses", "years", *_GROUP, "selection", "aliases", "gaps"})
    text(request["question"], request["selection"], *(request[k] for k in _GROUP))
    if not distinct_ids(request["houses"]):
        raise ValueError("Supply at least one house")
    years = request["years"]
    # Match the evidence registry's four-digit collection years.
    if (not isinstance(years, list) or not years
            or any(type(y) is not int or not 1000 <= y <= 9999 for y in years)
            or any(b != a + 1 for a, b in zip(years, years[1:]))):
        raise ValueError("Supply consecutive, increasing collection years")
    suffix = re.fullmatch(r"[^0-9]+(\d{2}|\d{4})", request["season"])
    if suffix and any(not str(year).endswith(suffix[1]) for year in years):
        raise ValueError("Season and collection years disagree")
    aliases = request["aliases"]
    if not isinstance(datasets, dict) or not isinstance(aliases, dict) or datasets.keys() != aliases.keys():
        raise ValueError("Name exactly one question alias per supplied event")
    text(*aliases, *aliases.values())
    if not isinstance(request["gaps"], list):
        raise ValueError("Supply an array of explicit gaps")
    cells = {h: {str(y): None for y in years} for h in request["houses"]}
    for gap in request["gaps"]:
        fields(gap, {"house", "year", "reason"})
        text(gap["reason"])
        _place(cells, gap["house"], gap["year"], None, [gap["reason"]])
    return cells


def _place(cells, house, year, event_id, reasons):
    text(house)
    if type(year) is not int or house not in cells or str(year) not in cells[house]:
        raise ValueError("Event or gap outside the declared houses and years")
    if cells[house][str(year)] is not None:
        raise ValueError(f"More than one event or gap for {house!r} in {year}")
    cell = dict(house=house, year=year, event_id=event_id, reasons=reasons, cautions=[],
                status="missing" if event_id is None else "usable")
    cells[house][str(year)] = cell
    return cell


def _coverage(data, cell):
    event = data["event"]
    reasons, cautions = cell["reasons"], cell["cautions"]
    size, total, gaps = len(data["appearances"]), event["verified_total"], event["sequence_gaps"]
    for key in ("expected", "verified_total", "sequence_gaps"):
        count = event[key]
        if count is not None and (type(count) is not int or count < (0 if key == "sequence_gaps" else 1)):
            raise ValueError(f"Invalid registered {key}")
    for count, key in ((total, "total_basis"), (gaps, "gap_basis")):
        if count is not None:
            text(event[key])
        elif event[key] is not None:
            raise ValueError(f"Unexpected {key} without a registered count")
    for key in ("scope", "exclusions", "limitations", "format"):
        if event[key] is not None:
            text(event[key])
    if event["scope"] is None:
        reasons.append("The event scope is undocumented.")
    if total is None:
        reasons.append(f"No verified total for the {size} registered appearances.")
    elif size < total:
        reasons.append(f"Incomplete coverage. Only {size} of the verified total of {total} are registered.")
    elif size > total:
        reasons.append(f"The {size} registered appearances exceed the verified total of {total}.")
    if event["expected"] is not None and event["expected"] != size:
        reasons.append(f"The expected count of {event['expected']} conflicts with {size} registered appearances.")
    if gaps is None:
        cautions.append("Sequence completeness is unknown. No walk order is inferred.")
    elif gaps:
        reasons.append(f"Reconcile {gaps} recorded sequence gaps before comparing whole events.")
    for key in ("exclusions", "limitations"):
        if event[key]:
            cautions.append(f"Event {key} include {event[key]}")


def _measurement(data, cell):
    alias = cell["alias"]
    question, roster = data["questions"][alias], data["rosters"][alias]
    payload = question["payload"]
    cell.update(pin=question["pin"], scenario=question["scenario"], unit=payload["unit"])
    reasons, cautions = cell["reasons"], cell["cautions"]
    for kind, record, version in (("collection", data, collection.METHOD),
                                  ("roster", roster, METHODS["roster"]),
                                  ("measurement", question, METHODS["measurement"])):
        if record["method"] != version:
            reasons.append(f"Unsupported {kind} method version.")
    if payload["methodology"] != EDITION:
        reasons.append("Only Edition 5 recording definitions are supported.")
    if payload["basis"] != "visual":
        reasons.append("Attributed source claims cannot supply visual prevalence.")
    if payload["family_id"] is not None or payload["feature_id"] == "family_membership":
        reasons.append("Family membership is local to one event.")
    if not any(slot["entity_id"] is not None for slot in roster["payload"]["slots"]):
        reasons.append("No measurement opportunities are bound to participants.")
    # Phase 8 checks the selected report. A withheld or empty alternative
    # matters just as much here, so verify it before acting on its contents.
    reports = payload["reports"]
    if not reports[cell["scenario"]]["assignment"] and set(reports) != {"fixed"}:
        raise ValueError("Only disputed eligibility can have named scenarios")
    looks = set(data["appearances"])
    for name, report in sorted(reports.items()):
        text(name)
        if name != cell["scenario"]:
            replay = _report(roster["payload"], payload["inputs"], report["assignment"])
            if dump(replay) != dump(report):
                raise ValueError(f"Inconsistent alternative eligibility report {name!r}")
            if report["counts"]["unresolved"]:
                cautions.append(f"Alternative {name!r} retains unresolved eligible units.")
        outside = looks - {member["appearance_id"] for member in report["members"]}
        if outside:
            message = f"Scenario {name!r} lacks roster members for {len(outside)} registered appearances."
            # Appearance questions need every look even when the alias counts
            # targets. An item question can have several bags or no bag on a
            # given look. Keep gallery coverage and inventory coverage distinct.
            if payload["unit"] == "appearance" or payload["policy"]["opportunity"] == "appearance":
                reasons.append(message)
            else:
                cautions.append(message + " Check the item or participant inventory separately. "
                                "The rate describes only the declared eligible units.")
        if report["withheld_reason"]:
            reasons.append(f"Scenario {name!r} is withheld. " + report["withheld_reason"])
        if not report["counts"]["eligible"]:
            reasons.append(f"Scenario {name!r} has an empty eligible population.")
    if len(reports) > 1:
        cautions.append("Check every submitted eligibility scenario, including alternatives to the selection.")


def _compare(datasets, events, question):
    # Evaluate the original set throughout. Missing roles can make comparisons
    # nontransitive, so comparing only to the first available year is unsafe.
    for a, b in combinations(sorted(events), 2):
        left, right = events[a], events[b]
        spec = {question: dict(left=left["alias"], right=right["alias"])}
        match = alignment.align(datasets[a], datasets[b], spec)["matches"][question]
        x, y = datasets[a]["event"], datasets[b]["event"]
        conflicts = list(match["reasons"])
        if x["scope"] and y["scope"] and x["scope"] != y["scope"]:
            conflicts.append("Registered event scopes differ.")
        for cell, other in ((left, b), (right, a)):
            cell["reasons"].extend(f"{reason} [Compared with {other!r}]" for reason in conflicts)
            if x["format"] != y["format"]:
                cell["cautions"].append(f"Presentation format differs from {other!r}.")
        # Localize labels for display only. Caution text never decides status.
        for note in match["cautions"]:
            side, _, detail = note.partition(" ")
            if side in ("left", "right"):
                owner = left if side == "left" else right
                owner["cautions"].append("This event " + detail)
            else:
                left["cautions"].append(f"{note} [Compared with {b!r}]")
                right["cautions"].append(f"{note} [Compared with {a!r}]")


def prepare(datasets, request):
    """Return a detached, complete grid preserving every gap and blocked event."""
    panel = snapshot(request)
    cells = _frame(datasets, panel)
    events = {}
    try:
        for event_id, alias in panel["aliases"].items():
            data = check_dataset(datasets[event_id])
            event = data["event"]
            if data["event_id"] != event_id or alias not in data["questions"]:
                raise ValueError(f"Expected event {event_id!r} with question alias {alias!r}")
            for key in _GROUP:
                if event[key] != panel[key]:
                    raise ValueError(f"Registered {key} for {event_id!r} differs from the selection")
            cell = _place(cells, event["house"], event["year"], event_id, [])
            cell["alias"] = alias
            events[event_id] = cell
            _coverage(data, cell)
            _measurement(data, cell)
            if len(datasets) == 1:
                alignment._coverage("This event", data, alias, cell["cautions"])
        for house, row in cells.items():
            for year, cell in row.items():
                if cell is None:
                    raise ValueError(f"Supply an event or explicit gap for {house!r} in {year}")
        _compare(datasets, events, panel["question"])
    except (KeyError, AttributeError, IndexError, TypeError) as exc:
        raise ValueError("Malformed collection metadata or measurement") from exc
    for cell in events.values():
        if cell["reasons"]:
            cell["status"] = "blocked"
        cell["cautions"] = list(dict.fromkeys(cell["cautions"]))
    panel.update(cells=cells, limitations=[
        "Only the named houses, collection years, season, line and positioning are in scope.",
        "Missing or blocked events cannot establish absence. Unresolved eligible units stay in the denominator.",
        "Matching definitions cannot establish comparable photography, source independence or accurate labels.",
        "Selection alone establishes no origin, influence, stability, wider trend, adoption or forecast.",
    ])
    return panel
