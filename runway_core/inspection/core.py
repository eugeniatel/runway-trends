"""Identities for work, independent of which run or reviewer happened to find it."""

from ..visual.adapters import digest

# The Phase 3 question key. Keep qualifier (the proposition) separate from value.
FIELDS = ("appearance_id", "entity_id", "feature_id", "region", "side",
          "state_id", "family_id", "qualifier", "basis")


def question_key(item):
    return tuple(item.get(k, {"qualifier": "", "basis": "visual"}.get(k)) for k in FIELDS)


def identity(event, kind, key):
    return kind + "-" + digest([event, kind, key])


def task(event, kind, key, status, action, *, attempted=False, **data):
    return dict(event_id=event, task_id=identity(event, kind, key), kind=kind,
                status=status, complete=action is None, next_action=action,
                attempted=attempted, **data)


def select(row, names):
    return {k: row[k] for k in names.split()}
