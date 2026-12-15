"""Inspect work coverage and review omissions. Operator only, never a blind packet."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

from .. import db as database
from ..observations.storage import dump
from ..visual.adapters import parse
from . import report, review_queue, review_discovery
from .report import work_file


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m runway_core.inspection", description=__doc__,
        epilog="Only review-discovery records a routing decision. No media, model or acceptance.")
    parser.add_argument("--db", type=Path, required=True, help="Existing migrated work database")
    commands = parser.add_subparsers(dest="command", required=True)
    for key, function in (("report", report), ("queue", review_queue)):
        sub = commands.add_parser(key, help=function.__doc__)
        sub.add_argument("event_id")
        sub.add_argument("--appearance", dest="appearance_id")
    sub = commands.add_parser("review-discovery", help="Record a scoped follow-up or deferral",
                              description=review_discovery.__doc__,
        epilog="Required JSON fields are event_id, task_id, input_digest, based_on, reviewer, "
               "origin (human), reason and decision. Use the task's review_revision for based_on.")
    sub.add_argument("file", help="JSON keyword arguments including event_id and task_id, or - for stdin")
    args = parser.parse_args(argv)
    with closing(database.connect(work_file(args.db), readonly=args.command != "review-discovery")) as db:
        database.require_current(db)
        if args.command == "review-discovery":
            data = parse(sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Expected keyword arguments")
            return review_discovery(db, **data)
        operation = report if args.command == "report" else review_queue
        return operation(db, args.event_id, appearance_id=args.appearance_id)


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (OSError, ValueError, OverflowError, KeyError, TypeError, sqlite3.Error) as exc:
        sys.exit(str(exc))
