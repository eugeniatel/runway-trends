"""Operations on supplied, scoped material evidence. No image-to-fiber inference."""

import math

from .. import evidence, observations as obs
from ..observations.definitions import EDITION
from ..observations.storage import atomic, one, token
from ._common import array, flag, names, number, obj, require, text
from .rules import CLAIMS, FEATURES, assess


@atomic
def record_attribution(db, event_id, component_id, feature_id, cues, *, claim_revision,
                       rule_revision, region, author, side="unspecified", state_id=None, previous=None):
    """Bind transcription to one current Phase 3 claim before proposing a draft.

    The source statement must be copied exactly. Mapping its words to a
    dimension, proposition or explicit exclusion is a separate human task.
    Use obs.record with multiple claims for a checked source conflict.
    """
    text(event_id, component_id, feature_id)
    require(feature_id in CLAIMS, "Expected an attribution question")
    token(claim_revision)
    source = one(db, """SELECT source_id FROM obs_claims JOIN obs_current USING(event_id, revision_id)
                       WHERE event_id=? AND revision_id=?""",
                 (event_id, claim_revision), "Missing or stale claim")
    evidence.require_use(db, event_id, source["source_id"], "automated_analysis")
    claim = obs.detail(db, event_id, claim_revision)
    require(isinstance(cues, dict) and claim["scope"] == "entity"
            and claim["entity_id"] == component_id == cues.get("source_component_id") == cues.get("component_id")
            and claim["statement"] == cues.get("statement") and cues.get("scope") == claim["scope"],
            "Use the exact component, statement and current claim")
    saved = obs.rule(db, feature_id, rule_revision)
    require(saved["previous"] is None and saved["methodology"] == EDITION
            and saved["definition"] == FEATURES[feature_id],
            "Definition changed. Reconcile the question first.")
    text(cues.get("target"))
    answer = assess(feature_id, cues)
    return obs.record(db, event_id, component_id, feature_id, basis="claim", stage="draft",
                      qualifier=cues["target"], claims=[claim_revision], author=author,
                      region=region, side=side, state_id=state_id, rule_revision=rule_revision,
                      previous=previous, method="surface-attribution-v1", origin="software", **answer)


def composition(rows, *, components, disjoint, exhaustive):
    """D81. Validate declarations and compute a mass-weighted result only if justified.

    One row per mutually exclusive component/layer, using grams and percentage
    points. Partial, non-mass and incomparable declarations stay local.
    Ranges and non-numeric qualifications belong in the original source claim.
    """
    flag(disjoint, exhaustive)
    expected = names(components)
    require(expected, "Declare the population of component/layer IDs")
    seen, sources, weighted, masses = set(), set(), {}, []
    reasons = set()
    if not disjoint or not exhaustive:
        reasons.add("Component partition is unverified")
    for row in array(rows):
        obj(row, ("component_id", "layer", "denominator", "basis", "source_id", "date", "evidence",
                  "complete", "exclusions", "percentages", "mass_g"))
        key = row["component_id"]
        text(key, row["layer"], row["denominator"], row["basis"], row["source_id"], row["date"])
        flag(row["complete"])
        names(row["exclusions"])
        require(key in expected and key not in seen, "Duplicate or unexpected component")
        seen.add(key)
        require(row["evidence"] in ("declared", "specimen_test"), "Need matched composition evidence")
        sources.add(row["evidence"])
        p = row["percentages"]
        require(isinstance(p, dict) and p, "Need named constituent percentages")
        text(*p)
        require(all(0 <= number(x) <= 100 for x in p.values()), "Invalid percentage")
        total = math.fsum(p.values())
        require(total <= 100 and (not row["complete"] or total == 100), "Inconsistent declaration total")
        if not row["complete"] or row["exclusions"] or row["basis"] != "mass":
            reasons.add("Incomplete or incompatible percentage basis")
        if row["mass_g"] is None:
            reasons.add("Missing component mass")
        else:
            mass = number(row["mass_g"], positive=True)
            masses.append(mass)
            for constituent, value in p.items():
                weighted.setdefault(constituent, []).append(mass * value)
    if expected != seen:
        reasons.add("Missing component declaration")
    if len(sources) > 1:
        reasons.add("Separate reported and specimen evidence")
    return dict(components=rows, limitations=sorted(reasons),
                mass_percent=None if reasons else
                {key: math.fsum(vals) / math.fsum(masses) for key, vals in weighted.items()})


def operations(rows):
    """D90/D115/D122. Reconcile supplied process IDs within one event.

    Repeated links to a motif, finish or application never multiply the
    operation. Visible effects without process support remain unassigned.
    """
    records, effects, seen = {}, set(), set()
    for row in array(rows):
        obj(row, ("application_id", "effect_id", "operation_id"),
            ("substrate_id", "operation", "stage", "evidence", "reference"))
        app, effect, key = row["application_id"], row["effect_id"], row["operation_id"]
        text(app, effect)
        effects.add((app, effect))
        if key is None:
            require(len(row) == 3, "Keep proposed processes separate from supported operations")
            continue
        text(key, row.get("substrate_id"), row.get("operation"), row.get("stage"), row.get("reference"))
        require(row.get("evidence") in ("matched_record", "diagnostic_structure", "specimen_test"),
                "A visual effect alone cannot identify a production operation")
        identity = {k: row[k] for k in ("operation", "stage")}
        record = records.setdefault(key, dict(**identity, links=[]))
        require(all(record[k] == val for k, val in identity.items()), "Contradictory operation identity")
        link = tuple(sorted(row.items()))
        if link not in seen:
            record["links"].append(row)
            seen.add(link)
    return dict(operations=records, operation_count=len(records), applications=len({a for a, _ in effects}),
                effects=len(effects))


def motion(frames, *, continuous, comparable, same_landmarks, unfolding_excluded):
    """D89, D106, D128. One tracked response, never one appearance per frame.

    Field coverage and scale are optional paired measurements. Length refers
    to the same two material points, distinct from apparent motif scale.
    """
    flag(continuous, comparable, same_landmarks, unfolding_excluded)
    require(len(array(frames)) >= 2, "Need two or more ordered measurements")
    q, lengths, fields, scales, times = [], [], [], [], []
    for f in frames:
        obj(f, ("time", "visible"), ("edge", "anchor", "reference", "length", "field_share", "scale"))
        flag(f["visible"])
        t = number(f["time"])
        require(not times or t > times[-1], "Need strictly increasing times")
        times.append(t)
        if not f["visible"]:
            require(len(f) == 2, "Do not supply projected measurements during tracking loss")
            continue
        q.append((number(f.get("edge")) - number(f.get("anchor"))) / number(f.get("reference"), positive=True))
        for name, data in (("length", lengths), ("scale", scales)):
            if name in f:
                data.append(number(f[name], positive=True))
        if "field_share" in f:
            require(0 <= number(f["field_share"]) <= 1, "Invalid projected share")
            fields.append(f["field_share"])
    n = len(frames)
    valid = continuous and comparable and same_landmarks and len(q) == n
    return dict(frames=frames, comparable=valid, positions=q if valid else None,
                excursion=max(q)-min(q) if valid else None,
                apparent_extension=(lengths[-1]-lengths[0])/lengths[0]
                if valid and unfolding_excluded and len(lengths) == n else None,
                exposure_range=max(fields)-min(fields) if valid and len(fields) == n else None,
                scale_ratio=scales[-1]/scales[0] if valid and len(scales) == n else None)
