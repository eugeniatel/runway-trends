"""D156, D163–174. Screen unreviewed configurations within each gallery.

The reviewed families workflow requires measured membership and aligned
targets. These positions supply neither. Keep suggestions separate from every
supplied grouping and test each hypothesis against all its pairs and its core.
"""

from collections import defaultdict
from itertools import combinations
from math import exp, fsum, log

from .common import locations, state


_CANDIDATES = ("profile_repeat", "possible_variant", "partial_match")
_OUTCOMES = _CANDIDATES + ("weak_overlap", "insufficient")


def _evidence(rows, features):
    """Retain the comparison population and counterexamples for each cue."""
    evidence = {}
    for feature in features:
        codes = {code: [] for code in ("1", "0", "?", "x", "u")}
        regions = {}
        conflicts = []
        for number, row in rows.items():
            if row["tests"][feature] not in codes:
                raise ValueError("Unknown gallery feature state")
            code = state(row, feature)
            codes[code].append(number)
            if code == "1":
                for place in sorted(locations(row, feature)):
                    regions.setdefault(place, []).append(number)
            if feature in row["conflicts"]:
                conflicts.append(number)
        evidence[feature] = dict(states=codes, conflicts=conflicts, regions=regions)
    return evidence


def _contrast(members, rows, evidence):
    """Apply the same visible tests to two positions or a complete proposed group."""
    shared, zeros, changed, unresolved = [], [], {}, {}
    aligned, different, unlocalized, disjoint = {}, {}, [], set()
    for feature in evidence:
        visible, no_cue, missing = [], [], []
        for number in members:
            code = state(rows[number], feature)
            if code == "1":
                visible.append(number)
            elif code == "0":
                no_cue.append(number)
            else:
                missing.append(number)
        if missing:
            unresolved[feature] = missing
        if visible and no_cue:
            changed[feature] = dict(visible=visible, no_cue=no_cue)
        if len(no_cue) == len(members):
            zeros.append(feature)
        if len(visible) != len(members):
            continue
        shared.append(feature)
        places = [locations(rows[n], feature) for n in members]
        reported = [p for p in places if p]
        if len(reported) < len(places):
            unlocalized.append(feature)
        if len(reported) < 2:
            continue
        common = set.intersection(*reported)
        if not common:
            disjoint.add(feature)
        elif len(reported) == len(places):
            aligned[feature] = sorted(common)
        if any(p != common for p in reported):
            different[feature] = [sorted(p) if p else None for p in places]

    # Disjoint reported placements still agree on presence at position level.
    # Unreported placements cannot establish either agreement or a change.
    anchors = [f for f in shared if f not in disjoint]
    return dict(positions=list(members), shared_positive=shared, shared_no_cue=zeros,
                changed=changed, unresolved=unresolved, shared_regions=aligned,
                different_regions=different, regions_uncompared=unlocalized,
                anchors=anchors, distinguishing=[f for f in anchors if evidence[f]["states"]["0"]])


def _pair(members, rows, evidence):
    result = _contrast(members, rows, evidence)
    missing = len(result["unresolved"])
    assessed = len(evidence) - missing
    shared = len(result["shared_positive"])
    union = shared + len(result["changed"])
    anchors = len(result["anchors"])
    # A missing reading opposite a zero can never add a shared positive.
    possible = sum(all(state(rows[n], f) != "0" for n in members) for f in result["unresolved"])
    result.update(assessed=assessed, intended=len(evidence), coverage=assessed / len(evidence),
                  union=union, jaccard=shared / union if union else None,
                  conservative_overlap=anchors / (union + missing) if union else None,
                  optimistic_overlap=(anchors + possible) / (union + possible) if union else None)

    # Conservative screen. Every unknown could add a mismatch. Two shared
    # positives on a tiny, jointly visible subset cannot qualify on their own.
    if union < 2 or assessed * 3 < len(evidence) * 2:
        outcome = "insufficient"
    elif anchors + possible < 2 or result["optimistic_overlap"] < 0.5:
        outcome = "weak_overlap"
    elif anchors < 2 or result["conservative_overlap"] < 0.5:
        outcome = "insufficient"
    elif result["changed"] or result["different_regions"]:
        outcome = "possible_variant"
    elif missing:
        outcome = "partial_match"
    else:
        outcome = "profile_repeat"
    result["outcome"] = outcome
    return result


def _profiles(members, rows, features):
    """One vote per complete, nonempty binary profile occurrence (D163–167)."""
    groups = defaultdict(list)
    incomplete, empty = [], []
    for n in members:
        codes = {f: state(rows[n], f) for f in features}
        positive = tuple(f for f, code in codes.items() if code == "1")
        if any(code not in ("1", "0") for code in codes.values()):
            incomplete.append(n)
        elif positive:
            groups[positive].append(n)
        else:
            empty.append(n)
    total = sum(map(len, groups.values()))
    variants = [dict(positive=list(profile), positions=numbers, share=len(numbers) / total)
                for profile, numbers in groups.items()]
    diversity = None
    if total:
        shares = [v["share"] for v in variants]
        concentration = fsum(p * p for p in shares)
        diversity = dict(richness=len(shares), largest_share=max(shares),
                         shannon_effective=exp(-fsum(p * log(p) for p in shares)),
                         simpson_concentration=concentration, inverse_simpson=1 / concentration)
    return dict(features=list(features), contributors=total, incomplete=incomplete,
                no_visible_cues=empty, variants=variants, diversity=diversity,
                profile_lost_if_removed=sorted(v[0] for v in groups.values() if len(v) == 1),
                recurrence_lost_if_removed=sorted(n for v in groups.values() if len(v) == 2 for n in v))


def _rank(pair):
    return (pair["conservative_overlap"], pair["coverage"], len(pair["anchors"]))


def _group(members, rows, evidence, pairs, details):
    """Test every link, then check for a shared core even when all links pass."""
    group = _contrast(members, rows, evidence)
    internal = list(combinations(members, 2))
    details.update(internal)
    weak, open_pairs, rivals = [], [], []
    contested = set()
    for key in internal:
        outcome = pairs[key]["outcome"]
        if outcome == "weak_overlap":
            weak.append(list(key))
        elif outcome in ("partial_match", "insufficient"):
            open_pairs.append(list(key))
        else:
            continue
        contested.update(key)

    # A strong match to an excluded position challenges an exclusive grouping.
    # Keep all ties. Never add the outsider or choose a winning membership.
    outsiders = sorted(rows.keys() - set(members))
    for n in members:
        outside = [tuple(sorted((n, other))) for other in outsiders]
        candidates = [k for k in outside if pairs[k]["outcome"] in _CANDIDATES]
        if not candidates:
            continue
        best = max(_rank(pairs[k]) for k in candidates)
        closest = [k for k in candidates if _rank(pairs[k]) == best]
        inside = [pairs[tuple(sorted((n, m)))] for m in members if m != n]
        challenge = any(p["outcome"] not in _CANDIDATES or _rank(p) <= best for p in inside)
        if challenge:
            contested.add(n)
        rivals.append(dict(position=n, closest_outside=[list(k) for k in closest],
                           challenges_membership=challenge))
        details.update(closest)

    if len(group["anchors"]) < 2:
        contested.update(members)
    group.update(weak_pairs=weak, open_pairs=open_pairs, rivals=rivals,
                 common_core_screen=len(group["anchors"]) >= 2,
                 contested_positions=sorted(contested),
                 profiles=_profiles(members, rows, evidence))
    if group["unresolved"]:
        joint = [f for f in evidence if f not in group["unresolved"]]
        group["joint_profiles"] = _profiles(members, rows, joint) if joint else None
    return group


def _scenarios(gallery, supplied, rows, evidence, pairs, details):
    scenarios, links = {}, {}
    for name, assignments in sorted(supplied.items()):
        groups = []
        assigned = set()
        links[name] = set()
        for positions in assignments.get(gallery, []):
            members = sorted(positions)
            if (len(members) < 2 or len(set(members)) != len(members)
                    or assigned.intersection(members) or not set(members) <= rows.keys()):
                raise ValueError("Invalid or overlapping design group")
            assigned.update(members)
            links[name].update(combinations(members, 2))
            groups.append(_group(members, rows, evidence, pairs, details))
        remaining = sorted(rows.keys() - assigned)
        scenarios[name] = dict(groups=groups, ungrouped=remaining,
                               units_if_ungrouped_separate=len(groups) + len(remaining))

    alternatives = []
    for a, b in combinations(scenarios, 2):
        splits = sorted(links[a] - links[b])
        merges = sorted(links[b] - links[a])
        change = (scenarios[b]["units_if_ungrouped_separate"] -
                  scenarios[a]["units_if_ungrouped_separate"])
        alternatives.append(dict(first=a, second=b, split_pairs=[list(k) for k in splits],
                                 merged_pairs=[list(k) for k in merges], unit_count_change=change,
                                 contested_positions=sorted({n for k in splits + merges for n in k})))
    return scenarios, alternatives


def _gallery(gallery, features, plan):
    if not gallery["rows"] or any(r["number"] != i or set(r["tests"]) != set(features)
                                  for i, r in enumerate(gallery["rows"], 1)):
        raise ValueError("Expected all gallery positions and feature tests in order")
    rows = {r["number"]: r for r in gallery["rows"]}
    evidence = _evidence(rows, features)
    pairs = {k: _pair(k, rows, evidence) for k in combinations(rows, 2)}
    by_outcome = {outcome: [] for outcome in _OUTCOMES}
    for key, pair in pairs.items():
        by_outcome[pair["outcome"]].append(key)
    details = set()
    for outcome, keys in by_outcome.items():
        if outcome in _CANDIDATES:
            keys.sort(key=lambda key: _rank(pairs[key]), reverse=True)
        details.update(keys[:plan["limit"]])
    scenarios, alternatives = _scenarios(gallery["id"], plan["families"], rows, evidence,
                                         pairs, details)
    automatic = dict(pair_count=len(pairs), counts={k: len(v) for k, v in by_outcome.items()},
                     by_outcome={k: [list(key) for key in v] for k, v in by_outcome.items()})
    return dict(id=gallery["id"], positions=len(rows), evidence=evidence,
                profiles=_profiles(rows, rows, evidence), automatic=automatic,
                comparisons=[pairs[k] for k in sorted(details)],
                supplied_scenarios=scenarios, alternatives=alternatives)


def analyze(data, plan):
    """Return a deterministic draft from the normalized observations and plan."""
    try:
        features = data["features"]
        ids = {g["id"] for g in data["galleries"]}
        if (not ids or len(ids) != len(data["galleries"]) or len(features) < 2
                or len(set(features)) != len(features)
                or type(plan["limit"]) is not int or plan["limit"] < 1
                or any(set(s) - ids for s in plan["families"].values())):
            raise ValueError("Expected normalized galleries, family scenarios and limit")
        galleries = [_gallery(g, features, plan) for g in data["galleries"]]
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("Invalid gallery evidence or family scenario") from exc
    return dict(
        status="unreviewed", unit="numbered foreground gallery position",
        scope="Visible configurations within each gallery. Only supplied scenarios define groups.",
        method=dict(
            profiles="Complete nonempty binary profiles, one vote per position, ignoring location. "
                     "The first position is the earliest complete observation in that scope. "
                     "With missing readings, joint_profiles restricts the group to tests resolved "
                     "for every member. Compare only identical feature scopes.",
            similarity="Equal-feature Jaccard on jointly resolved positives. Conflicts reopen as ?.",
            anchors="Shared positives except disjoint reported placements. Distinguishing cues "
                    "have a visible counterexample elsewhere in the gallery.",
            screen="Exploratory. Require at least two anchors, two thirds joint coverage and "
                   "conservative overlap of at least half. Divide the anchor count by the sum "
                   "of the jointly resolved positive union size and the unresolved test count. "
                   "Optimistic overlap adds every possible shared positive to both anchors and union.",
            contrasts="Differences in visible cues or reported regions only. Region lists follow "
                      "position order. A missing location cannot establish a difference.",
            order="Candidates by conservative overlap, coverage and anchor count, then position. "
                  "Weak or insufficient pairs by position. Rivals compare against the weakest link.",
            detail_limit_per_outcome=plan["limit"],
            details="Also retain all supplied within-group comparisons and strongest outside rivals. "
                    "A group needs two anchors across all members to pass the common core check.",
        ),
        limitations=[
            "Feature co-presence may reflect common styling, correlated labels or limited views.",
            "No established design membership, physical identity, manufacturing change or chronology.",
            "Profile diversity excludes incomplete and empty profiles. Screening is uncalibrated.",
        ],
        galleries=galleries,
    )
