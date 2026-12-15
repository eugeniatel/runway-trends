"""Record or inspect observations in an explicit migrated work database."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from .. import db as database
from . import (STAGES, add_claim, add_entity, add_family, add_relationship, blind_packet,
               coverage, current, current_results, define_rule, derive, detail, history, install_rules, packet_key,
               record, rule, stale, trace)
from .storage import atomic

WRITES = {"entity": add_entity, "relationship": add_relationship, "family": add_family,
          "claim": add_claim, "record": record, "derive": derive, "define-rule": define_rule}
COMMANDS = {"install-rules": install_rules, "coverage": coverage, "rule": rule, "current": current,
            "current-results": current_results,
            "blind-packet": blind_packet, "packet-key": packet_key, "stale": stale, "detail": detail,
            "trace": trace, "history": history}


def _example(db, event_id):
    """A synthetic input for apply following the Phase 2 example and first front match."""
    version = rule(db, "toe_exposure")["rule_revision"]
    return [
        dict(action="entity", event_id=event_id, appearance_id="a", entity_id="wearer",
             kind="subject", label="wearer"),
        dict(action="entity", event_id=event_id, appearance_id="a", entity_id="shoe",
             kind="physical_item", label="shoe", subject_id="wearer"),
        dict(action="record", event_id=event_id, entity_id="shoe", feature_id="toe_exposure",
             rule_revision=version, region="toe", side="left", status="present",
             method="example-v1", author="fixture", origin="software", reason="Synthetic example",
             evidence=[dict(view_id="front", match_revision=1, visibility="clear",
                            clue="Opening around toe area")]),
    ]


def _parse():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "First migrate a work DB, register Phase 2 evidence, then install-rules. "
        "Write commands take JSON keyword arguments from FILE or '-' for stdin. "
        "See python3 -m pydoc runway_core.observations for API signatures."))
    parser.add_argument("--db", required=True, help="Existing work database")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, operation in WRITES.items():
        commands.add_parser(name, help=operation.__doc__.splitlines()[0]).add_argument("file")
    commands.add_parser("apply", help="Atomic JSON list of write objects with an action field").add_argument("file")
    commands.add_parser("example", help=_example.__doc__).add_argument("event_id", nargs="?", default="example")
    commands.add_parser("install-rules", help="Seed missing starter definitions")
    commands.add_parser("coverage", help="Compare recording coverage against the written register")
    sub = commands.add_parser("rule")
    sub.add_argument("feature_id")
    sub.add_argument("--rule-revision", type=int)
    for cmd in ("current", "current-results", "blind-packet", "packet-key", "stale", "detail", "trace", "history"):
        sub = commands.add_parser(cmd, help=COMMANDS[cmd].__doc__.splitlines()[0])
        sub.add_argument("event_id")
        if cmd == "current":
            sub.add_argument("--stage", choices=STAGES, default="draft")
            sub.add_argument("--basis", choices=("visual", "claim"), default="visual")
            for key in ("reviewer", "feature-id", "appearance-id", "entity-id", "family-id"):
                sub.add_argument("--" + key)
        elif cmd in ("blind-packet", "packet-key"):
            sub.add_argument("appearance_id")
            sub.add_argument("--reviewer", required=True)
        elif cmd in ("detail", "trace"):
            sub.add_argument("revision_id", type=int)
        elif cmd in ("history", "current-results"):
            sub.add_argument("--kind")
            sub.add_argument("--object-id")
    return vars(parser.parse_args())


def _object(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Duplicate JSON field")
    return result


@atomic
def _apply(db, operations):
    if not isinstance(operations, list) or not operations:
        raise ValueError("Expected a nonempty JSON list")
    results = []
    for item in operations:
        if not isinstance(item, dict) or item.get("action") not in WRITES:
            raise ValueError("Expected a recognized write action")
        args = dict(item)
        operation = WRITES[args.pop("action")]
        results.append(operation(db, **args))
    return results


def main():
    args = _parse()
    path, command = Path(args.pop("db")).resolve(), args.pop("command")
    readonly = command not in {*WRITES, "apply", "install-rules", "blind-packet"}
    if not readonly and database.is_default_inventory(path):
        raise ValueError("Use a separate work database")
    with closing(database.connect(path, readonly=readonly)) as db:
        database.require_current(db)
        if command == "example":
            return _example(db, **args)
        if command in COMMANDS:
            return COMMANDS[command](db, **args)
        file = args["file"]
        data = json.loads(sys.stdin.read() if file == "-" else Path(file).read_text(encoding="utf-8"),
                          object_pairs_hook=_object)
        if command == "apply":
            return _apply(db, data)
        value = WRITES[command](db, **data)
        if type(value) is int:
            return {"rule_revision" if command == "define-rule" else "revision_id": value}
        return value


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
        sys.exit(str(exc))
