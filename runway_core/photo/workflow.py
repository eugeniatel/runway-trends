"""Private photograph intake and isolated handoff to the gallery analyses."""

from collections import Counter
from copy import deepcopy

from .. import gallery
from ..gallery.common import state
from ..gallery.inputs import normalize
from ..observations.storage import dump
from ..visual.adapters import digest, fields
from . import roster


def _aligned(packet, rows, stage):
    expected = [roster.identity(g, r) for g, r in roster.positions(packet)]
    observed = [roster.identity(r["gallery"], r) for r in rows]
    if dump(expected) != dump(observed):
        raise ValueError("Position mismatch in " + stage)


def image_packet(packet, extraction):
    """Give image measurements their own vocabulary and no garment labels."""
    _aligned(packet, extraction["rows"], "extraction")
    result = deepcopy(packet)
    result["definitions"] = dict(extraction["definitions"])
    result["features"] = sorted(result["definitions"])
    for (_, row), measured in zip(roster.positions(result), extraction["rows"]):
        row.update(lower="unexamined", conflicts=[], regions={}, tests=dict(measured["proposals"]))
    normalize(result)
    return result


def scan(folders):
    """Produce an immediately analyzable image-only packet from ordered stills."""
    from . import extraction
    request, paths = roster.prepare(folders)
    blank = roster.to_packet(request)
    return image_packet(blank, extraction.analyze(blank, dict(paths=paths)))


def _enrich(packet, regions):
    """Add supported placements, never change a reading or infer ownership."""
    result = deepcopy(packet)
    for (_, row), located in zip(roster.positions(result), regions["rows"]):
        labels = located["regions"]
        if not isinstance(labels, dict) or any(k in row["conflicts"] for k in labels):
            raise ValueError("Disputed or invalid placement")
        row["regions"] = deepcopy(labels)
    normalize(result)
    return result


def _comparison(packet, other):
    """Compare only re-examined answers, without promoting either reading."""
    _aligned(packet, [roster.identity(g, r) for g, r in roster.positions(other)], "reread")
    changed, checked = [], 0
    for (g, row), (_, second) in zip(roster.positions(packet), roster.positions(other)):
        for feature, code in second["tests"].items():
            prior = row["tests"][feature]
            if "u" in (code, prior):
                continue
            checked += 1
            if code != prior:
                changed.append(dict(roster.identity(g, row), feature=feature, original=prior,
                                    reread=code, opposite={prior, code} == {"0", "1"}))
    return dict(checked=checked, changes=changed, opposite=sum(x["opposite"] for x in changed),
                scope="Exposed consistency check. No adjudication or accuracy estimate.")


def _check_coverage(packet, results, analysis):
    """A second aggregation must point to exactly the same positions as Phase 15."""
    audit = results["quality"]
    _aligned(packet, audit["rows"], "quality")
    for item in audit["coverage"]:
        name = item["gallery"]
        questions = analysis["results"]["reliability"]["questions"]
        for query in item["features"] + item["pairs"]:
            key = "+".join(query["features"])
            source = questions[key]["trace"][name]
            expected = {"1": source["present"], "0": source["absent"], "?": source["unresolved"]}
            if query["still"]["positions"] != expected:
                raise ValueError("Inconsistent quality trace for " + key)


def _coverage(packet, results):
    by_gallery = {}
    for g in packet["galleries"]:
        name = g["id"]
        rows = g["rows"]
        counts = Counter(state(r, f) for r in rows for f in packet["features"])
        image = Counter(code for item in results["extraction"]["rows"] if item["gallery"] == name
                        for code in item["proposals"].values())
        by_gallery[name] = dict(
            photographs=len(rows), image_tests=dict(image), readings=dict(counts),
            disputed=sum(len(r["conflicts"]) for r in rows),
            components=sum(len(item["components"]) for item in results["components"]["rows"]
                           if item["gallery"] == name),
            localized=sum(len(r["regions"]) for r in rows),
            positions_with_locations=sum(bool(r["regions"]) for r in rows),
            alternative_answers=sum(len(item["alternatives"]) for item in results["views"]["rows"]
                                    if item["gallery"] == name))
    return by_gallery


def run(packet, plan, inputs, provenance, reread=None):
    """Use the same verified roster for all six producers. Preserve original answers."""
    from . import components, extraction, matching, quality, regions, views

    baseline = gallery.analyze(packet, plan)
    context = dict(notes={}, metadata={}, locations=None, parts=None, matches=None,
                   views_input=None)
    context.update(inputs)
    context.update(plan=baseline["plan"], baseline=baseline["results"])
    results = {}
    for stage, module in (("extraction", extraction), ("components", components),
                          ("regions", regions), ("views", views),
                          ("matching", matching), ("quality", quality)):
        before = digest([packet, context])
        result = module.analyze(packet, context)
        if digest([packet, context]) != before:
            raise ValueError("Analysis changed its input in " + stage)
        if not isinstance(result, dict) or not result:
            raise ValueError("Empty analysis in " + stage)
        if stage in ("extraction", "components", "regions", "views"):
            _aligned(packet, result["rows"], stage)
        results[stage] = context[stage] = result

    images = image_packet(packet, results["extraction"])
    enriched = _enrich(packet, results["regions"])
    analysis = gallery.analyze(enriched, plan) if enriched != packet else baseline
    # Placement can legitimately change coverage, co-location and family proposals.
    # The still-only position lists, cohort counts and weighting must stay identical.
    if baseline["results"]["reliability"] != analysis["results"]["reliability"]:
        raise ValueError("Region assignments changed the observed gallery counts")
    _check_coverage(packet, results, analysis)
    comparison = _comparison(packet, reread) if reread is not None else None
    return dict(version="photo-draft-v1", status=baseline["status"], unit=baseline["unit"],
                provenance=provenance, original_sha256=digest(packet),
                baseline_sha256=digest(baseline), reread=comparison,
                limitations=baseline["limitations"] + [
                    "Image measurements describe pixels. Clothing answers require separate evidence.",
                    "Alternative views remain separate. No automatic change to an original answer."],
                coverage=_coverage(enriched, results), packet=enriched, image_packet=images,
                results=results, analysis=analysis)


def analyze(request, folders, plan, *, answers=None, views_input=None, reread=None, annotations=None):
    """Reopen a prepared roster with optional visual answers and supplemental views."""
    paths = roster.checked_paths(request, folders)
    packet = roster.to_packet(request, answers)
    if reread is not None and answers is None:
        raise ValueError("Rereading requires a first reading")
    other = roster.to_packet(request, reread) if reread is not None else None
    inputs = dict(paths=paths)
    if views_input is not None:
        fields(views_input, {"request_sha256", "version", "records"})
        if views_input["request_sha256"] != request["request_sha256"]:
            raise ValueError("Supplemental views require the matching request")
        inputs["views_input"] = {k: views_input[k] for k in ("version", "records")}
    if annotations is not None:
        fields(annotations, {"request_sha256"}, {"parts", "locations", "matches"})
        if annotations["request_sha256"] != request["request_sha256"]:
            raise ValueError("Supplemental annotations require the matching request")
        inputs.update({k: v for k, v in annotations.items() if k != "request_sha256"})
    sources = dict(request=request, answers=answers, views_input=views_input, reread=reread,
                   annotations=annotations)
    provenance = dict(format="photo-request-v1", inputs_sha256=digest(sources),
                      plan_sha256=digest(plan), sources=sources)
    return deepcopy(run(packet, plan, inputs, provenance, other))


def overview(draft):
    """Lightweight view of coverage and planned comparisons."""
    result = {k: draft[k] for k in ("version", "status", "unit", "limitations", "coverage", "reread")}
    result["overview"] = draft["analysis"]["overview"]
    result["views"] = draft["results"]["views"]["summary"]
    result["quality"] = draft["results"]["quality"]["counts"]
    matches = draft["results"]["matching"]
    result["matching"] = matches["totals"]
    result["group_checks"] = {
        g["id"]: {name: dict(
            totals=scenario["totals"],
            review=[dict(positions=r["positions"], visual=r["visual_summary"],
                         automated=r["all_links_and_core_pass"])
                    for r in scenario["groups"] if r["visual_summary"] != "configuration"
                    or not r["all_links_and_core_pass"]])
            for name, scenario in g["scenarios"].items()}
        for g in matches["galleries"]}
    result["regional_pairs"] = {
        g["id"]: [dict(features=[r["first"], r["second"]], both=r["cells"]["both"],
                       shared=len(r["regional"]["shared"]),
                       missing=len(r["regional"]["missing_locations"])) for r in g["pairs"]]
        for g in draft["analysis"]["results"]["relationships"]["galleries"]}
    return result
