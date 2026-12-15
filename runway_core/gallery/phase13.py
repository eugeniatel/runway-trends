"""Read the private Phase 13 gallery packet without trusting embedded file paths.

The analyst's plan pins the original integration bytes, including the separate
reread. Every underlying domain, predecessor and original is rechecked on
each run. No source links are fetched. Supplemental readings, published
summaries and the four evidence checks are never used as visual labels.
"""

import hashlib
from pathlib import Path
import re

from ..visual.adapters import parse

_DOMAINS = ("garments", "surfaces", "accessories", "styling", "evidence")


def _read(root, name, expected):
    path = root
    for part in Path(name).parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("Unexpected symlink in gallery packet")
    if not path.is_file():
        raise ValueError("Missing gallery input " + name)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Changed gallery input " + name)
    if name.endswith(".json"):
        return parse(raw.decode("utf-8"))


def _validate_index(record, gallery, number, index, streams, questions):
    identity = (gallery, number, record["sha256"])
    if (type(record["stream_index"]) is not int or record["stream_index"] != index
            or type(record["number"]) is not int
            or (record["gallery"], record["number"]) != identity[:2]):
        raise ValueError("Incorrect integration position")
    labels = {}
    for domain in _DOMAINS:
        entry = streams[domain]["rows"][index]
        if (type(entry["number"]) is not int
                or (entry["gallery"], entry["number"], entry["sha256"]) != identity
                or set(entry["tests"]) != set(questions[domain])):
            raise ValueError("Mismatched domain evidence in " + domain)
        labels.update(entry["tests"])
    if record["tests"] != labels or record["lower"] != streams["garments"]["rows"][index]["lower"]:
        raise ValueError("Integrated labels differ from the observed rows")
    source = streams["evidence"]["rows"][index]
    for key in ("slot_id", "view_id", "capture_id", "gallery_reference", "asset_url"):
        if source[key] != record[key]:
            raise ValueError("Incorrect evidence reference " + key)
    if source["image"] != f"{number:03d}.jpg":
        raise ValueError("Incorrect source image name")


def _packet(root, expected):
    integrated = _read(root, "work/phase13/integrated.json", expected)
    meta, records = integrated["metadata"], integrated["rows"]
    if meta["version"] != "phase13-private-draft-v1":
        raise ValueError("Unsupported integration format")
    scope, questions, hashes = meta["scope"], meta["questions"], meta["hashes"]
    if (not isinstance(scope, dict) or len(scope) not in (1, 2)
            or set(questions) != set(_DOMAINS)
            or any(not re.fullmatch(r"[A-Za-z0-9_-]+", g) for g in scope)):
        raise ValueError("Invalid gallery or domain")
    # Use the explicit row stream for order, independent of object key order.
    order = list(dict.fromkeys(r["gallery"] for r in records))
    if set(order) != set(scope):
        raise ValueError("Missing or extra gallery positions")
    paths = {name: f"work/phase13/{name}.json" for name in _DOMAINS}
    required = {"work/phase11/sources.sqlite", "work/phase12/comparison.json",
                "work/phase12/regional-lightness.json"}
    for name in order:
        required.update((f"work/phase11/{name}/draft.json", f"work/phase12/{name}/deep.json"))
    if set(hashes) != required | set(paths.values()):
        raise ValueError("Unexpected or missing integration input pins")
    for name in sorted(required):
        _read(root, name, hashes[name])
    streams = {k: _read(root, f, hashes[f]) for k, f in paths.items()}
    if any(len(s["rows"]) != len(records) for s in streams.values()):
        raise ValueError("Incomplete domain inventory")
    definitions = {}
    covered = set()
    for domain, stream in streams.items():
        keys = questions[domain]
        if (not isinstance(keys, list) or not keys or len(set(keys)) != len(keys)
                or covered.intersection(keys)):
            raise ValueError("Ambiguous domain questions")
        covered.update(keys)
        if domain != "evidence":
            for key in keys:
                definitions[key] = stream["metadata"]["definitions"][key]

    galleries, captures = [], set()
    offset = 0
    for name in order:
        n = scope[name]["n"]
        if type(n) is not int or n < 1 or offset + n > len(records):
            raise ValueError("Invalid gallery count")
        rows = []
        for number in range(1, n + 1):
            index = offset + number - 1
            r = records[index]
            _validate_index(r, name, number, index, streams, questions)
            image = f"work/phase11/{name}/{number:03d}.jpg"
            if r["image"] != image or r["capture_id"] in captures:
                raise ValueError("Unexpected original or duplicate capture")
            captures.add(r["capture_id"])
            _read(root, image, r["sha256"])
            tests = {k: r["tests"][k] for k in definitions}
            disputed = {k for column in ("previous", "second12", "blind13")
                        for k, code in r[column].items() if k in tests and tests[k] != code}
            if set(r["conflicts"]) != disputed:
                raise ValueError("Inconsistent disagreement trace")
            rows.append(dict(number=number, lower=r["lower"], tests=tests, regions={},
                             conflicts=sorted(disputed), source=r["capture_id"], sha256=r["sha256"]))
        offset += n
        galleries.append(dict(id=name, rows=rows))
    if offset != len(records):
        raise ValueError("Unexpected extra integrated rows")
    data = dict(version=1, features=list(definitions), definitions=definitions, galleries=galleries)
    return data, dict(format=meta["version"], sha256=expected, verified_sources=hashes,
                      scope=scope, original_images=len(captures), stills_only=True)


def load(path, expected):
    """Load only on explicit request with a separately pinned private packet."""
    path = Path(path).absolute()
    if path.parts[-3:] != ("work", "phase13", "integrated.json"):
        raise ValueError("Expected work/phase13/integrated.json under the packet root")
    try:
        return _packet(path.parents[2], expected)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed Phase 13 integration packet") from exc
