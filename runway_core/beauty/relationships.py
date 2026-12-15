"""D211–220. Narrow preparation for later analysis, without inference."""

from collections import Counter, defaultdict
from math import comb

from .. import observations as obs
from ..observations.storage import text
from .sweep import _view


def _union(windows):
    merged = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def walk_overlap(db, event_id, revisions, *, full_intervals=()):
    """Summarize current drafts for ONE directed interface across projections.

    A selected negative projection can't exclude overlap across the walk.
    full_intervals explicitly identifies revisions whose reading holds over
    the entire uninterrupted clip. Report timing by source and capture track,
    never summed across cameras. Exclude replays and finale from elapsed time.
    """
    revisions = list(revisions)
    timed = set(full_intervals)
    if not revisions or len(revisions) != len(set(revisions)) or timed - set(revisions):
        raise ValueError("Use distinct scoped revisions and pin full-interval judgments")
    scopes, views, events = set(), set(), []
    tracks = defaultdict(lambda: {"present": [], "absent": []})
    for pin in revisions:
        item = obs.detail(db, event_id, pin)
        if (not item["current"] or item.get("feature_id") != "beauty_overlap" or
                item["stage"] != "draft" or item["basis"] != "visual" or
                len(item["participants"]) != 2 or len(item["evidence"]) != 1):
            raise ValueError("Expected a current draft for one projected overlap")
        source, target = item["participants"]
        if source["kind"] != "region":
            raise ValueError("The first participant must be the beauty region")
        scopes.add((item["appearance_id"], item["subject_id"], source["entity_id"],
                    target["entity_id"], item["region"], item["side"], item["rule_revision"]))
        link = item["evidence"][0]
        view = _view(db, event_id, item["appearance_id"], item["subject_id"], item["state_id"],
                     link["view_id"], link["match_revision"])
        if view["view_id"] in views or len(scopes) > 1:
            raise ValueError("Do not repeat views or mix participants, regions or sides")
        views.add(view["view_id"])
        eligible = (pin in timed and item["status"] in ("present", "absent")
                    and view["role"] == "walk" and view["edit"] == "continuous"
                    and view["end_ms"] is not None and view["playback"] == 1
                    and view["timebase_verified"] == 1)
        if eligible:
            key = (view["source_id"], view["capture_id"], view["capture_subject"])
            tracks[key][item["status"]].append((view["start_ms"], view["end_ms"]))
        events.append(dict(revision_id=pin, view=view, status=item["status"], timed=eligible))

    durations = []
    for (source_id, capture_id, subject), windows in sorted(tracks.items()):
        yes, no = _union(windows["present"]), _union(windows["absent"])
        if any(a < d and c < b for a, b in yes for c, d in no):
            raise ValueError("Overlapping intervals have contradictory readings")
        durations.append(dict(source_id=source_id, capture_id=capture_id, capture_subject=subject,
                              observed_ms=sum(b-a for a, b in yes+no),
                              overlap_ms=sum(b-a for a, b in yes),
                              intervals=_union(yes+no), overlap_intervals=yes))
    ever = True if any(event["status"] == "present" for event in events) else None
    look, wearer, origin, target_id, region, side, rule = next(iter(scopes))
    return dict(event_id=event_id, appearance_id=look, subject_id=wearer,
                participants=[origin, target_id], stage="draft", region=region, side=side,
                rule_revision=rule,
                appearance_count=1, ever=ever, projections=events, tracks=durations)


def _changes(values):
    """Adjacent changes and confirmed returns in a supplied order, 1-based."""
    changes, returns, last, gaps = [], [], {}, []
    for pos, value in enumerate(values, 1):
        if value is None:
            gaps.append(pos)
            continue
        if pos > 1 and values[pos-2] not in (None, value):
            changes.append(pos)
        if value in last and any(v not in (value, None) for v in values[last[value]:pos-1]):
            returns.append(dict(label=value, previous=last[value], observed=pos))
        last[value] = pos
    return dict(labels=values, changes=changes, returns=returns, unknown=gaps)


def _allocations(groups):
    count, total, varies = 1, 0.0, False
    for rows in groups.values():
        beauty = Counter(r["beauty"] for r in rows)
        clothing = Counter(r["clothing"] for r in rows)
        # Swapping a matched label with another can change agreement only
        # when both margins vary and at least one label is shared.
        if len(beauty) > 1 and len(clothing) > 1 and beauty.keys() & clothing.keys():
            varies = True
        remaining = len(rows)
        for label, n in beauty.items():
            count *= comb(remaining, n)
            remaining -= n
            total += n * clothing[label] / len(rows)
    return dict(allocations=count, mean_matches=total, match_count_varies=varies)


def pairing_frame(order, assignments, *, basis, section_basis, exchange_basis=None):
    """D219–220. Compare labeled slots along ONE supplied reconciled order.

    Pass the complete order (rerun for alternate alignments). Missing rows
    remain unknown. Supply beauty/clothing labels on a common scale, an
    independently defined section, a constraint stratum (wearer, evidence,
    etc.) and execution ID per appearance. Only compare reallocations with
    explicit exchange assumptions, complete labels and no shared executions.
    The means assume equal weight across distinct compatible assignments.
    """
    text(basis, section_basis)
    if not isinstance(order, (list, tuple)) or not order or not isinstance(assignments, dict):
        raise ValueError("Supply an ordered roster and a mapping by appearance")
    text(*order)
    if len(set(order)) != len(order) or set(assignments) - set(order):
        raise ValueError("Use one slot per appearance, including missing looks")
    if exchange_basis is not None:
        text(exchange_basis)
    fields = ("beauty", "clothing", "section", "stratum", "execution")
    records = []
    for key in order:
        row = assignments.get(key, {})
        if not isinstance(row, dict) or set(row) - set(fields):
            raise ValueError("Unexpected pairing data")
        text(*(v for v in row.values() if v is not None))
        records.append({k: row.get(k) for k in fields})
    joined = [r for r in records if r["beauty"] and r["clothing"]]
    beauty = _changes([r["beauty"] for r in records])
    clothing = _changes([r["clothing"] for r in records])
    result = dict(order=list(order), basis=basis, section_basis=section_basis, decisions=["D219", "D220"],
                  exchange_basis=exchange_basis, records=records, beauty=beauty, clothing=clothing,
                  aligned_changes=sorted(set(beauty["changes"]) & set(clothing["changes"])),
                  eligible=len(order), joint=len(joined), coverage=len(joined)/len(order),
                  matches=sum(r["beauty"] == r["clothing"] for r in joined))
    if not exchange_basis:
        return dict(result, withheld="No exchange assumptions supplied")
    if any(None in r.values() for r in records):
        return dict(result, withheld="Incomplete pairing or constraint data")
    if len({r["execution"] for r in records}) != len(records):
        return dict(result, withheld="Shared executions require a block comparison")
    strata, sections = defaultdict(list), defaultdict(list)
    for row in records:
        strata[row["stratum"]].append(row)
        sections[row["stratum"], row["section"]].append(row)
    return dict(result, within_strata=_allocations(strata), within_sections=_allocations(sections))
