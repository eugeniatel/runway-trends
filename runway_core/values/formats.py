"""The domain answer formats. Keep free text opaque outside these features."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import re
from typing import FrozenSet, Optional, Tuple

from .catalog import feature_spec


@dataclass(frozen=True)
class Quantity:
    amount: Decimal
    unit: str
    dimension: str
    reference_spans: Optional[Decimal] = None


_NUMBER = r"[+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
# Keep the unit as stated, including compound names and cubic notation.
# A second quantity or a parenthetical annotation cannot become part of it.
_UNIT = r"""(?:[^\W\d_]+(?:[. _/-][^\W\d_]+)*\.?(?:³|3)?|['"′″])"""
_BAG = re.compile(rf"(width|height|depth|handle drop|strap length|capacity) ({_NUMBER}) ({_UNIT})")
_PROJECTED = re.compile(rf"({_NUMBER}) ({_UNIT}) (below|outward)(?: \(({_NUMBER}) reference spans\))?")
_DIRECTIONS = {"styling_extension": "below", "styling_bag_projection": "outward"}


def _amount(number):
    try:
        amount = Decimal(number)
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal amount") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Expected a positive finite amount")
    return amount


def parse_quantity(feature_id: str, value: str) -> Quantity:
    """Parse only an entire dimension or directed extension in its original units."""
    if not isinstance(value, str):
        raise ValueError("Expected measurement text")
    if feature_id == "garments_bag_dimension":
        match = _BAG.fullmatch(value)
        if match:
            dimension, number, unit = match.groups()
            return Quantity(_amount(number), unit, dimension)
    elif feature_id in _DIRECTIONS:
        match = _PROJECTED.fullmatch(value)
        if match and match[3] == _DIRECTIONS[feature_id]:
            number, unit, direction, ratio = match.groups()
            return Quantity(_amount(number), unit, direction, _amount(ratio) if ratio else None)
    raise ValueError(f"Expected the complete supported measurement with units for {feature_id}")


def parse_labels(feature_id: str, value: str) -> FrozenSet[str]:
    """Only the declared multi-answer questions produce unordered sets."""
    spec = feature_spec(feature_id)
    if not spec.multiple or not isinstance(value, str):
        raise ValueError("Expected a multi-label feature and textual value")
    if value.startswith("["):
        labels = json.loads(value)
    else:
        labels = [label.strip() for label in value.split(",")]
    if (not isinstance(labels, list) or not labels or any(
            not isinstance(label, str) or label not in spec.terms for label in labels)):
        raise ValueError(f"Unrecognized label for {feature_id}")
    result = frozenset(labels)
    if len(result) != len(labels):
        raise ValueError("Repeated label")
    if spec.domain == "geometry" and len(result) > 1:
        # Only apply conflicts established by the geometry rules. A shared
        # parent or overlapping form does not itself imply exclusion.
        from ..geometry.assessment import _INCOMPATIBLE, criteria
        routes = criteria(feature_id)["positive"]
        implied = {sign for term in result for sign in routes.get(term, ())}
        if any(implied.issuperset(pair) for pair in _INCOMPATIBLE.get(feature_id, ())):
            raise ValueError("Incompatible geometry descriptions at one scope")
    return result


def identity_path(value: str) -> Tuple[str, ...]:
    """D39. Resolve full paths and unambiguous terms only in the identity table."""
    from ..garments.forms import FORMS, REFERENCES

    if not isinstance(value, str):
        raise ValueError("Expected an identity term or path")
    terms = tuple(value.split(" > "))
    leaf = terms[-1]
    if leaf not in FORMS or leaf in REFERENCES:
        raise ValueError("Unmapped primary identity or reference-only form")
    path = FORMS[leaf][0]
    if len(terms) > 1 and path != terms:
        raise ValueError("Identity path contradicts the recorded form hierarchy")
    return path
