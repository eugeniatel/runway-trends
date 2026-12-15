"""Interpret answers to one question, retaining D38 status and D39 specificity."""

from dataclasses import dataclass, replace
from typing import FrozenSet, Mapping, Optional, Sequence, Tuple

from .catalog import Kind, _shipped_definition, feature_spec
from .formats import Quantity, identity_path, parse_labels, parse_quantity
from .validation import validate_answer


@dataclass(frozen=True)
class Answer:
    feature_id: str
    kind: Kind
    qualifier: str
    qualifier_role: str
    status: str
    value: Optional[str]
    basis: Optional[str]
    alternatives: Tuple[str, ...]
    uncertainty: Optional[str]
    missing: Optional[str]
    participants: Tuple[str, ...]
    reference: Optional[str]
    family_id: Optional[str]
    rule_revision: Optional[int]
    path: Tuple[str, ...] = ()
    labels: FrozenSet[str] = frozenset()
    quantity: Optional[Quantity] = None
    partial: bool = False
    unsupported: str = ""
    scope: Tuple[Tuple[str, Optional[str]], ...] = ()

    @property
    def depth(self) -> Optional[int]:
        """Number of established levels in the recorded identity hierarchy."""
        return len(self.path) or None

    @property
    def present(self) -> Optional[bool]:
        """None preserves all four unresolved states and inapplicability."""
        return {"present": True, "absent": False}.get(self.status)


# Descriptions with positive evidence but no exact endpoint, extent or subtype.
_BROAD = {"toe_exposure": "Toe opening", "bag_support": "Shoulder support",
          "styling_fastening": "engaged, extent unresolved"}


def interpret_answer(feature_id: str, qualifier: str, status: str, value: Optional[str] = None, *,
                     basis: Optional[str] = None, alternatives: Sequence[str] = (),
                     uncertainty: Optional[str] = None, missing: Optional[str] = None,
                     participants: Sequence[str] = (), reference: Optional[str] = None,
                     family_id: Optional[str] = None, rule_revision: Optional[int] = None) -> Answer:
    """Interpret one answer at its supported level, without promoting alternatives.

    Omitted basis stays unspecified. Participant IDs are in predicate order.
    A reference is an explicit identifier or term, never extracted from prose.
    Use interpret(row) for a decoded observation including its question scope.
    """
    from ..observations.storage import text, token

    validate_answer(feature_id, qualifier, status, value)
    if not all(isinstance(group, (list, tuple)) for group in (alternatives, participants)):
        raise ValueError("Supply sequences of named alternatives and participants")
    text(*alternatives, *participants)
    for field in (basis, uncertainty, missing, reference, family_id):
        if field is not None:
            text(field)
    if rule_revision is not None:
        token(rule_revision)
    if participants and (len(participants) < 2 or len(set(participants)) != len(participants)):
        raise ValueError("Use distinct participants in predicate order")
    spec = feature_spec(feature_id)
    answer = Answer(feature_id, spec.kind, qualifier, spec.qualifier_role, status, value,
                    basis, tuple(alternatives), uncertainty, missing, tuple(participants),
                    reference, family_id, rule_revision, unsupported=spec.unsupported)
    if basis and spec.bases and basis not in spec.bases:
        return replace(answer, unsupported="Incompatible evidence basis")
    if not answer.present or spec.unsupported:
        return answer
    if value is None:
        return replace(answer, partial=spec.kind != "binary" or (feature_id == "form_presence" and not qualifier))
    answer = replace(answer, partial=bool(missing or alternatives or _BROAD.get(feature_id) == value))
    if spec.kind == "numeric":
        return replace(answer, quantity=parse_quantity(feature_id, value))
    if feature_id == "garments_identity":
        try:
            return replace(answer, path=identity_path(value))
        except ValueError as exc:
            return replace(answer, unsupported=str(exc))
    if spec.multiple:
        try:
            return replace(answer, labels=parse_labels(feature_id, value))
        except ValueError as exc:  # Preserve unrecognized starter attachment text.
            return replace(answer, unsupported=str(exc))
    if feature_id == "garments_shaft_extent" and value.startswith("at least "):
        if value.removeprefix("at least ") not in spec.terms:
            return replace(answer, unsupported="Unknown shaft landmark")
        return replace(answer, partial=True)
    if spec.terms and value not in spec.terms and value != _BROAD.get(feature_id):
        return replace(answer, unsupported="Unmapped answer term")
    return answer


def interpret(row: Mapping) -> Answer:
    """Read a decoded observation, e.g. obs.detail. No DB access or revision lookup.

    The recording caller owns evidence, eligibility, review and freshness.
    A known stale observation or a locally revised rule cannot supply a match.
    """
    from ..observations.definitions import EDITION

    if not isinstance(row, Mapping) or row.get("kind", "observation") != "observation":
        raise ValueError("Expected an observation, not a derived result")
    if not {"feature_id", "status"} <= row.keys():
        raise ValueError("Missing feature or D38 status")
    feature = row["feature_id"]
    members = row.get("participants", ())
    if not isinstance(members, (tuple, list)):
        raise ValueError("Expected participants in predicate order")
    participants = [p.get("entity_id") if isinstance(p, Mapping) else p for p in members]
    rule = row.get("rule")
    if rule is not None and (
            not isinstance(rule, Mapping) or rule.get("previous") is not None
            or rule.get("methodology") != EDITION or rule.get("definition") != _shipped_definition(feature)
            or rule.get("feature_id") != feature or rule.get("rule_revision") != row.get("rule_revision")):
        # Never apply a shipped vocabulary to a locally changed question.
        answer = Answer(feature, "unknown", row.get("qualifier", ""), "scope", row["status"],
                        row.get("value"), row.get("basis"), tuple(row.get("alternatives", ())),
                        row.get("uncertainty"), row.get("missing"), tuple(participants), row.get("reference"),
                        row.get("family_id"), row.get("rule_revision"), unsupported="Unreconciled rule revision")
    else:
        fields = ("alternatives", "uncertainty", "missing", "reference", "basis", "family_id", "rule_revision")
        answer = interpret_answer(feature, row.get("qualifier", ""), row["status"], row.get("value"),
                                  participants=participants, **{k: row[k] for k in fields if k in row})
    scope = ("event_id", "appearance_id", "subject_id", "entity_id", "region", "side", "state_id")
    answer = replace(answer, scope=tuple((k, row[k]) for k in scope if k in row))
    if not row.get("current", True):
        return replace(answer, unsupported="Invalidated observation")
    return answer
