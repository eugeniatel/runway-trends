"""Edition 5 beauty proposals. Standard-library only, no media access.

Use FEATURES, assess(feature_id, cues), examples() with the Phase 4 runner.
TESTS lists literal diagnostic cues for one localized visual question. Use
Unit and sweep for D40 roster checks on synthetic matched views, including
unproposed opportunities. Use attributed_cues with a current Phase 3 source
claim and a separate manually checked proposition and date. The caller must
pin the same revision and target on the claim path.

All computed values are conditional on supplied landmarks, masks, scope and
cue judgments. They authorize neither automatic acceptance nor evaluation.
"""

from .assessment import assess, examples
from .measure import contribution, lip_contrast_cues, local_contrast, oklab, placement, relative_motion
from .rules import FEATURES, TESTS
from .sweep import METHOD, Unit, attributed_cues, regional_roster, sweep
from .coverage import (audit_snapshot, compare_sources, configuration, coverage,
                       family_candidate, nail_configuration)
from .relationships import pairing_frame, walk_overlap
