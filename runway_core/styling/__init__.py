"""Scoped, draft styling assessments on supplied observations.

Call visual.install_rules(db, ["styling"]) on a migrated work connection.
Check incompatible heads and retain revisions. Inspect question(feature_id)
and examples() for the cue format. Use assess() for obs.record kwargs with
the exact evidence, rule revision, entity, state and side. For capability,
use basis="claim" with an exact entity claim instead of visual evidence.

Register each pair once via add_pair(), then reuse the relationship ID.
Use qualifier for the projection, attribute, reference or color depth, and
family_id for family_membership. For asymmetry use both wearer sides and
store participants left then right. For sleeve readings use one side at a
time. Check the manually supplied roster with pair_opportunities(). Its
answers are proposals, not adjudications. Test existing revision pins via
configuration() and derive_transformation(). No discovery or acceptance.
"""

from .assessments import assess, question
from .definitions import FEATURES
from .measurements import exposure, layer_coverage
from .pairs import add_pair, configuration, pair_opportunities
from .transformations import derive_transformation


def examples():
    """Synthetic inputs only. Each call allocates fresh cues."""
    return [
        dict(feature_id="layering", expected_status="present",
             cues=dict(visibility="clear", boundaries_traced=True, order="first_outside", order_cue="return")),
        dict(feature_id="layering", expected_status="indeterminate",
             cues=dict(visibility="clear", boundaries_traced=True, projection_only=True)),
        dict(feature_id="interaction", expected_status="present",
             cues=dict(visibility="clear", same_projection=True, targets_matched=True, edge="first_interrupts")),
        dict(feature_id="styling_bag_projection", expected_status="present",
             cues=dict(visibility="clear", first=130, second=110, unit="px", error=3, reference_span=80,
                       endpoints_traced=True, aligned=True)),
        dict(feature_id="styling_role", expected_status="indeterminate",
             cues=dict(visibility="clear", reference="sleeve", conventional_role="arm covering", resemblance="cuff",
                       observed_role="waist tie", use_cue="knot at waist")),
        dict(feature_id="styling_motion", expected_status="present",
             cues=dict(visibility="clear", continuous=True, camera_controlled=True, pose_controlled=True, tracked=True,
                       unit="px", axis="lateral", samples=[
                           dict(ms=200, first=100, second=80, error=2),
                           dict(ms=400, first=112, second=81, error=3)])),
    ]
