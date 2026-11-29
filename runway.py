"""Local runway inventory. Python 3.9+; no external dependencies."""
import argparse
import base64
import collections
import itertools
import json
from pathlib import Path
import sqlite3
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
DEFAULT = "margiela-ss27"
CATEGORIES = {
    "garment": "coat jacket trousers skirt dress shirt top knitwear shorts vest cape jumpsuit underwear other unknown".split(),
    "footwear": "boots sandals pumps flats sneakers other unknown".split(),
    "accessory": "bag belt scarf gloves hat necklace eyewear other unknown".split(),
}


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False)


def initialise(db, path):
    show = json.loads(Path(path).read_text())
    numbers = sorted(look["number"] for look in show["looks"])
    if numbers != list(range(1, show["expected"] + 1)):
        raise ValueError("Missing, duplicate or out-of-range look number in manifest")
    for look in show["looks"]:
        if not all(look[key].startswith("https://") for key in ("url", "image")):
            raise ValueError("Each look needs HTTPS source and image URLs")
    db.executescript((ROOT / "schema.sql").read_text())
    with db:
        fields = ("id", "house", "line", "season", "shown", "expected", "source", "credit")
        values = tuple(show[k] for k in fields)
        old = db.execute("SELECT * FROM shows WHERE id=?", (show["id"],)).fetchone()
        if old and tuple(old) != values:
            raise ValueError("Existing show metadata differs; assign the new edition a distinct id")
        db.execute("INSERT OR IGNORE INTO shows VALUES (?,?,?,?,?,?,?,?)", values)
        for look in show["looks"]:
            key = (show["id"], look["number"])
            old = db.execute("SELECT url,image FROM looks WHERE show_id=? AND number=?", key).fetchone()
            if old and tuple(old) != (look["url"], look["image"]):
                raise ValueError("Existing reference differs for look %s" % look["number"])
            db.execute("INSERT OR IGNORE INTO looks VALUES (?,?,?,?)", key + (look["url"], look["image"]))
            db.execute("DELETE FROM metadata_tags WHERE show_id=? AND number=?", key)
            db.executemany("INSERT INTO metadata_tags VALUES (?,?,?)", [key+(t,) for t in set(look.get("metadata_tags", []))])
        for claim in show.get("claims", []):
            db.execute("INSERT OR IGNORE INTO claims VALUES (?,?,?,?,?)", (show["id"], *(claim[k] for k in ("speaker","scope","summary","url"))))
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


def save(db, show, number, stage, author, items, note="", based_on=None):
    look_record(db, show, number)
    if not author.strip() or not isinstance(items, list) or not isinstance(note, str):
        raise ValueError("Provide an author, list of items and text note")
    if not items and not note.strip():
        raise ValueError("An empty inventory needs a note explaining visibility")
    rows = []
    for item in items:
        family, category = item["family"], item["category"]
        if category not in CATEGORIES.get(family, []):
            raise ValueError("Unknown family/category: %s/%s" % (family, category))
        attrs = item.get("attributes", {})
        if not isinstance(attrs, dict) or not all(isinstance(v, str) and v.strip() for v in attrs.values()):
            raise ValueError("Attributes must map names to non-empty text values")
        if not isinstance(item.get("evidence"), str) or not item["evidence"].strip():
            raise ValueError("Every item needs a visible clue or specific source in evidence")
        rows.append((family, category, item.get("subtype",""), item["evidence"], json.dumps(attrs, sort_keys=True)))
    with db:
        db.execute("BEGIN IMMEDIATE")
        previous = latest(db, show, number, stage)
        if stage == "reviewed" and based_on != (previous["id"] if previous else None):
            raise ValueError("Review changed since checkout. Export a fresh review and reconcile your edits.")
        cursor = db.execute("INSERT INTO inventories(show_id,number,stage,author,note) VALUES (?,?,?,?,?)", (show,number,stage,author,note))
        db.executemany("INSERT INTO items(inventory_id,family,category,subtype,evidence,attributes) VALUES (?,?,?,?,?,?)", [(cursor.lastrowid, *row) for row in rows])
    return {"show":show,"number":number,"stage":stage,"items":len(rows)}


def checkout(db, args):
    look = look_record(db,args.show,args.number)
    review = latest(db,args.show,args.number,"reviewed")
    draft = latest(db,args.show,args.number,"draft")
    tags = [r[0] for r in db.execute("SELECT category FROM metadata_tags WHERE show_id=? AND number=? ORDER BY category",(args.show,args.number))]
    doc = dict(look, based_on=review["id"] if review else None, metadata_hints=tags,
               items=items_for(db,review if review else draft), note=review["note"] if review else "")
    with open(args.out,"x") as f:
        f.write(dump(doc)+"\n")
    if args.open:
        webbrowser.open(look["url"])
    return {"review_file":args.out,"look":look["url"],"items":len(doc["items"])}


def suggest(db, args):
    look = look_record(db,args.show,args.number)
    if args.image:
        data = Path(args.image).read_bytes()
    else:
        with urllib.request.urlopen(look["image"], timeout=30) as response:
            data = response.read()
    prompt = ("Inventory each distinguishable visible item of clothing, footwear and accessories. "
              "Return JSON with items (array) and note (string). Each item has family, category, subtype, "
              "evidence (visible location and clue), attributes (object of string values). "
              "Use these family/category combinations: " + json.dumps(CATEGORIES) +
              ". Use unknown for ambiguous categories. Attributes can include color, pattern, length, layer or silhouette. "
              "Omit uncertain attributes. Do not infer fiber, hidden layers, designer intent or wearer identity. "
              "A blazer is jacket/blazer; jeans are trousers/jeans. A pair of shoes is one item.")
    payload = {"model":args.model, "messages":[{"role":"user","content":prompt,"images":[base64.b64encode(data).decode()]}],
               "format":"json","stream":False,"options":{"temperature":0}}
    req = urllib.request.Request("http://localhost:11434/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=180) as response:
        result = json.loads(json.load(response)["message"]["content"])
    return save(db,args.show,args.number,"draft",args.model,result["items"],result.get("note",""))


def report(db, args, show):
    expected = db.execute("SELECT expected FROM shows WHERE id=?", (show,)).fetchone()
    if not expected:
        raise ValueError("Unknown show: "+show)
    inventories = db.execute("SELECT * FROM current_inventory WHERE show_id=? AND stage=? ORDER BY number",(show,args.stage)).fetchall()
    counts = collections.defaultdict(list)
    for inventory in inventories:
        items = [it for it in items_for(db,inventory) if args.family=="all" or it["family"]==args.family]
        if args.mode == "attributes":
            keys = {(it["category"],it["attributes"].get(args.attribute,"(unrecorded)")) for it in items}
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
    parser.add_argument("--db", default=str(ROOT/"runway.sqlite"))
    parser.add_argument("--show", default=DEFAULT)
    commands = parser.add_subparsers(dest="cmd", required=True)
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
    model = commands.add_parser("suggest")
    model.add_argument("number",type=int)
    model.add_argument("--model",default="gemma3:4b")
    model.add_argument("--image",help="Local image of this look, if available")
    stats = commands.add_parser("report")
    stats.add_argument("mode",choices=["frequency","pairs","attributes"])
    stats.add_argument("--attribute",default="color")
    stats.add_argument("--family",choices=[*CATEGORIES,"all"],default="garment")
    stats.add_argument("--stage",choices=["draft","reviewed"],default="reviewed")
    stats.add_argument("--compare",help="Second manifest's show ID")
    args = parser.parse_args()
    if args.cmd != "init" and not Path(args.db).exists():
        parser.exit(2,"Initialize the database with: python3 runway.py init\n")
    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        if args.cmd=="init":
            output=initialise(db,args.manifest)
        elif args.cmd=="checkout":
            output=checkout(db,args)
        elif args.cmd=="suggest":
            output=suggest(db,args)
        elif args.cmd=="review":
            doc=json.loads(Path(args.file).read_text())
            look=look_record(db,doc["show_id"],doc["number"])
            if look["url"] != doc["url"]:
                raise ValueError("Review file references a different look")
            output=save(db,doc["show_id"],doc["number"],"reviewed",args.by,doc["items"],doc.get("note",""),doc["based_on"])
        elif args.cmd=="report":
            output=[report(db,args,s) for s in ([args.show,args.compare] if args.compare else [args.show])]
        elif args.cmd=="claims":
            output=[dict(r) for r in db.execute("SELECT * FROM claims WHERE show_id=?",(args.show,))]
        elif args.cmd=="hints":
            output=[dict(r) for r in db.execute("SELECT category,COUNT(*) AS metadata_mentions FROM metadata_tags WHERE show_id=? GROUP BY category ORDER BY COUNT(*) DESC,category",(args.show,))]
        else:
            output=[dict(r) for r in db.execute("""SELECT l.number,l.url FROM looks l WHERE l.show_id=? AND NOT EXISTS
                     (SELECT 1 FROM current_inventory i WHERE i.show_id=l.show_id AND i.number=l.number AND i.stage='reviewed') ORDER BY l.number""",(args.show,))]
        print(dump(output))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        parser.exit(1,str(exc)+"\n")
    finally:
        db.close()


if __name__ == "__main__":
    main()
