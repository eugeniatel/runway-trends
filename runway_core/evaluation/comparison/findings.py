"""D175–180. Correspondence is supplied explicitly, never derived from prose."""

from collections import defaultdict

from ...observations.storage import text
from ...synthesis.replay import distinct_ids
from ...visual.adapters import fields
from .readings import mapping, ratio

QUEUES = ("synthesis", "investigation")
CASES = ("support", "counterexamples", "material")


def validate_claims(claims, roster):
    mapping(claims)
    for item in claims.values():
        fields(item, ("key", "status", "scope", "claim_type", "wording", "qualifiers", *CASES),
               ("duplicate_of",))
        text(item["scope"], item["claim_type"], item["wording"])
        if item["key"] is not None:
            text(item["key"])
        if item["status"] not in ("supported", "unsupported", "unresolved", "proposed"):
            raise ValueError("Explicit finding disposition required")
        distinct_ids(item["qualifiers"])
        if any(distinct_ids(item[k]) - roster for k in CASES):
            raise ValueError("Unknown appearance in finding")
        if set(item["material"]) - set(item["counterexamples"]):
            raise ValueError("Material exceptions must be named counterexamples")
    for item in claims.values():
        if "duplicate_of" in item:
            text(item["duplicate_of"])
            original = claims.get(item["duplicate_of"])
            if (not original or "duplicate_of" in original or item["key"] is None
                    or original["key"] != item["key"]):
                raise ValueError("Duplicate must point to an original with the same match key")


def validate_rankings(data, claims):
    fields(data, (), QUEUES)
    if not data or claims is None:
        raise ValueError("Rankings require named queues and the proposal ledger")
    for tiers in data.values():
        if not isinstance(tiers, list) or any(not distinct_ids(tier) for tier in tiers):
            raise ValueError("Use ordered nonempty tie sets")
        if distinct_ids([k for tier in tiers for k in tier]) - claims.keys():
            raise ValueError("Unknown ranked claim")


def _limits(item):
    issues = []
    if item["scope"] not in ("selected", "observed"):
        issues.append("unsupported_generalization")
    if item["claim_type"] != "description":
        issues.append("unsupported_explanation_or_inference")
    if item["status"] in ("unresolved", "unsupported"):
        issues.append(item["status"])
    if not item["support"] and not item["counterexamples"]:
        issues.append("no_cases")
    return issues


def index(claims):
    by_key, primary, unlinked, flags = defaultdict(list), {}, [], {}
    for name, item in claims.items():
        if item["key"] is None:
            unlinked.append(name)
        else:
            by_key[item["key"]].append(name)
        issues = _limits(item)
        if issues:
            flags[name] = issues
    for key, ids in by_key.items():
        originals = [k for k in ids if "duplicate_of" not in claims[k]]
        if len(originals) == 1:
            primary[key] = originals[0]
    return dict(primary=primary, unlinked=unlinked, flags=flags,
                duplicates={k: ids for k, ids in by_key.items() if len(ids) > 1},
                ambiguous=sorted(by_key.keys() - primary.keys()))


def _audit(left, right):
    missing = {k: sorted(set(right[k]) - set(left[k])) for k in ("support", "counterexamples", "qualifiers")}
    # Materiality is supplied by the reference. An exception the candidate
    # actually included is not omitted just because its priority differs.
    missing["material"] = sorted(set(right["material"]) - set(left["counterexamples"]))
    return dict(omitted=missing, added_examples=sorted(set(left["support"]) - set(right["support"])),
                added_counterexamples=sorted(set(left["counterexamples"]) - set(right["counterexamples"])),
                added_qualifiers=sorted(set(left["qualifiers"]) - set(right["qualifiers"])),
                wording_changed=left["wording"] != right["wording"],
                scope_changed=left["scope"] != right["scope"],
                beyond_selection=left["scope"] != "selected" and right["scope"] == "selected",
                type_changed=left["claim_type"] != right["claim_type"])


def claims(left, right, complete):
    a, b = index(left), index(right)
    expected = {key for key, name in b["primary"].items()
                if right[name]["status"] == "supported" and name not in b["flags"]}
    unknown = sorted(key for key, name in b["primary"].items()
                     if key not in expected and right[name]["status"] != "unsupported")
    missing = sorted(expected - a["primary"].keys() - set(a["ambiguous"]))
    linked = sorted(expected & a["primary"].keys())
    matches = {k: _audit(left[a["primary"][k]], right[b["primary"][k]]) for k in linked}
    omitted = {k: v["omitted"]["material"] for k, v in matches.items() if v["omitted"]["material"]}
    omitted.update({k: right[b["primary"][k]]["material"] for k in missing
                    if right[b["primary"][k]]["material"]})
    assessable = complete and not (unknown or a["unlinked"] or b["unlinked"]
                                   or a["ambiguous"] or b["ambiguous"])
    return dict(candidate=a, reference=b, supported_reference=sorted(expected),
                matches=matches, missed=missing, unresolved_reference=unknown,
                explicitly_unsupported=sorted(k for k in a["primary"].keys() & b["primary"].keys()
                                              if right[b["primary"][k]]["status"] == "unsupported"),
                no_reference=sorted(a["primary"].keys() - b["primary"].keys() - set(b["ambiguous"])),
                omitted_material=omitted,
                key_recall=ratio(len(linked), len(expected)) if assessable else None)


def _selection(data, queue):
    items, tiers = data["claims"], data["rankings"][queue]
    ranked = defaultdict(list)
    unlinked, flagged = [], []
    for rank, tier in enumerate(tiers, 1):
        for name in tier:
            item = items[name]
            if item["key"] is None:
                unlinked.append(name)
            else:
                ranked[item["key"]].append((rank, name))
            if _limits(item):
                flagged.append(name)
    return dict(tiers={k: v[0][0] for k, v in ranked.items() if len(v) == 1},
                selected={k: [name for _, name in v] for k, v in ranked.items()},
                unlinked=sorted(unlinked), flagged=sorted(flagged),
                duplicates=sorted(k for k, v in ranked.items() if len(v) > 1))


def _prefix(data, cutoff):
    tiers = data["rankings"]["synthesis"]
    entries = [(name, i) for i, tier in enumerate(tiers) for name in tier]
    ids = [name for name, _ in entries[:cutoff]]
    keys = [data["claims"][k]["key"] for k in ids]
    return dict(ids=ids, distinct_keys=sorted(set(keys) - {None}), available=len(entries),
                unlinked=[name for name, key in zip(ids, keys) if key is None],
                splits_tie=cutoff < len(entries) and entries[cutoff-1][1] == entries[cutoff][1])


def _cutoff(left, right, cutoff):
    a, b = (_prefix(data, cutoff) for data in (left, right))
    reference = index(right["claims"])["primary"]
    supported = {key for key, name in reference.items() if right["claims"][name]["status"] == "supported"
                 and not _limits(right["claims"][name])}
    selected, expected = set(a["distinct_keys"]), set(b["distinct_keys"])
    return dict(cutoff=cutoff, candidate=a, reference=b, missed=sorted(expected - selected),
                extra=sorted(selected - expected), supported_reference_keys=sorted(selected & supported))


def rankings(left, right, cutoffs):
    out = {}
    for queue in QUEUES:
        if any(queue not in data["rankings"] for data in (left, right)):
            out[queue] = None
            continue
        a, b = (_selection(data, queue) for data in (left, right))
        shared = a["tiers"].keys() & b["tiers"].keys()
        drifts = {k: a["tiers"][k] - b["tiers"][k] for k in sorted(shared)}
        missing = sorted(b["selected"].keys() - a["selected"].keys())
        added = sorted(a["selected"].keys() - b["selected"].keys())
        # A selected duplicate can have different wording or omit an exception.
        audit = {name: _audit(left["claims"][name], right["claims"][b["selected"][k][0]])
                 for k in sorted(b["tiers"]) for name in a["selected"].get(k, [])}
        out[queue] = dict(candidate=a, reference=b, tier_delta=drifts, missed=missing, extra=added,
                          selected_claims=audit)
        if queue == "synthesis":
            out[queue]["cutoffs"] = [_cutoff(left, right, k) for k in cutoffs]
    return out
