"""Check the saved Phase 17 contracts without resolving a source path or running inference."""

import re

from .. import gallery
from ..gallery.inputs import normalize, normalize_plan
from ..observations.storage import dump, text
from ..photo import roster
from ..recognition import checks, evaluation, foreground, garments, geometry, surfaces, workflow
from ..visual.adapters import digest, fields

STATUS = "private_unreviewed_development"


def _same(actual, expected, label):
    # JSON distinguishes true from 1, and 1.0 from a position index.
    if dump(actual) != dump(expected):
        raise ValueError("Inconsistent " + label)


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Invalid SHA-256")
    return value


def _reading(row):
    """Check the projection of the three raw sections through the foreground veto."""
    raw, trace = row["evidence"], row["foreground"]
    merged = dict(tests={}, scores={}, cues={}, regions={})
    for key, module in (("garments", garments), ("geometry", geometry), ("surfaces", surfaces)):
        workflow._validate(raw[key], module.DEFINITIONS)
        for name in merged:
            merged[name].update(raw[key][name])
    veto = foreground.withhold(trace, merged["tests"])
    for key, reason in veto.items():
        merged["tests"][key] = "?" if trace["usable"] else "x"
        merged["scores"][key] = None
        merged["cues"][key] = reason
        merged["regions"].pop(key, None)
    lower = raw["garments"]["lower"]
    if veto.keys() & {"seg_dress", "seg_pants", "seg_skirt"}:
        lower = "uncertain"
    merged.update(withheld=veto, lower=lower)
    _same({k: row[k] for k in merged}, merged, "final readings")


def _evaluation(previous, rows, request):
    """Replay only the mapped prior questions preserved in the exposed trace."""
    saved = previous["evaluation"]
    mapping = saved["mapping"]
    definitions = previous["definitions"]
    if not mapping.keys() <= request["definitions"].keys() or set(mapping.values()) != definitions.keys():
        raise ValueError("Invalid exposed mapping")
    groups = {g["id"]: [] for g in request["galleries"]}
    for entry in saved["rows"]:
        tests, conflicts = {}, []
        for key, question in mapping.items():
            claim = entry["claims"][key]
            tests[question] = claim["prior_raw"]
            if claim["prior"] == "disputed":
                conflicts.append(question)
        groups[entry["gallery"]].append(dict(number=entry["number"], sha256=entry["sha256"],
                                              tests=tests, conflicts=sorted(set(conflicts))))
    ref = dict(version=1, definitions=definitions, features=sorted(definitions),
               galleries=[dict(id=k, rows=v) for k, v in groups.items()])
    replay = evaluation.analyze(rows, ref, mapping)
    # Unmapped historical questions have no saved answers. Never fill them in.
    extra = saved["unmapped_prior"]
    if extra != sorted(set(extra) - definitions.keys()):
        raise ValueError("Invalid unmapped prior questions")
    text(*extra)
    replay["unmapped_prior"] = extra
    _same(saved, replay, "exposed evaluation")
    return digest([mapping, ref, extra, previous["scope"]])


def _retrieval(saved, rows, pairs, packet):
    """Recompute ties, missing scores and rankings from the complete within-gallery pool."""
    notes, scenarios = {}, {}
    sizes = {g["id"]: len(g["rows"]) for g in packet["galleries"]}
    for entry in saved["comparisons"]:
        name, (a, b) = entry["gallery"], entry["positions"]
        cases = notes.setdefault(name, {})
        text(entry["reading"], entry["scope"])
        if (type(a) is not int or type(b) is not int or not 1 <= a < b <= sizes[name]
                or (a, b) in cases):
            raise ValueError("Invalid selected retrieval link")
        cases[a, b] = dict(reading=entry["reading"], scope=entry["scope"])
    for name, result in saved["scenarios"].items():
        groups = scenarios[name] = {}
        for group in result["groups"]:
            groups.setdefault(group["gallery"], []).append(group["positions"])
    normalize_plan({"families": scenarios}, normalize(packet)[0])
    _same(saved, checks.retrieval(rows, pairs, notes, scenarios), "exposed retrieval")
    links = sorted((g, a, b, v["reading"], v["scope"])
                   for g, cases in notes.items() for (a, b), v in cases.items())
    return digest([links, scenarios])


def _previous(previous, rows, pairs, request, packet):
    if previous is None:
        return None
    pins = ("reference_sha256", "config_sha256", "source_sha256")
    fields(previous, set(pins) | {"scope", "definitions", "evaluation", "retrieval"})
    history = {k: _sha(previous[k]) for k in pins}
    history["mapped_inputs_sha256"] = _evaluation(previous, rows, request)
    history["selection_sha256"] = _retrieval(previous["retrieval"], rows, pairs, packet)
    return history


def verify(draft):
    fields(draft, {"version", "status", "model", "request", "answers", "packet", "rows",
                   "similarity", "review", "analysis", "limits", "automatic_sha256", "previous"},
           {"producer"})
    if draft["version"] != "recognition-v1" or draft["status"] != STATUS:
        raise ValueError("Expected a full private recognition-v1 draft")
    automatic = {k: v for k, v in draft.items() if k not in ("previous", "automatic_sha256")}
    if digest(automatic) != draft["automatic_sha256"]:
        raise ValueError("Draft automatic_sha256 mismatch")
    if "producer" in draft:
        producer = draft["producer"]
        fields(producer, {"software_version", "methodology"})
        text(producer["software_version"])
        method = producer["methodology"]
        fields(method, {"edition", "files", "sha256"})
        if method["edition"] != "Edition 5" or type(method["files"]) is not int or method["files"] != 15:
            raise ValueError("Invalid producer methodology")
        _sha(method["sha256"])
    model, request, rows = draft["model"], draft["request"], draft["rows"]
    text(model["source"])
    if "sha256" in model:
        _sha(model["sha256"])
    for key in ("runtime", "settings"):
        if key in model and (not isinstance(model[key], dict) or not model[key]):
            raise ValueError("Invalid model " + key)
    if request["definitions"].keys() != workflow.definitions().keys():
        raise ValueError("Expected all Phase 17 detector questions")
    packet = roster.to_packet(request, draft["answers"])
    _same(draft["packet"], packet, "answer packet")
    identities = [roster.identity(g, r) for g, r in roster.positions(request)]
    _same([roster.identity(r["gallery"], r) for r in rows], identities, "recognition roster")
    for row in rows:
        _reading(row)
    keys = ("gallery", "number", "sha256", "lower", "tests", "regions", "cues")
    answers = dict(reader=draft["version"] + "/" + digest(model),
                   request_sha256=request["request_sha256"],
                   rows=[{k: r[k] for k in keys} for r in rows])
    _same(draft["answers"], answers, "answer roster or reader")
    _same(draft["review"], workflow._review(rows), "review queue")
    _same(draft["similarity"], workflow._pairs(rows), "similarity roster or scores")
    analysis = draft["analysis"]
    gallery.recheck(packet, analysis["plan"], analysis)
    history = _previous(draft["previous"], rows, draft["similarity"]["pairs"], request, packet)
    return history
