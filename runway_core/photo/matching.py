"""Explore within-gallery resemblances on the current stills (D38, D166–174).

Optional context["matches"] has version "matches-v1", definitions_sha256
(visual.adapters.digest of packet definitions) and a list of comparisons.
Each comparison supplies gallery, positions (two increasing numbers), sha256
(the corresponding two image digests), scope, support, challenge, uncertainty
and reading (configuration, broader_only, contradiction or insufficient).
It describes a direct visual comparison at one stated scope. These observations
are separate from automatic screens and never train, override or merge them.

All output position numbers resolve in that gallery's evidence table. The
comparison table covers every unordered pair, including gaps and alternatives.
No media access, persistent state, transitive matches or family assignment.
"""

from collections import Counter, defaultdict
from itertools import combinations

from ..gallery import families
from ..gallery.common import state
from ..gallery.inputs import normalize, normalize_plan
from ..observations.storage import text
from ..visual.adapters import digest, fields

__all__ = ["analyze"]

_READINGS = ("configuration", "broader_only", "contradiction", "insufficient")
_DIMENSIONS = ("regions", "components", "layout")


def _list(value):
    if not isinstance(value, list):
        raise ValueError("Expected list in comparison evidence")
    return value


def _labels(values):
    text(*_list(values))
    if len(set(values)) != len(values):
        raise ValueError("Duplicate comparison label")
    return set(values)


def _annotations(packet, supplied, sources):
    result = defaultdict(dict)
    if supplied is None:
        return result
    fields(supplied, {"version", "definitions_sha256", "comparisons"})
    if (supplied["version"] != "matches-v1" or not _list(supplied["comparisons"])
            or supplied["definitions_sha256"] != digest(packet["definitions"])):
        raise ValueError("Missing or stale image comparison evidence")
    for item in supplied["comparisons"]:
        fields(item, {"gallery", "positions", "sha256", "reading", "scope",
                      "support", "challenge", "uncertainty"})
        name = item["gallery"]
        text(name, item["scope"], item["support"], item["challenge"], item["uncertainty"])
        pair = tuple(_list(item["positions"]))
        if (name not in sources or len(pair) != 2 or any(type(n) is not int for n in pair)
                or not 1 <= pair[0] < pair[1] <= len(sources[name]) or pair in result[name]
                or item["sha256"] != [sources[name][n-1]["sha256"] for n in pair]
                or item["reading"] not in _READINGS):
            raise ValueError("Invalid, duplicate or misaligned photograph comparison")
        result[name][pair] = dict(item, positions=list(pair), sha256=list(item["sha256"]))
    return result


def _participant(item, states):
    text(item["kind"], item["cue"])
    linked = _labels(item["features"])
    if not linked <= states.keys() or any(states[f] == "0" for f in linked):
        raise ValueError("Unsupported component feature")
    return dict(kind=item["kind"], cue=item["cue"],
                regions=sorted(_labels(item["regions"]) - {"whole", "unspecified"}),
                features=sorted(f for f in linked if states[f] == "1"),
                withheld=sorted(f for f in linked if states[f] != "1"))


def _parts(parts, states):
    """Optional local IDs let us compare directed layouts, never match IDs across rows."""
    components, relations, by_id = [], [], {}
    for item in _list(parts["components"]):
        component = _participant(item, states)
        if "id" in item:
            key = item["id"]
            text(key)
            if key in by_id:
                raise ValueError("Duplicate local component")
            component["id"] = key
            by_id[key] = component
        components.append(component)
    for item in _list(parts["relations"]):
        link = _participant(item, states)
        subject, target = item["subject"], item["target"]
        text(subject, target)
        if subject == target or subject not in by_id:
            raise ValueError("Invalid local component relation")
        left = by_id[subject]
        if target.startswith("body."):
            right = dict(kind=target, withheld=[])
        else:
            right = by_id[target]
        link.update(subject=subject, target=target, subject_kind=left["kind"],
                    target_kind=right["kind"],
                    eligible=not (left["withheld"] or right["withheld"] or link["withheld"]))
        relations.append(link)
    return components, relations


def _position(name, row, parts, placed):
    """Preserve the raw answers. Reopen disputes before constructing any anchors."""
    ref = dict(gallery=name, number=row["number"], sha256=row["sha256"])
    for entry in (parts, placed):
        if (type(entry["number"]) is not int or any(entry[k] != v for k, v in ref.items())
                or entry.get("tests", row["tests"]) != row["tests"]
                or sorted(entry.get("conflicts", row.get("conflicts", []))) !=
                sorted(row.get("conflicts", []))):
            raise ValueError("Misaligned component or regional source")
    states = {f: state(row, f) for f in row["tests"]}
    fields(placed["regions"], set(), states)
    regions = {}
    for f, labels in placed["regions"].items():
        places = _labels(labels)
        if not places or states[f] == "0":
            raise ValueError("Unsupported region in comparison")
        places -= {"whole", "unspecified"}
        if states[f] == "1" and places:
            regions[f] = sorted(places)
    components, relations = _parts(parts, states)
    return dict(ref, tests=dict(row["tests"]), states=states, conflicts=sorted(row.get("conflicts", [])),
                regions=regions, components=components, relations=relations)


def _tokens(record):
    """One set per positive question. Never multiply the vote by sites or parts."""
    anchors = {}
    for f, code in record["states"].items():
        if code != "1":
            continue
        places = set(record["regions"].get(f, []))
        kinds = defaultdict(set)
        for item in record["components"]:
            if f in item["features"]:
                kinds[item["kind"]].update(item["regions"])
        anchors[f] = places, kinds
    return anchors


def _layout(record):
    """A placement of an unlinked part is descriptive evidence, never a feature vote."""
    forms = {(part["kind"], site) for part in record["components"] if not part["withheld"]
             for site in part["regions"]}
    links = {(link["subject_kind"], link["kind"], link["target_kind"], site)
             for link in record["relations"] if link["eligible"] for site in link["regions"]}
    return forms | links


def _bundles(record):
    """Keep co-recorded traits on one local component apart from coincident kinds."""
    return {(part["kind"], tuple(part["features"]), tuple(part["regions"]))
            for part in record["components"] if len(part["features"]) > 1}


def _prevalence(anchors):
    """Describe common cues separately from discriminating evidence (D170)."""
    counts = Counter()
    for signature in anchors.values():
        for f, (places, kinds) in signature.items():
            counts.update((f, None, place) for place in places)
            for kind, sites in kinds.items():
                counts[f, kind, None] += 1
                counts.update((f, kind, site) for site in sites)
    return [dict(feature=f, kind=k, region=p, positions=n)
            for (f, k, p), n in sorted(counts.items(), key=lambda x: tuple(s or "" for s in x[0]))]


def _disjoint(sets):
    reported = [s for s in sets if s]
    return len(reported) >= 2 and not set.intersection(*reported)


def _align(values):
    """Intersect evidence over ALL members, including for groups larger than two."""
    places, parts = zip(*values)
    regions = sorted(set.intersection(*places))
    components, different = {}, []
    for kind in sorted(set.intersection(*(set(p) for p in parts))):
        sites = [p[kind] for p in parts]
        if _disjoint(sites):
            different.append(kind)
        else:
            components[kind] = sorted(set.intersection(*sites))
    return regions, components, _disjoint(places), _disjoint([set(p) for p in parts]), different


def _compare(members, records, anchors, layouts, features, negatives):
    """The same rule tests direct pairs and the proposed group-wide core."""
    shared, changes, gaps, differences, unplaced = [], [], [], [], []
    regional, component, challenges = {}, {}, {}
    for f in features:
        codes = {records[n]["states"][f] for n in members}
        if codes - {"1", "0"}:
            gaps.append(f)
        if {"1", "0"} <= codes:
            changes.append(f)
        if codes != {"1"}:
            continue
        shared.append(f)
        values = [anchors[n][f] for n in members]
        if any(v != values[0] for v in values[1:]):
            differences.append(f)
        places, kinds, disjoint, distinct, displaced = _align(values)
        if disjoint or distinct or displaced:
            challenges[f] = dict(disjoint_regions=disjoint, different_parts=distinct,
                                 displaced_kinds=displaced)
        if places:
            regional[f] = places
        if kinds:
            component[f] = kinds
        if not places and not any(kinds.values()):
            unplaced.append(f)

    # A conflict in one stream must remain visible even when another agrees.
    aligned = sorted((regional.keys() | component.keys()) - challenges.keys())
    distinguishing = sorted(negatives.intersection(aligned))
    layout = [list(key) for key in sorted(set.intersection(*(layouts[n] for n in members)))]
    bundles = [_bundles(records[n]) for n in members]
    same_bundles = set.intersection(*bundles)
    bundle_difference = any(b != same_bundles for b in bundles)
    assessed = len(features) - len(gaps)
    # Keep comparable visible support and the conservative denominator separate.
    union = len(set(shared + changes + gaps))
    if assessed * 3 < len(features) * 2:
        screen = "insufficient"
    elif len(set(aligned) - set(unplaced)) < 2 or len(aligned) * 2 < union:
        screen = "limited"
    elif not distinguishing:
        screen = "common_only"
    else:
        screen = "candidate"
    if changes:
        repeat = "visible_cue_change"
    elif challenges:
        repeat = "placement_challenge"
    elif gaps or not shared:
        repeat = "insufficient"
    elif (differences or unplaced or bundle_difference
          or any(layouts[n] != layouts[members[0]] for n in members)):
        repeat = "binary_repeat_only"
    else:
        repeat = "same_recorded_anchors"
    result = dict(positions=list(members), assessed=assessed, shared=shared, changed=changes,
                unresolved=gaps, regions=regional, components=component, unplaced=unplaced,
                anchor_differences=differences, challenges=challenges, aligned=aligned,
                layout=layout, distinguishing=distinguishing, screen=screen, repeat=repeat,
                conservative_overlap=len(aligned) / union if union else None)
    if same_bundles or bundle_difference:
        result["bundles"] = dict(different=bundle_difference, shared=[
            dict(kind=k, features=list(fs), regions=list(sites))
            for k, fs, sites in sorted(same_bundles)])
    return result


def _rank(pair, dimension):
    if dimension == "layout":
        # Count distinct component kinds or full directed triples, not multiple sites.
        return (len({tuple(key[:-1]) for key in pair["layout"]}), pair["assessed"])
    return (len(pair[dimension].keys() - pair["challenges"].keys()), pair["assessed"])


def _rivals(members, records, pairs):
    """Keep all leading alternatives separately by dimension, without membership votes."""
    rivals = []
    for n in members:
        inside = [pairs[tuple(sorted((n, m)))] for m in members if m != n]
        outside = [pairs[tuple(sorted((n, m)))] for m in records if m not in members]
        if not outside:
            continue
        for dimension in _DIMENSIONS:
            best = max(_rank(p, dimension) for p in outside)
            if best[0]:
                weakest = min(_rank(p, dimension) for p in inside)
                rivals.append(dict(position=n, dimension=dimension,
                                   pairs=[p["positions"] for p in outside if _rank(p, dimension) == best],
                                   challenges=best >= weakest))
    return rivals


def _group(previous, records, pairs, core, notes):
    members = core["positions"]
    internal = [pairs[k] for k in combinations(members, 2)]
    challengers = _rivals(members, records, pairs)
    open_links = [p["positions"] for p in internal if p["screen"] != "candidate"]
    readings = [p["visual"]["reading"] for p in internal if p["visual"]]
    outside = [list(k) for k in sorted(notes) if len(set(k).intersection(members)) == 1]
    if len(readings) < len(internal):
        visual = "incomplete"
    elif len({p["visual"]["scope"] for p in internal}) != 1:
        visual = "different_scopes"
    elif len(set(readings)) == 1:
        visual = readings[0]
    else:
        visual = "mixed"
    # These are review reasons, never membership decisions or resolved disputes.
    flags = []
    if previous["contested_positions"]:
        flags.append("prior_contest")
    if open_links:
        flags.append("weak_or_incomplete_link")
    if core["screen"] != "candidate":
        flags.append("limited_common_core")
    if any(x["challenges"] for x in challengers):
        flags.append("competing_placement")
    if core["challenges"]:
        flags.append("placement_difference")
    if any(records[n]["conflicts"] for n in members):
        flags.append("disputed_reading")
    if visual != "configuration":
        flags.append("check_visual_scope")
    if any(notes[tuple(k)]["reading"] == "configuration" for k in outside):
        flags.append("outside_visual_resemblance")
    return dict(positions=members, core=core, internal_pairs=[p["positions"] for p in internal],
                prior_contested=previous["contested_positions"], prior_rivals=previous["rivals"],
                outside=challengers, visual_alternatives=outside, visual_summary=visual,
                review_flags=flags, unresolved_links=open_links, all_links_and_core_pass=not open_links and
                core["screen"] == "candidate", unit_change_if_split=len(members)-1)


def _gallery(name, records, features, prior, notes):
    anchors = {n: _tokens(row) for n, row in records.items()}
    layouts = {n: _layout(row) for n, row in records.items()}
    negatives = {f for f in features if any(r["states"][f] == "0" for r in records.values())}
    earlier = {tuple(k): outcome for outcome, entries in prior["automatic"]["by_outcome"].items()
               for k in entries}

    def compare(members):
        return _compare(members, records, anchors, layouts, features, negatives)

    pairs = {}
    for key in combinations(records, 2):
        pairs[key] = dict(compare(key), prior=earlier[key], visual=notes.get(key))
    scenarios = {}
    for scenario, run in prior["supplied_scenarios"].items():
        groups = [_group(g, records, pairs, compare(g["positions"]), notes) for g in run["groups"]]
        scenarios[scenario] = dict(
            groups=groups, ungrouped=run["ungrouped"],
            totals=dict(groups=len(groups), prior_contested=sum(bool(g["prior_contested"]) for g in groups),
                        all_links_and_core_pass=sum(g["all_links_and_core_pass"] for g in groups),
                        visual=dict(Counter(g["visual_summary"] for g in groups))),
            units_if_grouped=run["units_if_ungrouped_separate"], units_if_separate=len(records))
    totals = dict(positions=len(records), pairs=len(pairs), annotated=len(notes),
                  annotated_positions=len({n for pair in notes for n in pair}),
                  candidates=sum(p["screen"] == "candidate" for p in pairs.values()))
    return dict(id=name, totals=totals, intended=len(features), evidence=list(records.values()),
                anchor_frequency=_prevalence(anchors), comparisons=list(pairs.values()),
                screens=dict(Counter(p["screen"] for p in pairs.values())),
                repeats=dict(Counter(p["repeat"] for p in pairs.values())),
                visual_readings=dict(Counter(note["reading"] for note in notes.values())),
                scenarios=scenarios)


def analyze(packet, context):
    """Return draft correspondence evidence for all positions, including unexamined ones."""
    try:
        data, sources = normalize(packet)
        if "definitions" not in packet:
            raise ValueError("Defined comparison questions required")
        plan = normalize_plan(context["plan"], data)
        baseline = families.analyze(data, plan)
        if digest(baseline) != digest(context["baseline"]["families"]):
            raise ValueError("Stale or incomplete prior family screen")
        notes = _annotations(packet, context.get("matches"), sources)
        parts = _list(context["components"]["rows"])
        placed = _list(context["regions"]["rows"])
        if len(parts) != len(placed) or len(parts) != sum(map(len, sources.values())):
            raise ValueError("Incomplete component or region evidence")
        offset, galleries = 0, []
        for gallery, prior in zip(packet["galleries"], baseline["galleries"]):
            name = gallery["id"]
            records = {}
            for row in gallery["rows"]:
                records[row["number"]] = _position(name, row, parts[offset], placed[offset])
                offset += 1
            galleries.append(_gallery(name, records, packet["features"], prior, notes[name]))
    except (KeyError, IndexError, AttributeError, TypeError) as exc:
        raise ValueError("Invalid comparison evidence") from exc
    totals = Counter()
    for g in galleries:
        totals.update(g["totals"])
    return dict(
        status="private_unreviewed_development", unit="foreground gallery position",
        totals=dict(totals), galleries=galleries,
        method=dict(
            comparison="All unordered pairs within one gallery. Numbers resolve to the evidence "
                       "table, including original tests, disagreements and effective states.",
            anchors="One vote per undisputed positive feature with a common reported region or "
                    "component kind. Component values list shared component sites. Empty lists "
                    "mean no common site reported. No joint owner or same-part inference.",
            layout="Separate shared labels [kind, site] and directed relationships "
                   "[subject kind, relation, target kind, site] from local participants. "
                   "Bundles compare sets of two or more positives recorded on one component "
                   "with the same kind and sites. Neither adds votes to the automatic screen.",
            challenges="Disjoint component kinds or reported places for a feature or its shared kind "
                       "withhold that vote. Missing locations are open. Changed means both a "
                       "positive and a no-visible-cue reading. Disputes reopen as ?.",
            screen="Candidate requires two placed aligned features, at least two thirds jointly assessed "
                   "and at least half of all tests except unanimous no-cue readings aligned, "
                   "and a no-visible-cue counterexample elsewhere for an aligned feature. Without "
                   "a counterexample the result is common_only. Apply separately to every link "
                   "and across the whole group. The all_links_and_core_pass flag concerns "
                   "only this screen. Inspect visual readings and competing evidence separately.",
            outside="For each member and dimension rank alternatives by unchallenged shared "
                    "feature count or distinct shared layout tuples ignoring site multiplicity, "
                    "then joint coverage. Retain all positive leaders and flag "
                    "ties or improvements over the weakest inside comparison.",
            repeat="Exact recorded anchors require complete equal nonempty positive profiles, "
                   "equal recorded kinds and sites and some location for each positive. Even "
                   "this leaves the possibility of different designs open.",
            visual="Direct still annotations at the named scope only. Configuration allows "
                   "differences outside the stated landmarks. Broader_only retains a weaker "
                   "resemblance. Contradiction addresses only that scope. No inferred links.",
            sensitivity="Hypothetical units if every supplied group counts once versus all "
                        "positions separate. Overlapping scenarios are never added together."),
        limitations=[
            "Exposed draft observations. No calibrated threshold, independent review or accuracy.",
            "Features can be correlated, including repeated styling and broad component roles. "
            "Same labels need not identify corresponding edges, sides, depth or construction.",
            "Selected photograph comparisons are separate from automatic cues. Missing comparisons "
            "and unexamined, insufficient, uncertain or disputed evidence cannot establish absence.",
            "No assignment, shared base, physical identity, ownership, eligibility, intent or order "
            "is inferred. Compare concealed joins and movement before narrowing a match.",
        ])
