"""Edition 5 object inspections. Pure draft proposals, never stored automatically.

Call assess(feature_id, cues) once per entity, region, side, state and basis.
Use a separate Phase 3 qualifier for each named proposition (e.g. a form or
transformation). For toes pass side='left' or 'right' to observations.record,
never pool both sides. When orientation is unknown retain image-relative
evidence separately and defer the wearer-side question. Match revisions, claims, prior readings,
authorship, event and participant identifiers belong to the recording caller.

Visibility is feature-specific. Supply 'clear' or 'partial' with inspected
cues. An empty packet means unexamined. For an unusable view supply just
visibility and optional limitation. Use question(feature_id) to inspect the
cue vocabulary and examples() for synthetic packets. For a source mapping
use basis='claim', visibility='clear' for a legible statement, and submit
the claim revision separately. No view, match or source is created here.
"""

from copy import deepcopy

from . import attributes, bags, footwear, forms, inspection, objects
from .core import VISIBILITY, apply
from .inspection import compare_sides, object_map, review_checks
from .objects import garment_structure

_CHECKS = {**footwear.CHECKS, **bags.CHECKS, **forms.CHECKS, **objects.CHECKS,
           **attributes.CHECKS, **inspection.CHECKS}
FEATURES = {key: check.definition for key, check in _CHECKS.items()}


def _check(feature_id):
    if not isinstance(feature_id, str) or feature_id not in _CHECKS:
        raise ValueError("Unknown garment inspection")
    return _CHECKS[feature_id]


def assess(feature_id, cues):
    """Return only D38 answer fields suitable for observations.record."""
    return apply(_check(feature_id), cues)


def question(feature_id):
    """Return the question, accepted input fields and any named cue combinations."""
    check = _check(feature_id)
    fields = {"visibility": list(VISIBILITY), "basis": list(check.definition["bases"])}
    for key, spec in check.fields.items():
        if spec is bool or spec is str:
            fields[key] = "boolean" if spec is bool else "text"
        elif isinstance(spec, list):
            fields[key] = {"distinct_entries": list(spec)}
        else:
            fields[key] = list(spec)
    guide = dict(definition=deepcopy(check.definition), fields=fields,
                 detail="Seek full context and a matched detail of this region. Track repeated captures.",
                 exceptions={"unexamined": "Use an empty packet.",
                             "unusable": "State visibility and optionally supply limitation text.",
                             "conflicting": "Supply alignment_checked=true and distinct readings.",
                             "inapplicable": "Supply only inapplicable with an established reason."})
    if feature_id in ("form_presence", "garments_identity"):
        guide["forms"] = {k: dict(path=list(path), observed=list(cues), reference_only=k in forms.REFERENCES)
                          for k, (path, cues) in forms.FORMS.items()}
    if feature_id in attributes.ROUTES:
        guide["targets"] = {k: list(v) for k, v in attributes.ROUTES[feature_id].items()}
    if feature_id in ("garments_transformation", "garments_reported_transformation"):
        source = objects.OPERATIONS if "visual" in fields["basis"] else objects.CLAIM_OPERATIONS
        guide["operations"] = {k: v.split() for k, v in source.items()}
        guide["reference_fields"] = list(objects.REFERENCE)
    return guide


def examples():
    """Small synthetic packets. Use a fresh scope for each independent case."""
    return [dict(feature_id=key, cues=cues, expected_status=status) for key, cues, status in (
        ("toe_exposure", dict(visibility="clear", front="peep", edge_traced=True,
                              at_edge="hosiery"), "present"),
        ("toe_exposure", dict(visibility="clear", mark="split_label"), "indeterminate"),
        ("toe_exposure", dict(visibility="clear", front="closed", edge_traced=True,
                              enclosure_inspected=True, compartments="big_toe",
                              boundaries_traced=True), "absent"),
        ("toe_division", dict(visibility="clear", compartments="big_toe",
                              boundaries_traced=True), "present"),
        ("bag_support", dict(visibility="clear", route="to_shoulder", anchors_traced=True,
                             load="taut_suspension", placement="underarm", body_located=True), "present"),
        ("bag_support", dict(visibility="clear", placement="underarm", body_located=True), "indeterminate"),
        ("form_presence", dict(visibility="clear", form="skirt",
                               observed=["one_lower_opening", "skirt_body"]), "present"),
    )]
