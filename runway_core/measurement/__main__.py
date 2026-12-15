"""Measure frozen opportunities or rehearse independent review in an explicit work database."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from .. import db as database
from . import (audit, calculate, detail, freeze_joint_predictions, freeze_predictions, freeze_roster,
               freeze_split, history, measure, objectives, review_packet, save_audit)
from .storage import KINDS

WRITES = {"freeze-roster": freeze_roster, "measure": measure, "freeze-split": freeze_split,
          "freeze-joint-predictions": freeze_joint_predictions,
          "freeze-predictions": freeze_predictions, "review-packet": review_packet, "save-audit": save_audit}
JSON_COMMANDS = dict(WRITES, calculate=calculate, audit=audit)


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def _args():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Use an explicitly migrated work file. FILE takes API keyword arguments as JSON, "
        "or '-' for stdin. See python3 -m pydoc runway_core.measurement for an example."))
    parser.add_argument("--db", required=True, help="Existing migrated work database")
    commands = parser.add_subparsers(dest="command", required=True)
    for key, function in JSON_COMMANDS.items():
        commands.add_parser(key, help=function.__doc__.splitlines()[0]).add_argument("file")
    commands.add_parser("objectives", help=objectives.__doc__)
    sub = commands.add_parser("detail", help=detail.__doc__)
    sub.add_argument("event_id")
    sub.add_argument("revision", type=int)
    sub = commands.add_parser("history", help=history.__doc__)
    sub.add_argument("event_id")
    sub.add_argument("--kind", choices=KINDS)
    sub.add_argument("--name")
    return parser.parse_args()


def main():
    args = _args()
    path = Path(args.db).resolve()
    if database.is_default_inventory(path):
        raise ValueError("Use a separate work database")
    with closing(database.connect(path, readonly=args.command not in WRITES)) as db:
        database.require_current(db)
        if args.command == "objectives":
            return objectives()
        if args.command == "detail":
            return detail(db, args.event_id, args.revision)
        if args.command == "history":
            return history(db, args.event_id, kind=args.kind, name=args.name)
        data = json.loads(sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8"),
                          object_pairs_hook=_object)
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        result = JSON_COMMANDS[args.command](db, **data)
        return {"revision": result} if type(result) is int else result


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
    except (ValueError, TypeError, OverflowError, OSError, sqlite3.Error) as exc:
        sys.exit(str(exc))
