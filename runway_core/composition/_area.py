"""D94/D151. One supplied raster per look, anchored to the selected evidence."""

from ._frame import require, ratio


def _projection(frame, member, row):
    from ..observations.storage import text, token
    from ..surfaces import coverage

    require(set(row) == {"appearance_id", "state_id", "view_id", "match_revision", "protocol",
                         "comparable", "domain", "masks"}, "Expected one complete projection")
    text(row["state_id"], row["view_id"], row["protocol"])
    token(row["match_revision"])
    inputs = frame.active(member)
    require(inputs and isinstance(row["masks"], dict)
            and set(row["masks"]) == {r["slot_id"] for r in inputs},
            "Trace each active slot exactly once in this projection")
    require(len({r["subject_id"] for r in inputs}) == 1 and inputs[0]["subject_id"],
            "Separate wearers before measuring area")
    confirmed, possible = [], []
    for r in inputs:
        require(r["source"] == "adjudication" and r["status"] in ("present", "absent", "indeterminate")
                and r["state_id"] in (None, row["state_id"])
                and any(e["visibility"] == "clear" and e["role"] == "support"
                        and all(row[k] == e[k] for k in ("state_id", "view_id", "match_revision"))
                        for e in r["evidence"]), "Missing clear adjudicated support in this view and state")
        masks = row["masks"][r["slot_id"]]
        require(isinstance(masks, dict) and set(masks) == {"confirmed", "possible"},
                "Specify confirmed and possible masks for every slot")
        local = coverage(row["domain"], **masks)
        if local["total"]:
            require(bool(local["confirmed"]) == (r["status"] == "present")
                    and (r["status"] != "absent" or not local["unresolved"])
                    and (r["status"] != "indeterminate" or local["unresolved"]),
                    "Masks contradict the scoped adjudication")
        confirmed.extend(masks["confirmed"])
        possible.extend(masks["possible"])
    # Union all fragments in the same raster before calculating either share.
    return dict(event_id=frame.event, appearance_id=row["appearance_id"], protocol=row["protocol"],
                comparable=row["comparable"], view_id=row["view_id"], state_id=row["state_id"],
                coverage=coverage(row["domain"], confirmed, possible=possible))


def measure_area(frame, request, limitations, pins):
    from ..dependencies import match
    from ..observations.storage import text
    from ..surfaces import aggregate_coverage
    from ..values import feature_spec

    p = frame.payload
    spec = feature_spec(p["feature_id"])
    require(p["unit"] == "appearance" and p["basis"] == "visual" and spec.domain == "surfaces"
            and spec.kind == "binary" and not frame.report["withheld_reason"],
            "Area requires a supported visual surface question measured by appearance")
    require(set(request) == {"kind", "question", "protocol", "projections"}
            and isinstance(request["projections"], list), "Provide a protocol and projection list")
    text(request["protocol"])
    eligible = {m["appearance_id"]: m for m in frame.eligible()}
    views = {}
    for row in request["projections"]:
        look = row["appearance_id"]
        require(look in eligible and look not in views, "Expected one projection per eligible appearance")
        views[look] = _projection(frame, eligible[look], row)
        pins.append(match(frame.event, row["view_id"], row["match_revision"]))
    result = aggregate_coverage(sorted(eligible), list(views.values()), event_id=frame.event,
                                protocol=request["protocol"])
    result.update(views=views, unit="projected_pixel", area="Union of traced visible trait footprints",
                  coverage=ratio(result["usable"], result["eligible"]))
    support, contrary, unknown = [], [], []
    for look, member in eligible.items():
        if look in result["skipped"]:
            unknown.append(member)
            continue
        c = views[look]["coverage"]
        if c["confirmed"]:
            support.append(member)
        if c["unresolved"]:
            unknown.append(member)
        if not c["confirmed"] and not c["unresolved"]:
            contrary.append(member)
    limitations.append("Footprints and comparability are supplied for the named protocol. "
                       "Evidence links constrain the masks but cannot verify tracing accuracy. "
                       "Pooled pixels depend on camera scale. No physical area is inferred.")
    if result["skipped"]:
        limitations.append("Equal-look and pooled area use comparable nonempty domains only. "
                           "Eligible sensitivity gives each skipped look the full possible range.")
    return result, (support, contrary, unknown)
