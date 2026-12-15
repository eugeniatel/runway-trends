"""Search item attributes, attached details and motifs at their own level."""

ATTACHMENTS = ("attached", "separate", "unclear")
PART_FIELDS = {"kind", "attachment", "placement", "length", "color"}
MOTIF_FIELDS = {"kind", "scale", "color"}


def values(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def validate_labels(field, records):
    if not isinstance(records, list) or not records:
        raise ValueError(f"{field} needs a nonempty list of records")
    for record in records:
        allowed = PART_FIELDS if field == "details" else MOTIF_FIELDS
        if not isinstance(record, dict) or not record.get("kind") or record.keys() - allowed:
            raise ValueError(f"Each {field} entry needs a kind and recognized fields")
        for name, value in record.items():
            entries = values(value) if name == "color" else [value]
            if not entries or not all(isinstance(v, str) and v.strip() for v in entries):
                raise ValueError(f"Invalid {field} {name}")
        if field == "details" and record.get("attachment") not in ATTACHMENTS:
            raise ValueError("Each detail needs attached, separate or unclear")


def details(item):
    attrs = item["attributes"]
    records = list(attrs.get("details", []))
    if item["family"] != "accessory":
        return records
    names = {item["category"], item["subtype"].lower()}
    if not names.intersection({"tie", "sash", "waist sash", "waist tie", "necktie"}):
        return records
    # The accessory itself is the tie. Only one physical item appears in the results.
    if not any(r["kind"] == "tie" for r in records):
        record = {key: attrs[key] for key in ("placement", "length", "color") if key in attrs}
        record.update(kind="tie", attachment="separate")
        if "sash" in names or "waist sash" in names or "waist tie" in names:
            record.setdefault("placement", "waist")
        records.append(record)
    return records


def motifs(item):
    attrs = item["attributes"]
    if "motifs" in attrs:
        return attrs["motifs"]
    # Older projects may only have a flat pattern label.
    records = []
    for label in values(attrs.get("pattern")):
        term = label.strip().casefold()
        if term in {"plain", "solid", "none", "unknown", "unrecorded", "not visible"}:
            continue
        record = {"kind": {"polka dot": "dot", "patterned": "unspecified",
                            "small repeating motif": "unspecified",
                            "small repeating geometric": "geometric"}.get(term, term)}
        if term in {"small repeating motif", "small repeating geometric"}:
            record["scale"] = "small"
        records.append(record)
    return records


def matches(record, filters):
    for name, wanted in filters.items():
        if wanted is None:
            continue
        actual = values(record.get(name))
        # Sourced textile, fiber and material records wrap the label with its provenance.
        actual = [entry.get("value") if isinstance(entry, dict) else entry for entry in actual]
        if not any(isinstance(v, str) and v.casefold() == wanted.casefold() for v in actual):
            return False
    return True


def search(db, args, get_items):
    if not db.execute("SELECT 1 FROM shows WHERE id=?", (args.show,)).fetchone():
        raise ValueError("Unknown show: " + args.show)
    detail_filters = dict(kind=args.detail, attachment=args.attachment, placement=args.placement,
                          length=args.detail_length, color=args.detail_color)
    motif_filters = dict(kind=args.motif, scale=args.scale, color=args.pattern_color)
    check_details = any(detail_filters.values())
    check_motifs = args.patterned or any(motif_filters.values())
    revisions = db.execute("SELECT * FROM current_inventory WHERE show_id=? AND stage=? ORDER BY number",
                           (args.show, args.stage)).fetchall()
    results = []
    for revision in revisions:
        for item in get_items(db, revision):
            if not matches(item, dict(category=args.category, family=args.family)):
                continue
            if not all(matches(item["attributes"], {k: v}) for k, v in args.attribute):
                continue
            matched_details = [d for d in details(item) if matches(d, detail_filters)]
            matched_motifs = [m for m in motifs(item) if matches(m, motif_filters)]
            if (check_details and not matched_details) or (check_motifs and not matched_motifs):
                continue
            results.append(dict(look=revision["number"], category=item["category"], subtype=item["subtype"],
                                details=matched_details, motifs=matched_motifs))
    return dict(stage=args.stage, inventoried_looks=len(revisions), matching_items=len(results),
                look_numbers=sorted({r["look"] for r in results}), results=results)
