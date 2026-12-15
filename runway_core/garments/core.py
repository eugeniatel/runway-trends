"""Shared D37–D38 gates. A check addresses one proposition at a time."""

from dataclasses import dataclass
from typing import Callable

from ..observations.definitions import DEFINITIONS
from ..observations.storage import text


@dataclass(frozen=True)
class Check:
    definition: dict
    fields: dict
    evaluate: Callable


ITEM = ("physical_item", "visible_form", "component")
PART = ITEM + ("region", "layer")
SHOE = "One footwear side in the specified state"
BAG = "One bag appearance in the specified state"


def definition(name, parent, question, decisions, unit, required, alternative, fallback,
               *, variants=(), entities=ITEM, bases=("visual",), negative=None, supporting=(),
               exclusions=(), combinations=(), denominator=None):
    """Build Phase 3 metadata for additional questions only."""
    return dict(
        preferred=name, parent=parent, question=question, aliases=[],
        decisions=list(dict.fromkeys(decisions.split() + ["D37", "D38", "D44"])),
        variants=list(variants), entities=list(entities), bases=list(bases),
        required_evidence=required, supporting=list(supporting),
        negative_evidence=negative or "Descriptive question. Withhold the value if unresolved.",
        alternatives=list(alternative), exclusions=list(exclusions),
        combinations=list(combinations), fallback=fallback, unit=unit,
        denominator=denominator or f"All eligible units ({unit.lower()}), including unresolved cases.",
        validation=f"Check omissions, alternatives and specificity independently for {name.lower()}."
    )


def present(value, reason, **limits):
    text(value, reason)
    return dict(status="present", value=value, reason=reason, **limits)


def absent(coverage, reason):
    text(coverage, reason)
    return dict(status="absent", negative_coverage=coverage, reason=reason)


def uncertain(rule, missing=None, reason=None, alternatives=None):
    return dict(status="indeterminate", alternatives=list(alternatives or rule["alternatives"]),
                missing=missing or rule["required_evidence"], reason=reason or rule["fallback"])


def strings(values, field):
    if not isinstance(values, list):
        raise ValueError(f"Expected a list for {field}")
    text(*values)
    if len(set(values)) != len(values):
        raise ValueError(f"Repeated {field}")
    return values


def validate_fields(cues, fields):
    """Validate all supplied fields, including cues on a partial view."""
    for key, value in cues.items():
        if key not in fields:
            raise ValueError(f"Unknown cue {key!r}")
        spec = fields[key]
        if spec is bool:
            if type(value) is not bool:
                raise ValueError(f"Expected a boolean for {key}")
        elif spec is str:
            text(value)
        elif spec is list:
            strings(value, key)
        elif isinstance(spec, list):
            if not set(strings(value, key)) <= set(spec):
                raise ValueError(f"Unknown entry in {key}")
        else:
            text(value)
            if value not in spec:
                raise ValueError(f"Unknown {key}: {value}")


UNUSABLE = ("occluded", "out_of_frame", "insufficient_resolution", "motion_obscured",
            "lighting_obscured", "unavailable")
VISIBILITY = ("clear", "partial", "unexamined", "conflicting") + UNUSABLE


def apply(check, cues):
    """A partial cue cannot resolve a proposition that needs a clear view.

    Visibility applies to the diagnostic cue, not to the full item. Conflict
    requires an explicit scope/alignment check. Phase 3 checks the actual
    support and challenge pins when recording the draft.
    """
    if not isinstance(cues, dict):
        raise ValueError("Expected a cue dictionary")
    rule = check.definition
    data = dict(cues)
    basis = data.pop("basis", rule["bases"][0])
    if basis not in rule["bases"]:
        raise ValueError("Unsupported evidence basis")
    if "inapplicable" in data:
        text(data["inapplicable"])
        if len(data) != 1:
            raise ValueError("Give only the established reason for inapplicability")
        return dict(status="not_applicable", reason=data["inapplicable"])
    visibility = data.pop("visibility", None if data else "unexamined")
    if visibility not in VISIBILITY:
        raise ValueError("State visibility for the scoped cue")
    if visibility == "unexamined":
        if data:
            raise ValueError("An unexamined proposition cannot include observations")
        return dict(status="not_examined", reason="No completed inspection of this proposition.")
    if visibility == "conflicting":
        if set(data) != {"alignment_checked", "readings"} or data["alignment_checked"] is not True:
            raise ValueError("Check alignment, side and state before declaring conflict")
        readings = strings(data["readings"], "readings")
        if len(readings) < 2:
            raise ValueError("Keep the disagreeing readings")
        return dict(status="conflicting", reason="Aligned readings disagree at the same scope.",
                    alternatives=list(readings))
    if visibility in UNUSABLE:
        if set(data) - {"limitation"}:
            raise ValueError("Supply only the limitation for an unusable cue")
        limitation = data.get("limitation", rule["required_evidence"])
        text(limitation)
        return dict(status="not_observable", missing=limitation,
                    reason="Evidence " + visibility.replace("_", " ") + ".")
    validate_fields(data, check.fields)
    result = check.evaluate(rule, data, basis)
    if visibility == "partial" and result["status"] in ("present", "absent"):
        return uncertain(rule, reason="Only part of the diagnostic evidence is available.")
    return result


def starter(key, fields, evaluate):
    return Check(DEFINITIONS[key], fields, evaluate)
