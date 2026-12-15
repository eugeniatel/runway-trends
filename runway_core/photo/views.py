"""Reconcile foreground still questions with selected view records (D35–44, D60–61, D146).

analyze(packet, context) takes the raw gallery v1 packet. No files, media or
registries are opened. context.get("views_input") may be None, or for example

    {"version": 1, "records": [
      {"gallery": "demo", "number": 1, "sha256": "<original SHA-256>",
       "source": "contact sheet", "locator": "plate 7", "capture": "shot-7",
       "kind": "detail", "subject": "foreground", "state": "same",
       "linkage": "justified", "anchors": ["striped yoke", "split cuffs"],
       "angle": "1", "evidence": "Oblique view of the same front.",
       "answers": {"tab": {"code": "1", "cue": "Bound tab below the placket."}}}
    ]}

Use a global capture ID for the originating exposure or shot, shared by
copies, crops and repeats. For derivatives of packet stills use the original
source ID as capture. Optional asset_sha256 identifies exact copies. Source
and locator identify the supplied view. For kind "motion", also supply
strictly increasing sampled "seconds" and "continuity" (continuous, edited,
unknown). Include the sampled "second" in each examined motion answer.
Other kinds are still, detail, preview and reference. Preview
tiles are stills. Angle uses the gallery codes for a different perspective.

Subject is foreground, other or ambiguous relative to the target. State is
same, different or unknown. Linkage is an operator annotation, justified or
provisional with at least two distinct surrounding outfit anchors apart from
the queried cue, otherwise ambiguous or unmatched. Only aligned foreground
readings of the same styled state can enter the conditional scenario. Use
answers {} for no feature inspection. Each answer applies to the exact packet
question, at the observed instant only. Use code 1/0/?/x/u and a cue or limit.
A 0 needs "complete": true for adequate inspection of all required regions.
Use a separate record for each state. No temporal proposition, transition,
physical identity or independence is inferred from changed views.

Phase 13 notes and metadata are optional. Its integrated supplements are
joint position readings, never answers attributed to individual frames.
Record numbers in support and shared_groups are one-based within each row.
Groups identify repeated locators or declared captures, not unique appearances.
Motion records and reported_samples are raw totals, including repeats and
withheld candidates. supported_positions counts each target at most once.
alternatives is sparse, conditional on accepting the listed correspondences.
Keep the original and disputes_open scenarios even when an alternative exists.
"""

from collections import Counter, defaultdict
from copy import deepcopy
import re

from ..gallery.common import state
from ..gallery.inputs import CODES, normalize
from ..observations.storage import dump, text
from ..visual.adapters import digest, fields


_CHECKS = {"identity_link": "link", "additional_angle": "angle", "motion": "motion"}
_LINKED = ("provisional", "justified")
_KEY = ("gallery", "number", "sha256")
_SHA = re.compile("[0-9a-f]{64}")
_LIMITS = [
    "Private, exposed academic development. Unreviewed. No licence, validation or release decision.",
    "One foreground gallery position per original. Extra views, crops and repeats add no units.",
    "Links concern represented styling only. No wearer, object, event order or line assignment.",
    "Additional views are selective. An angle, listing, general note or text lead supplies no feature answer.",
    "Conditional alternatives assume the recorded links and scopes. They do not adjudicate disputes.",
    "Sample times are source-local. Edits, gaps, posture and viewpoint can change apparent relationships.",
    "No inference of continuity across records, speed, recurrence, transformation, ownership or intent.",
    "Source independence and completeness are unknown. Counts of records and samples are not independent votes.",
]


def _key(row):
    text(row["gallery"], row["sha256"])
    if type(row["number"]) is not int or not _SHA.fullmatch(row["sha256"]):
        raise ValueError("Invalid foreground position or digest")
    return tuple(row[k] for k in _KEY)


def _codes(values):
    if not isinstance(values, dict) or any(v not in CODES for v in values.values()):
        raise ValueError("Expected gallery answer codes")
    text(*values)


def _times(values):
    if (not isinstance(values, list) or len(values) < 2
            or any(type(t) not in (int, float) or t < 0 for t in values)
            or any(a >= b for a, b in zip(values, values[1:]))):
        raise ValueError("Expected at least two ordered, nonnegative sample times")


def _supplied(v, features):
    required = {*_KEY, "source", "locator", "capture", "kind", "subject", "state",
                "linkage", "anchors", "angle", "evidence", "answers"}
    if v.get("kind") == "motion":
        required.update(("seconds", "continuity"))
        _times(v["seconds"])
        if v["continuity"] not in ("continuous", "edited", "unknown"):
            raise ValueError("Missing motion continuity assessment")
    fields(v, required, {"asset_sha256"})
    text(v["source"], v["locator"], v["capture"], v["evidence"])
    if "asset_sha256" in v and not _SHA.fullmatch(v["asset_sha256"]):
        raise ValueError("Invalid supplementary SHA-256")
    if (v["kind"] not in ("still", "detail", "preview", "reference", "motion")
            or v["subject"] not in ("foreground", "other", "ambiguous")
            or v["state"] not in ("same", "different", "unknown")
            or v["linkage"] not in (*_LINKED, "ambiguous", "unmatched")
            or v["angle"] not in CODES or not isinstance(v["anchors"], list)):
        raise ValueError("Invalid view, subject, state, linkage, angle or anchors")
    text(*v["anchors"])
    if v["linkage"] in _LINKED and len({a.casefold() for a in v["anchors"]}) < 2:
        raise ValueError("Link requires distinct surrounding outfit anchors")
    fields(v["answers"], set(), features)
    for answer in v["answers"].values():
        required = {"code", "cue"}
        if v["kind"] == "motion" and answer["code"] != "u":
            required.add("second")
            if (type(answer["second"]) not in (float, int)
                    or answer["second"] not in v["seconds"]):
                raise ValueError("Motion reading must cite a sampled instant")
        fields(answer, required, {"complete"})
        text(answer["cue"])
        if answer["code"] not in CODES or type(answer.get("complete", False)) is not bool:
            raise ValueError("Invalid answer or coverage flag")
    return dict(origin="views_input", source=v["source"], linkage=v["linkage"],
                samples=len(v.get("seconds", [])), angle=v["angle"], raw=v)


def _archived(v, sources):
    """Read the source's own locator convention. A pair of still indices is not time."""
    text(v["source"], v["type"], v["evidence"])
    text(sources[v["source"]]["url"], sources[v["source"]]["scope"])
    _codes({k: v[k] for k in _CHECKS.values()})
    if "sha256" in v and not _SHA.fullmatch(v["sha256"]):
        raise ValueError("Invalid evidence asset digest")
    samples = 0
    if v["type"] == "motion samples":
        if v["motion"] != "1" or ("seconds_span" in v) == ("position_or_seconds" in v):
            raise ValueError("Ambiguous motion sample record")
        if "seconds_span" in v:
            _times(v["seconds_span"])
            samples = v["frames_sampled"]
            if len(v["seconds_span"]) != 2 or type(samples) is not int or samples < 2:
                raise ValueError("Invalid sampled span")
        else:
            _times(v["position_or_seconds"])
            samples = len(v["position_or_seconds"])
    else:
        locator = v["position_or_seconds"]
        values = locator if isinstance(locator, list) else [locator]
        if (v["motion"] == "1" or "seconds_span" in v or "frames_sampled" in v
                or not values or any(type(t) not in (float, int) or t < 0 for t in values)):
            raise ValueError("Missing source locator or motion credited to a still")
    link = {"1": "provisional", "?": "ambiguous", "0": "unmatched",
            "x": "insufficient", "u": "unexamined"}[v["link"]]
    if v["type"] == "carousel reference":
        link = "inspected_reference" if "pixels" in v else "reference_only"
    return dict(origin="phase13", source=v["source"], linkage=link,
                samples=samples, angle=v["angle"], raw=v)


def _archive(metadata, galleries):
    e, i = metadata["evidence"], metadata["integrated"]
    if (e["version"] != "phase13-evidence-1" or i["version"] != "phase13-private-draft-v1"
            or set(e["galleries"]) != set(galleries) or not isinstance(e["sources"], dict)):
        raise ValueError("Unexpected evidence metadata")
    out = {k: e[k] for k in ("version", "as_of", "definitions", "codes", "row_guide",
                              "sources", "next_view_dictionary", "other_views_and_limits",
                              "source_limits", "inspection_limits")}
    out["original_sources"] = {g: e["galleries"][g]["source"] for g in galleries}
    out["integration"] = i["version"]
    for key in ("methodology", "status", "unit"):
        if key in e:
            out[key] = e[key]
    return out


def _attach(row, note, meta):
    e, i = note["evidence"], note["integrated"]
    original = row["original"]
    if (_key(e) != _key(row) or _key(i) != _key(row) or e["subject_id"] != "foreground"
            or e["capture_id"] != original["source"]
            or e["source_id"] != meta["original_sources"][row["gallery"]]["source_id"]
            or any(e[k] != i[k] for k in ("slot_id", "view_id", "capture_id", "asset_url",
                                           "gallery_reference"))
            or i["tests"] != {**original["tests"], **e["tests"]}
            or set(i["conflicts"]) != set(original["conflicts"])):
        raise ValueError("Mismatched source, original or integrated answers")
    fields(e["tests"], {*_CHECKS, "line_evidence"})
    _codes(e["tests"])
    text(e["cue"])
    views = e.get("views", [])
    if not isinstance(views, list):
        raise ValueError("Expected a list of view records")
    row["records"] = [_archived(v, meta["sources"]) for v in views]
    for check, key in _CHECKS.items():
        values = {v[key] for v in views}
        if values and e["tests"][check] != next(c for c in ("1", "?", "x", "0", "u") if c in values):
            raise ValueError("View rollup differs from the source records")
        if e["tests"][check] == "1" and not any(
                v["linkage"] == "provisional" and v["raw"][key] == "1" for v in row["records"]):
            raise ValueError("Missing supporting view record")
    # Revisit codes and the other targeted findings use two distinct 13E layouts.
    if not isinstance(e.get("supplement", {}), dict) or not isinstance(i["supplement"], dict):
        raise ValueError("Expected named supplemental codes")
    joint = dict(e.get("supplement", {}))
    if "waist_revisit" in e:
        if joint:
            raise ValueError("Ambiguous joint reading")
        joint = {k: e[k] for k in ("waist_shape", "waist_belt")}
        text(e["waist_revisit"]["target"], e["waist_revisit"]["geometric"],
             e["waist_revisit"]["release"], e["waist_revisit"]["next"])
    elif joint:
        text(joint.pop("limit"))
    _codes(joint)
    if joint != i["supplement"] or (joint and e["tests"]["identity_link"] != "1"):
        raise ValueError("Supplement lacks matching linked evidence")
    row["supplement"] = joint
    row["evidence"] = {k: v for k, v in e.items() if k not in (*_KEY, "views")}
    row["earlier"] = {k: i[k] for k in ("previous", "second12", "blind13")}
    for answers in row["earlier"].values():
        _codes(answers)
    changed = {name for answers in row["earlier"].values() for name, code in answers.items()
               if name in original["tests"] and code != original["tests"][name]}
    if changed != set(original["conflicts"]):
        raise ValueError("Inconsistent dispute record")


def _group(rows):
    """Group capture aliases and shared preview locators without joining their subjects."""
    originals = {r["original"]["source"] for r in rows}
    original_hashes = {r["sha256"] for r in rows}
    groups = defaultdict(list)
    aliases = {}
    for row in rows:
        for rec in row["records"]:
            if rec["origin"] != "views_input":
                continue
            v = rec["raw"]
            # Derivatives retain their parent's capture ID across publishers.
            identifiers = [("view", v["source"], v["locator"])]
            if "asset_sha256" in v:
                identifiers.append(("asset", v["asset_sha256"]))
            for alias in identifiers:
                if aliases.setdefault(alias, v["capture"]) != v["capture"]:
                    raise ValueError("Inconsistent capture IDs for the same supplied view")
    for row in rows:
        for index, record in enumerate(row["records"], 1):
            v = record["raw"]
            reasons = []
            if record["linkage"] not in _LINKED:
                reasons.append(record["linkage"])
            if record["origin"] == "phase13":
                asset = v.get("sha256")
                key = ("archived", v["source"], v["type"],
                       dump(v.get("position_or_seconds", v.get("seconds_span"))))
                if asset:
                    key = ("asset", asset)
                    if key in aliases:
                        key = ("capture", aliases[key])
            else:
                asset = v.get("asset_sha256")
                key = ("capture", v["capture"])
                if v["capture"] in originals:
                    reasons.append("original_capture")
                if v["subject"] != "foreground":
                    reasons.append("subject_" + v["subject"])
                if v["kind"] == "reference":
                    reasons.append("reference_only")
            if asset in original_hashes:
                reasons.append("original_bytes")
            record["withheld"] = reasons
            groups[key].append((row, index, record))
    shared = []
    for group, members in enumerate(groups.values(), 1):
        targets = {_key(r) for r, _, rec in members if not rec["withheld"]}
        repeated = any("original_bytes" in rec["withheld"] or rec["linkage"] == "inspected_reference"
                       for _, _, rec in members)
        for _, _, record in members:
            record["group"] = group
            if repeated and not record["withheld"]:
                record["withheld"].append("original_capture")
            # Shared archival tiles can show several outfits at one approximate time.
            # Explicit foreground assignments for a supplied capture must be unique.
            if len(targets) > 1 and record["origin"] == "views_input":
                record["withheld"].append("competing_foreground_targets")
        if len(members) > 1:
            refs = [dict(gallery=r["gallery"], number=r["number"], sha256=r["sha256"], record=n)
                    for r, n, _ in members]
            shared.append(dict(group=group, references=refs))
    return shared


def _reconcile(row):
    support = {k: [] for k in (*_LINKED, "additional_angle", "motion")}
    candidates = defaultdict(list)
    for index, rec in enumerate(row["records"], 1):
        v = rec["raw"]
        if not rec["withheld"]:
            support[rec["linkage"]].append(index)
            if rec["angle"] == "1":
                support["additional_angle"].append(index)
            if rec["samples"]:
                support["motion"].append(index)
        if rec["origin"] != "views_input":
            continue
        for name, answer in v["answers"].items():
            reasons = list(rec["withheld"])
            if v["state"] != "same":
                reasons.append("state_" + v["state"])
            if answer["code"] == "0" and not answer.get("complete"):
                reasons.append("incomplete_negative")
            if answer["code"] in ("x", "u"):
                reasons.append("insufficient" if answer["code"] == "x" else "unexamined")
            candidates[name].append(dict(record=index, code=answer["code"], withheld=reasons))
    row["support"] = support
    original = row["original"]
    if row["supplement"]:
        if not any(row["records"][n - 1]["origin"] == "phase13" for n in support["provisional"]):
            raise ValueError("Missing distinct support for joint supplement")
        for name, code in row["supplement"].items():
            if name in original["tests"]:
                candidates[name].append(dict(origin="phase13_joint", code=code, withheld=[]))
    opened = {name: state(original, name) for name in original["tests"]}
    row["has_supplementary_codes"] = bool(candidates)
    readings, alternatives = {}, {}
    for name, still in original["tests"].items():
        if name not in candidates and name not in original["conflicts"]:
            continue
        entries = candidates[name]
        accepted = {item["code"] for item in entries if not item["withheld"]}
        prior = {k: v[name] for k, v in row["earlier"].items() if name in v}
        all_codes = {still, *prior.values(), *accepted}
        opposed = {"0", "1"} <= all_codes
        conflict = opposed or ("?" in accepted and bool({"1", "0"} & all_codes))
        if conflict:
            opened[name] = "?"
        if accepted:
            clear = accepted & {"0", "1"}
            if conflict:
                proposal = "?"
            elif clear:
                proposal = next(iter(clear))
            elif "?" in accepted:
                proposal = "?"
            else:
                # Only an explicit joint reassessment can mark a target obscured.
                proposal = "x" if "x" in accepted else "u"
            alternatives[name] = proposal
        readings[name] = dict(original=still, earlier=prior, answers=entries,
                              opposed=opposed, disputed=name in original["conflicts"] or conflict,
                              differs_from_still=bool(accepted - {still}))
    row.update(readings=readings, alternatives=alternatives, disputes_open=opened)


def _counts(rows):
    records = [rec for row in rows for rec in row["records"]]
    groups = Counter(r["group"] for r in records)
    checks = {name: sum(bool(r["support"][name]) for r in rows)
              for name in (*_LINKED, "additional_angle", "motion")}
    linked = [r for r in rows if any(r["support"][k] for k in _LINKED)]
    return dict(positions=len(rows), positions_with_records=sum(bool(r["records"]) for r in rows),
                records=len(records), groups=len(groups),
                shared_groups=sum(n > 1 for n in groups.values()),
                records_by_source=dict(Counter(v["source"] for v in records)),
                records_by_linkage=dict(Counter(v["linkage"] for v in records)),
                motion_records=sum(bool(v["samples"]) for v in records),
                reported_samples=sum(v["samples"] for v in records),
                linked_positions=len(linked), supported_positions=checks,
                linked_without_codes=sum(not r["has_supplementary_codes"] for r in linked),
                linked_without_alternatives=sum(not r["alternatives"] for r in linked),
                positions_with_alternatives=sum(bool(r["alternatives"]) for r in rows),
                differences_from_still=sum(code != r["original"]["tests"][feature]
                                           for r in rows for feature, code in r["alternatives"].items()),
                alternatives=sum(len(r["alternatives"]) for r in rows))


def analyze(packet, context):
    """Return a deterministic, unreviewed sensitivity analysis with every position retained."""
    try:
        normalize(packet)
        if not isinstance(context, dict):
            raise ValueError("Expected an analysis context")
        metadata, notes = context.get("metadata", {}), context.get("notes", {})
        if not isinstance(metadata, dict) or not isinstance(notes, dict):
            raise ValueError("Malformed evidence context")
        galleries = [gallery["id"] for gallery in packet["galleries"]]
        archive = None
        if ({"evidence", "integrated"} & metadata.keys()
                or any("evidence" in n or "integrated" in n for n in notes.values())):
            archive = _archive(metadata, galleries)
        rows, by_key = [], {}
        for gallery in packet["galleries"]:
            for still in gallery["rows"]:
                row = dict(gallery=gallery["id"], number=still["number"], sha256=still["sha256"],
                           subject="foreground", original={**still, "conflicts": still.get("conflicts", [])},
                           evidence=None, earlier={}, supplement={}, records=[])
                if archive:
                    _attach(row, notes[still["sha256"]], archive)
                rows.append(row)
                by_key[_key(row)] = row
        if archive and set(notes) != {r["sha256"] for r in rows}:
            raise ValueError("Unknown evidence position")
        extra = context.get("views_input")
        if extra is not None:
            fields(extra, {"version", "records"})
            if (type(extra["version"]) is not int or extra["version"] != 1
                    or not isinstance(extra["records"], list)):
                raise ValueError("Expected version 1 view records")
            for v in extra["records"]:
                by_key[_key(v)]["records"].append(_supplied(v, packet["features"]))
        shared = _group(rows)
        for row in rows:
            _reconcile(row)
        result = dict(version=1, unit="foreground gallery position", rows=rows, phase13=archive,
                      definitions_sha256=digest(packet.get("definitions", {})),
                      shared_groups=shared, summary=_counts(rows), limitations=list(_LIMITS),
                      galleries={g: _counts([r for r in rows if r["gallery"] == g]) for g in galleries})
        dump(result)
        return deepcopy(result)
    except (KeyError, TypeError, AttributeError, IndexError, StopIteration) as exc:
        raise ValueError("Missing or inconsistent view evidence") from exc
