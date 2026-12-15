"""Validate the adapter boundary and bind domain answers to exact Phase 3 evidence."""

from copy import deepcopy

from ..observations.storage import one, text
from ..observations.support import check_evidence
from .adapters import fields
from .domains import assess
from .evidence import MissingInterval
from .prompts import ZONES
from .scope import SIDES


VISIBLE = ("clear", "partial", "conflicting")
VISIBILITY = VISIBLE + ("occluded", "out_of_frame", "insufficient_resolution",
                        "motion_obscured", "lighting_obscured")
RESOLVED = ("present", "absent", "not_applicable")


def _link(item, views, *, regional=False):
    fields(item, {"view", "clue", "side", "visibility"} | ({"zone"} if regional else {"role"}),
           {"limitation", "proposals"} if regional else {"limitation"})
    text(item["view"], item["clue"], item["side"], item["visibility"])
    if item["view"] not in views or item["side"] not in SIDES or item["visibility"] not in VISIBILITY:
        raise ValueError("Unknown or out-of-scope view, side or visibility")
    if item["visibility"] != "clear" or "limitation" in item:
        text(item.get("limitation"))
    if regional:
        if item["zone"] not in ZONES or not isinstance(item.get("proposals", []), list):
            raise ValueError("Invalid regional reading")
        text(*item.get("proposals", []))
        if item.get("proposals") and item["visibility"] not in VISIBLE:
            raise ValueError("No proposal from an obscured region")
    elif item["role"] not in ("support", "challenge", "context"):
        raise ValueError("Unknown evidence role")


def readings(response, views):
    fields(response, {"readings"})
    if not isinstance(response["readings"], list):
        raise ValueError("Expected an array of readings")
    for item in response["readings"]:
        _link(item, views, regional=True)
    return response["readings"]


def sweep_coverage(inventory, sweep, views):
    def proposals(group, zone):
        return {(r["side"], term) for r in group if r["zone"] == zone for term in r.get("proposals", [])}

    result = {}
    for zone in ZONES:
        first, second = proposals(inventory, zone), proposals(sweep, zone)
        by_view = {key: [r for r in sweep if r["zone"] == zone and r["view"] == key]
                   for key in views}
        result[zone] = dict(
            inventory_proposed=bool(first), sweep_proposed=bool(second),
            # Exact term overlap only. This cannot establish an object's identity.
            inventory_only=[list(x) for x in sorted(first - second)],
            sweep_only=[list(x) for x in sorted(second - first)],
            repeated_terms=[list(x) for x in sorted(first & second)],
            examined=any(by_view.values()),
            visibility={v: sorted({r["visibility"] for r in group}) or ["not_examined"]
                        for v, group in by_view.items()})
    return result


def _mapped(db, event, q):
    """Human-supplied mapping, hydrated from an authorized scope-checked claim after visual passes."""
    cues = deepcopy(q["mapping"]["cues"])
    if len(q["claims"]) > 1:
        return cues  # only a genuine source conflict may cite multiple assertions below
    claim = one(db, """SELECT * FROM obs_claims JOIN obs_current USING(event_id,revision_id)
                       WHERE event_id=? AND revision_id=?""",
                (event, q["claims"][0]), "Missing or stale claim")
    bound = {}
    if q["domain"] == "surfaces":
        bound = dict(scope=claim["scope"], statement=claim["statement"], target=q["qualifier"],
                     source_component_id=claim["entity_id"], component_id=q["entity_id"])
    elif q["domain"] == "beauty":
        bound = {k: claim[k] for k in ("source_id", "scope", "locator", "statement")}
    elif q["domain"] == "garments" and q["feature_id"] == "form_presence":
        bound = dict(basis="claim", source_scope=claim["scope"], form=q["qualifier"])
    elif q["feature_id"] in ("garments_attribution", "garments_reported_transformation"):
        bound = dict(source_scope=claim["scope"])
        if q["feature_id"] == "garments_attribution":
            bound["statement"] = claim["statement"]
    for key, value in bound.items():
        if cues.setdefault(key, value) != value:
            raise ValueError("Mapping disagrees with the pinned source or question")
    return cues


def candidate(db, plan, scope, details, response, views):
    """Validate even unsuccessful candidates. The model never chooses a revision or a status."""
    from ..values import validate_answer

    q = details["scope"]
    event, state = plan["event_id"], plan.get("state_id")
    claims, evidence = q["claims"], []
    if claims:
        cues = _mapped(db, event, q)
    elif not views:
        missing = ("A usable continuous clip or matched frame sequence." if q["pass"] == "motion"
                   else "A usable matched view of the scoped region.")
        gap = scope["motion_gap" if q["pass"] == "motion" else "visual_gap"]
        validate_answer(q["feature_id"], q["qualifier"], gap, None, cues={})
        return dict(answer=dict(status=gap, reason="No usable view in this plan.",
                                missing=missing), evidence=[], claims=[])
    else:
        fields(response, {"cues", "evidence"}, {"inspected"})
        cues = response["cues"]
        if not isinstance(cues, dict) or not isinstance(response["evidence"], list):
            raise ValueError("Expected a cue object and an evidence array")
        for item in response["evidence"]:
            _link(item, views)
            link = dict(item)
            view = scope["bindings"][link.pop("view")]["view"]
            evidence.append(dict(link, view_id=view["view_id"], match_revision=view["match_revision"]))
    if cues.get("basis", q["basis"]) != q["basis"]:
        raise ValueError("Wrong cue basis")
    if "form" in cues and q["feature_id"] == "form_presence" and cues["form"] != q["qualifier"]:
        raise ValueError("Wrong form proposition")
    if not cues:
        answer = dict(status="not_examined", reason="No completed feature inspection supplied.")
    else:
        answer = assess(q["domain"], q["feature_id"], deepcopy(cues))
    status = answer["status"]
    validate_answer(q["feature_id"], q["qualifier"], status, answer.get("value"), cues=cues)
    if len(claims) > 1 and status != "conflicting":
        raise ValueError("Map one source assertion at a time outside a checked conflict")
    if claims and status == "not_examined":
        raise ValueError("A mapped source must not be unexamined")
    if not claims:
        if status == "absent":
            text(response.get("inspected"))
            if not answer.get("negative_coverage"):
                raise ValueError("Domain did not establish a negative")
            answer["negative_coverage"] += " " + response["inspected"]
        elif "inspected" in response:
            raise ValueError("Negative inspection scope is for absence only")
        if status == "not_applicable":
            if not any(e["role"] == "support" and e["visibility"] == "clear" for e in evidence):
                raise ValueError("Require clear support for a resolved feature or exclusion")
    try:
        check_evidence(db, event, details["target"], state, q["region"], q["side"], None, q["basis"],
                       status, evidence, claims, answer.get("negative_coverage"),
                       answer.get("alternatives"), answer.get("missing"), feature_id=q["feature_id"],
                       qualifier=q["qualifier"], value=answer.get("value"), cues=cues,
                       motion=q["pass"] == "motion")
    except MissingInterval as exc:
        # Keep an observed displacement when there are too few instants
        # to see a return or recurrence. Never modify the raw checkpoint.
        if q["feature_id"] == "geometry_movement" and exc.available >= 2:
            unsupported = {"repeated", "comparable_cycles"}
            if exc.available < 3:
                unsupported.add("returns")
            limited = dict(cues, signs=[s for s in cues["signs"] if s not in unsupported])
            answer = assess(q["domain"], q["feature_id"], limited)
            answer["missing"] = str(exc)
        else:
            rule = details["rule"]
            answer = dict(status="indeterminate", reason="Temporal support is incomplete.",
                          alternatives=rule["alternatives"], missing=str(exc), uncertainty=rule["fallback"])
        validate_answer(q["feature_id"], q["qualifier"], answer["status"], answer.get("value"), cues=cues)
    return dict(answer=answer, evidence=evidence, claims=claims)


def checked(candidate, check, question, raw, fresh):
    """A second pass may withhold a resolution. It cannot promote a weaker reading."""
    fields(check, {"verdict", "reason"}, {"alternatives", "missing"})
    text(check["reason"])
    if check["verdict"] == "consistent":
        fields(check, {"verdict", "reason"})
        for link in raw["evidence"]:
            if link["role"] != "support" or link["visibility"] != "clear":
                continue
            seen = {r["side"] for r in fresh if r["zone"] == question["zone"]
                    and r["visibility"] == "clear" and r["view"] == link["view"]}
            if "both" in seen:
                seen.update(("left", "right"))
            side = question["side"] if link["side"] == "both" else link["side"]
            if (side == "both" and {"left", "right"} <= seen or side in seen
                    or side == "unspecified" and seen):
                continue
            raise ValueError("No corresponding fresh reading. Withhold the resolution.")
        return candidate
    if check["verdict"] != "withhold" or not isinstance(check.get("alternatives"), list) or not check["alternatives"]:
        raise ValueError("Provide a verification disposition and competing explanations")
    text(check.get("missing"), *check["alternatives"])
    return dict(candidate, answer=dict(status="indeterminate", reason=check["reason"],
                                       alternatives=check["alternatives"], missing=check["missing"]))
