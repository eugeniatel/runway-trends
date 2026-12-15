"""Run a historical collection plan or verify a previous draft."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

from .. import db as database
from ..collection import _work_file
from ..observations.storage import dump
from ..visual.adapters import parse
from . import analyze, overview, recheck


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m runway_core.trends", description=__doc__,
        allow_abbrev=False, epilog="Use - for stdin. See python3 -m pydoc runway_core.trends for a plan.")
    parser.add_argument("--db", required=True, help="Existing migrated work database opened read-only")
    commands = dict(analyze=analyze, recheck=recheck, overview=overview)
    parser.add_argument("command", choices=commands)
    parser.add_argument("file", help="Plan for analyze or full draft for recheck and overview")
    args = parser.parse_args(argv)
    value = parse(sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8"))
    with closing(database.connect(_work_file(args.db), readonly=True)) as db:
        return commands[args.command](db, value)


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (ValueError, TypeError, OSError, OverflowError, sqlite3.Error) as exc:
        sys.exit(str(exc))
