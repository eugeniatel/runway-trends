"""Edition 5 operational questions for local styling, subordinate to the register."""

from ..observations.definitions import DEFINITIONS
from .operations import TESTS

FEATURES = {key: DEFINITIONS[key] for key in ("layering", "interaction", "family_membership")}
PART = ("physical_item", "component", "visible_form", "layer", "region")
PAIR = ("relationship",)


def _rule(name, title, decisions, entities, unit, question, required, contrary,
          alternative, supporting, alongside, fallback, *, variants=(), aliases=(), basis="visual"):
    FEATURES["styling_" + name] = dict(
        preferred=title, parent="Styling and layering", question=question,
        decisions=["D38", "D44", *("D" + str(n) for n in decisions), "D148", "D150"],
        aliases=list(aliases), variants=list(variants), entities=list(entities), bases=[basis],
        required_evidence=required, negative_evidence="Inspect the complete scope. " + contrary,
        supporting=[supporting], exclusions=[alternative + " alone"], alternatives=[alternative],
        combinations=[alongside], fallback=fallback, unit=unit,
        denominator="All eligible units, including unresolved ones. Unit is " + unit.lower()
        + (" Count inverse pairs once." if entities == PAIR else ""),
        validation="Audit omitted and reversed readings by side, region and state. Compare against "
        + alternative.lower() + " in independent cases.")


_rule("strata", "Apparent layering", [133, 134, 136], PAIR, "One regional stratum pair.",
      "Are two visually distinguishable strata present here?",
      "Trace two distinct surfaces and a layering boundary, reveal or overlap.",
      "Resolve a single uninterrupted surface without a layering cue.",
      "Color division", "Reappearing inner field", "Unresolved physical order",
      "Preserve the visible division without inferring independent items.")

_rule("opening", "Apparent opening", [133, 137, 140], PART, "One candidate opening.",
      "Do visible edges define an apparent opening?",
      "Follow the edges around the apparent exposed field.",
      "Establish a visually continuous field with no apparent gap.",
      "Shading", "Converging edges", "Textile backing",
      "Retain any visible edges without inferring bare skin or unfastening.",
      variants=["V", "Slit", "Gap", "Cutout", "Keyhole", "Open front", "Perforation"])

_rule("direct_skin", "Direct skin exposure", [137], PART, "One bounded patch.",
      "Is skin directly uncovered in this patch?",
      "Trace anatomical continuity and resolve the covering path over the patch.",
      "Establish complete textile coverage or a different substrate throughout.",
      "Skin-like color", "Uninterrupted anatomical texture", "Apparent opening",
      "Separate skin visible through a covering from directly visible skin.")

_rule("scrunching", "Scrunched sleeve", [51, 59, 138], PART, "One relevant sleeve side.",
      "Do stacked folds compress the sleeve along its axis?",
      "Locate stacked folds and axial compression beyond ordinary elbow bending.",
      "Trace the uncompressed sleeve along the entire relevant arm segment.",
      "Elbow crease", "Matched straight arm", "Turned cuff",
      "Record visible folds without assuming an intervention or permanent gathering.")

_rule("cuff_turn", "Turned sleeve edge", [138], PART, "One sleeve edge.",
      "Does the sleeve material return over itself at the edge?",
      "Trace the same material through a return at the terminal edge.",
      "Trace a continuous straight termination with no return.",
      "Applied contrasting cuff", "Successive turns", "Sleeve compression",
      "Keep any edge contrast without claiming a roll.", variants=["Folded back", "Rolled"])

_rule("tuck", "Tucked segment", [139], PAIR, "One segment and receiving boundary.",
      "Does the first segment continue inside the second boundary?",
      "Trace continuous material entering beneath a receiving edge.",
      "Follow the entire relevant free edge outside the receiver.",
      "Tuck-like convergence", "Matched side view", "Blousing",
      "Preserve the visible convergence without assuming a tuck.")

_rule("tuck_like", "Tuck-like convergence", [139], PAIR, "One candidate edge and receiver.",
      "Do folds converge and disappear at the receiving boundary?",
      "Trace a visible convergence into the receiving edge.",
      "Trace the full spread of material past the boundary with no convergence.",
      "Fold ending above the boundary", "Matched side view", "Unresolved continuity",
      "Keep the visible folds without assigning their owner.")

_rule("partial_tuck", "Partial tuck", [139], PAIR, "One component and receiving boundary.",
      "Does the same component have both tucked and exterior portions?",
      "Connect a traced entry to an exterior free edge on the same component.",
      "Establish the entire component boundary inside or entirely outside.",
      "Overlapping pale components", "Matched entry and exit", "Waist emphasis",
      "Keep the local tuck or tuck-like convergence separate from full extent.",
      variants=["Front-focused", "One-sided"])

_rule("asymmetry", "Asymmetric wearing", [138, 139, 141, 147], PAIR,
      "One corresponding left and right pair for the same attribute.",
      "Do corresponding sides have different supported arrangements?",
      "Align wearer sides, equivalent attributes, pose, viewpoint and configuration.",
      "Verify matching treatments across both corresponding sides.",
      "Unequal pose", "Matched side details", "Unresolved cut",
      "Keep the individual sides, including a concealed counterpart.")

_rule("edges", "Front edge arrangement", [140], PART, "One front segment.",
      "How are the fronts arranged in this state?",
      "Trace both front edges at the same level.",
      "A resolved arrangement is a positive description. Exclude an inapplicable interface separately.",
      "Apparent seam", "Edge paths", "Unknown engagement",
      "Keep the visible edge without inferring the fastening state.",
      variants=["Separated", "Meeting", "Crossed", "Overlapping"])

_rule("fastening", "Engaged closure", [74, 140], PART, "One functional closure or closure set.",
      "Is any part of the identified closure engaged?",
      "Verify the mechanism and trace at least one engaged position or joined path.",
      "Trace the complete usable mechanism and all positions disengaged.",
      "Button-like decoration", "Joined teeth near slider", "Separated upper edges",
      "Retain the front geometry without assigning use.",
      variants=["Partly engaged", "Fully engaged", "Engaged extent unresolved"])

_rule("extension", "Projected edge extension", [57, 58, 140, 141, 149], PAIR,
      "One comparable pair of endpoints in a projection.",
      "Does the first endpoint extend below the second?",
      "Locate both endpoints in one aligned coordinate system with increasing downward position.",
      "Resolve both endpoints with the first level with or above the second.",
      "Cropped tip", "Local reference span", "Unresolved garment identities",
      "Preserve visible portions without inferring a concealed endpoint or physical length.")

_rule("framing", "Framed center", [135, 141, 147, 149], PAIR,
      "One framing form and a visible center in a projection.",
      "Do the first participant's edges frame the second?",
      "Locate the visible center between traced boundaries of the surrounding form.",
      "Resolve the entire center and show the relevant boundaries clear of it.",
      "Adjacent color fields", "Corresponding side edges", "Mobile side panels",
      "Keep visible portions without assigning ownership or concealed width.")

_rule("color_match", "Color recurrence", [107, 142, 147], PAIR,
      "One comparable color field pair at a stated classification depth.",
      "Do the two fields share a supported color class?",
      "Match resolved field classifications at one depth under comparable lighting.",
      "Resolve different classifications at the same depth.",
      "Reflection", "Matched diffuse areas", "Different apparent lightness",
      "Keep individual colors and raw differences without inventing a similarity threshold.",
      variants=["Broad family", "Named color"])

_rule("contrast", "Attribute contrast", [107, 142, 147], PAIR,
      "One comparable field pair for a specified attribute.",
      "Do these fields differ on the stated attribute?",
      "Compare supported distinct categories on the same declared scale.",
      "Resolve the same class throughout both fields.",
      "Lighting difference", "Adjacent areas", "Color recurrence",
      "Retain field classifications separately.", variants=["Lightness", "Surface", "Motif", "Hue"])

_rule("bag_projection", "Bag projection beyond clothing", [143], PAIR,
      "One bag and clothing contour at a stated level and side.",
      "Does the bag project beyond the visible clothing boundary?",
      "Trace both outer edges at the same level on a shared outward axis.",
      "Resolve the container entirely within the clothing contour at this level.",
      "Concealed edge", "Visible clothing span", "Underarm placement",
      "Preserve position without inferring support or the hidden clothing outline.")

_rule("contact", "Accessory contact", [135, 144, 213], PAIR,
      "One accessory interface with a component or body region.",
      "Do the participants physically touch here?",
      "Resolve the touching surfaces in depth at the shared interface.",
      "Resolve a gap along the entire possible contact path.",
      "Projected overlap", "Matched oblique view", "Unresolved support",
      "Keep the projected interaction without assigning contact, load or attachment.")

for name, title, positive, negative, alternative in (
    ("wrapped", "Wrapped path", "Follow a path around the target.", "Trace the full path clear of it.", "Crossing"),
    ("tied", "Tied arrangement", "Trace interlacing or a knot.", "Resolve the entire unknotted run.", "Crossing"),
    ("threaded", "Threaded path", "Trace entry and exit through the opening.",
     "Verify bypass of the entire opening.", "Adjacent paths"),
):
    _rule(name, title, [135, 140, 144], PAIR, "One element and target interface.",
          "Is a " + title.lower() + " established at this interface?", positive, negative,
          alternative, "Reverse view", "Free ends", "Keep visible paths and intersections.")

_rule("role", "Alternative styling role", [16, 32, 59, 133, 145], PART,
      "One established component in a named alternative use.",
      "Is an identifiable component being used in a different role?",
      "Identify the original role, trace continuity and show the distinct use in this arrangement.",
      "Verify exclusive conventional use throughout the specified scope.",
      "Purpose-built imitation", "Traced cuff and sleeve root", "Additional design contribution",
      "Preserve the resemblance and arrangement without inferring repurposing.")

_rule("orientation", "Reoriented wearing", [16, 32, 145], PART,
      "One oriented item in its current state.",
      "Are identifiable orientation landmarks reversed as worn?",
      "Match reference and current structural markers or observe an actual reversal.",
      "Establish normal orientation from the complete corresponding landmarks.",
      "Built-in inverted appearance", "Traced interior label", "Reversible design",
      "Retain the visible face without claiming reversal.",
      variants=["Inside out", "Back to front", "Upside down"])

_rule("motion", "Relative layer movement", [59, 60, 135, 141, 146, 149], PAIR,
      "One tracked pair within a continuous observed interval.",
      "Does relative position change within the observed interval?",
      "Track the same two boundaries over time controlling for pose and camera changes.",
      "Verify maintained arrangement throughout the complete comparable interval.",
      "Camera displacement", "Repeated comparable phase", "Persistent central outline",
      "Keep instantaneous positions separate from recurrence, intervention and construction.")

_rule("action", "Demonstrated styling action", [59, 60, 133, 145, 146, 173], PART,
      "One witnessed intervention on an identified component.",
      "Is an intervention changing the arrangement visible?",
      "Trace the actor, target and witnessed manipulation through a continuous passage.",
      "Inspect the complete passage and establish only passive movement.",
      "Passive movement", "Hand following the edge", "Documented capability",
      "Keep each state separately. Verify endpoints before deriving a reconfiguration.")

_rule("operation", "Visual transformation relative to a reference", [16, 32, 59, 133, 145, 171, 172],
      PART, "One component, reference and proposed operation.",
      "Does the observed difference meet the named operation's visual test?",
      "Align the reference and retained features. Trace the operation-specific discriminators.",
      "Withhold the operation if its visual discriminator is unresolved.",
      "Different wearing state", "Matched reference detail", "Additional transformations",
      "Preserve the visible difference without claiming production history or actual material.",
      variants=list(TESTS))
FEATURES["styling_operation"]["supporting"].extend(
    operation + " requires " + ", ".join(cues) for operation, cues in TESTS.items())

_rule("capability", "Reported alternative configuration", [16, 32, 133, 145, 146],
      ("physical_item", "component"), "One item and specifically documented configuration.",
      "Does an item-specific source document this possible configuration?",
      "Link an explicit statement to the exact item and configuration.", "Require an explicit exclusion.",
      "Collection-level description", "Exact variant record", "Different observed configuration",
      "Keep the source claim separate from the observed presentation.", basis="claim")
