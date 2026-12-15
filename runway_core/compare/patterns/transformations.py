"""D145, D169–174. Match analytical contrasts, never local identifiers."""

from ... import families, values
from ...cooccurrence.roster import SYMMETRIC
from ...observations.storage import text
from ...styling.checks import fields, names
from . import CASES, SIDES


def _mapping(data):
    if not isinstance(data, dict) or not data:
        raise ValueError("Expected a nonempty mapping")
    text(*data)
    return data


def axes_and_actions(request):
    fields(request, ("kind", "axes", "correspondences", *SIDES), ("purpose",))
    common = set(_mapping(request["axes"]))
    for side in SIDES:
        spec = request[side]
        fields(spec, ("nodes", "links"), ("paths",))
        for link in _mapping(spec["links"]).values():
            if "transition" in link:
                action = link["transition"]["action"]
                text(action)
                common.add(action)
    return sorted(common)


def _local(data, axes, spec, aliases):
    """Translate common question roles. All endpoint IDs stay in their own event."""
    local = dict(kind="transformations", axes={aliases[k]: d for k, d in axes.items()},
                 nodes={}, links={}, paths=spec.get("paths", {}))
    for key, node in _mapping(spec["nodes"]).items():
        fields(node, axes.keys())
        local["nodes"][key] = {aliases[k]: node[k] for k in axes}
    for key, link in spec["links"].items():
        item = local["links"][key] = dict(link)
        if "transition" in link:
            t = link["transition"]
            item["transition"] = dict(t, axis=aliases[t["axis"]], action=aliases[t["action"]])
    result, = families.analyze(data, local)["results"]
    return result


def _roles(endpoint, feature, mapping):
    participants = endpoint["participants"]
    if not participants:
        if not mapping:
            return []
        participants = [endpoint["entity_id"]]
    if not set(participants) <= mapping.keys():
        raise ValueError("Declare the role of each local participant")
    roles = names([mapping[k] for k in participants])
    return sorted(roles) if feature in SYMMETRIC else roles


def _answer(question, reading, proof):
    # Local pins and participant bindings have already been checked. Scope
    # across events is the declared axis, region, side and ordered roles.
    return values.interpret_answer(
        question["feature_id"], question["qualifier"], reading["status"], reading["value"],
        basis="visual", alternatives=proof["alternatives"], missing=proof["missing"])


def _compare_axis(spec, axis, endpoints, roles):
    result = dict(dimension=axis, outcome="unassessable")
    # Phase 6 flags an entire link when any axis is unknown. Keep its other
    # scoped descriptions unless the comparison itself has been challenged.
    if any(link["disputed"] or link.get("transition", {}).get("challenges")
           or alias in link["unassessable"] for link, alias, _ in endpoints):
        return dict(result, reason="Incomplete, disputed or challenged link")
    signatures, differences = [], {}
    for position in ("start", "end"):
        answers = []
        for side, (link, alias, summary) in zip(SIDES, endpoints):
            q = summary["evidence"][alias]
            item = link["differences"][alias][position]
            proof = next(slot for slot in q["slots"] if slot["slot_id"] == item["slot_id"])
            role = _roles(item, q["feature_id"], roles[side])
            signatures.append((proof["entity_kind"], item["region"], item["side"], role))
            answers.append(_answer(q, item, proof))
        delta = values.compare_answers(*answers, matched_endpoints=spec.get("matched_endpoints"))
        differences[position] = dict(outcome=delta.outcome, reason=delta.reason)
    if any(signature != signatures[0] for signature in signatures):
        return dict(result, reason="Participant kind, region, side or ordered roles differ")
    result.update(roles=signatures[0][-1], alignment=differences)
    if differences["start"]["outcome"] != "equal":
        return dict(result, reason="Different or unassessable reference descriptions")
    first = answers[0]
    qualified_reference = (first.qualifier_role == "reference" or
                           first.feature_id == "styling_operation" and
                           first.qualifier not in values.feature_spec(first.feature_id).terms)
    if qualified_reference and first.qualifier and first.qualifier != spec["reference"]:
        return dict(result, reason="Qualifier names a different reference")
    if differences["end"]["outcome"] == "unequal":
        return dict(result, outcome="different_targets")
    if differences["end"]["outcome"] != "equal":
        return dict(result, reason="Unassessable target comparison")
    if not first.present:
        return dict(result, outcome="both_absent")

    if first.kind == "transformation":
        # Use Phase 6's accepted operation records, separately from differences
        # in presentation or from changes between two operation descriptions.
        for link, alias, summary in endpoints:
            unit = link["differences"][alias]["end"]["unit_id"]
            records = [r for r in summary["recorded_operations"] if r["axis"] == alias
                       and r["operation"] == first.value
                       and link["target"] in r["nodes_by_member"].get(unit, [])]
            if len(records) != 1:
                return dict(result, reason="Incomplete operation description")
        if first.value.replace(" ", "_") == "surface_resemblance":
            return dict(result, outcome="resemblance")
        return dict(result, outcome="shared_operation", operation=first.value,
                    contribution=records[0]["contribution"])
    changed = [link["differences"][alias] for link, alias, _ in endpoints]
    if all(d["status"] == "changed" for d in changed) and changed[0]["direction"] == changed[1]["direction"]:
        return dict(result, outcome="shared_change", direction=changed[0]["direction"])
    return dict(result, outcome="resemblance")


def _looks(link):
    return sorted({axis[k]["appearance_id"] for axis in link["differences"].values()
                   for k in ("start", "end") if "appearance_id" in axis[k]})


def _cases(outcome):
    if outcome in ("different_targets", "both_absent"):
        return "counterexamples"
    if outcome == "unassessable":
        return "unresolved"
    return "support"


def transformations(pair, request, aliases):
    within = {s: _local(pair[s], request["axes"], request[s], aliases[s]) for s in SIDES}
    results, seen = {}, set()
    cases = {key: {s: set() for s in SIDES} for key in CASES}
    assessed = 0
    for key, spec in sorted(_mapping(request["correspondences"]).items()):
        fields(spec, (*SIDES, "reference", "alignment", "alternative"), ("roles", "matched_endpoints"))
        text(spec["reference"], spec["alignment"], spec["alternative"], *[spec[s] for s in SIDES])
        if "matched_endpoints" in spec and type(spec["matched_endpoints"]) is not bool:
            raise ValueError("Confirm projection alignment with a boolean")
        roles = spec.get("roles", {s: {} for s in SIDES})
        fields(roles, SIDES)
        links, looks = {}, {}
        for side in SIDES:
            if not isinstance(roles[side], dict):
                raise ValueError("Map local participants to roles")
            text(*roles[side], *roles[side].values())
            summary = within[side]["summary"]
            link = links[side] = summary["links"][spec[side]]
            looks[side] = _looks(link)
        pair_key = (spec["left"], spec["right"])
        if pair_key in seen:
            raise ValueError("Repeated correspondence")
        seen.add(pair_key)
        results[key] = dict(spec, appearances=looks, axes={},
                            direction_basis={s: links[s]["direction_basis"] for s in SIDES})
        for name, dimension in sorted(request["axes"].items()):
            endpoints = [(links[s], aliases[s][name], within[s]["summary"])
                         for s in SIDES]
            result = _compare_axis(spec, dimension, endpoints, roles)
            results[key]["axes"][name] = result
            role = _cases(result["outcome"])
            assessed += int(role != "unresolved")
            for side in SIDES:
                cases[role][side].update(looks[side])
    if any({pair_key[i] for pair_key in seen} != within[s]["summary"]["links"].keys()
           for i, s in enumerate(SIDES)):
        raise ValueError("Name every selected link in a correspondence")
    summary = dict(unit="axis of a named link correspondence", assessed_axes=assessed,
                   requested_axes=len(results) * len(request["axes"]), correspondences=results)
    cases = {key: {s: sorted(groups[s]) for s in SIDES} for key, groups in cases.items()}
    limits = [
        "Correspondences, references and role assignments are declared analytical choices. "
        "Each outcome concerns one axis of selected links. They can share participants.",
        "A common description or change does not establish a shared design, intervention, "
        "influence or development history. An inspected absence cannot prove removal.",
        "Styling, execution and component comparisons remain separate. Only a checked transition "
        "records a witnessed action within its event. No cross-event chronology is inferred.",
    ]
    return within, summary, cases, limits
