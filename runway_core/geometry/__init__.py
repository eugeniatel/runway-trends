"""Edition 5 D47–D62 and D69–D78, offline geometry and construction drafts.

Use criteria(feature_id) for the admissible sign combinations and examples()
for the assess() wire format. Signs are local supplied judgments. Supply
view, region, side, state, participants, basis and exact revisions at
observations.record. Read the written chapters for exclusions at each scope.

measure(kind, scope, marks, alternatives=...) produces a measurement payload
for observations.derive on valid input. derive_measurement() checks scoped
draft pins before storing that calculation. Use profile() for visible interval
unions, fold_progression() for crest spacing, track() for local displacement,
and reconfiguration() for a proposed change across separate state readings.
See tests/test_phase4c_*.py for complete synthetic input formats. All
geometry is projected unless measured circumferences are supplied to ease().
"""

from .assessment import FEATURES, assess, criteria, examples
from .measurements import ease, measure
from .motion import reconfiguration, track
from .persistence import derive_measurement
from .profile import fold_progression, profile
from .review import check_identifications, compare_readings, count_positions

__all__ = ["FEATURES", "assess", "criteria", "examples", "measure", "ease", "profile",
           "fold_progression", "track", "reconfiguration", "count_positions", "compare_readings",
           "derive_measurement", "check_identifications"]
