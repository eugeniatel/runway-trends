"""Run local, unreviewed recognition on one or two numbered galleries. Emit private JSON."""

import argparse
from pathlib import Path
import sys

from ..gallery.workflow import verified
from ..observations.storage import dump
from ..visual.adapters import digest, parse
from . import workflow
from .model import Segmenter


def _read(path):
    result = parse(Path(path).read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m runway_core.recognition", description=__doc__,
                                     epilog="See python -m pydoc runway_core.recognition for setup.")
    commands = parser.add_subparsers(dest="action", required=True)
    for name, help_text in (("analyze", "Build a complete private draft"),
                            ("packet", "Emit just the machine readings for the gallery workflow"),
                            ("overview", "Summarize coverage, comparisons and priorities"),
                            ("recheck", "Recompute from the photographs and check a complete draft")):
        command = commands.add_parser(name, help=help_text, allow_abbrev=False)
        command.add_argument("folders", nargs="+", help="One or two numbered photograph directories")
        command.add_argument("--model", default="work/phase17/model.onnx", help="Local pinned weights")
        command.add_argument("--plan", help="Optional JSON gallery analysis plan for these definitions")
        if name != "packet":
            command.add_argument("--compare", help="Check exposed pilot labels after measuring the images")
        if name == "recheck":
            command.add_argument("--draft", required=True, help="Previously saved full JSON draft")
    args = parser.parse_args(argv)
    plan = _read(args.plan) if args.plan is not None else None
    saved = _read(args.draft) if args.action == "recheck" else None
    draft = workflow.analyze(args.folders, Segmenter(args.model), plan,
                             compare=getattr(args, "compare", None))
    if args.action == "recheck":
        if "producer" not in saved:
            # Replay the original v1 contract without attributing today's code
            # to an older run. Compare all fields that the old contract saved.
            draft.pop("producer")
            draft["automatic_sha256"] = digest({
                k: v for k, v in draft.items() if k not in ("automatic_sha256", "previous")})
            return dict(verified(draft, saved), producer="unknown in original draft")
        return verified(draft, saved)
    if args.action == "overview":
        return workflow.overview(draft)
    if args.action == "packet":
        return draft["packet"]
    return draft


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (ValueError, TypeError, RecursionError, OSError, OverflowError) as exc:
        sys.exit(str(exc))
