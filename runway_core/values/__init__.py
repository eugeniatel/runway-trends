"""Pure Edition 5 answer interpretation. No DB, scoring or review actions.

Use value_kind(id) and validate_answer(id, qualifier, status, value, cues=...)
at recording boundaries. Use interpret_answer with the same four fields
and optional observation context, or interpret(obs.detail(...)). Compare
two Answers or decoded observation mappings with compare_answers(a, b).
Compare only original quantities, never inferred physical dimensions.
"""

from .catalog import Feature, Kind, coverage, feature_spec, value_kind
from .comparison import Comparison, compare_answers
from .formats import Quantity, identity_path, parse_labels, parse_quantity
from .interpretation import Answer, interpret, interpret_answer
from .validation import validate_answer

__all__ = ["Feature", "Kind", "coverage", "feature_spec", "value_kind", "validate_answer",
           "Answer", "Quantity", "interpret", "interpret_answer", "identity_path",
           "parse_labels", "parse_quantity", "Comparison", "compare_answers"]
