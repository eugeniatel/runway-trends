"""Read local photographs and observations. Output private JSON to standard output."""

import argparse
from pathlib import Path
import sys

from ..gallery.workflow import verified
from ..observations.storage import dump
from ..visual.adapters import parse
from . import pilot, roster, workflow


def _read(path):
    return parse(Path(path).read_text(encoding="utf-8")) if path else None


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m runway_core.photo", description=__doc__,
                                     epilog="See python3 -m pydoc runway_core.photo for examples.")
    commands = parser.add_subparsers(dest="action", required=True)
    for name, help_text in (("scan", "Measure photographs and produce a Phase 15 image-only packet"),
                            ("prepare", "Create a hash-bound request for a separate visual reading")):
        command = commands.add_parser(name, help=help_text, allow_abbrev=False)
        command.add_argument("folders", nargs="+", help="One or two numbered photograph directories")
        if name == "prepare":
            command.add_argument("--definitions", help="JSON map of feature names to visible tests")
    for name, help_text in (("analyze", "Produce the full draft"),
                            ("overview", "Summarize coverage and gallery comparisons"),
                            ("recheck", "Recompute and compare with a saved full draft")):
        command = commands.add_parser(name, help=help_text, allow_abbrev=False)
        command.add_argument("input", help="Saved request or private integrated packet")
        command.add_argument("plan", help="Gallery plan or pinned pilot configuration")
        if name == "recheck":
            command.add_argument("draft")
        command.add_argument("--pilot", action="store_true", help="Verify the existing private pilot")
        command.add_argument("--folder", action="append", help="Repeat in original order for two galleries")
        command.add_argument("--answers", help="Visual responses bound to this request")
        command.add_argument("--reread", help="Separate answers for a consistency check")
        command.add_argument("--views", help="Optional supplemental view evidence")
        command.add_argument("--annotations", help="Optional components, locations and design evidence")
    args = parser.parse_args(argv)
    if args.action == "scan":
        return workflow.scan(args.folders)
    if args.action == "prepare":
        definitions = _read(args.definitions)
        if args.definitions and not isinstance(definitions, dict):
            raise ValueError("Supply a mapping of definitions")
        return roster.prepare(args.folders, definitions)[0]
    plan = _read(args.plan)
    if args.pilot:
        if args.folder or args.answers or args.reread or args.views or args.annotations:
            parser.error("Pilot inputs must come from the pinned configuration")
        draft = workflow.run(*pilot.load(args.input, plan))
    else:
        if not args.folder or (args.reread and not args.answers):
            parser.error("Supply --folder for new photographs and --answers before a --reread")
        values = {k: _read(getattr(args, k)) for k in ("answers", "reread", "views", "annotations")}
        if any(getattr(args, k) and value is None for k, value in values.items()):
            raise ValueError("An explicit evidence file cannot be null")
        draft = workflow.analyze(_read(args.input), args.folder, plan, answers=values["answers"],
                                 views_input=values["views"], reread=values["reread"],
                                 annotations=values["annotations"])
    if args.action == "recheck":
        return verified(draft, _read(args.draft))
    if args.action == "overview":
        return workflow.overview(draft)
    return draft


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (OSError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        sys.exit(str(exc))
