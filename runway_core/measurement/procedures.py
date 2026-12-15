"""Pin D45 review procedures separately from the evidence for each case."""

from hashlib import sha256
import json
from math import isfinite

from .. import observations as obs
from ..observations.storage import dump, one, text

VERSION = "review-typed-v1"


def _digest(obj):
    return sha256(dump(obj).encode()).hexdigest()


def procedure(db, roster, scoring):
    """Freeze answer semantics before revealing any reference.

    Compare original quantities separately per unit and dimension. Optionally
    require one unit. Custom numeric questions require one declared unit.
    Ordinal distances require an explicit ascending order (D04 has one).
    Native multi-label values follow the feature catalog. For explicitly
    declared custom sets use a JSON string array or a declared separator.
    A named scalar procedure can specify how to compare otherwise opaque data.
    No declaration can turn differing variants into binary agreement.
    """
    from ..values import feature_spec, value_kind

    feature = roster["feature_id"]
    native = value_kind(feature)
    registered_set = feature_spec(feature).multiple
    spec = {} if scoring is None else scoring
    if not isinstance(spec, dict):
        raise ValueError("Expected a scoring declaration")
    # D20 asks whether a toe is exposed/divided. The starter questions permit
    # optional subtype detail. A subtype comparison is a separate target task.
    d20 = feature in ("toe_exposure", "toe_division") and not roster["qualifier"]
    selected = roster.get("value") is not None
    default = "multilabel" if registered_set else native
    kind = spec.get("kind", "binary" if d20 or selected else default)
    if selected and kind != "binary":
        raise ValueError("A variant-specific roster tests that exact proposition")
    if d20 and roster["unit"] == "appearance" and kind != "binary":
        raise ValueError("Compare toe variants on individual sides")
    if not isinstance(kind, str):
        raise ValueError("Expected an answer type")
    if kind != default and not ((d20 or selected) and kind == "binary") and not (
            kind in ("categorical", "ordinal", "numeric", "multilabel")
            and native == "unknown"):
        raise ValueError("Scoring procedure conflicts with the feature's answer type")
    options = {"ordinal": {"order"}, "multilabel": {"separator"}, "numeric": {"unit"}}
    if set(spec) - {"kind"} - options.get(kind, set()):
        raise ValueError("Unexpected scoring settings")
    spec = dict(spec, kind=kind)
    if kind == "numeric" and (native != kind or "unit" in spec):
        text(spec.get("unit"))
    if kind == native == "ordinal":
        order = list(feature_spec(feature).terms)
        if feature == "garments_shoulder_coverage":
            order.reverse()  # D04 least to greatest coverage
        if spec.setdefault("order", order) != order:
            raise ValueError("Incompatible ordinal order for this feature")
    if kind == "ordinal":
        order = spec.get("order")
        if not isinstance(order, list) or len(order) < 2:
            raise ValueError("Declare ordered levels")
        text(*order)
        if len(set(order)) != len(order):
            raise ValueError("Duplicate ordinal level")
    if registered_set and "separator" in spec:
        raise ValueError("Native multi-label questions use the registered format")
    if kind == "multilabel" and not registered_set:
        separator = spec.setdefault("separator", ", ")
        if not isinstance(separator, str) or not separator.strip():
            raise ValueError("Declare a nonempty label separator")
    rule = obs.rule(db, feature, roster["rule_revision"])
    proposition = {k: roster[k] for k in ("feature_id", "rule_revision", "methodology", "basis",
                   "qualifier", "family_id", "unit", "target_unit", "scope", "level", "question")}
    proposition["value"] = roster.get("value")
    return dict(version=VERSION, native_kind=native, scoring=spec, proposition=proposition,
                rule_sha256=_digest(rule["definition"]), decisions=rule["definition"]["decisions"],
                rule={k: rule[k] for k in ("feature_id", "rule_revision", "methodology",
                                           "previous", "definition")})


def pin_rows(db, event_id, roster, data):
    """Recover stable observation fields even for older counts.inputs rows.

    Never look up another revision by entity or import a superseding answer.
    Preserve counts' missing/stale and eligibility decisions.
    """
    scope = ("appearance_id", "entity_id", "region", "side", "state_id")
    for row in data:
        for key in ("qualifier", "feature_id", "family_id", "basis"):
            row.setdefault(key, roster[key])
        if row.get("revision_id") is None or row["source"] == "stale":
            continue
        if {"run_id", "value", "alternatives", "uncertainty", "recorded_status", "review_pins",
                "author", "method", "methodology", "stage", "origin", "rule_revision"} <= row.keys():
            continue
        detail = obs.detail(db, event_id, row["revision_id"])
        if (detail["kind"] != "observation" or any(row[k] != detail[k] for k in scope)
                or any(roster[k] != detail[k] for k in ("feature_id", "basis", "family_id",
                                                         "qualifier", "rule_revision"))):
            raise ValueError("Observation revision does not match the frozen proposition")
        for field in ("feature_id", "family_id", "value", "qualifier", "alternatives",
                      "uncertainty", "missing", "run_id",
                      "author", "origin", "method", "methodology", "rule_revision", "stage"):
            row[field] = detail[field]
        row["recorded_status"] = detail["status"]
        row["review_pins"] = [p["input_id"] for p in detail["dependencies"] if p["role"] == "review"]
    return data


def _manifest(db, run_id):
    # runs.status() owns a transaction. Freeze is already inside a savepoint.
    raw = one(db, "SELECT manifest FROM analysis_runs WHERE run_id=?", (run_id,),
              "Unknown draft run")["manifest"]
    if sha256(raw.encode()).hexdigest() != run_id:
        raise ValueError("Draft run manifest does not match its identifier")
    return json.loads(raw)


def _visual_question(db, manifest, row):
    """The plan and verification checkpoint must both identify this draft."""
    settings = manifest["settings"]
    plan = settings.get("plan")
    text(settings.get("prompts"), settings.get("protocol"), settings.get("register"),
         manifest["models"].get("adapter"))
    if (not isinstance(plan, dict) or plan.get("appearance_id") != row["appearance_id"]
            or manifest["scope"] != "visual/" + row["appearance_id"]
            or manifest["input_version"] != _digest(plan) or plan.get("author") != row["author"]
            or plan.get("event_id") != manifest["collection"]
            or plan.get("state_id") != row["state_id"]):
        raise ValueError("Visual run and draft scope differ")
    result = one(db, """SELECT result_json FROM analysis_events
                 WHERE run_id=? AND step='verification' AND kind='completed'""",
                 (row["run_id"],), "Missing visual verification checkpoint")
    checkpoint = json.loads(result["result_json"])
    drafts = checkpoint.get("drafts", {})
    matches = [q for q in plan.get("questions", []) if drafts.get(q["key"]) == row["revision_id"]]
    if len(matches) != 1:
        raise ValueError("Visual verification did not produce this draft")
    q = matches[0]
    if (any(q[k] != row[k] for k in ("entity_id", "feature_id", "region", "side", "rule_revision"))
            or q.get("qualifier", "") != row["qualifier"] or q.get("basis", "visual") != "visual"
            or q.get("family_id") != row["family_id"]):
        raise ValueError("Visual question and draft differ")
    # A dropped or reassigned context view may never have become a citation.
    # Older checkpoints lack per-question aliases. Check the entire plan.
    aliases = checkpoint.get("input_views", {}).get(q["key"])
    declared = {"v" + str(i): pin for i, pin in enumerate(plan["views"], 1)}
    if aliases is not None and not set(aliases) <= declared.keys():
        raise ValueError("Unknown visual input alias")
    views = [declared[k] for k in (declared if aliases is None else aliases)]
    row["input_views"] = [{k: v[k] for k in ("view_id", "match_revision")} for v in views]
    return {k: q.get(k) for k in ("domain", "pass", "zone")}


def draft_procedure(db, event_id, method, data):
    """Compare actual version inputs, while retaining separate case/run pins.

    Unversioned direct submissions are declared-only rehearsals. They cannot be
    combined with versioned runs. Input versions and media vary by specimen.
    """
    versions, pins = {}, {}
    for row in data:
        if row["source"] not in ("draft", "invalid_answer"):
            continue
        if row["method"] != method:
            raise ValueError("Draft method differs from the declared procedure")
        version = dict(method=method, origin=row["origin"], rule_revision=row["rule_revision"],
                       methodology=row["methodology"], provenance="declared_only")
        run_id = row["run_id"]
        if run_id is not None:
            manifest = _manifest(db, run_id)
            if (manifest["collection"] != event_id or manifest["method_version"] != row["methodology"]):
                raise ValueError("Draft run and methodology differ")
            settings = dict(manifest["settings"])
            if manifest["scope"].startswith("visual/"):
                version["visual_question"] = _visual_question(db, manifest, row)
                # The complete immutable manifest is addressable by run_id.
                settings.pop("plan")
                settings.pop("pins", None)
            version.update(provenance="run", software_version=manifest["software_version"],
                           method_version=manifest["method_version"], models=manifest["models"],
                           steps=manifest["steps"], settings_sha256=_digest(settings),
                           prompts=settings.get("prompts"), protocol=settings.get("protocol"),
                           register=settings.get("register"))
            pins[run_id] = dict(scope=manifest["scope"], input_version=manifest["input_version"],
                                sources=manifest["sources"], settings_sha256=_digest(manifest["settings"]))
        versions[_digest(version)] = version
    if len(versions) > 1:
        raise ValueError("Mixed draft procedure versions. Freeze each version separately.")
    return dict(version=next(iter(versions.values()), None),
                version_sha256=next(iter(versions), None), runs=pins)


_RESOLVED = ("present", "absent")


def _normalize(procedure, row, result):
    from ..values import interpret

    spec = procedure["scoring"]
    value = row.get("value")
    kind = spec["kind"]
    interpreted = interpret(dict(row, rule=procedure["rule"],
                                 status=row.get("recorded_status", row["status"])))
    if interpreted.unsupported and not (procedure["native_kind"] == "unknown" and kind != "unknown"):
        raise ValueError(interpreted.unsupported)
    result["partial"] = interpreted.partial
    if kind == "binary":
        return row["status"]
    if row["status"] == "absent":
        # An inspected exclusion has no value. It is never zero or a label.
        return None
    if not value:
        raise ValueError("missing_value")
    if interpreted.partial:
        raise ValueError("incomplete_identification")
    if kind == "ordinal" and "order" in spec and value not in spec["order"]:
        raise ValueError("unordered_level")
    if kind == "numeric":
        if procedure["native_kind"] == "numeric":
            q = interpreted.quantity
            result.update(unit=q.unit, dimension=q.dimension)
            if "unit" in spec and q.unit != spec["unit"]:
                raise ValueError("mismatched_unit")
            amount = str(q.amount)
        else:
            # Custom scalar questions use a bare JSON number in the declared unit.
            raw = json.loads(value)
            if type(raw) not in (int, float):
                raise ValueError("invalid_measurement")
            amount = value
        if not isfinite(float(amount)):
            raise ValueError("nonfinite_measurement")
        return amount
    if kind == "multilabel":
        if procedure["native_kind"] != "unknown":
            return sorted(interpreted.labels)
        labels = json.loads(value) if value.startswith("[") else value.split(spec["separator"])
        if not isinstance(labels, list) or not labels:
            raise ValueError("invalid_labels")
        text(*labels)
        if len(set(labels)) != len(labels):
            raise ValueError("duplicate_label")
        return sorted(labels)
    if interpreted.path:
        result["depth"] = interpreted.depth
        return " > ".join(interpreted.path)
    # Compare exact recorded terms only. A relationship inherits the roster's
    # ordered participants. No inverse, synonym or transformation is inferred.
    return value


def answer(procedure, row):
    """Keep exact answers, limitations and normalized values side by side."""
    spec = procedure["scoring"]
    status = row["status"]
    result = {k: row.get(k) for k in ("value", "qualifier", "alternatives", "missing", "uncertainty")}
    result.update({k: row.get(k) for k in ("feature_id", "rule_revision", "basis", "family_id",
                   "appearance_id", "entity_id", "region", "side", "state_id")})
    result.update(participants=row.get("participants", []), native_kind=procedure["native_kind"],
                  status=status, kind=spec["kind"], unit=spec.get("unit"),
                  qualified=any(row.get(k) for k in ("uncertainty", "alternatives", "missing")),
                  decision=status if status in (*_RESOLVED, "not_examined") else "abstain",
                  normalized=None, partial=False, issue=None)
    if status in _RESOLVED:
        try:
            result["normalized"] = _normalize(procedure, row, result)
        except ValueError as exc:
            result.update(decision="unscorable", issue=str(exc))
    return result


def answers(procedure, members, data):
    """One decision per counting unit, preserving every underlying slot."""
    indexed = {s["slot_id"]: s for s in data}
    result = {}
    for member in members:
        key = member["unit_id"]
        slots = [indexed[s] for s in member["slots"]]
        if key in result:
            raise ValueError("Duplicate review unit")
        # A description can be comparable even when it has no prevalence
        # test. For an explicit trait use only the counting policy's result.
        selected = procedure["proposition"]["value"] is not None
        status = member["status"] if selected else member["description_status"]
        row = slots[0] if len(slots) == 1 else dict(procedure["proposition"], value=None)
        a = answer(procedure, dict(row, status=status))
        a["appearance_id"] = member["appearance_id"]
        a["description_status"] = member["description_status"]
        if any(s["source"] == "invalid_answer" for s in slots):
            a.update(decision="unscorable", issue="invalid_answer")
        if len(slots) > 1 and a["kind"] != "binary" and status not in ("not_examined", "not_applicable"):
            a.update(decision="unscorable", issue="no_value_rollup")
        a.update(slots=member["slots"], revisions=member["revisions"])
        result[key] = a
    return result
