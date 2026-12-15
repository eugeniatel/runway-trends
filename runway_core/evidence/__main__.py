"""Offline reference intake, reconciliation and D36 coverage for a work database."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from .. import db as database
from . import (assess, coverage, history, intake, legacy_packet, permissions, preview, proposals,
               record_order, records, registry, require_use, review, set_permission, synthetic_case)
from .rights import ACTIONS


def _json(path):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Duplicate JSON field")
        return data
    return json.loads(sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8"),
                      object_pairs_hook=unique)


def _parser():
    parser = argparse.ArgumentParser(prog="python3 -m runway_core.evidence", description=__doc__, epilog=(
        "First run python3 runway.py --db WORK migrate. All inputs are metadata. "
        "Use '-' for a JSON packet on stdin. No files or media are retrieved."))
    parser.add_argument("--db", help="Explicit migrated work database")
    commands = parser.add_subparsers(dest="command", required=True)
    example = commands.add_parser("example", help="Print a synthetic packet without opening a database")
    example.add_argument("event_id", nargs="?", default="example")
    example.add_argument("--extended", action="store_true", help="Include video, details, states and targets")
    for name, help_text in (
            ("preview", "Check a packet and list proposals without storing the batch"),
            ("intake", "Register an event packet. Use example for the JSON shape"),
            ("legacy", "Import only the references of a compatible saved Vogue manifest"),
            ("order", "JSON arguments for record_order, including event_id and order_id"),
            ("assess", "JSON arguments for assess, including event_id, target_id and view_id")):
        commands.add_parser(name, help=help_text).add_argument("file")
    for name, description in (
            ("coverage", "Compare all six coverage dimensions, combined and by source"),
            ("records", "List every subject-view and its disposition"),
            ("registry", "Show the event, sources and current rights"),
            ("proposals", "List matching and duplicate leads"),
            ("history", "Read the decisions for one view"),
            ("review", "Append a human decision on one subject-view"),
            ("permissions", "Show allowed, denied, expired and unknown uses"),
            ("permit", "Record a human permission decision with its basis"),
            ("check", "Fail unless the specified use is explicitly allowed")):
        sub = commands.add_parser(name, help=description)
        sub.add_argument("event_id")
        if name in ("history", "review"):
            sub.add_argument("view_id")
        if name == "review":
            sub.add_argument("status", choices=("candidate", "matched", "disputed", "rejected"))
            sub.add_argument("appearance_id")
            sub.add_argument("--state-id")
            sub.add_argument("--alternative")
            sub.add_argument("--role", choices=("walk", "finale", "replay"))
        if name == "coverage":
            sub.add_argument("--angle", action="append", dest="angles")
            sub.add_argument("--min-width", type=int)
        if name in ("permissions", "permit", "check"):
            sub.add_argument("source_id")
        if name in ("permit", "check"):
            sub.add_argument("action", choices=ACTIONS)
        if name == "permit":
            sub.add_argument("decision", choices=("allowed", "unknown", "denied"))
            sub.add_argument("--expires-on")
        if name in ("review", "permit"):
            sub.add_argument("--reviewer", required=True)
            sub.add_argument("--basis", required=True)
            sub.add_argument("--expected-revision", required=True, type=int)
    return parser


def main():
    parser = _parser()
    args = vars(parser.parse_args())
    path, command = args.pop("db"), args.pop("command")
    if command == "example":
        return synthetic_case(**args)
    if not path:
        parser.error("Pass --db WORK before the command")
    readonly = command in ("history", "coverage", "registry", "records", "proposals", "permissions", "check")
    if not readonly and database.is_default_inventory(path):
        parser.error("Use a separate work database")
    with closing(database.connect(path, readonly=readonly)) as db:
        database.require_current(db)
        if command == "preview":
            return preview(db, _json(args["file"]))
        if command in ("legacy", "intake"):
            data = _json(args["file"])
            return {"event_id": intake(db, legacy_packet(data) if command == "legacy" else data)}
        if command in ("order", "assess"):
            args = _json(args["file"])
        action = {"review": review, "coverage": coverage, "records": records, "registry": registry,
                  "history": history, "proposals": proposals, "permit": set_permission,
                  "check": require_use, "permissions": permissions,
                  "order": record_order, "assess": assess}[command]
        value = action(db, **args)
        return {"revision": value} if type(value) is int else value


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, sqlite3.Error) as exc:
        sys.exit(str(exc))
