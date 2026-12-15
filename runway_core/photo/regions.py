"""Visible regional anchors for a foreground still (D37–38, D135–136, D152).

Use explicit packet regions and/or context["locations"]. An optional annotation
set contains version "regions-v1", definitions_sha256 (visual.adapters.digest
of the definitions mapping), and rows, one per packet position. Each row has
gallery, number, sha256 and placements keyed by feature. Use {} for a position
with no placements. A placement names regions and cites one or both of

* still_cue, a description of the visible cue in this exact photograph
* domain, refs (dotted paths into that domain's note for the position), and
  notes_sha256 (digest of the mapping from these paths to their text).

Locations are partial positive lists. Notes must be selected explicitly.
Neither a question name nor a free-text search can place a cue. Image bytes
are checked upstream. This module performs no media access or recognition.
"""

from ..gallery.common import state
from ..gallery.inputs import normalize
from ..observations.storage import text
from ..visual.adapters import digest, fields


REGIONS = (
    "head", "face", "ear", "neck", "shoulder", "torso", "sleeve", "wrist",
    "hand", "waist", "hip", "thigh", "knee", "lower_leg", "foot", "hem",
)
_OPEN = {"u": "unexamined", "x": "insufficient", "?": "uncertain"}


def _names(values):
    if not isinstance(values, list) or not values:
        raise ValueError("Expected non-empty list of regional labels or evidence references")
    text(*values)
    if len(set(values)) != len(values):
        raise ValueError("Duplicate regional label or evidence reference")
    return values


def _annotations(packet, context, evidence):
    if not isinstance(context, dict):
        raise ValueError("Expected regional context")
    supplied = context.get("locations")
    if supplied is None or supplied == {} or supplied == []:
        return {}
    fields(supplied, {"version", "definitions_sha256", "rows"})
    if (supplied["version"] != "regions-v1" or not packet.get("definitions")
            or supplied["definitions_sha256"] != digest(packet["definitions"])):
        raise ValueError("Missing or changed regional definitions or format")
    expected = {row["sha256"]: (gallery, row["number"])
                for gallery, rows in evidence.items() for row in rows}
    if not isinstance(supplied["rows"], list) or len(supplied["rows"]) != len(expected):
        raise ValueError("Expected an annotation row for each photograph")
    index = {}
    for record in supplied["rows"]:
        fields(record, {"gallery", "number", "sha256", "placements"})
        key = record["sha256"]
        text(record["gallery"], key)
        if (type(record["number"]) is not int or key in index
                or expected.get(key) != (record["gallery"], record["number"])):
            raise ValueError("Duplicate or misaligned regional evidence")
        fields(record["placements"], set(), packet["features"])
        index[key] = record["placements"]
    return index


def _description(item, identity, feature, context):
    """Validate the cited fields at their source, including the original answer."""
    domain = item["domain"]
    text(domain)
    notes = context.get("notes")
    if not isinstance(notes, dict) or not isinstance(notes.get(identity["sha256"]), dict):
        raise ValueError("Missing regional notes for photograph")
    note = notes[identity["sha256"]].get(domain)
    if (not isinstance(note, dict) or type(note.get("number")) is not int
            or any(note.get(k) != v for k, v in identity.items())
            or not isinstance(note.get("tests"), dict) or note["tests"].get(feature) != "1"):
        raise ValueError("Missing or mismatched positive source note")
    excerpts = {}
    for path in _names(item["refs"]):
        if path.split(".", 1)[0] in (*identity, "tests", "source", "conflicts", "regions"):
            raise ValueError("Describe a visible cue, not a source identifier or answer")
        value = note
        for part in path.split("."):
            if not part or not isinstance(value, dict) or part not in value:
                raise ValueError("Missing regional cue reference")
            value = value[part]
        text(value)
        excerpts[path] = value
    if digest(excerpts) != item["notes_sha256"]:
        raise ValueError("Changed regional cue text")
    return dict(domain=domain, excerpts=excerpts, notes_sha256=item["notes_sha256"])


def _placement(item, identity, feature, context):
    refs = {"domain", "refs", "notes_sha256"}
    fields(item, {"regions"}, refs | {"still_cue"})
    places = set(_names(item["regions"]))
    if places.difference(REGIONS):
        raise ValueError("Unknown annotation region")
    detail = dict(annotated_regions=sorted(places))
    if refs.intersection(item):
        fields(item, refs | {"regions"}, {"still_cue"})
        detail.update(_description(item, identity, feature, context))
    elif "still_cue" not in item:
        raise ValueError("Regional placement requires visible evidence")
    if "still_cue" in item:
        text(item["still_cue"])
        detail["still_cue"] = item["still_cue"]
    return places, detail


def _position(identity, raw, features, placements, context):
    regions, evidence, unresolved, unused = {}, {}, {}, {}
    for feature in features:
        code = raw["tests"][feature]
        supplied = set(raw["regions"].get(feature, []))
        if supplied.difference(REGIONS):
            unused[feature] = sorted(supplied.difference(REGIONS))
        places, detail = set(), {}
        if feature in placements:
            places, detail = _placement(placements[feature], identity, feature, context)
        # Keep the raw reading and any conflict distinct even for a prior 0.
        if state(raw, feature) != "1":
            if feature in raw["conflicts"] or code in _OPEN:
                reason = "disputed" if feature in raw["conflicts"] else _OPEN[code]
                unresolved[feature] = dict(code=code, reason=reason,
                                           withheld=bool(places or supplied))
            elif places:
                raise ValueError("Regional annotation contradicts negative answer")
            continue
        # A partial list can add evidence without negating another location.
        packet_places = supplied.intersection(REGIONS)
        if packet_places:
            detail["packet_regions"] = sorted(packet_places)
        combined = places | packet_places
        if combined:
            regions[feature] = sorted(combined)
            evidence[feature] = detail
        else:
            unresolved[feature] = dict(code=code, reason="unlocated")
    return dict(identity, regions=regions, evidence=evidence, unresolved=unresolved,
                unsupported_labels=unused, tests=dict(raw["tests"]),
                conflicts=list(raw["conflicts"]))


def _coverage(rows, features):
    """Count each position once per question, regardless of anchor count."""
    counts = {}
    for feature in features:
        gaps = [r["unresolved"][feature]["reason"] for r in rows if feature in r["unresolved"]]
        located = sum(feature in r["regions"] for r in rows)
        counts[feature] = dict(positive=located + gaps.count("unlocated"), located=located,
                               unlocated=gaps.count("unlocated"), disputed=gaps.count("disputed"),
                               negative=len(rows) - located - len(gaps),
                               **{name: gaps.count(name) for name in _OPEN.values()})
    return dict(positions=len(rows), features=counts)


def analyze(packet, context):
    """Project explicit, hash-bound annotations onto undisputed positives only."""
    data, sources = normalize(packet)
    annotations = _annotations(packet, context, sources)
    features = data["features"]
    rows, coverage = [], {}
    for gallery in data["galleries"]:
        name = gallery["id"]
        group = []
        for raw, source in zip(gallery["rows"], sources[name]):
            key = source["sha256"]
            identity = dict(gallery=name, number=source["number"], sha256=key)
            group.append(_position(identity, raw, features, annotations.get(key, {}), context))
        coverage[name] = _coverage(group, features)
        rows.extend(group)
    return dict(
        rows=rows, coverage=coverage, vocabulary=list(REGIONS), status="unreviewed",
        limitations=[
            "One foreground still per gallery position. This uses explicit annotations only.",
            "An anchor may locate one participant, visible edge or part of a larger field. "
            "Repeated colors can occur at multiple sites within one region.",
            "Shared labels indicate coarse projected co-presence. They cannot establish the "
            "same side, depth, surface, owner, attachment, construction, support or intent.",
            "Missing, disjoint and unsupported labels leave additional locations open. "
            "No complete regional negatives or independent evaluation follow from these drafts.",
        ])
