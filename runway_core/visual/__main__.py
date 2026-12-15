"""Run offline visual inspections as unreviewed drafts in an explicit migrated work DB."""

import argparse
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import sys

from .. import db as database, observations as obs
from . import (DOMAINS, PASSES, FixtureAdapter, JsonAdapter, catalog, install_rules,
               prompts, resume, start, status)
from .adapters import parse


def _example(db):
    """Synthetic plan and fixture. Requires a pinned local front view and an existing shoe entity."""
    q = dict(key="left", domain="garments", feature_id="toe_exposure", entity_id="shoe",
             rule_revision=obs.rule(db, "toe_exposure")["rule_revision"],
             region="toe", zone="ankles_feet", side="left")
    plan = dict(event_id="example", appearance_id="a", author="fixture",
                views=[dict(view_id="front", match_revision=1)], questions=[q])
    cue = dict(view="v1", side="left", visibility="clear", clue="Shoe edge around exposed hosiery")
    scan = dict(readings=[dict(cue, zone="ankles_feet", proposals=["possible shoe opening"])])
    fixture = dict(inventory=dict(readings=[]), sweep=scan, boundaries=deepcopy(scan),
                   relationships=dict(readings=[]), composition=dict(readings=[]), verification=deepcopy(scan))
    fixture["features/left"] = dict(cues=dict(visibility="clear", front="peep",
                                             edge_traced=True, at_edge="hosiery"),
                                    evidence=[dict(cue, role="support")])
    fixture["check/left"] = dict(verdict="consistent", reason="Same aperture and wearer side")
    return dict(plan=plan, fixture=fixture)


def _exchange(request):
    print(request, flush=True)
    return sys.stdin.readline()


def _parse():
    parser = argparse.ArgumentParser(prog="python3 -m runway_core.visual", description=__doc__, epilog=(
        "Use catalog, install-rules, then example for plan and fixture formats. Register a permitted "
        "local path and SHA-256, match views and create entities separately. No media retrieval "
        "over the network. The CLI never installs permissions or confirms matches."))
    parser.add_argument("--db", type=Path, required=True, help="Existing migrated work file")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("catalog", "install-rules"):
        cmd = commands.add_parser(name, help="Inspect modules" if name == "catalog" else
                                  "Install missing definitions and report incompatible revisions")
        cmd.add_argument("--domain", action="append", choices=DOMAINS)
    commands.add_parser("example", help=_example.__doc__)
    commands.add_parser("prompts", help="Print pass order, inspection regions and output shapes")
    commands.add_parser("status", help="Show history and current support for drafts").add_argument("run_id")
    for name in ("start", "run", "resume"):
        cmd = commands.add_parser(name, help={"start": "Pin a plan without opening media",
                                               "run": "Start and process a plan",
                                               "resume": "Process pending passes for a pinned run"}[name])
        if name == "resume":
            cmd.add_argument("run_id")
        else:
            cmd.add_argument("plan", type=Path, help="JSON plan file")
        model = cmd.add_mutually_exclusive_group(required=True)
        model.add_argument("--fixture", type=Path, help="Synthetic response map file")
        model.add_argument("--stdio", metavar="VERSION", help=(
            "Trusted local adapter only. Writes each JSON request including base64 media to stdout. "
            "Read one JSON line with request_id and result from stdin. Never log this stream."))
        if name != "start":
            cmd.add_argument("--retry", action="store_true", help="Record a retry of the failed pass")
            cmd.add_argument("--through", choices=PASSES, help="Stop after this checkpoint")
    return parser.parse_args()


def main():
    args = _parse()
    path = args.db.resolve()
    if database.is_default_inventory(path):
        raise ValueError("Use a separate work database")
    readonly = args.command in ("catalog", "prompts", "example", "status")
    with closing(database.connect(path, readonly=readonly)) as db:
        database.require_current(db)
        if args.command == "catalog":
            return catalog(args.domain)
        if args.command == "install-rules":
            return install_rules(db, args.domain)
        if args.command == "prompts":
            return dict(version=prompts.VERSION, passes=PASSES, regions=prompts.ZONES,
                        common=prompts.COMMON, prompts=prompts.PROMPTS, readings=prompts.READINGS,
                        cues=prompts.CUES, check=prompts.CHECK)
        if args.command == "example":
            return _example(db)
        if args.command == "status":
            return status(db, args.run_id)
        adapter = (FixtureAdapter(parse(args.fixture.read_text(encoding="utf-8"))) if args.fixture
                   else JsonAdapter(args.stdio, _exchange))
        run_id = args.run_id if args.command == "resume" else start(
            db, parse(args.plan.read_text(encoding="utf-8")), adapter)
        if args.command == "start":
            return {"run_id": run_id}
        try:
            result = resume(db, run_id, adapter, retry=args.retry, through=args.through)
        except (OSError, ValueError, KeyError, TypeError, OverflowError, sqlite3.Error) as exc:
            raise ValueError(f"Run {run_id} stopped. {exc}") from exc
        return dict(run_id=run_id, status=result["status"], next_step=result["next_step"],
                    current_drafts=result["current_drafts"], result=result["completed"].get("verification"))


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, OverflowError, sqlite3.Error) as exc:
        sys.exit(str(exc))
