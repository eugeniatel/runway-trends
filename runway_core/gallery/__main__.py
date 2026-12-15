"""Analyze published gallery observations offline. All outputs are private drafts."""

import argparse
from pathlib import Path
import sys

from ..observations.storage import dump
from ..visual.adapters import parse
from . import phase13, workflow


def _json(path):
    return parse(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python3 -m runway_core.gallery", description=__doc__, allow_abbrev=False,
        epilog="See python3 -m pydoc runway_core.gallery for example input and plan.")
    parser.add_argument("command", choices=("analyze", "overview", "recheck"))
    parser.add_argument("input", help="Annotated gallery JSON file")
    parser.add_argument("plan", help="Analysis plan JSON file")
    parser.add_argument("draft", nargs="?", help="Original full draft for recheck")
    parser.add_argument("--pilot", action="store_true",
                        help="Verify the complete local Phase 13 packet using the plan's input_sha256")
    args = parser.parse_args(argv)
    if (args.command == "recheck") != bool(args.draft):
        parser.error("Supply a draft only for recheck")
    plan = _json(args.plan)
    if args.pilot:
        if not isinstance(plan, dict) or "input_sha256" not in plan:
            raise ValueError("Private replay requires input_sha256 in the plan")
        packet, provenance = phase13.load(args.input, plan.pop("input_sha256"))
        result = workflow._run(packet, plan, provenance)
    else:
        result = workflow.analyze(_json(args.input), plan)
    if args.command == "recheck":
        return workflow.verified(result, _json(args.draft))
    if args.command == "overview":
        return {key: result[key] for key in ("status", "unit", "limitations", "overview")}
    return result


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (OSError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        sys.exit(str(exc))
