"""Directed, provisional comparisons of named evidence, independent of runway order."""

from collections import defaultdict

from .. import dependencies, observations, values
from ..observations.storage import atomic, text, token
from ..styling.checks import fields, names
from ._evidence import RESOLVED, mapping, snapshot


def _uninterrupted(db, event, rows):
    """A cut between separately valid clips can break a proposed action."""
    from ..styling.transformations import _intervals
    from ..visual.evidence import subject_track

    before, action, after = (_intervals(db, row) for row in rows)
    for key in before.keys() & action.keys() & after.keys():
        if before[key][1] < action[key][0] < action[key][1] < after[key][0]:
            first = before[key][0]
            last = max(after[key][0], after[key][1] - 1)
            if (subject_track(db, event, *key, "frame", first)
                    == subject_track(db, event, *key, "frame", last)):
                return
    raise ValueError("Check for cuts between the named states and action")


@atomic
def with_transitions(db, dataset, pins):
    """Attach checked styling drafts for before/action/after links only.

    The base dataset and each transformation must be current together.
    Reuse the existing continuous-track, ordinal and participant checks.
    A draft itself never replaces a measurement of any of the three readings.
    """
    from .. import collection
    from ..styling.transformations import _transition, _endpoint

    event = dataset["event_id"]
    fresh = collection.build(db, event, {a: q["pin"] for a, q in dataset["questions"].items()},
                             scenarios={a: q["scenario"] for a, q in dataset["questions"].items()})
    if any(dataset[k] != fresh[k] for k in ("event_id", "appearances", "questions")):
        raise ValueError("Stale measurement dataset")
    if not isinstance(pins, list) or not pins:
        raise ValueError("Supply typed observation transformation pins")
    checked = []
    for pin in pins:
        if not isinstance(pin, dict) or pin != dependencies.observation(
                event, pin.get("revision"), kind="transformation"):
            raise ValueError("Expected an observation transformation pin")
        revision = pin["revision"]
        token(revision)
        if any(record["pin"] == pin for record in checked):
            raise ValueError("Duplicate transformation pin")
        draft = observations.detail(db, event, revision)
        p = draft.get("payload", {})
        if (draft["pin"] != pin or not draft["current"] or draft["method"] != "styling-comparison-v1"
                or p.get("stage") != "draft" or p.get("reference_kind") != "earlier_state"
                or p.get("relationship") != "demonstrated_reconfiguration"):
            raise ValueError("Expected a current provisional styling transition")
        before, after = p["baseline"], p["target"]
        action = p["contributions"]["presentation"]["action_revision"]
        revisions = [before["revision_id"], action, after["revision_id"]]
        roles = {d["pin"]["revision"]: d["role"] for d in draft["dependencies"]
                 if d["pin"]["namespace"] == "observation" and d["pin"]["kind"] == "observation"}
        if [roles.get(r) for r in revisions] != ["reference", "support", "support"]:
            raise ValueError("Unpinned transition endpoints or action")
        rows = [observations.detail(db, event, r) for r in revisions]
        if (any(not r["current"] or r["stage"] != "adjudication" or r["origin"] != "human"
                or r["basis"] != "visual" or r["status"] not in RESOLVED for r in rows)
                or before != _endpoint(rows[0]) or after != _endpoint(rows[2])
                or before["entity_id"] != after["entity_id"]
                or any(before[k] != after[k] for k in ("appearance_id", "region", "side"))):
            raise ValueError("Use matched, resolved, adjudicated visual endpoints and intervention")
        _transition(db, *rows)
        _uninterrupted(db, event, rows)
        checked.append(dict(pin=pin, revisions=revisions,
                            challenges=[d["pin"] for d in draft["dependencies"] if d["role"] == "challenge"]))
    return snapshot(dict(dataset, transitions=checked))


def _node(questions, targets):
    fields(targets, questions.keys())
    identity, cells, states = None, {}, set()
    for alias, q in questions.items():
        target = targets[alias]
        if target is None:
            cells[alias] = None
            continue
        text(target)
        if target not in q.targets:
            raise ValueError("Unknown target for " + alias)
        row = cells[alias] = q.targets[target]
        participant = (row["appearance_id"], row.get("subject_id"), row["entity_id"], row["state_id"])
        if not row["entity_id"] or (identity is not None and identity != participant):
            raise ValueError("Keep one identified participant and worn state per comparison node")
        opp = q.opps[row["slot_id"]]
        if not opp["exclusion"] and row["source"] == "adjudication":
            states.update(opp["states"])
        identity = participant
    if identity is None:
        raise ValueError("Name at least one endpoint target")
    if len(states) > 1:
        raise ValueError("Align the states evidenced at each node")
    return identity, cells


def _endpoint(q, row):
    if not row:
        return dict(status="not_examined"), None
    slot = row["slot_id"]
    opp, member = q.opps[slot], q.members[q.at[slot]]
    info = dict(target_id=row["target_id"], slot_id=slot, unit_id=member["unit_id"],
                status=opp["status"], exclusion=opp["exclusion"],
                appearance_id=row["appearance_id"], entity_id=row["entity_id"], state_id=row["state_id"],
                participants=row["participants"], region=row["region"], side=row["side"])
    if (opp["exclusion"] or row["source"] != "adjudication" or row["status"] not in RESOLVED
            or member["description_status"] not in RESOLVED
            or member["description_status"] != row["status"]
            or "Reconcile this recording definition" in (q.data["policy"]["withheld_reason"] or "")):
        return info, None
    info.update(value=row["value"], observation=dependencies.observation(q.pin["event_id"], row["revision_id"]))
    # Align local identity and projection explicitly at the link before
    # comparing answers. Do not ask value comparison to infer object identity.
    answer = values.interpret_answer(row["feature_id"], row["qualifier"], row["status"], row["value"],
                                     basis=row["basis"], alternatives=row["alternatives"],
                                     missing=row.get("missing"), rule_revision=row["rule_revision"])
    return info, answer


def _difference(q, start, end, aligned):
    baseline, left = _endpoint(q, start)
    target, right = _endpoint(q, end)
    result = dict(start=baseline, end=target, status="unassessable")
    if not left or not right:
        return dict(result, reason="Missing, excluded or unresolved scoped evidence")
    if (any(start[k] != end[k] for k in ("entity_kind", "region", "side"))
            or len(start["participants"]) != len(end["participants"])
            or (start["appearance_id"] == end["appearance_id"] and start["entity_id"] == end["entity_id"]
                and start["participants"] != end["participants"])):
        return dict(result, reason="Participant type, region, side or roles differ")
    delta = values.compare_answers(right, left, matched_endpoints=aligned)
    result["reason"] = delta.reason
    if delta.equal is None:
        return result
    result.update(status="invariant" if delta.equal else "changed",
                  direction="unchanged" if delta.equal else "reference_to_target")
    if delta.difference is not None:
        result.update(delta=str(delta.difference), unit=delta.unit,
                      direction=_direction(delta.difference))
    elif delta.order is not None:
        result["direction"] = _direction(delta.order)
    elif delta.presence_equal is False:
        result["direction"] = "gained" if right.present else "lost"
    if left.labels and right.labels:
        result.update(retained=sorted(delta.shared), gained=sorted(delta.left_only),
                      lost=sorted(delta.right_only))
    return result


def _direction(number):
    return "increase" if number > 0 else "decrease" if number < 0 else "unchanged"


def _substitution(spec, questions, diffs, nodes):
    fields(spec, ("identity", "role"))
    identity, role = spec["identity"], spec["role"]
    role_feature = questions[role].data["feature_id"]
    if (questions[identity].data["feature_id"] != "garments_identity"
            or role_feature not in ("styling_role", "garments_carried_role", "garments_bag_placement")):
        raise ValueError("Substitution requires measured identity and role or placement")
    if (diffs[identity]["status"] != "changed" or diffs[role]["status"] != "invariant"
            or any(diffs[a][k]["status"] != "present" for k in ("start", "end") for a in (identity, role))
            or nodes[0][0][2] == nodes[1][0][2]):
        return "unresolved"
    for _, node in nodes:
        def views(alias):
            return {e["view_id"] for e in node[alias]["evidence"]
                    if e["role"] == "support" and e["visibility"] == "clear"}

        if not views(identity).intersection(views(role)):
            return "unresolved"
    return "same_position" if role_feature == "garments_bag_placement" else "same_role"


def _observed(ev, link, diffs):
    fields(link, ("pin", "axis", "action"))
    pin = link["pin"]
    token(pin["revision"])
    if pin != dependencies.observation(ev.event, pin["revision"], kind="transformation"):
        raise ValueError("Wrong transformation pin")
    found = [d for d in ev.data.get("transitions", []) if d["pin"] == pin]
    if len(found) != 1:
        raise ValueError("Use with_transitions to verify the styling draft on the work database")
    draft = found[0]
    first, action, last = draft["revisions"]
    diff = diffs[link["axis"]]
    if (diff["status"] != "changed" or diff["start"]["observation"]["revision"] != first
            or diff["end"]["observation"]["revision"] != last):
        raise ValueError("Unmatched or reversed before/after evidence")
    q = ev.get(link["action"])
    if q.data["feature_id"] != "styling_action":
        raise ValueError("Expected the intervention measurement")
    matches = [r for r in q.rows.values() if r["revision_id"] == action and _endpoint(q, r)[1]]
    if len(matches) != 1 or matches[0]["status"] != "present":
        raise ValueError("Action missing or excluded from the selected scenario")
    ev.extra.append(pin)
    return dict(stage="draft", pin=pin, challenges=draft["challenges"],
                action=dependencies.observation(ev.event, action), value=matches[0]["value"])


def _link(ev, questions, nodes, link, substitution):
    fields(link, ("reference", "target", "selection", "alignment", "alternative"),
           ("disputed", "matched_endpoints", "transition"))
    text(link["selection"], link["alignment"], link["alternative"])
    if "disputed" in link:
        text(link["disputed"])
    if "matched_endpoints" in link and type(link["matched_endpoints"]) is not bool:
        raise ValueError("Explicitly confirm or reject projection alignment")
    start, end = link["reference"], link["target"]
    text(start, end)
    if start == end or start not in nodes or end not in nodes:
        raise ValueError("Specify two distinct named nodes")
    before, after = nodes[start], nodes[end]
    diffs = {name: _difference(q, before[1][name], after[1][name], link.get("matched_endpoints"))
             for name, q in questions.items()}
    record = dict(reference=start, target=end, selection=link["selection"], alignment=link["alignment"],
                  alternative=link["alternative"], disputed=link.get("disputed"), relationship="analytical_comparison",
                  direction_basis="chosen reference", differences=diffs)
    for status in ("invariant", "changed", "unassessable"):
        record[status] = [k for k, d in diffs.items() if d["status"] == status]
    if substitution is not None:
        record["substitution"] = _substitution(substitution, questions, diffs, [before, after])
    if "transition" in link:
        draft = _observed(ev, link["transition"], diffs)
        record.update(transition=draft, relationship="demonstrated_reconfiguration",
                      direction_basis="matched states and witnessed action on one continuous track")
    if (link.get("disputed") or record["unassessable"] or record.get("substitution") == "unresolved"
            or record.get("transition", {}).get("challenges")):
        status = "unresolved"
    elif record["changed"]:
        status = "contrast"
    else:
        status = "repetition"
    ev.cases[{"unresolved": "unresolved", "contrast": "support", "repetition": "counterexamples"}[
        status]].update((before[0][0], after[0][0]))
    return dict(record, status=status)


def _reachable(links, start, end, omitted):
    edges = defaultdict(set)
    for key, link in links.items():
        if key not in omitted:
            edges[link["reference"]].add(link["target"])
    todo, seen = [start], {start}
    while todo:
        node = todo.pop()
        if end in edges[node]:
            return True
        for other in edges[node] - seen:
            seen.add(other)
            todo.append(other)
    return False


def _sensitivity(links, path):
    names(path)
    pairs = [(links[k]["reference"], links[k]["target"]) for k in path]
    if any(a[1] != b[0] for a, b in zip(pairs, pairs[1:])):
        raise ValueError("A directed path needs consecutive matching endpoints")
    start, end = pairs[0][0], pairs[-1][1]
    disputed = {key for key, link in links.items() if link["status"] == "unresolved"}
    return dict(links=path, start=start, end=end, return_to_reference=start == end,
                uninterrupted_without_uncertain=not disputed.intersection(path),
                endpoints_connected_without_uncertain=_reachable(links, start, end, disputed),
                remove_one={key: dict(path_intact=key not in path,
                                      endpoints_connected=_reachable(links, start, end, {key}))
                            for key in sorted(disputed)})


def _operations(links, axes):
    occurrences = defaultdict(list)
    for key, link in links.items():
        for alias in link["changed"]:
            d = link["differences"][alias]
            operation = (alias, d["direction"])
            if d["direction"] == "reference_to_target":
                operation += (d["start"]["value"], d["end"]["value"])
            occurrences[operation].append(key)
    rows = []
    for operation, keys in occurrences.items():
        clear = [key for key in keys if links[key]["status"] != "unresolved"]
        rows.append(dict(axis=operation[0], dimension=axes[operation[0]], direction=operation[1],
                         values=list(operation[2:]),
                         links=keys, undisputed_links=clear, repeated=len(clear) > 1))
    return rows


def _recorded_operations(questions, nodes):
    """Preserve D16 operation descriptions even where they are invariant."""
    from ..styling.operations import BUILT_IN

    for alias, q in questions.items():
        if q.data["policy"]["value_kind"] != "transformation":
            continue
        groups = defaultdict(dict)
        for name, (_, cells) in nodes.items():
            info, answer = _endpoint(q, cells[alias])
            if answer and answer.present and answer.value and not (answer.unsupported or answer.partial):
                groups[answer.value].setdefault(info["unit_id"], []).append(name)
        for value, units in groups.items():
            yield dict(axis=alias, operation=value, nodes_by_member=units,
                       repeated_across_members=len(units) > 1,
                       contribution="built_in" if value.replace(" ", "_") in BUILT_IN else "unresolved")


def transformations(ev, request):
    fields(request, ("kind", "axes", "nodes", "links"), ("paths", "substitution"))
    questions = {}
    for name, dimension in mapping(request["axes"]).items():
        q = questions[name] = ev.get(name)
        if dimension not in ("component", "execution", "presentation", "motion", "composition"):
            raise ValueError("Specify the dimension of each comparison")
        if q.data["family_id"] or q.data["policy"]["rollup"] != "direct":
            raise ValueError("Use direct descriptive measurements for comparison endpoints")
        feature = q.data["feature_id"]
        if ((feature.startswith("styling_") and feature != "styling_operation"
             or feature in {"bag_support", "garments_bag_placement", "garments_bag_other_load",
                            "layering", "interaction"})
                and dimension not in ("presentation", "composition", "motion")):
            raise ValueError("Worn states do not identify an execution")
        if dimension == "motion" and feature != "styling_motion":
            raise ValueError("A motion comparison needs measured movement")
    if len({q.pin["revision"] for q in questions.values()}) != len(questions):
        raise ValueError("Use each measured axis once")
    nodes = {key: _node(questions, v) for key, v in mapping(request["nodes"]).items()}
    if len({identity for identity, _ in nodes.values()}) != len(nodes):
        raise ValueError("Reuse the same node for one participant in one state")
    links = {}
    edges = set()
    for key, spec in mapping(request["links"]).items():
        link = links[key] = _link(ev, questions, nodes, spec, request.get("substitution"))
        edge = link["reference"], link["target"]
        if edge in edges:
            raise ValueError("Repeated directed comparison")
        edges.add(edge)
    if set(nodes) != {node for edge in edges for node in edge}:
        raise ValueError("Unused comparison node")
    paths = {k: _sensitivity(links, p) for k, p in request.get("paths", {}).items()}
    text(*paths)
    ev.limits.append("Provisional comparisons only. Directions follow named references except for "
                     "checked continuous interventions. No runway order, design history, physical reuse, "
                     "intent or new manufactured variant is inferred.")
    ev.limits.append("Alignment and dimensions are supplied for this comparison. Differences refer to "
                     "the selected scoped descriptions. Repeated differences count directed comparisons, "
                     "not independent events. Alternative routes establish connectivity only.")
    return dict(unit="named directed comparison", stage="draft", links=links, paths=paths,
                operations=_operations(links, request["axes"]), axes=request["axes"],
                recorded_operations=list(_recorded_operations(questions, nodes)),
                coverage=dict(requested_links=len(links),
                              complete_links=sum(l["status"] != "unresolved" for l in links.values()),
                              participants_in_state=len(nodes)))
