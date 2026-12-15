"""Operator-only D42 and D178 rehearsal on a separate, migrated work file."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

from .. import db as database
from ..collection import _work_file
from ..observations.storage import dump
from ..visual.adapters import parse
from . import freeze, freeze_blind, recheck, report, review_packet


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        epilog="FILE is a JSON object of API arguments. Use - for stdin. Keep outputs away from blind reviewers.")
    parser.add_argument("--db", required=True, help="Existing work database")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
            ("freeze", "Write the allocation and lock predictions together"),
            ("freeze-blind", "Lock the blind group reserved by a calibration run"),
            ("review-packet", "Recheck the entire draw and issue opaque review tokens"),
            ("report", "Recheck a trial and its saved audit pins"),
            ("compare-findings", "Compare frozen findings with a reconstruction of this event"),
            ("freeze-findings", "Write a replayed analysis and its comparison protocol")):
        commands.add_parser(name, help=help_text).add_argument("file")
    for name in ("recheck", "recheck-findings"):
        commands.add_parser(name, help="Check the original run against current evidence").add_argument("run_id")
    args = parser.parse_args(argv)
    write = args.command in {"freeze", "freeze-findings", "freeze-blind", "review-packet"}
    with closing(database.connect(_work_file(args.db), readonly=not write)) as db:
        if args.command == "recheck":
            return recheck(db, args.run_id)
        if args.command == "recheck-findings":
            from .findings import recheck_findings
            return recheck_findings(db, args.run_id)
        data = parse(sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object of arguments")
        if args.command == "freeze-findings":
            from .findings import freeze_findings
            return {"run_id": freeze_findings(db, **data)}
        if args.command == "compare-findings":
            from .reconstruction import compare_findings
            return compare_findings(db, **data)
        return {"freeze": freeze, "freeze-blind": freeze_blind,
                "review-packet": review_packet, "report": report}[args.command](db, **data)


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (ValueError, TypeError, OSError, OverflowError, sqlite3.Error) as exc:
        sys.exit(str(exc))
