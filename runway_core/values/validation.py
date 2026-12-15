"""Contradictions detectable in a single stored reading or its supplied cues."""

from typing import Mapping, Optional

from .catalog import feature_spec
from .formats import identity_path, parse_labels, parse_quantity


def _selector(feature, spec, qualifier, status, value, cues):
    from ..observations.storage import text

    role = spec.qualifier_role
    if role in ("form", "target", "operation"):
        selected = cues.get(role)
        if selected is not None:
            text(selected)
        # A styling operation may also be qualified by its reference.
        named = qualifier and (feature != "styling_operation" or qualifier in spec.terms)
        if named and selected is not None and qualifier != selected:
            raise ValueError(f"{feature} qualifier contradicts the selected {role}")
        if value is not None and ((named and qualifier != value)
                                  or (selected is not None and selected != value)):
            raise ValueError(f"{feature} value contradicts the selected {role}")
        if role == "target" and spec.domain == "surfaces" and status in ("present", "absent"):
            if cues.get("reported") and cues["reported"] != (value or selected or qualifier):
                raise ValueError("Reported value contradicts the selected target")
        if role != "form" and spec.terms:
            for term in (value, selected):
                if term is not None and term not in spec.terms:
                    raise ValueError(f"Unknown {role} for {feature}")
    elif feature == "styling_color_match":
        depth = {"broad family": "family", "named color": "named"}.get(qualifier, qualifier)
        if depth in ("family", "named") and (cues.get("depth", depth) != depth
                or (value is not None and value != depth + " match")):
            raise ValueError("Color comparison differs in classification depth")
    elif feature == "styling_contrast" and qualifier + " contrast" in spec.terms:
        if (cues.get("attribute", qualifier) != qualifier
                or (value is not None and value != qualifier + " contrast")):
            raise ValueError("Contrast compares a different attribute")
    elif feature == "styling_asymmetry" and qualifier:
        if cues.get("attribute", qualifier) != qualifier or (value and value != "unequal " + qualifier):
            raise ValueError("Asymmetry compares a different attribute")
    elif feature == "garments_bag_dimension" and qualifier:
        from ..garments import question
        if qualifier in question(feature)["fields"]["dimension"]:
            if cues.get("dimension", qualifier) != qualifier or (value and not value.startswith(qualifier + " ")):
                raise ValueError("Different dimension from the qualified question")


def validate_answer(feature_id: str, qualifier: str, status: str, value: Optional[str],
                    *, cues: Optional[Mapping] = None) -> None:
    """Check one D38 answer. Evidence sufficiency stays with the recording caller.

    A missing variant does not undo a supported starter proposition. No cue
    field acquires selector semantics simply because another domain uses it.
    """
    from ..observations.readings import STATUSES
    from ..observations.storage import text

    text(feature_id, status)
    if qualifier != "":
        text(qualifier)
    if status not in STATUSES or (status != "present" and value is not None):
        raise ValueError("Only a D38 present reading can carry a value")
    if value is not None:
        text(value)
    if cues is not None and not isinstance(cues, Mapping):
        raise ValueError("Supply a cue mapping")
    cues = {} if cues is None else cues
    spec = feature_spec(feature_id)
    if spec.kind == "unknown":
        return
    if "basis" in cues and cues["basis"] not in spec.bases:
        raise ValueError("Incompatible evidence basis for this question")
    _selector(feature_id, spec, qualifier, status, value, cues)
    if value is None:
        return
    if value.casefold() in {"unknown", "unresolved", "indeterminate", "not_observable",
                            "not_examined", "not_applicable", "conflicting", "absent"}:
        raise ValueError("A D38 gap or absence is not a present description")
    if spec.kind == "numeric":
        quantity = parse_quantity(feature_id, value)
        if (cues.get("dimension", quantity.dimension) != quantity.dimension
                or cues.get("units", quantity.unit) != quantity.unit
                or cues.get("unit", quantity.unit) != quantity.unit):
            raise ValueError("Different dimension or units from the supplied cues")
        if "stated_measure" in cues:
            text(cues["stated_measure"])
            if value != f'{quantity.dimension} {cues["stated_measure"]} {quantity.unit}':
                raise ValueError("Preserve the stated measure")
    elif spec.multiple and feature_id != "attachment":
        parse_labels(feature_id, value)
    elif feature_id == "bag_support" and value not in spec.terms:
        raise ValueError("Only shoulder load or shared shoulder load supports bag_support")
    elif feature_id == "garments_bag_placement":
        if value not in spec.terms or cues.get("placement", value) != value:
            raise ValueError("Expected a bag position, separate from load and mechanism")
    elif feature_id == "garments_identity" and " > " in value:
        identity_path(value)
