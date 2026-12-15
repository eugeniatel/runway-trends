"""Conditional D44/D217 checks on a single sweep. No adjudication or census."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256

from .. import observations as obs
from ..observations.definitions import EDITION
from ..observations.storage import dump, text, token
from .rules import FEATURES, TESTS
from .sweep import Unit, sweep

SCOPE = ("event_id", "appearance_id", "subject_id", "state_id")


def _unit(row):
    return Unit(row["feature_id"], row["region"], row["side"], row["digit"],
                row["subregion"], tuple(row["participants"]))


def _ratio(a, b):
    return a / b if b else None


def _aligned(views, aligned):
    if not views or type(aligned) is not bool:
        raise ValueError("Declare the view set and alignment")
    scope = {k: views[0][k] for k in SCOPE}
    pins = {}
    for view in views:
        if (any(view[k] != scope[k] for k in SCOPE) or
                pins.setdefault(view["view_id"], view["match_revision"]) != view["match_revision"]):
            raise ValueError("Incompatible wearer, appearance, state or revision")
    if len(pins) > 1 and (not aligned or scope["state_id"] is None):
        raise ValueError("A joint reading needs a shared state and explicit view alignment")
    return scope, pins


def coverage(packet, feature_id, *, region=None, side=None, disputed=()):
    """Retain every question in a fixed roster. Disputed eligibility blocks rates."""
    text(feature_id)
    if feature_id not in TESTS:
        raise ValueError("Expected a visual question")
    if side is not None and side not in ("left", "right", "central"):
        raise ValueError("Specify a single wearer side")
    if region is not None:
        text(region)
    selected = [r for r in packet["rows"] if r["feature_id"] == feature_id
                and (region is None or r["region"] == region)
                and (side is None or r["side"] == side)]
    units = [_unit(r) for r in selected]
    if len(set(units)) != len(units):
        raise ValueError("Repeated opportunity")
    if TESTS[feature_id].area == "nails" and len({u.region for u in units}) > 1:
        raise ValueError("Report hands and feet separately")
    statuses = [row["answer"]["status"] for row in selected]
    if not set(statuses) <= set(obs.STATUSES):
        raise ValueError("Unknown status")
    disputed = set(disputed)
    if disputed - {u for u, s in zip(units, statuses) if s != "not_applicable"}:
        raise ValueError("Disputed unit outside the conditional roster")
    counts = Counter(statuses)
    p, a, n = counts["present"], counts["absent"], len(selected)-counts["not_applicable"]
    unresolved = n - p - a
    inspected = sum(row["inspected"] for row in selected)
    adequate = sum(row["adequate"] for row in selected)
    rates = None if disputed else dict(
        minimum=_ratio(p, n), maximum=_ratio(p + unresolved, n),
        resolved_share=_ratio(p, p+a), resolution=_ratio(p+a, n),
        inspection=_ratio(inspected, n), evidence=_ratio(adequate, n))
    return dict(feature_id=feature_id, region=region, side=side, view=packet["view"],
                stage="draft", eligible_if_included=n, unresolved=unresolved,
                counts={s: counts[s] for s in obs.STATUSES}, disputed=len(disputed),
                omitted=sum(row["omitted"] for row in selected), inspected=inspected,
                adequate=adequate, rates=rates)


def compare_sources(packets, feature_id, *, region, side, common_views, aligned):
    """D217. Compare coverage at fixed view depth with all available evidence.

    An additional capture can supply a new diagnostic cue or reveal disagreement.
    Report those units for review without turning a pooled reading into a label.
    """
    views = [p["view"] for p in packets]
    scope, pins = _aligned(views, aligned)
    common = set(common_views)
    if len(views) != len(pins) or not common or common - pins.keys():
        raise ValueError("Use distinct matched views and name the common subset")
    per_view = {}
    rosters = {}
    for p in packets:
        key = p["view"]["view_id"]
        per_view[key] = coverage(p, feature_id, region=region, side=side)
        rosters[key] = {_unit(r): r for r in p["rows"] if r["feature_id"] == feature_id
                        and r["region"] == region and r["side"] == side}
    units = list(next(iter(rosters.values())))
    if not units or any(set(frame) != set(units) for frame in rosters.values()):
        raise ValueError("Keep the same nonempty opportunity roster in every view")

    def summarize(keys):
        adequate, inspected, excluded = 0, 0, 0
        disagreements = []
        for u in units:
            rows = [rosters[key][u] for key in keys]
            states = {r["answer"]["status"] for r in rows}
            if "not_applicable" in states:
                if len(states) != 1:
                    raise ValueError("Resolve cross-source eligibility first")
                excluded += 1
            if {"present", "absent"} <= states:
                disagreements.append({k: rosters[k][u] for k in sorted(keys)})
            adequate += any(r["adequate"] for r in rows)
            inspected += any(r["inspected"] for r in rows)
        eligible = len(units)-excluded
        return dict(views=sorted(keys), eligible=eligible, excluded=excluded, adequate=adequate,
                    inspected=inspected, evidence=_ratio(adequate, eligible),
                    inspection=_ratio(inspected, eligible), disagreements=disagreements)

    return dict(scope=scope, stage="draft", per_view=per_view,
                common=summarize(common), combined=summarize(pins))


def nail_configuration(packet, region, side, *, digits=(1, 2, 3, 4, 5)):
    """D207. True/False/None over the declared complete eligible digit roster.

    'exactly_one' concerns the tested color only. No inference of polish, an
    intentional accent or uniformity of any other attribute is warranted.
    """
    if region not in ("fingernail", "toenail") or side not in ("left", "right"):
        raise ValueError("Specify hand or foot nails on one wearer side")
    requested = [Unit("regional_beauty", region, side, d) for d in digits]
    if not requested or len(set(requested)) != len(requested):
        raise ValueError("Declare a complete nonempty digit roster")
    actual = [_unit(r) for r in packet["rows"] if r["feature_id"] == "regional_beauty"
              and r["region"] == region and r["side"] == side]
    if set(requested) != set(actual):
        raise ValueError("Include omitted digits, one whole-nail question per digit")
    result = coverage(packet, "regional_beauty", region=region, side=side)
    p, a, u = result["counts"]["present"], result["counts"]["absent"], result["unresolved"]
    if not result["eligible_if_included"]:
        raise ValueError("No eligible nails")
    return dict(coverage=result, possible_count=[p, p+u],
                any=True if p else None if u else False,
                all=False if a else None if u else True,
                variation=True if p and a else None if u else False,
                exactly_one=False if p > 1 or p+u < 1 else None if u else True)


def configuration(parts, *, aligned=False):
    """D201/D218. Conjunction of required (sweep, Unit) pairs.

    Supply a separate set of defining relationships for each family/variant.
    Cross-view compatibility requires both a common state and an explicit
    alignment judgment. A known false part rules out the conjunction.
    """
    if not isinstance(parts, (tuple, list)) or not parts or type(aligned) is not bool:
        raise ValueError("Expected required components and an alignment decision")
    scope, views = _aligned([p["view"] for p, _ in parts], aligned)
    statuses = {}
    for packet, unit in parts:
        rows = [r for r in packet["rows"] if _unit(r) == unit]
        if len(rows) != 1 or unit in statuses:
            raise ValueError("Require exactly one reading of each component")
        statuses[unit] = rows[0]["answer"]["status"]
    counts = Counter(statuses.values())
    if counts["not_applicable"]:
        raise ValueError("Resolve configuration eligibility first")
    answer = False if counts["absent"] else True if counts["present"] == len(parts) else None
    return dict(matches=answer, required=len(parts), statuses=dict(counts), stage="draft",
                scope=scope, views=views)


def family_candidate(packet, *, principle, required, alternative, allowed_changes, variants,
                     aligned_views=None):
    """D218. Check one family and optional variants on a single aligned wearer.

    Declare the nearest alternative as a competing explanation. Positive
    membership needs its discriminating cues ruled out. A variant adds
    constraints to the base. Unresolved variants do not erase a supported base.
    Map a Unit to a supplemental packet only after verifying alignment.
    """
    text(principle)
    if (not isinstance(allowed_changes, list) or not isinstance(variants, dict)
            or not required or not alternative):
        raise ValueError("Specify defining, competing and varying features")
    text(*allowed_changes, *variants.keys())

    aligned_views = {} if aligned_views is None else aligned_views
    scope, pins = _aligned([packet["view"]] + [p["view"] for p in aligned_views.values()], True)

    def matches(units):
        parts = [(aligned_views.get(unit, packet), unit) for unit in units]
        return configuration(parts, aligned=True)["matches"]

    primary, rival = matches(required), matches(alternative)
    member = False if primary is False else True if primary and rival is False else None
    groups = {}
    for name, units in variants.items():
        result = matches(units)
        groups[name] = False if member is False or result is False else member if result else None
    return dict(principle=principle, allowed_changes=list(allowed_changes), stage="draft",
                primary=primary, alternative=rival, member=member, variants=groups,
                scope=scope, views=pins, decision="D218")


def audit_snapshot(db, packet, *, revisions, exposure, conditions, group, selection):
    """D221–222. Fingerprint development predictions including abstentions.

    A digest helps an operator detect changes. It cannot establish allocation,
    rights, reviewer independence or how reliably cues can be extracted.
    """
    text(group, selection)
    if exposure not in ("development", "unknown", "held_out") or selection not in (
            "stress", "representative"):
        raise ValueError("Declare exposure and separate stress from representative cases")
    if not isinstance(conditions, dict) or not {"scale", "light", "contrast"} <= conditions.keys():
        raise ValueError("Preserve source conditions")
    text(*conditions.keys(), *conditions.values())
    view = packet["view"]
    units = [_unit(row) for row in packet["rows"]]
    pairs = list(zip(units, packet["rows"]))
    current = sweep(
        db, view["event_id"], view["appearance_id"], view["subject_id"], view["state_id"],
        view_id=view["view_id"], match_revision=view["match_revision"], roster=units,
        inspections={u: r["cues"] for u, r in pairs if not r["omitted"]},
        mirrored=packet["mirrored"],
        image_sides={u: r["image_side"] for u, r in pairs if r["image_side"] is not None})
    if current != packet:
        raise ValueError("Expected an unchanged matched draft")
    rules = {}
    for key in sorted({row["feature_id"] for row in packet["rows"]}):
        pin = revisions.get(key)
        token(pin)
        rule = obs.rule(db, key)
        if (pin != rule["rule_revision"] or rule["previous"] is not None
                or rule["definition"] != FEATURES[key] or rule["methodology"] != EDITION):
            raise ValueError("Rule revision changed")
        rules[key] = rule
    payload = dict(packet=current, rules=rules, exposure=exposure, conditions=deepcopy(conditions),
                   group=group, selection=selection, thresholds=None)
    return dict(payload, fingerprint=sha256(dump(payload).encode()).hexdigest(),
                independent_evaluation=False)
