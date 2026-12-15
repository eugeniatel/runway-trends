"""Phase 4D, Edition 5. Offline draft cues and projected surface measurements.

Use FEATURES with the Phase 3 registry and assess(feature_id, cues) for
observation kwargs. examples() shows synthetic visual cues. TESTS gives
the joint visual conditions. record_attribution binds exact source pins.
Keep applications as localized Phase 3 regions under their supported owner.
For measurements, preserve the scoped inputs and calculation in obs.derive
with the exact observation revisions. A proposal never constitutes review.

All array functions take fabricated, already aligned rows of pixels or masks.
Source matching, mask tracing, scope selection, diagnostic cue judgments,
naming and independent evaluation are external to this package.
"""

from ._common import diversity
from .area import (aggregate_coverage, coverage, coverage_scenarios, mask_audit,
                   material_coverage, pattern_coverage)
from .color import boundary_bands, chroma_change, contrast, hue_distance, oklab, sample_region
from .materials import composition, motion, operations, record_attribution
from .rules import FEATURES, TESTS, assess, examples
from .palette import clusters, compare_palettes, nested_palettes
from .motifs import compare_design, design_bounds, geometry, instances, landmark_residuals, repeat
from .collection import audit, change_bounds, design_inventory, pattern_prevalence, prevalence, sequence
