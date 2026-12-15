"""Read one collection from an explicitly migrated work database."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

from .. import db as database
from ..observations.storage import dump
from ..visual.adapters import fields, parse
from . import _work_file, build, recheck


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m runway_core.collection", description=__doc__,
        allow_abbrev=False, epilog="FILE is JSON. Use - for stdin. See python3 -m pydoc runway_core.collection.")
    parser.add_argument("--db", required=True, help="Existing work database opened read-only")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="Read event_id, measurements and optional scenarios").add_argument("file")
    commands.add_parser("recheck", help="Verify an original build output against current data").add_argument("file")
    commands.add_parser("analyze", help="Run a collection plan and replay its draft findings").add_argument("file")
    args = parser.parse_args(argv)
    with closing(database.connect(_work_file(args.db), readonly=True)) as db:
        data = parse(sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8"))
        if args.command == "recheck":
            return recheck(db, data)
        if args.command == "analyze":
            from .workflow import analyze
            return analyze(db, data)
        fields(data, {"event_id", "measurements"}, {"scenarios"})
        return build(db, **data)


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (ValueError, TypeError, OSError, OverflowError, sqlite3.Error) as exc:
        sys.exit(str(exc))
