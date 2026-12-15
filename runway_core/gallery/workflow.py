"""Validate once, retain traceable inputs and run all six offline analyses."""

from ..observations.storage import dump
from ..visual.adapters import digest, parse
from .inputs import normalize, normalize_plan
from .overview import overview


def _run(raw, plan, provenance):
    # Import here so each independent producer can be used or tested on its own.
    from . import discovery, evaluation, families, relationships, reliability, structure

    data, evidence = normalize(raw)
    request = normalize_plan(plan, data)
    before = digest([data, request])
    outputs = {}
    for name, module in (("families", families), ("relationships", relationships),
                         ("structure", structure), ("reliability", reliability),
                         ("discovery", discovery), ("evaluation", evaluation)):
        result = module.analyze(data, request)
        if digest([data, request]) != before:
            raise ValueError("Analysis mutated its inputs: " + name)
        if not isinstance(result, dict) or not result:
            raise ValueError("Empty analysis: " + name)
        outputs[name] = result
    draft = dict(
        version="gallery-draft-v1", status="private_unreviewed_development",
        unit="foreground published gallery position",
        limitations=["No line eligibility or runway order inferred.",
                     "Exposed observations. No independent validation or rights clearance.",
                     "Exploratory candidates. Persistence and adoption are untested."],
        features=data["features"], definitions=raw.get("definitions"),
        provenance=provenance, evidence=evidence, plan=request,
        input_sha256=data["input_sha256"], plan_sha256=digest(plan),
        overview=overview(data, request, outputs), results=outputs)
    # Canonical JSON is the on-disk replay contract, including numeric types.
    return parse(dump(draft))


def analyze(raw, plan):
    """Analyze an in-memory version 1 packet of operator-supplied observations."""
    return _run(raw, plan, {"format": "gallery-v1", "media": "supplied references only"})


def verified(current, draft):
    if dump(current) != dump(draft):
        raise ValueError("Draft differs from the current input, plan or analysis")
    return dict(status="reproduced", draft_sha256=digest(current),
                scope="Consistency only. No review, validation or approval.")


def recheck(raw, plan, draft):
    """Recalculate and compare the full stored draft, not just a reported total."""
    return verified(analyze(raw, plan), draft)
