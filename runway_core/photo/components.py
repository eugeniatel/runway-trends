"""Position-scoped, unreviewed forms and relationships (D06, D09–18, D24–29,
D37–39, D47, D56, D69, D134–135). No physical item or appearance counts.

Inputs use the gallery v1 packet and optional position-bound domain notes.
Only structured questions, lower labels, side codes and explicit annotations
can propose participants. Descriptions retain their original scope, including
negations and competing readings. No free text classification is performed.

An optional parts-v1 object pins definitions_sha256 and contains a subset of
rows keyed by gallery, number and sha256. Each supplies components, relations,
alternative and seek.
Components have id, domain, kind, cue, regions, features. Relations use
subject and target component IDs in place of id and domain. They can refer to
existing form IDs in the same row. Feature links require undisputed support.
"""

from copy import deepcopy

from ..gallery.common import locations, state
from ..gallery.inputs import CODES, normalize
from ..garments import compare_sides
from ..observations.storage import text
from ..visual.adapters import digest, fields

_REGIONS = set("head face ear neck shoulder torso sleeve wrist hand waist hip thigh knee "
               "lower_leg foot hem".split())
_NOTES = {
    "garments": ("upper", "neck", "sleeves", "base", "cue"),
    "styling": ("cue", "sleeves_waist", "accessories"),
    "accessories": ("cue", "head_eye", "neck_chest", "ears", "hands_waist", "footwear", "carry"),
    "surfaces": ("main", "secondary", "accents", "surface", "motifs", "cue"),
}
# Structured question IDs, never terms to search for in a description.
# Locations implicit in a proposition are kept narrow. A carried garment
# need not cover the corresponding part of the body.
_FORMS = {
    "jacket_form": ("garment", "garments.upper", None),
    "long_outer": ("garment", "garments.upper", None),
    "trouser_form": ("garment", "garments.base", None),
    "boot_form": ("footwear", "accessories.footwear.upper_ankle", "foot"),
    "ear_ornament": ("accessory", "accessories.ears.detail", "ear"),
    "eyewear": ("accessory", "accessories.head_eye", "face"),
    "head_cover": ("accessory", "accessories.head_eye", "head"),
    "neck_tie": ("accessory", "styling.cue", "neck"),
}
_LAYERS = {
    "torso_layers": ("overlaps", "overlying_stratum", "underlying_stratum", "torso"),
    "open_front": ("frames", "separated_fronts", "framed_clothing", "torso"),
    "extended_shirt": ("extends_below", "shirt_like_edge", "shorter_layer_edge", None),
}
_RELATIONS = {"frames", "overlaps", "extends_below", "borders", "above",
              "obscures", "reveals", "crosses", "beside"}
_SIDE_STATES = {"1": "present", "0": "absent", "?": "indeterminate",
                "u": "not_examined", "x": "not_observable"}


def _match(ref, item):
    if (type(item["number"]) is not int or
            any(item[k] != v for k, v in ref.items())):
        raise ValueError("Component evidence belongs to another position or photograph")


def _check_details(data):
    """Only copy the declared side, visible-profile and footwear evidence."""
    for name, prefix in (("ears", ""), ("hands_waist", "glove_")):
        if name in data:
            fields(data[name], {prefix + "L", prefix + "R", "detail"})
            text(data[name]["detail"])
    if "footwear" in data:
        shoe = data["footwear"]
        fields(shoe, set(), {"toe", "upper_ankle", "heel_sole"})
        text(*(v for k, v in shoe.items() if k != "toe"))
        if "toe" in shoe:
            orientation = {"L", "R"} if set(shoe["toe"]) <= {"L", "R"} else {"front", "rear"}
            fields(shoe["toe"], set(), orientation)
            text(*shoe["toe"].values())
    if "carry" in data:
        carry = data["carry"]
        fields(carry, {"side", "forms", "support"}, {"arrangements"})
        for key in ("forms", "arrangements"):
            n = carry.get(key)
            if n is not None and (type(n) is not int or n < 0):
                raise ValueError("Expected a nonnegative visible minimum")
        if carry["side"] not in (None, "left", "right", "both"):
            raise ValueError("Expected an image-relative side")
        if carry["support"] is not None:
            text(carry["support"])


def _descriptions(packet, row, ref, notes, metadata):
    """Read only current still observations. Never borrow earlier/supplemental answers."""
    if not isinstance(notes, dict):
        raise ValueError("Expected notes for this photograph")
    result = {}
    for domain, keys in _NOTES.items():
        if domain not in notes:
            continue
        note = notes[domain]
        _match(ref, note)
        if domain == "garments" and note["lower"] != row["lower"]:
            raise ValueError("Changed lower silhouette")
        definitions = metadata.get(domain, {}).get("definitions")
        if definitions is not None and set(note["tests"]) != set(definitions):
            raise ValueError("Different question set in domain notes")
        for key, code in note["tests"].items():
            if (row["tests"].get(key) != code or
                    definitions is not None and packet["definitions"][key] != definitions[key]):
                raise ValueError("Domain reading or definition differs from packet")
        result[domain] = {k: deepcopy(note[k]) for k in keys if k in note}
        text(*(v for k, v in result[domain].items()
               if k not in ("ears", "hands_waist", "carry", "footwear")))
    _check_details(result.get("accessories", {}))
    return result


def _sides(data, prefix=""):
    codes = [data[prefix + letter] for letter in ("L", "R")]
    if any(code not in CODES for code in codes):
        raise ValueError("Expected separate image-side observations")
    sides = {s: dict(status=_SIDE_STATES[c], negative_coverage=data["detail"])
             for s, c in zip(("left", "right"), codes)}
    return compare_sides(sides, orientation="image")


def _node(identifier, kind, domain, features, regions, cue, basis):
    text(cue)
    return dict(id=identifier, kind=kind, domain=domain, features=features,
                regions=regions, cue=cue, basis=basis, owner=None)


def _link(kind, subject, target, features, regions, cue, basis):
    return dict(kind=kind, subject=subject, target=target, features=features,
                regions=regions, cue=cue, basis=basis)


def _places(row, key, default=None):
    supplied = locations(row, key) & _REGIONS
    return sorted(supplied) or ([default] if default else [])


def _forms(row, visible, notes):
    nodes = {}
    for key, (domain, path, region) in _FORMS.items():
        if key not in visible:
            continue
        cue = notes
        for part in path.split("."):
            cue = cue.get(part, {}) if isinstance(cue, dict) else {}
        if not cue:
            cue = "Visible cue recorded for " + key
            path = "tests." + key
        nodes[key] = _node(key, key, domain, [key], _places(row, key, region), cue, path)
    return nodes


def _lower(row, nodes, relations, notes):
    """D09 and D11. A broad silhouette does not decide division or continuity."""
    label = row["lower"]
    kind = {"skirt/dress": "skirt_like", "shorts": "short_leg_silhouette",
            "trouser": "long_leg_silhouette"}.get(label)
    cue = notes.get("garments", {}).get("base", "Lower silhouette recorded as " + label)
    if label == "layered" and "garments" in notes:
        # The structured garment stream defines this particular lower class.
        nodes["overlay"] = _node("overlay", "skirt_like_overlay", "visible_form", [], [],
                                 cue, "garments.lower")
        kind = "long_leg_silhouette"
        target = "trouser_form" if "trouser_form" in nodes else "lower"
        relations.append(_link("overlaps", "overlay", target, [], [], cue, "garments.lower"))
    if kind and not (kind == "long_leg_silhouette" and "trouser_form" in nodes):
        nodes["lower"] = _node("lower", kind, "visible_form", [], [], cue, "lower")


def _accessories(row, visible, nodes, relations, notes):
    data = notes.get("accessories", {})
    if "ears" in data:
        sides = _sides(data["ears"])
        if ("ear_ornament" in row["tests"] and state(row, "ear_ornament") == "0"
                and sides["pattern"] != "both inspected bare"):
            raise ValueError("Both sides must be clear for a negative ear observation")
        if "ear_ornament" in nodes:
            if "present" not in sides["sides"].values():
                raise ValueError("Unsupported positive ear observation")
            nodes["ear_ornament"]["sides"] = sides
    if "hands_waist" in data:
        hands = data["hands_waist"]
        sides = _sides(hands, "glove_")
        if "present" in sides["sides"].values():
            nodes["hand_cover"] = dict(_node("hand_cover", "hand_cover", "visible_form",
                                             [], ["hand"], hands["detail"],
                                             "accessories.hands_waist"), sides=sides)
    keys = [k for k in ("bag", "multiple_containers") if k in visible]
    if not keys:
        return
    multiple = "multiple_containers" in keys
    if multiple and "bag" in row["tests"] and state(row, "bag") == "0":
        raise ValueError("Multiple containers contradict the negative container reading")
    places = sorted(set().union(*(_places(row, k) for k in keys)))
    cue = data.get("cue", "Multiple visible container profiles" if multiple
                   else "Visible container body")
    bag = _node("container", "container_form", "accessory", keys, places, cue,
                "accessories.cue" if "cue" in data else "tests")
    nodes["container"] = bag
    bag["minimum_forms"] = 2 if multiple else 1
    if "carry" not in data or "bag" not in visible:
        return
    carry = data["carry"]
    minimum = carry["forms"]
    if type(minimum) is not int or minimum < bag["minimum_forms"]:
        raise ValueError("Inconsistent container minimum")
    if multiple:
        bag["minimum_forms"] = minimum
    bag["image_side"] = carry["side"]
    # Contact or a path is weaker than a load-bearing mechanism (D24).
    route = (carry["support"] or "").split("+")
    if not set(route) <= {"hand", "wrist", "shoulder"}:
        return
    for region in dict.fromkeys(route):
        relations.append(_link("carry_path", "container", "body." + region,
                               ["bag"], [region], cue, "accessories.carry"))


def _layers(row, visible, nodes, relations, notes):
    """Use local roles when no annotation resolves the participants of a pair."""
    grounded = {f for rel in relations for f in rel["features"]}
    for key, (kind, left, right, place) in _LAYERS.items():
        if key not in visible or key in grounded:
            continue
        places = _places(row, key, place)
        cue = notes.get("styling", {}).get("cue", "Visible relationship recorded for " + key)
        subject, target = key + ".a", key + ".b"
        for identifier, role in ((subject, left), (target, right)):
            nodes[identifier] = _node(identifier, role, "apparent_layer", [key],
                                      list(places), cue, "tests." + key)
        relations.append(_link(kind, subject, target, [key], places, cue, "tests." + key))


def _annotations(parts, definitions):
    if parts is None:
        return {}
    fields(parts, {"version", "definitions_sha256", "rows"})
    if (parts["version"] != "parts-v1" or parts["definitions_sha256"] != digest(definitions) or
            not isinstance(parts["rows"], list) or not parts["rows"]):
        raise ValueError("Expected nonempty parts version 1")
    result = {}
    for entry in parts["rows"]:
        fields(entry, {"gallery", "number", "sha256", "components", "relations",
                       "alternative", "seek"})
        text(entry["alternative"], entry["seek"], entry["sha256"])
        if (entry["sha256"] in result or not isinstance(entry["components"], list)
                or not isinstance(entry["relations"], list)
                or not (entry["relations"] or entry["components"])):
            raise ValueError("Duplicate or empty component annotation")
        result[entry["sha256"]] = entry
    return result


def _add_parts(extra, ref, visible, nodes, relations):
    _match(ref, extra)
    common = {"kind", "cue", "regions", "features"}
    for item in extra["components"] + extra["relations"]:
        text(item["kind"], item["cue"])
        for key, allowed in (("regions", _REGIONS), ("features", visible)):
            names = item[key]
            if (not isinstance(names, list) or not set(names) <= allowed
                    or len(set(names)) != len(names)):
                raise ValueError("Unsupported annotation " + key)
    for item in extra["components"]:
        fields(item, common | {"id", "domain"})
        text(item["id"])
        if (item["id"] in nodes or "." in item["id"]
                or item["domain"] not in ("garment", "accessory", "visible_form",
                                          "footwear", "apparent_layer")):
            raise ValueError("Duplicate or invalid visible participant")
        nodes[item["id"]] = dict(deepcopy(item), owner=None, basis="parts")
    for item in extra["relations"]:
        fields(item, common | {"subject", "target"})
        a, b = item["subject"], item["target"]
        if item["kind"] not in _RELATIONS or a == b or a not in nodes or b not in nodes:
            raise ValueError("Unknown visible relation or participant")
        for identifier in (a, b):
            part = nodes[identifier]
            for key in item["features"]:
                if key not in part["features"]:
                    part["features"].append(key)
        relations.append(dict(deepcopy(item), basis="parts"))


def _row(packet, gallery, row, notes, metadata, extra):
    ref = dict(gallery=gallery, number=row["number"], sha256=row["sha256"])
    descriptions = _descriptions(packet, row, ref, notes, metadata)
    states = {f: state(row, f) for f in packet["features"]}
    visible = {k for k, c in states.items() if c == "1"}
    nodes, relations = _forms(row, visible, descriptions), []
    _lower(row, nodes, relations, descriptions)
    _accessories(row, visible, nodes, relations, descriptions)
    if extra:
        _add_parts(extra, ref, visible, nodes, relations)
    _layers(row, visible, nodes, relations, descriptions)
    supported = {f for item in list(nodes.values()) + relations for f in item["features"]}
    unassigned = visible - supported
    return dict(ref, lower=row["lower"], tests=dict(row["tests"]), states=states,
                conflicts=sorted(row.get("conflicts", [])),
                gaps={k: c for k, c in states.items() if c in ("?", "x", "u")},
                descriptions=descriptions, components=list(nodes.values()), relations=relations,
                unassigned=[dict(feature=k, regions=_places(row, k))
                            for k in states if k in unassigned],
                closer_check={k: extra[k] for k in ("alternative", "seek")} if extra else None)


def analyze(packet, context):
    """Build a fresh, JSON-compatible graph for every position, in input order."""
    try:
        normalize(packet)
        if "definitions" not in packet or not isinstance(context, dict):
            raise ValueError("Expected defined questions and a source context")
        notes, metadata = context.get("notes", {}), context.get("metadata", {})
        if not isinstance(notes, dict) or not isinstance(metadata, dict):
            raise ValueError("Expected dictionaries of notes and domain definitions")
        parts = _annotations(context.get("parts"), packet["definitions"])
        rows = [_row(packet, group["id"], row, notes.get(row["sha256"], {}), metadata,
                     parts.pop(row["sha256"], None))
                for group in packet["galleries"] for row in group["rows"]]
        if parts or set(notes) - {r["sha256"] for r in rows}:
            raise ValueError("Component evidence outside the supplied galleries")
    except (KeyError, AttributeError, TypeError) as exc:
        raise ValueError("Malformed component evidence") from exc
    return dict(
        rows=rows, unit="Foreground presentation at one gallery position in one still",
        status="Private unreviewed draft",
        limits=[
            "Form and layer records may overlap. They never count independent objects.",
            "Roles are local to a question. Co-presence cannot establish shared participants.",
            "Null owners leave integration, separation and physical attachment unresolved.",
            "Body endpoints denote observed paths. They do not identify load or bag position.",
            "Descriptions retain original orientations. Accessory sides use image left/right "
            "or front/rear placement. Garment notes may use wearer-relative sides.",
            "Known question IDs assume the shared vocabulary. Other signals stay unassigned.",
            "No image recognition, eligibility decision, identity match or independent review.",
        ],
        checks={
            "garment": "Compare one-piece construction with separates at side and rear joins.",
            "visible_form": "Trace leg openings and overlaps beyond the apparent silhouette.",
            "apparent_layer": "Check inserts and folded edges against independent hems.",
            "waist_shape": "Trace release beyond belt, pose and hand pressure.",
            "accessory": "Inspect junctions for trim, linked bodies or separate objects.",
            "footwear": "Check both ankle junctions for hosiery, straps or shaft edges.",
        },
    )
