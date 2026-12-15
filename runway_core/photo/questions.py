"""Shared foreground questions for stills. These are exploratory definitions, not results."""

SURFACE_SCOPE = (
    "Apply to visible clothing, apparent layers, trims and clear legwear. Exclude shoes, "
    "bags, headwear, jewelry, accessory ties, belts, scarves, held objects, background and "
    "uncovered body. Keep disputed ownership open."
)

DEFINITIONS = {
    "jacket_form": (
        "Jacket-like torso front with sleeves and main edge around or above upper thigh. Look "
        "for a combination of sleeve and shoulder shape, front edges, overlap, pockets, bands "
        "and structure. Include a distinct short jacket form above possible extensions. Exclude "
        "vest alone, shirt collar alone and long coat alone."),
    "long_outer": (
        "Coat, cape or comparable torso or shoulder outer form reaching knee or lower, "
        "including clear long side or rear panels. A scarf, isolated dangling trim, long dress "
        "or overskirt alone is insufficient. Mark competing panel ownership or threshold "
        "readings open."),
    "trouser_form": (
        "Long visibly divided garment legs including those under overlays. Check inside edges, "
        "separate ends, cuffs and crossing paths. Exclude a slit, center fold, shorts, close "
        "hosiery and footwear alone. Use x if a substantial outer or fringe conceals the "
        "relevant opening."),
    "lower_flare": (
        "Substantial projected widening of a clothing form below the hips, including short "
        "spreading skirts, late flares and broad outer panels. Exclude a peplum confined to the "
        "hip, straight wide legs, a slit alone, an accessory or a single narrow tail."),
    "pleat_field": (
        "Repeated coherent regular pleat-like folds on any visible clothing area. Look for "
        "consistent returns, ridges and valleys or radiating fans. Exclude print, ribbed "
        "texture, isolated creases, irregular gathers and ordinary drapery alone. No claim of "
        "permanent pleating."),
    "waist_shape": (
        "Garment draws in at waist by cut, gathering, darts, closure or panel lines with "
        "release above or below. Exclude anatomical taper and belt alone. Exclude a waistband, "
        "pocket pose or color boundary alone."),
    "hue_echo": (
        "A recognizable chromatic family across separate clothing regions, including repeated "
        "localized motifs, colored trim on separated components, legwear or visibly distinct "
        "layers. Includes evident brown, navy, olive and colored gold tones. Excludes "
        "continuous uniform fabric alone, black, white and gray alone, glints alone or a single "
        "fastener row."),
    "light_dark": (
        "Conspicuous light and dark juxtaposition across sizeable garment areas. Exclude skin, "
        "background, trim, bags and footwear."),
    "geometric_field": (
        "Repeated angular, grid, check, dot or stripe pattern, including legible openwork or "
        "relief geometry. Exclude single shapes, simple fastening rows, mere ribs, grain, "
        "pleats and repeated incidental fold highlights. Recognizable figurative motifs alone "
        "do not count as dots."),
    "botanical_motif": (
        "Legible plant, leaf, fruit or flower form on clothing at any depth, including "
        "projecting blossoms. Exclude held objects. Generic curls or ruffles are insufficient."),
    "floral_relief": (
        "Projecting flower-like forms on clothing. Exclude flat prints, hair, jewelry, bags and "
        "nonspecific ruffling or bows. No inference of technique."),
    "sheer_effect": (
        "Underlying region discernible through a clothing surface, including translucent "
        "veiling and visible gaps in openwork. Exclude ordinary openings, slits, empty space "
        "below fringe, skin-toned fields or thin appearance alone. The cue does not distinguish "
        "physical transmission from openings or establish bare skin."),
    "boot_form": (
        "At least one visible footwear upper rising around or above the ankle as a shaft. "
        "Exclude ankle straps and socks alone. Require both ankle junctions for 0. An obscured "
        "second ankle can leave a low shoe visible but the position unresolved. Continuous "
        "netting without clear joins leaves hosiery versus shaft open."),
    "bag": (
        "Recognizable carried container body. Require more than a strap, pocket or gesture. "
        "Include a carried case or pouch regardless of support. Preserve ambiguous props, "
        "clipped edges and hidden bodies separately."),
    "multiple_containers": (
        "At least two visibly distinct carried container forms, even if connected. Require "
        "separate body profiles, e.g. distinct bases and upper paths or individually bounded "
        "pouch forms. Exclude folds, tassels, handles and unshaped lining. A single disputed "
        "object alone cannot establish two. Entire concealed arrangements remain x."),
    "ear_ornament": (
        "Ornament at either ear, including a visible suspended drop. A glint in hair alone is "
        "insufficient. Positive if either side is supported. Otherwise ? if either has "
        "competing evidence, x if either is hidden, 0 only when both are inspected and "
        "negative. Pairing and symmetry unverified."),
    "eyewear": (
        "Frames or lenses worn over the eyes including clear, tinted and ornamental lenses. A "
        "dotted veil alone does not qualify."),
    "head_cover": (
        "Substantial hat or covering over the crown including full sculptural headpieces. "
        "Exclude hair alone, decorative loops, bands and veils alone. Retain ambiguity with "
        "updos, fringes and veil bases."),
    "torso_layers": (
        "Two or more visible overlapping clothing strata on torso, including an apparent "
        "overlay or a bounded inner form seen through another surface. Exclude a collar, scarf, "
        "lining, folded-back front, hip-only overlap or transparency alone. Physical "
        "independence unresolved."),
    "open_front": (
        "Outer front edges visibly separated over torso clothing, including a partial gap past "
        "a fastening or across a bridging link. A neckline or lapel V alone above a meeting or "
        "crossed front, a split only over hips or exposed-looking chest alone does not qualify. "
        "Any qualifying pair counts, including mantle fronts. No claim about fastener "
        "engagement."),
    "extended_shirt": (
        "Shirt-like lower edge visible below a shorter clothing layer at the same side or "
        "adjacent front, including one exposed tail or a shirt below a short middle layer "
        "inside a longer coat. Exclude a lone shirt, cuff, scarf end or shirt visible only "
        "inside longer open fronts."),
    "neck_tie": (
        "Recognizable knotted long necktie with discernible descending blade. Exclude bows, "
        "scarves, chains and a tiny triangle alone. Short possibly bladed segments with "
        "competing interpretations stay open."),
    "eye_extension": (
        "Distinct line or color field extending laterally beyond at least one outer eye corner. "
        "Inspect both outer margins for a negative. Preserve possible lash edges, orbital shade "
        "and cast shadows separately."),
    "brow_color": (
        "Distinct contrasting chromatic pigment-like field at or across at least one brow, e.g. "
        "yellow or yellow-green. A bright spot, light or dark brow, adjacent lid tint or warm "
        "cast alone is insufficient. This describes apparent color only. Inspect both brow "
        "areas for a negative."),
}

# Keep the domain-wide exclusion with every question when the six are used singly.
for _key in ("hue_echo", "light_dark", "geometric_field", "botanical_motif",
             "floral_relief", "sheer_effect"):
    DEFINITIONS[_key] += " " + SURFACE_SCOPE
