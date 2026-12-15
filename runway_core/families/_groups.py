"""D151 and D169–174. Compare measured memberships without transitive closure."""

from collections import Counter
from itertools import combinations

from research import metrics
from ..observations.storage import text
from ..styling.checks import fields, names
from ._evidence import RESOLVED, mapping, scope


def _cues(ev, family, definition):
    """A screen for further review. Common features never resolve a membership."""
    fields(definition, ("defining", "variation", "competitor", "alignment"), ("common",))
    text(definition["variation"], definition["competitor"], definition["alignment"])
    defining = mapping(definition["defining"])
    if any(value not in RESOLVED for value in defining.values()):
        raise ValueError("Name the expected status of each defining cue")
    common = definition.get("common", [])
    if common != []:
        names(common)
    questions = {}
    for name in names(list(defining) + common):
        q = questions[name] = ev.get(name)
        if q.data["family_id"] or q.data["policy"]["rollup"] != "direct":
            raise ValueError("Match scoped landmarks independently of membership or wider rollups")
    if len({q.pin["revision"] for q in questions.values()}) != len(questions):
        raise ValueError("Do not reuse a cue under a different alias")
    checks = {}
    for unit, member in family.members.items():
        readings, opposing, gaps = {}, [], []
        for alias, q in questions.items():
            target = family.aligned(q, unit)
            status = q.status(target)
            readings[alias] = dict(unit_id=target, status=status)
            if alias in defining:
                if status not in RESOLVED:
                    gaps.append(alias)
                elif status != defining[alias]:
                    opposing.append(alias)
        decision = family.status(unit)
        if decision == "not_applicable":
            screen = "excluded"
        elif opposing:
            screen = "contradiction"
        elif gaps:
            screen = "insufficient"
        else:
            screen = "candidate"
        conflict = ((screen == "contradiction" and decision == "present")
                    or (screen == "candidate" and decision == "absent"))
        if conflict:
            ev.cases["unresolved"].add(member["appearance_id"])
            ev.cases["counterexamples"].add(member["appearance_id"])
        checks[unit] = dict(screen=screen, decision=decision, review_disagreement=conflict,
                            cues=readings, opposing=opposing, unresolved=gaps)
    return checks


def _profile(ev, q, definition):
    supported, excluded, unknown, opposed = [], [], [], []
    for unit, member in q.members.items():
        look = member["appearance_id"]
        status = q.status(unit)
        if status == "present":
            supported.append(unit)
            ev.cases["support"].add(look)
        elif status == "absent":
            opposed.append(unit)
            ev.cases["counterexamples"].add(look)
        elif status == "not_applicable":
            excluded.append(unit)
        else:
            unknown.append(unit)
            ev.cases["unresolved"].add(look)
    result = dict(family_id=q.data["family_id"], declared_level=q.data["level"],
                  supported=sorted(supported), contradictions=sorted(opposed),
                  unresolved=sorted(unknown), excluded=sorted(excluded),
                  appearances=sorted({q.members[u]["appearance_id"] for u in supported}),
                  supported_count=len(supported) if not q.withheld and q.audit["counts"]["eligible"] else None)
    if definition is not None:
        checks = result["screen"] = _cues(ev, q, definition)
        # Compare how common each landmark is among aligned candidates
        # and among the reviewed counterexamples. Missing cues stay open.
        result["cue_counts"] = {
            alias: {label: dict(Counter(checks[u]["cues"][alias]["status"] for u in cases))
                    for label, cases in (("supported", supported), ("opposed", opposed), ("open", unknown))}
            for alias in list(definition["defining"]) + definition.get("common", [])}
    return result


def _pairs(questions, profiles, units):
    for a, b in combinations(sorted(units), 2):
        shared, opposed, unresolved, candidates = [], [], [], []
        for name, q in questions.items():
            states = {q.status(a), q.status(b)}
            if states == {"present"}:
                shared.append(name)
            elif states == RESOLVED:
                opposed.append(name)
            elif "not_applicable" not in states and not states <= RESOLVED:
                unresolved.append(name)
            checks = profiles[name].get("screen")
            if checks and checks[a]["screen"] == checks[b]["screen"] == "candidate":
                candidates.append(name)
        yield dict(units=[a, b], shared=shared, opposed=opposed,
                   unresolved=unresolved, shared_candidates=candidates)


def _variant_status(statuses):
    """A recurring execution gets one assessment. Do not vote across repeats."""
    states = set(statuses) - {"not_applicable"}
    if not states:
        return "not_applicable"
    if "conflicting" in states or RESOLVED <= states:
        return "conflicting"
    if len(states) == 1:
        return states.pop()
    return "indeterminate"


def _aggregate(statuses, mode):
    states = set(statuses) - {"not_applicable"}
    if not states:
        return "not_applicable"
    decisive = "present" if mode == "any" else "absent"
    if decisive in states:
        return decisive
    if states - RESOLVED:
        return "indeterminate"
    return "absent" if mode == "any" else "present"


def _design(base, variants, questions, profiles, trait):
    q = questions[base]
    members = profiles[base]["supported"]
    assigned, unresolved, inconsistent, executions = {}, set(), {}, {}
    for name in variants:
        variant = questions[name]
        # No implicit parent membership. Preserve contradictions across levels.
        orphan = sorted(set(profiles[name]["supported"]) - set(members))
        if orphan:
            inconsistent[name] = orphan
        units = []
        for unit in members:
            status = variant.status(unit)
            if status == "present":
                assigned.setdefault(unit, []).append(name)
                units.append(unit)
            elif status not in ("not_applicable", "absent"):
                unresolved.add(unit)
        if not units:
            continue
        record = dict(units=units, appearances=sorted({q.members[u]["appearance_id"] for u in units}))
        if trait:
            record["trait_units"] = {u: q.aligned(trait, u) for u in units}
            readings = {u: trait.status(k) for u, k in record["trait_units"].items()}
            record.update(readings=readings, status=_variant_status(readings.values()))
        executions[name] = record
    unassigned = sorted(set(members) - set(assigned))
    overlaps = {u: labels for u, labels in assigned.items() if len(labels) > 1}
    gaps = set(unassigned) | set(overlaps) | unresolved
    result = dict(units=members, appearances=profiles[base]["appearances"],
                  variants=executions, supported_variant_count=(
                      len(executions) if executions and not overlaps and not inconsistent else None),
                  unassigned=unassigned, overlaps=overlaps, unresolved=sorted(unresolved),
                  variant_without_supported_base=inconsistent)
    if trait and members:
        states = [r["status"] for r in executions.values()]
        if gaps or inconsistent or profiles[base]["unresolved"]:
            states.append("indeterminate")
        if overlaps or inconsistent:
            # These labels do not define distinct, compatible executions here.
            states = ["indeterminate"]
        for mode in ("any", "all"):
            result[mode] = _aggregate(states, mode)
    return result


def _prevalence(designs, mode, name):
    statuses = {base: result[mode] for base, result in designs.items() if mode in result}
    rows = [metrics.Reading(base, status, negative_supported=status == "absent")
            for base, status in statuses.items()]
    count = metrics.prevalence(statuses, rows, scope=name, feature=mode + " eligible variant").as_dict()
    count["missing_ids"] = list(count["missing_ids"])
    return dict(count, unit="supported named base design", statuses=statuses)


def _grouping(name, plan, questions, profiles, trait):
    first = next(iter(questions.values()))
    used = set()
    for base, variants in mapping(plan).items():
        if variants != []:
            names(variants)
        if set(variants) & (used | plan.keys()):
            raise ValueError("A variant must have one named parent within a grouping")
        used.update(variants)
    aliases = used | plan.keys()
    if aliases - questions.keys():
        raise ValueError("Groupings need measured membership for every base and variant")
    if (any(questions[b].data["level"] != "base_design" for b in plan)
            or any(questions[v].data["level"] != "variant" for v in used)):
        raise ValueError("Declare base_design and variant levels on their respective membership rosters")
    if any(questions[a].withheld for a in aliases):
        return dict(withheld_reason="A membership measurement is withheld.", supported_design_count=None)
    usable = trait if trait and not trait.withheld else None
    designs = {base: _design(base, variants, questions, profiles, usable) for base, variants in plan.items()}
    assigned = {u: [b for b in plan if u in designs[b]["units"]] for u in first.members}
    n = sum(bool(d["units"]) for d in designs.values())
    result = dict(designs=designs, supported_design_count=n if any(
                      questions[b].audit["counts"]["eligible"] for b in plan) else None,
                  singletons=[b for b, d in designs.items() if len(d["units"]) == 1],
                  overlaps={u: labels for u, labels in assigned.items() if len(labels) > 1},
                  unassigned=sorted(u for u, labels in assigned.items() if not labels and
                                    any(questions[b].status(u) != "not_applicable" for b in plan)),
                  unresolved={b: profiles[b]["unresolved"] for b in plan if profiles[b]["unresolved"]},
                  covered_appearances=sorted({first.members[u]["appearance_id"] for u in assigned if assigned[u]}))
    if result["overlaps"]:
        result.update(supported_design_count=None, withheld_reason=(
            "Overlapping base assignments need separate plans before counting distinct designs."))
    elif trait:
        if trait.withheld:
            result["withheld_reason"] = trait.withheld
        else:
            result["prevalence"] = {mode: _prevalence(designs, mode, name) for mode in ("any", "all")}
    return result


def _sensitivity(groupings, pairs):
    for left, right in combinations(groupings, 2):
        a, b = groupings[left], groupings[right]
        comparison = dict(first=left, second=right)
        if a["supported_design_count"] is None or b["supported_design_count"] is None:
            yield dict(comparison, withheld_reason="Unreconciled membership")
            continue
        splits, merges, open_pairs = [], [], []
        for pair in pairs:
            def relation(group):
                keys = set(group["designs"])
                if keys.intersection(pair["shared"]):
                    return "shared"
                if keys.intersection(pair["unresolved"]):
                    return "open"
                if all(any(u in d["units"] for d in group["designs"].values()) for u in pair["units"]):
                    return "separate"
                return "open"

            before, after = relation(a), relation(b)
            if "open" in (before, after):
                open_pairs.append(pair["units"])
            elif before != after:
                (splits if before == "shared" else merges).append(pair["units"])
        yield dict(comparison, split_pairs=splits, merged_pairs=merges, open_pairs=open_pairs,
                   design_count_change=b["supported_design_count"] - a["supported_design_count"],
                   same_covered_appearances=a["covered_appearances"] == b["covered_appearances"])


def families(ev, request):
    fields(request, ("kind", "memberships"), ("definitions", "groupings", "trait"))
    questions = {name: ev.get(name) for name in names(request["memberships"])}
    if any(q.data["feature_id"] != "family_membership" or not q.data["family_id"]
           or q.data["value"] is not None for q in questions.values()):
        raise ValueError("Use named family_membership questions")
    if len({q.data["family_id"] for q in questions.values()}) != len(questions):
        raise ValueError("One measurement per named group")
    first = next(iter(questions.values()))
    for q in questions.values():
        if q.data["policy"]["rollup"] != "direct" and ("definitions" in request or "groupings" in request):
            raise ValueError("Use direct target measurements to compare designs")
        if (q.data["unit"] != first.data["unit"] or q.audit["assignment"] != first.audit["assignment"]
                or q.members.keys() != first.members.keys()
                or q.rows.keys() != first.rows.keys()
                or any(scope(row) != scope(first.rows[s]) or row.get("owner_id") != first.rows[s].get("owner_id")
                       for s, row in q.rows.items())
                or q.at != first.at):
            raise ValueError("Align candidate rosters and eligibility scenarios before comparing groups")
    defs = request.get("definitions", {})
    if not isinstance(defs, dict) or defs.keys() - questions.keys() or any(not d for d in defs.values()):
        raise ValueError("Define only the requested membership screens")
    profiles = {a: _profile(ev, q, defs.get(a)) for a, q in questions.items()}
    units = sorted(first.members)
    pairs = list(_pairs(questions, profiles, units))
    assigned = {u: [a for a, q in questions.items() if q.status(u) == "present"] for u in units}
    result = dict(unit=first.data["unit"], profiles=profiles, pairs=pairs,
                  coverage=dict(candidate_members=len(units), measured_groups=len(questions)),
                  overlapping_memberships={u: v for u, v in assigned.items() if len(v) > 1},
                  unassigned=[u for u in units if not assigned[u] and
                              any(q.status(u) != "not_applicable" for q in questions.values())],
                  partition_established=False)
    ev.limits.append("Each profile covers its measured candidates. Shared landmarks nominate comparisons "
                     "only. No partition, physical reuse or extra execution follows from resemblance.")
    if first.data["policy"]["rollup"] != "direct":
        ev.limits.append("Overlap on a broader unit can involve different components or states.")
    if "groupings" in request:
        trait = ev.get(request["trait"]) if "trait" in request else None
        if trait and (trait.data["family_id"] or trait.data["policy"]["rollup"] != "direct"):
            raise ValueError("Select a separate, directly measured trait")
        plans = mapping(request["groupings"])
        groups = {k: _grouping(k, v, questions, profiles, trait) for k, v in plans.items()}
        for group in groups.values():
            open_units = set(group.get("overlaps", {}))
            for design in group.get("designs", {}).values():
                open_units.update(design["overlaps"])
                for orphans in design["variant_without_supported_base"].values():
                    open_units.update(orphans)
                if trait and not trait.withheld:
                    open_units.update(design["unassigned"])
                    for execution in design["variants"].values():
                        if execution["status"] not in (*RESOLVED, "not_applicable"):
                            open_units.update(execution["units"])
            ev.cases["unresolved"].update(first.members[u]["appearance_id"] for u in open_units)
            if group.get("withheld_reason"):
                ev.limits.append(group["withheld_reason"])
        result.update(groupings=groups, sensitivity=list(_sensitivity(groups, pairs)))
        ev.limits.append("Groupings are supplied analytical hypotheses. Base and variant roles are declared "
                         "in each plan. Counts cover supported named groups only. Missing assignments stay "
                         "open. A changed denominator requires a separate calculation.")
        if trait:
            ev.limits.append("Any and all concern eligible executions per supported base. A repeated "
                             "execution needs consistent trait answers. Bounds cover missing classifications "
                             "within that population only.")
    elif "trait" in request:
        raise ValueError("Variant measures need explicit base and variant groups")
    return result
