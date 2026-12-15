"""Compare two named collections or replay an operator draft."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

from .. import db as database
from ..collection import _work_file
from ..observations.storage import dump
from ..visual.adapters import parse
from . import analyze, recheck


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m runway_core.compare", description=__doc__,
        allow_abbrev=False, epilog="Use - to read JSON from stdin. See python3 -m pydoc runway_core.compare.")
    parser.add_argument("--db", required=True, help="Existing migrated work database opened read-only")
    parser.add_argument("command", choices=("analyze", "recheck"))
    parser.add_argument("file", help="Comparison plan for analyze or full original draft for recheck")
    args = parser.parse_args(argv)
    value = parse(sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8"))
    with closing(database.connect(_work_file(args.db), readonly=True)) as db:
        return (analyze if args.command == "analyze" else recheck)(db, value)


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (ValueError, TypeError, OSError, OverflowError, sqlite3.Error) as exc:
        sys.exit(str(exc))
