"""Compare private Phase 17 development counts offline. Write canonical JSON to stdout."""

import argparse
from pathlib import Path
import sys

from ..observations.storage import dump
from ..visual.adapters import parse
from . import capture, compare


def _read(path):
    return parse(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python3 -B -m runway_core.baseline", description=__doc__,
        epilog="See python3 -B -m pydoc runway_core.baseline for usage and denominators.")
    commands = parser.add_subparsers(dest="action", required=True)
    one = commands.add_parser("capture", help="Summarize a full recognition analyze JSON draft")
    one.add_argument("draft", help="Full saved draft. Redirect stdout to a fresh private baseline.")
    two = commands.add_parser("compare", help="Compare two saved baselines, after minus before")
    two.add_argument("before", help="Earlier capture JSON")
    two.add_argument("after", help="Later capture JSON. Inspect status and skipped before using deltas.")
    args = parser.parse_args(argv)
    if args.action == "capture":
        return capture(_read(args.draft))
    return compare(_read(args.before), _read(args.after))


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (ValueError, OSError, RecursionError, OverflowError) as exc:
        sys.exit(str(exc))
