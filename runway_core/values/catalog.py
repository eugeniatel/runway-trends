"""Read-only Edition 5 value metadata. No imports through visual or measurement.

The kind describes a supported *answer*, independently of the D38 decision.
A relation can also carry a set or a number. The shape of an answer comes
from the domain's actual output, not from untyped variant examples alone.
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, Tuple

Kind = Literal["binary", "categorical", "ordinal", "numeric", "multilabel",
               "relationship", "transformation", "unknown"]


@dataclass(frozen=True)
class Feature:
    """Terms name comparable labels, excluding open text and partial extents.

    Ordinal terms follow the catalog's order (D04 runs full to none).
    'relationship' flags an actual participant entity even if the answer
    is numeric. Bag support describes a load relation on a bag directly.
    """

    domain: str
    kind: Kind
    qualifier_role: str
    bases: Tuple[str, ...]
    terms: Tuple[str, ...] = ()
    multiple: bool = False
    relationship: bool = False
    unsupported: str = ""


_UNKNOWN = Feature("", "unknown", "scope", (), unsupported="Unmapped feature")
_ORDINAL = {"garments_shoulder_coverage", "garments_hem", "garments_shaft_extent",
            "garments_bag_scale", "styling_fastening"}
_NUMERIC = {"garments_bag_dimension", "styling_extension", "styling_bag_projection"}
_OPERATIONS = {"garments_transformation", "garments_reported_transformation", "styling_operation"}
_ROLES = {
    "form_presence": "form", "garments_identity": "candidate",
    "garments_bag_dimension": "dimension", "interaction": "projection",
    "beauty_overlap": "projection", "styling_color_match": "depth",
    "styling_contrast": "attribute", "styling_asymmetry": "attribute",
    "styling_orientation": "reference", "styling_role": "reference",
}

# In these cases the metadata's illustrative variants and the executed
# descriptions differ. Never split free text on commas.
_STYLING = {
    "styling_cuff_turn": ("turned edge", "rolled"),
    "styling_fastening": ("partly engaged", "fully engaged"),
    "styling_color_match": ("family match", "named match"),
    "styling_contrast": ("lightness contrast", "hue contrast", "surface contrast",
                         "motif contrast", "chroma contrast"),
    "styling_motion": ("recurring relative movement", "temporary displacement with return",
                       "relative displacement in observed interval"),
    "styling_tied": ("knot", "interlaced"),
    "styling_partial_tuck": ("entry and exterior on the same component",),
    "layering": ("first outside second",),
    "interaction": ("first obscures second",),
    "family_membership": ("defining relationships aligned",),
}
_STYLING_FIELDS = {
    "styling_opening": ("shape", "uninterrupted"),
    "styling_edges": ("arrangement", None),
    "styling_orientation": ("direction", "normal"),
    "styling_action": ("action", "passive"),
}


def _domains():
    # Late imports let observation writers call validation without an import
    # cycle through domain packages that themselves use observations.
    from .. import beauty, garments, geometry, styling, surfaces
    return garments, geometry, surfaces, styling, beauty


def _shipped_definition(feature_id):
    return next((m.FEATURES[feature_id] for m in _domains() if feature_id in m.FEATURES), None)


@lru_cache(maxsize=1)
def _catalog():
    from ..garments.attributes import ROUTES
    from ..garments.footwear import OPENINGS
    from ..observations.definitions import DEFINITIONS
    from ..surfaces.rules import CLAIMS

    specs = {}
    domains = _domains()
    garments, geometry, surfaces, styling, beauty = domains
    for module in domains:
        domain = module.__name__.split(".")[-1]
        for key, rule in module.FEATURES.items():
            relationship = rule["entities"] == ["relationship"]
            kind = "relationship" if relationship else "binary"
            role = _ROLES.get(key, "scope")
            terms = tuple(rule["variants"])
            multiple, unsupported = False, ""
            if key in _NUMERIC:
                kind = "numeric"
            elif key in _OPERATIONS:
                kind, role = "transformation", "operation"
            elif key == "garments_attribution" or (module is beauty and key not in beauty.TESTS):
                kind, unsupported = "unknown", "Attributed statement without a controlled value"
            elif module is garments:
                if key in ROUTES:
                    role = "target"
                if key == "garments_bag_other_load":
                    kind, multiple = "multilabel", True
                elif key == "toe_exposure":
                    kind, terms = "categorical", tuple(OPENINGS.values())
                elif key == "bag_support":
                    kind, terms = "relationship", (*terms, rule["preferred"])
                elif key == "garments_independence":
                    kind = "categorical"
                    terms = tuple("Independent " + name for name in garments.question(key)["fields"]["kind"])
                elif key == "form_presence":
                    terms = ()  # named proposition, including legacy descriptions
                elif terms and not relationship:
                    kind = "categorical"
            elif module is geometry:
                terms = tuple(geometry.criteria(key)["positive"])
                multiple = len(terms) > 1
                if multiple and not relationship:
                    kind = "multilabel"
            elif module is surfaces:
                if key in CLAIMS:
                    role, terms = "target", ()
                else:
                    terms = (rule["preferred"],)
            elif module is beauty:
                terms = (beauty.TESTS[key].title,)
            elif module is styling:
                terms = _STYLING.get(key, terms)
                if key in _STYLING_FIELDS:
                    field, negative = _STYLING_FIELDS[key]
                    terms = tuple(t for t in styling.question(key)["fields"][field] if t != negative)
                    kind = "categorical"
                elif key in ("styling_cuff_turn", "styling_role", "styling_capability"):
                    kind = "categorical"
            if key in _ORDINAL:
                kind = "ordinal"
            if key in DEFINITIONS and key not in ("form_presence", "component_material"):
                # Starter terms remain valid in addition to domain output.
                terms = tuple(dict.fromkeys((*terms, *rule["variants"], rule["preferred"], *rule["aliases"])))
            if key in specs:
                raise ValueError(f"Duplicate catalog feature {key}")
            specs[key] = Feature(domain, kind, role, tuple(rule["bases"]), terms,
                                 multiple, relationship, unsupported)
    return specs


def feature_spec(feature_id: str) -> Feature:
    """Return immutable metadata. Unknown IDs never inherit a prefix's rules."""
    return _catalog().get(feature_id, _UNKNOWN)


def value_kind(feature_id: str) -> Kind:
    return feature_spec(feature_id).kind


def coverage():
    """Return fresh per-domain mappings and explicit reasons for unsupported IDs."""
    domains, unsupported = {}, {}
    for key, spec in sorted(_catalog().items()):
        domains.setdefault(spec.domain, {})[key] = spec.kind
        if spec.unsupported:
            unsupported[key] = spec.unsupported
    return dict(domains=domains, unsupported=unsupported)
