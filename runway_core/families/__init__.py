"""D151, D169–174. Read-only analysis of a current collection.build dataset.

    result = analyze(dataset, {"kind": "families", "memberships": ["front"]})

Membership aliases select family_membership measurements. Compare profiles
on the same bindings, unit and eligibility assignment. Freeze direct target
questions for the optional cue screens and analytical design groupings.
All identifiers below are question aliases, except named plans, nodes,
links, paths and target IDs. Optional family request fields include::

    "definitions": {"front": {"defining": {"fork": "present", "seam": "absent"},
        "common": ["button"], "variation": "trim", "competitor": "simple V",
        "alignment": "same wearer side, level, posture and frontal projection"}},
    "groupings": {"one": {"base": ["blue", "tan"]}, "split": {"left": [], "right": []}},
    "trait": "pocket"

Add every base and variant question to memberships. Freeze membership
rosters with level="base_design" or level="variant" for those roles.
Plans supply the parent links as analytical hypotheses. Measurement detail
does not carry the observation registry's parent edges. Each group needs
its own membership decisions. Use a separate directly measured trait.
Cue and trait joins require the same participant, region, side and state.
Each profile's screen is provisional and distinct from its measured decision.
Each design supplies one D44 status for any and all eligible variants.
Unknown variant assignments block exhaustive conclusions. A plan with no
executions declared supplies no variant evidence. Counts are conditional on
the named, supported groups. Pair diagnostics do not validate the decisions.
The returned profiles use measured unit IDs. The evidence section links
each unit's slots to the selected scenario, exclusions and reading pins.
Case pointers may overlap across groups and evidence roles.

For directed comparisons supply a target ID per axis at each named node
(null for an unavailable axis). Use one entity in one state per node::

    request = {"kind": "transformations",
        "axes": {"edges": "presentation", "finish": "execution"},
        "nodes": {"A": {"edges": "ea", "finish": "fa"},
                  "B": {"edges": "eb", "finish": "fb"}},
        "links": {"ab": {"reference": "A", "target": "B",
                  "selection": "first matched example",
                  "alignment": "same frontal region and pose",
                  "alternative": "light differs"}},
        "paths": {"contrast": ["ab"]}}

Axes label the analytical dimension (also component, composition or motion).
Use direct, visual target measurements. A link may give a disputed reason
(string) and matched_endpoints (bool, required true for projected distances).
The optional request field substitution names identity and role axis aliases.
Use garments_identity with styling_role, garments_carried_role or
garments_bag_placement. A common position supports a positional comparison
only. Direction and difference are target minus reference. Operations count
changes in the measured descriptions, never prevalence from raw values.
recorded_operations separately lists the adjudicated D16 descriptions
on selected members, including operations unchanged across a link.

For a witnessed change, call with_transitions(db, dataset, [pin]) on a
fresh base dataset. Use dependencies.observation(event, revision,
kind="transformation") for a styling.derive_transformation draft. Specify
transition={"pin": pin, "axis": "edges", "action": "adjustment"} on its
link. The action alias selects a separate styling_action measurement.
Rebuild that optional evidence context at replay. Every transformation stays
a draft. Neither helper writes decisions. Recheck currency before reuse.
"""

from ._evidence import Evidence, snapshot
from ._groups import families as _families
from ._paths import transformations as _transformations, with_transitions

__all__ = ["analyze", "with_transitions"]


def analyze(dataset, request):
    """Return one deterministic JSON result for the declared comparisons."""
    request = snapshot(request)
    if not isinstance(request, dict) or request.get("kind") not in ("families", "transformations"):
        raise ValueError("Choose families or transformations")
    try:
        ev = Evidence(dataset)
        run = _families if request["kind"] == "families" else _transformations
        return ev.finish(request, run(ev, request))
    except (TypeError, KeyError, IndexError, AttributeError) as exc:
        raise ValueError("Invalid measurement or comparison request: " + str(exc)) from exc
