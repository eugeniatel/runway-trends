"""Trace a warning to the population and comparison that changed."""

from ._ranges import window


def _changes(a, b, metrics):
    return {m: [a[m]["direction"], b[m]["direction"]] for m in metrics
            if a[m]["direction"] != b[m]["direction"]}


_SHOW = ("equal_show", "pooled_units")
_PANEL = ("mean_prevalence", "house_presence")


def challenge_history(shows, record, flag):
    available = [s for s in shows if s.bounds is not None]
    witnesses = [s.year for s in available if s.description["presence"] == "present"]
    if len(available) <= 2:
        flag("short_history", "At most one pair of usable shows is available. "
             "There is no third observation to challenge that comparison.")
    if len(witnesses) == 1:
        flag("single_show", "Only one show supports presence. Recurrence is unestablished.",
             year=witnesses[0])
    prior = {str(row["year"]): row["direction"] for row in record["each_prior"]
             if row["direction"] != "withheld"}
    windows = [row["equal_show"]["direction"] for row in record["windows"]
               if row["equal_show"]["direction"] != "withheld"]
    signs = set(prior.values()) | set(windows)
    if "unresolved" in signs:
        flag("unresolved_change", "Classification or eligibility leaves at least one "
             "final comparison without a common direction.")
    if len(signs - {"unresolved"}) > 1:
        flag("baseline_change", "The direction or equality of the final comparison "
             "depends on the earlier season or window.", each_prior=prior)
    for row in record["windows"]:
        if row["equal_show"]["direction"] != row["pooled_units"]["direction"]:
            flag("weighting_change", "Equal show weights and pooled units give different "
                 "readings for the same years.", baseline_years=row["baseline_years"])

    # A final show cannot be omitted and still be the endpoint. Report the
    # shortened series separately, with its own year. Do not backfill gaps.
    omissions = record["omit_show"] = []
    past, last = shows[:-1], shows[-1]
    usable = [s for s in past if s.bounds is not None]
    for show in available:
        if show is last:
            check = window(usable, last, omit_endpoint=True)
            check.update(direction="withheld", reason="The omitted show is the endpoint.")
            shortened = (window([s for s in usable if s is not past[-1]], past[-1])
                         if past else None)
        else:
            check = window([s for s in usable if s is not show], last)
            shortened = None
        result = dict(year=show.year, event_id=show.cell["event_id"], against_final=check,
                      shortened_series=shortened)
        omissions.append(result)
        after = shortened if show is last else check
        if after and after["equal_show"]["direction"] != "withheld" and last.bounds is not None:
            changed = _changes(record["available_prior"], after, _SHOW)
            if changed:
                flag("show_influence", "Leaving out this show changes the direction assessment "
                     "for the available series.", year=show.year,
                     alternative_final_year=after["final_year"], changes=changed)


def challenge_panel(record, flag):
    periods = record["participation"]
    for first, second in zip(periods, periods[1:]):
        if first["available"] != second["available"]:
            flag("participation_change", "The available house sets differ. Their direct "
                 "comparison combines selection and within-house differences.",
                 earlier_year=first["year"], year=second["year"])
    for row in record["each_prior"]:
        paired = row["paired"]
        years = dict(earlier_year=row["year"], year=row["final_year"])
        if len(paired["earlier_houses"]) < 2:
            flag("limited_overlap", "Fewer than two houses can be compared at both endpoints.",
                 **years)
        for target in ("available", "balanced"):
            changed = _changes(paired, row[target], _PANEL)
            if changed:
                flag("composition_change", "The panel reading depends on which houses are "
                     "included.", comparison=target, changes=changed, **years)
        for h, reduced in row["omit_house"].items():
            if not reduced["earlier_houses"]:
                continue
            changed = _changes(paired, reduced, _PANEL)
            if changed:
                flag("house_influence", "Removing one paired house changes the panel reading.",
                     omitted_house=h, changes=changed, **years)


def challenge_family(name, alternative, result, flag):
    for event, after in alternative["events"].items():
        year, house = after["year"], after["house"]
        before = result["houses"][house]["cells"][str(year)]
        if before["presence"] != after["presence"]:
            flag("family_presence", "Omitting the named appearances changes the evidence "
                 "for presence.", house=house, year=year, event_id=event, assumption=name,
                 before=before["presence"], after=after["presence"])
    for house, after in alternative["houses"].items():
        before = result["houses"][house]
        years = [a["year"] for a, b in zip(before["each_prior"], after["each_prior"])
                 if a["direction"] != b["direction"]]
        windows = [a["baseline_years"] for a, b in zip(before["windows"], after["windows"])
                   if _changes(a, b, _SHOW)]
        changed = _changes(before["available_prior"], after["available_prior"], _SHOW)
        if years or windows or changed:
            flag("family_influence", "Omitting the named appearances changes or removes "
                 "a final comparison.", house=house, assumption=name, prior_years=years,
                 windows=windows, available_prior=changed)
    for before, after in zip(result["panel"]["each_prior"], alternative["panel"]["each_prior"]):
        changes = {k: delta for k in ("available", "paired", "balanced")
                   if (delta := _changes(before[k], after[k], _PANEL))}
        if changes:
            flag("family_panel", "Omitting the named appearances changes a panel comparison.",
                 assumption=name, earlier_year=after["year"], year=after["final_year"],
                 changes=changes)
