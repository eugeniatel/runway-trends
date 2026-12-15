"""Local runway inventory. Python 3.9+; no external dependencies."""
import argparse
import base64
import collections
import hashlib
import itertools
import json
from pathlib import Path
import sqlite3
import urllib.request
import webbrowser

from label_search import ATTACHMENTS, search, validate_labels
from runway_core import db as database, recovery, runs

ROOT = Path(__file__).resolve().parent
DEFAULT = "margiela-ss27"
CATEGORIES = {
    "garment": "coat jacket trousers skirt dress shirt top knitwear shorts vest cape jumpsuit underwear other unknown".split(),
    "footwear": "boots sandals pumps flats sneakers other unknown".split(),
    "accessory": "bag belt scarf gloves hat necklace eyewear bracelet earrings ring brooch tie sash headpiece hosiery legwear other unknown".split(),
}


# Suggested fields are shared by humans and the image model. Free-form attributes
# remain available for house-specific details and older inventories.
DETAIL_FIELDS = {
    "appearance": "color, secondary_color, pattern, surface, opacity, drape",
    "cut": "silhouette, fit, length, neckline, collar, lapel, shoulder, sleeve, waist, rise, leg, hem",
    "construction": "closure, seams, pockets, construction, trim, embellishment, placement, layer",
    "accessories": "shape, handle, carry, hardware, toe, heel, shaft",
}
MATERIAL_FIELDS = {"reported_fabric", "reported_fiber", "reported_material"}


def attribute_values(attributes, field):
    value = attributes.get(field, "(unrecorded)")
    values = value if isinstance(value, list) else [value]
    return [v.get("value", v.get("kind")) if isinstance(v, dict) else v for v in values]


def validate_attributes(attrs):
    if not isinstance(attrs, dict):
        raise ValueError("Attributes must be an object")
    for field, value in attrs.items():
        if field in ("details", "motifs"):
            validate_labels(field, value)
            continue
        values = value if isinstance(value, list) else [value]
        if not values:
            raise ValueError("Omit unrecorded fields: " + field)
        for v in values:
            if field in MATERIAL_FIELDS:
                if (not isinstance(v, dict)
                    or not all(isinstance(v.get(k), str) and v[k].strip()
                               for k in ("value", "component", "source"))
                    or not v["source"].startswith("https://")):
                    raise ValueError(field + " needs a value, component and item-specific HTTPS source")
            elif not isinstance(v, str) or not v.strip():
                raise ValueError(field + " needs non-empty text or a list of text values")


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False)


def digest(value):
    # Keep the existing manifest's supersedes_draft_sha256 encoding.
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def hints_for(db, show, number):
    return [row[0] for row in db.execute(
        "SELECT category FROM metadata_tags WHERE show_id=? AND number=? ORDER BY category",
        (show, number))]


def initialise(db, path):
    show = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(show["id"], str) or not show["id"].strip():
        raise ValueError("A show needs a nonempty text id")
    if type(show["expected"]) is not int or show["expected"] < 1:
        raise ValueError("Expected look count must be a positive integer")
    numbers = sorted(look["number"] for look in show["looks"])
    if len(numbers) != show["expected"] or any(type(n) is not int or n != i for i, n in enumerate(numbers, 1)):
        raise ValueError("Missing, duplicate or out-of-range look number in manifest")
    for look in show["looks"]:
        if not all(isinstance(look[k], str) and look[k].startswith("https://") for k in ("url", "image")):
            raise ValueError("Each look needs HTTPS source and image URLs")
        tags = look.get("metadata_tags", [])
        if not isinstance(tags, list) or not all(isinstance(t, str) and t.strip() for t in tags):
            raise ValueError("Metadata hints must be a list of nonempty strings")
    # Reserve the writer before reading any existing metadata or revisions.
    with database.inventory_writer(db):
        fields = ("id", "house", "line", "season", "shown", "expected", "source", "credit")
        values = tuple(show[k] for k in fields)
        old = db.execute("SELECT * FROM shows WHERE id=?", (show["id"],)).fetchone()
        if old and tuple(old) != values:
            raise ValueError("Existing show metadata differs; assign the new edition a distinct id")
        # The evidence registry can predate the legacy catalog. Compare shared
        # event metadata in either import order, never infer a look from a slot.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_events'").fetchone():
            event = db.execute("SELECT house,line,season,shown FROM evidence_events WHERE event_id=?",
                               (show["id"],)).fetchone()
            if event and any(value is not None and value != show[key]
                             for key, value in zip(("house", "line", "season", "shown"), event)):
                raise ValueError("Show conflicts with the existing evidence event")
        if not old:
            db.execute("INSERT INTO shows VALUES (?,?,?,?,?,?,?,?)", values)
        for look in show["looks"]:
            key = (show["id"], look["number"])
            old = db.execute("SELECT url,image FROM looks WHERE show_id=? AND number=?", key).fetchone()
            if old and tuple(old) != (look["url"], look["image"]):
                raise ValueError("Existing reference differs for look %s" % look["number"])
            if not old:
                db.execute("INSERT INTO looks VALUES (?,?,?,?)", key + (look["url"], look["image"]))
            tags = sorted(set(look.get("metadata_tags", [])))
            if tags != hints_for(db, *key):
                db.execute("DELETE FROM metadata_tags WHERE show_id=? AND number=?", key)
                db.executemany("INSERT INTO metadata_tags VALUES (?,?,?)", [key+(t,) for t in tags])
        for claim in show.get("claims", []):
            db.execute("INSERT INTO claims VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                       (show["id"], *(claim[k] for k in ("speaker","scope","summary","url"))))
        for look in show["looks"]:
            draft = look.get("visual_draft")
            if not draft or latest(db, show["id"], look["number"], "reviewed"):
                continue
            previous = latest(db, show["id"], look["number"], "draft")
            if previous:
                expected = look.get("supersedes_draft_sha256")
                if expected is None:
                    continue  # A seed never replaces a local revision.
                old_draft = dict(author=previous["author"], note=previous["note"], items=items_for(db, previous))
                proposed = dict(author=draft["author"], note=draft["note"], items=[
                    dict(family=i["family"], category=i["category"], evidence=i["evidence"],
                         subtype=i.get("subtype", ""), attributes=i.get("attributes", {}))
                    for i in draft["items"]])
                if proposed == old_draft:
                    continue
                if digest(old_draft) != expected:
                    raise ValueError("Draft changed for look %s. Reconcile before importing." % look["number"])
            store_inventory(db, show["id"], look["number"], "draft", draft["author"], draft["items"], draft["note"])
    return {"show": show["id"], "looks": len(numbers)}


def look_record(db, show, number):
    row = db.execute("SELECT * FROM looks WHERE show_id=? AND number=?", (show, number)).fetchone()
    if not row:
        raise ValueError("Unknown show or look number")
    return dict(row)


def latest(db, show, number, stage):
    return db.execute("SELECT * FROM current_inventory WHERE show_id=? AND number=? AND stage=?", (show, number, stage)).fetchone()


def items_for(db, inventory):
    if inventory is None:
        return []
    rows = db.execute("SELECT family, category, subtype, evidence, attributes FROM items WHERE inventory_id=? ORDER BY id", (inventory["id"],))
    return [dict(dict(row), attributes=json.loads(row["attributes"])) for row in rows]


def inventory_snapshot(db, show, number):
    # Pin both streams in the same read snapshot. The digest also guards
    # against revision IDs being reused in a restored or different database.
    db.execute("SAVEPOINT inventory_snapshot")
    try:
        look = look_record(db, show, number)
        collection = tuple(db.execute("SELECT * FROM shows WHERE id=?", (show,)).fetchone())
        tags = hints_for(db, show, number)
        revisions = {}
        for stage in ("reviewed", "draft"):
            row = latest(db, show, number, stage)
            if row:
                revisions[stage] = dict(row, items=items_for(db, row))
        review, draft = revisions.get("reviewed", {}), revisions.get("draft", {})
        selected = review or draft
        return dict(look, based_on=review.get("id"), based_on_draft=draft.get("id"),
                    source_sha256=digest([collection, look, tags, revisions]), metadata_hints=tags,
                    items=selected.get("items", []), note=selected.get("note", ""))
    finally:
        db.execute("RELEASE inventory_snapshot")


def save(db, source, stage, author, items, note="", *, check_suggestion=None):
    show, number = source["show_id"], source["number"]
    with database.inventory_writer(db):
        if check_suggestion is not None:
            check_suggestion()
        current = inventory_snapshot(db, show, number)
        if any(key not in source or source[key] != current[key]
               for key in ("url", "image", "based_on", "based_on_draft", "source_sha256")):
            action = "Export a fresh checkout and reconcile your edits." if stage == "reviewed" else "Retry suggest."
            raise ValueError("Stale or incomplete source for this draft or review. " + action)
        return store_inventory(db, show, number, stage, author, items, note)


def store_inventory(db, show, number, stage, author, items, note):
    look_record(db, show, number)
    if not isinstance(author, str) or not author.strip() or not isinstance(items, list) or not isinstance(note, str):
        raise ValueError("Provide an author, list of items and text note")
    if not items and not note.strip():
        raise ValueError("An empty inventory needs a note explaining visibility")
    rows = []
    for item in items:
        family, category = item["family"], item["category"]
        if category not in CATEGORIES.get(family, []):
            raise ValueError("Unknown family/category: %s/%s" % (family, category))
        if not isinstance(item.get("subtype", ""), str):
            raise ValueError("Item subtype must be text")
        attrs = item.get("attributes", {})
        validate_attributes(attrs)
        if not isinstance(item.get("evidence"), str) or not item["evidence"].strip():
            raise ValueError("Every item needs a visible clue or specific source in evidence")
        rows.append((family, category, item.get("subtype",""), item["evidence"], json.dumps(attrs, sort_keys=True)))
    cursor = db.execute("INSERT INTO inventories(show_id,number,stage,author,note) VALUES (?,?,?,?,?)", (show,number,stage,author,note))
    db.executemany("INSERT INTO items(inventory_id,family,category,subtype,evidence,attributes) VALUES (?,?,?,?,?,?)", [(cursor.lastrowid, *row) for row in rows])
    return {"show":show,"number":number,"stage":stage,"items":len(rows)}


def checkout(db, args):
    doc = inventory_snapshot(db, args.show, args.number)
    with open(args.out, "x", encoding="utf-8") as f:
        f.write(dump(doc)+"\n")
    if args.open:
        webbrowser.open(doc["url"])
    return {"review_file":args.out,"look":doc["url"],"items":len(doc["items"])}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise PermissionError("Refusing redirect outside the authorized suggestion request")


def _suggest_open(request, timeout):
    # Keep model input on localhost and retrieval on the registered URL.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    return opener.open(request, timeout=timeout)


def suggest(db, args):
    from runway_core.visual import media

    database.require_current(db)
    look = inventory_snapshot(db, args.show, args.number)
    binding = media.legacy_binding(db, look, args.image)
    slot = binding[0]

    def recheck():
        if media.legacy_binding(db, look, args.image) != binding:
            raise ValueError("Suggestion permissions or source changed. Retry suggest.")

    if args.image is not None:
        data = media.local_file(slot["local_path"], slot["sha256"])
    else:
        with _suggest_open(slot["asset_url"], timeout=30) as response:
            data = media.verify(response.read(), slot["sha256"])
    prompt = ("Inventory each distinguishable visible item of clothing, footwear and accessories. "
              "Return JSON with items (array) and note (string). Each item has family, category, subtype, "
              "evidence (visible location and clue), attributes (object of text or lists of text). "
              "Use these family/category combinations: " + json.dumps(CATEGORIES) +
              ". Use unknown for ambiguous categories. Describe visible details using these fields: " + json.dumps(DETAIL_FIELDS) + ". "
              "Use attributes.details for components, a list with kind, attachment (attached, separate, unclear), "
              "and optional placement, length, color. A waist tie on a garment has kind tie. Put an independent sash "
              "in accessory/sash only. Use attributes.motifs for patterns, a list with kind (e.g. floral, dot, check, "
              "or unspecified for a visible unidentified pattern) and optional scale and motif color. "
              "Omit uncertain attributes. Never name fabrics, fibers or material composition from a photo. Describe visible surface or drape instead. Do not infer hidden layers, designer intent or wearer identity. "
              "A blazer is jacket/blazer; jeans are trousers/jeans. A pair of shoes is one item.")
    payload = {"model":args.model, "messages":[{"role":"user","content":prompt,"images":[base64.b64encode(data).decode()]}],
               "format":"json","stream":False,"options":{"temperature":0}}
    req = urllib.request.Request("http://localhost:11434/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"})
    recheck()
    with _suggest_open(req, timeout=180) as response:
        result = json.loads(json.load(response)["message"]["content"])
    return save(db, look, "draft", args.model, result["items"], result.get("note", ""),
                check_suggestion=recheck)


def report(db, args, show):
    expected = db.execute("SELECT expected FROM shows WHERE id=?", (show,)).fetchone()
    if not expected:
        raise ValueError("Unknown show: "+show)
    inventories = db.execute("SELECT * FROM current_inventory WHERE show_id=? AND stage=? ORDER BY number",(show,args.stage)).fetchall()
    counts = collections.defaultdict(list)
    for inventory in inventories:
        items = [it for it in items_for(db,inventory) if args.family=="all" or it["family"]==args.family]
        if args.mode == "attributes":
            keys = {(it["category"],value) for it in items for value in attribute_values(it["attributes"], args.attribute)}
        else:
            cats = sorted({it["category"] for it in items if it["category"] not in ("other","unknown")})
            keys = itertools.combinations(cats,2) if args.mode=="pairs" else [(c,) for c in cats]
        for key in keys:
            counts[key].append(inventory["number"])
    return {"show":show,"stage":args.stage,"inventoried_looks":len(inventories),"expected_looks":expected[0],
            "results":[{"key":key,"looks":len(nums),"share_of_inventoried_looks":round(len(nums)/len(inventories),4),"look_numbers":nums}
                       for key,nums in sorted(counts.items(),key=lambda p:(-len(p[1]),p[0]))]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", help="SQLite file. Required for database management and analysis runs.")
    parser.add_argument("--show", help=f"Legacy inventory show (default {DEFAULT}, or the review file's ID)")
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("migrate", help="Create or upgrade a work database with automatic backup")
    commands.add_parser("db-status", help="Verify schema, integrity and all table fingerprints")
    commands.add_parser("backup", help="Save a verified snapshot to a new file").add_argument("destination")
    commands.add_parser("restore", help="Restore a backup to a new --db file").add_argument("snapshot")
    runs.add_parser(commands)
    init = commands.add_parser("init")
    init.add_argument("manifest",nargs="?",default=str(ROOT/"data/margiela-ss27.json"))
    commands.add_parser("queue")
    commands.add_parser("claims")
    commands.add_parser("hints")
    edit = commands.add_parser("checkout")
    edit.add_argument("number",type=int)
    edit.add_argument("--out",required=True)
    edit.add_argument("--open",action="store_true")
    accept = commands.add_parser("review")
    accept.add_argument("file")
    accept.add_argument("--by",required=True)
    model = commands.add_parser("suggest", description=(
        "Requires a migrated registry with the exact photograph and current permissions "
        "for automated analysis and retrieval (or storage for a registered local image)."))
    model.add_argument("number",type=int)
    model.add_argument("--model",default="gemma3:4b")
    model.add_argument("--image", help="Registered local image with a matching SHA-256")
    stats = commands.add_parser("report")
    stats.add_argument("mode",choices=["frequency","pairs","attributes"])
    stats.add_argument("--attribute",default="color")
    stats.add_argument("--family",choices=[*CATEGORIES,"all"],default="garment")
    stats.add_argument("--stage",choices=["draft","reviewed"],default="reviewed")
    stats.add_argument("--compare",help="Second manifest's show ID")
    find = commands.add_parser("search", description="Find individual items and their details")
    find.add_argument("--stage", choices=["draft", "reviewed"], default="reviewed")
    find.add_argument("--category")
    find.add_argument("--family", choices=CATEGORIES)
    find.add_argument("--attribute", nargs=2, action="append", default=[], metavar=("FIELD", "VALUE"))
    find.add_argument("--detail", help="Component kind, e.g. tie")
    find.add_argument("--attachment", choices=ATTACHMENTS)
    find.add_argument("--placement")
    find.add_argument("--detail-length")
    find.add_argument("--detail-color")
    find.add_argument("--patterned", action="store_true")
    find.add_argument("--motif", help="Motif kind, e.g. floral, dot or check")
    find.add_argument("--scale")
    find.add_argument("--pattern-color", help="Color of the motif")
    args = parser.parse_args()
    management = {"migrate", "backup", "restore", "db-status", "run"}
    if args.cmd in management and (not args.db or not args.db.strip() or args.db == ":memory:"):
        parser.error("Pass --db FILE before the command to select a work database")
    if args.cmd in ("migrate", "run") and database.is_default_inventory(args.db):
        parser.error("Use a separate work database for migrations and analysis runs")
    if args.db is None:
        args.db = str(ROOT / "runway.sqlite")
    if args.show is None and args.cmd != "review":
        args.show = DEFAULT
    if args.cmd not in management and args.cmd != "init" and not Path(args.db).exists():
        parser.exit(2, "Initialize the database with: python3 runway.py init\n")
    db = None
    try:
        if args.cmd == "restore":
            print(dump(recovery.restore(args.snapshot, args.db)))
            return
        db = database.connect(args.db, create=args.cmd in ("init", "migrate"),
                              readonly=args.cmd == "db-status")
        db.row_factory = sqlite3.Row
        if args.cmd == "migrate":
            output = database.migrate(db)
        elif args.cmd == "backup":
            output = recovery.backup(db, args.destination)
        elif args.cmd == "db-status":
            output = database.status(db)
        elif args.cmd == "run":
            database.require_current(db)
            output = runs.execute(db, args)
        elif args.cmd=="init":
            output=initialise(db,args.manifest)
        elif args.cmd=="checkout":
            output=checkout(db,args)
        elif args.cmd=="suggest":
            output=suggest(db,args)
        elif args.cmd=="review":
            doc=json.loads(Path(args.file).read_text(encoding="utf-8"))
            if args.show is not None and doc["show_id"] != args.show:
                raise ValueError("Review file does not match the selected show")
            output=save(db, doc, "reviewed", args.by, doc["items"], doc.get("note",""))
        elif args.cmd=="search":
            output=search(db,args,items_for)
        elif args.cmd=="report":
            # Both sides of a comparison must describe the same committed snapshot.
            with db:
                db.execute("BEGIN")
                shows = [args.show, args.compare] if args.compare else [args.show]
                output = [report(db, args, show) for show in shows]
        elif args.cmd=="claims":
            output=[dict(r) for r in db.execute("SELECT * FROM claims WHERE show_id=?",(args.show,))]
        elif args.cmd=="hints":
            output=[dict(r) for r in db.execute("SELECT category,COUNT(*) AS metadata_mentions FROM metadata_tags WHERE show_id=? GROUP BY category ORDER BY COUNT(*) DESC,category",(args.show,))]
        else:
            output=[dict(r) for r in db.execute("""SELECT l.number,l.url FROM looks l WHERE l.show_id=? AND NOT EXISTS
                     (SELECT 1 FROM current_inventory i WHERE i.show_id=l.show_id AND i.number=l.number AND i.stage='reviewed') ORDER BY l.number""",(args.show,))]
        print(dump(output))
    except (OSError, ValueError, KeyError, TypeError, OverflowError, sqlite3.Error) as exc:
        parser.exit(1,str(exc)+"\n")
    finally:
        if db is not None:
            db.close()


if __name__ == "__main__":
    main()
