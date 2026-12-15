"""D162, D174, D178–180 and D222. Operator rehearsal on one event.

    from runway_core.evaluation import comparison
    q = dict(unit="appearance", definition="visible opening/v1")
    plan = dict(event_id="E", roster=["a", "b"], method="count/v1",
                matching="exact_ids", scopes={"toe": dict(q, levels=["counts"])})
    def version(source, n, method):
        scope = dict(q, trace={"source": source}, complete=["counts"],
                     counts=dict(present=n, eligible=2, unresolved=0))
        return dict(event_id="E", roster=["a", "b"], method=method, scopes={"toe": scope})
    result = comparison.compare(version("prediction", 1, "count/v1"),
                                version("replay", 2, "count/v1"),
                                version("worksheet", 2, "manual/v1"), plan)

The protocol selects scopes and levels. Give each scope the same definition
ID (including grain, eligibility scenario and matching convention) and unit
on all inputs. Its optional population is a subset of the appearance roster.
Use separate scopes for different opportunities, feature depths or scenarios.
A scope trace needs a source locator. Include source revisions, specific views,
pin and case links, search history, disagreement, effort and reasons for ranks
there as applicable. See tests/test_phase7d_comparison.py for an executable
projection from synthesis.verify and separately supplied reference evidence.

Omit a scope/level or use null for missing evidence. Null independent means no
reconstruction was supplied. 'complete' lists levels with exhaustive inventories
for the stated scope, independently of unresolved readings. Default is none.
An empty inventory is explicit. Missing inventories cannot establish omissions.

* observations and relationships map canonical opportunity IDs (including
  participants, state, region and side as appropriate) to D38 strings or
  {status, value} for exact JSON comparison. Null value with present leaves
  the variant open. In appearance scopes observation keys are appearance IDs.
* counts gives D44 present, eligible, unresolved. Keep the supplied calculation
  separate from recounts. A withheld estimate must stay missing.
* positions lists D38 states in one explicit full roster order. Repeat order
  in protocol and scope. boundaries lists cuts after positions or disjoint
  inclusive cut ranges [lo,hi]. Exact uses points only. Interval matching
  minimizes displacement after maximizing one-to-one matches in sequence.
  Optional boundary_tolerance in the protocol adds a separate relaxed reading.
* groups maps canonical group IDs to appearance lists or null for unresolved
  membership. Splits/mergers use separated pairs among jointly assigned members.
* claims maps proposal IDs to {key, status, wording, scope, claim_type, support,
  counterexamples, material, qualifiers}. Use a shared finding key or null for
  unlinked. Distinguish supported, unsupported, proposed and unresolved. List
  appearance IDs for cases cited in the finding, including the material subset
  of counterexamples. Only cited cases count when checking for omissions.
  List literal qualifiers. Use duplicate_of for a second version of a proposal.
  Only selected or observed descriptions are within scope. Key recall concerns
  correspondence alone. It cannot certify wording, examples or explanations.
* rankings contains synthesis and/or investigation selections as ordered
  lists of tied proposal IDs, e.g. [["p1","p2"],["p3"]]. A tier shift is
  candidate minus reference. Optional scope cutoffs select the first k saved
  synthesis entries, retaining input order within ties and flagging split ties.
  Pass the comparison plan in evaluation.findings protocol.comparison and
  mirror its declared cutoffs here when comparing a frozen queue.

Run after freezing the records and protocol separately. Keep this trace away
from reviewers. This pure comparison has no access to the original database.
"""

from hashlib import sha256
from pathlib import Path

from research.metrics import STATUSES
from ...observations.definitions import EDITION
from ...observations.storage import text
from ...synthesis.replay import digest, distinct_ids, snapshot
from . import findings, readings, structure
from ...visual.adapters import fields
from .readings import mapping, number

__all__ = ["compare"]

METHOD = "comparison-v1/sha256:" + digest({
    path.name: sha256(path.read_bytes()).hexdigest()
    for path in Path(__file__).resolve().parent.glob("*.py")})
LEVELS = ("observations", "relationships", "counts", "positions", "boundaries",
          "groups", "claims", "rankings")
SEQUENCE = {"positions", "boundaries"}
IDENTITY = ("event_id", "roster", "method", "scopes")
ROLES = ("frozen", "adjudicated", "independent")
LIMITS = (
    "One event. Supplied roles, method identity, completeness and prior freezing are unverified.",
    "No authentication, reviewer independence, accuracy, approval or statistical inference established.",
    "Exact IDs and supplied links only. No semantic review, source recheck or adjudication of prose.",
    "Partial comparisons describe listed inputs only. Unmatched items need review. Rates may be undefined.",
    "Only supplied scenarios and ordered spans are compared. No reconstruction across unknown order gaps.",
    "Check disagreement, review effort, search coverage and representativeness separately.",
)


def _plan(plan):
    fields(plan, (*IDENTITY, "matching"))
    text(plan["event_id"], plan["method"])
    roster = distinct_ids(plan["roster"])
    mapping(plan["scopes"])
    if plan["matching"] != "exact_ids" or not plan["scopes"]:
        raise ValueError("Select scopes and specify exact_ids matching")
    for spec in plan["scopes"].values():
        fields(spec, ("unit", "definition", "levels"),
               ("population", "order", "boundary_tolerance", "cutoffs"))
        text(spec["unit"], spec["definition"])
        selected = distinct_ids(spec["levels"])
        if not selected or selected.difference(LEVELS):
            raise ValueError("Unknown or empty comparison level selection")
        if "rankings" in selected and "claims" not in selected:
            raise ValueError("Select claims for ranking comparisons")
        if "cutoffs" in spec:
            cuts = spec["cutoffs"]
            if ("rankings" not in selected or not isinstance(cuts, list) or not cuts
                    or any(not number(k) for k in cuts) or cuts != sorted(set(cuts))):
                raise ValueError("Use increasing positive synthesis cutoffs")
        population = distinct_ids(spec.get("population", plan["roster"]))
        if population - roster:
            raise ValueError("Selected population outside roster")
        if selected & SEQUENCE:
            if (spec["unit"] != "appearance" or population != roster
                    or distinct_ids(spec.get("order")) != roster):
                raise ValueError("Specify the complete appearance order")
        elif "order" in spec:
            raise ValueError("Order requires a sequence comparison")
        if "boundary_tolerance" in spec:
            number(spec["boundary_tolerance"])
            if "boundaries" not in selected:
                raise ValueError("Tolerance applies only to boundaries")


def _scope(data, spec, roster):
    fields(data, ("unit", "definition", "trace"), ("complete", "order", *spec["levels"]))
    if any(data[name] != spec[name] for name in ("definition", "unit")):
        raise ValueError("Mismatched question or unit")
    if not isinstance(data["trace"], dict):
        raise ValueError("A source trace is required")
    text(data["trace"].get("source"))
    present = {k for k in spec["levels"] if data.get(k) is not None}
    complete = distinct_ids(data.get("complete", []))
    if complete - present:
        raise ValueError("Missing evidence cannot be marked complete")
    if (present & SEQUENCE or "order" in data) and data.get("order") != spec.get("order"):
        raise ValueError("Mismatched order. Compare on the same explicit span")
    summary = {}
    for name in sorted(present):
        value = data[name]
        if name in ("observations", "relationships"):
            readings.validate_rows(value)
            if name == "observations":
                if spec["unit"] == "appearance" and value.keys() - roster:
                    raise ValueError("Observation outside selected appearance roster")
                summary[name] = readings.recount(value.values(), data.get("counts"))
                if spec["unit"] == "appearance":
                    summary[name]["unlisted"] = sorted(roster - value.keys())
        elif name == "counts":
            readings.validate_counts(value)
        elif name == "positions":
            if (not isinstance(value, list) or len(value) != len(roster)
                    or any(v not in STATUSES for v in value)):
                raise ValueError("Use one D38 state per position")
            summary[name] = readings.recount(value, data.get("counts"))
            if "observations" in present:
                summary[name]["disagreements"] = [
                    k for k, v in zip(data["order"], value)
                    if readings.state(data["observations"].get(k)) != v]
        elif name == "boundaries":
            structure.validate_cuts(value, len(roster))
        elif name == "groups":
            structure.validate_groups(value, roster)
        elif name == "claims":
            findings.validate_claims(value, roster)
            summary[name] = findings.index(value)
        elif name == "rankings":
            findings.validate_rankings(value, data.get("claims"))
            summary[name] = {queue: sum(map(len, tiers)) for queue, tiers in value.items()}
    return summary


def _inspect(record, plan, role):
    if record is not None:
        fields(record, IDENTITY)
        text(record["method"])
        mapping(record["scopes"])
        if record["event_id"] != plan["event_id"] or distinct_ids(record["roster"]) != set(plan["roster"]):
            raise ValueError("Use one event and roster throughout")
        if role != "independent" and record["method"] != plan["method"]:
            raise ValueError("Use the same calculation method on frozen and adjudicated inputs")
        if record["scopes"].keys() - plan["scopes"].keys():
            raise ValueError("Unexpected scope")
    coverage = {}
    for alias, spec in plan["scopes"].items():
        data = record["scopes"].get(alias) if record else None
        population = set(spec.get("population", plan["roster"]))
        summary = _scope(data, spec, population) if data is not None else {}
        row = data or {}
        coverage[alias] = dict(
            population_size=len(population),
            supplied={k: len(row[k]) for k in spec["levels"] if k != "counts" and row.get(k) is not None},
            missing=[k for k in spec["levels"] if row.get(k) is None],
            partial=[k for k in spec["levels"] if row.get(k) is not None and k not in row.get("complete", [])],
            complete=row.get("complete", []), checks=summary)
    return coverage


def _compare(a, b, spec, roster):
    def compare_level(k):
        x, y = a.get(k), b.get(k)
        if x is None or y is None:
            return dict(coverage="missing", result=None)
        complete = all(k in d.get("complete", []) for d in (a, b))
        # A reference marked complete can still lack a known appearance.
        # Silent omissions in the candidate remain in the recall denominator.
        if k == "observations" and spec["unit"] == "appearance" and y.keys() != roster:
            complete = False
        if k == "rankings" and (x.keys() != y.keys() or any(
                "claims" not in d.get("complete", []) for d in (a, b))):
            complete = False
        if k in ("observations", "relationships"):
            result = readings.readings(x, y, complete)
        elif k == "counts":
            result = readings.counts(x, y, complete)
        elif k == "positions":
            result = structure.positions(x, y, spec["order"])
        elif k == "boundaries":
            result = structure.boundaries(x, y, spec.get("boundary_tolerance"))
        elif k == "groups":
            result = structure.groups(x, y, roster, complete)
        elif k == "claims":
            result = findings.claims(x, y, complete)
        else:
            result = findings.rankings(a, b, spec.get("cutoffs", []))
        return dict(coverage="complete" if complete else "partial", result=result)
    return {k: compare_level(k) for k in spec["levels"]}


def compare(frozen, adjudicated, independent, protocol):
    """Return three directional differences, always first role minus second."""
    plan = snapshot(protocol)
    _plan(plan)
    records = dict(zip(ROLES, map(snapshot, (frozen, adjudicated, independent))))
    if records["frozen"] is None or records["adjudicated"] is None:
        raise ValueError("Supply frozen and adjudicated versions")
    coverage = {k: _inspect(row, plan, k) for k, row in records.items()}
    comparisons = {}
    for left, right in (("frozen", "adjudicated"), ("frozen", "independent"),
                        ("adjudicated", "independent")):
        pair = comparisons[left + "_vs_" + right] = {}
        for alias, spec in plan["scopes"].items():
            a, b = [(records[k] or {}).get("scopes", {}).get(alias) or {} for k in (left, right)]
            pair[alias] = _compare(a, b, spec, set(spec.get("population", plan["roster"])))
    return dict(event_id=plan["event_id"], status="rehearsal", method=METHOD, methodology=EDITION,
                independence="unverified", limitations=list(LIMITS), protocol=plan,
                trace=records, input_digest=digest([plan, records]), coverage=coverage,
                comparisons=comparisons)
