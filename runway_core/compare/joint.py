"""D44/D64/D152. Recalculate overlap, even when both marginal rates stay fixed."""

from itertools import product

from .. import cooccurrence
from ..cooccurrence.roster import EligibilityConflict
from .contract import contrast, outer_limits


def _options(dataset, selected):
    """Cross local scenarios first. Only inconsistent assignments may be skipped."""
    aliases = selected["question_ids"]
    questions = dataset["questions"]
    choices = [sorted(questions[a]["payload"]["reports"]) for a in aliases]
    cases, conflicts = [], []
    for names in product(*choices):
        scenarios = dict(zip(aliases, names))
        if scenarios == selected["scenarios"]:
            row = selected
        else:
            # Project just the two adjudicated questions. Their own saved reports
            # already passed measurement replay. Re-align the actual units under
            # each choice, including slots that have different local target IDs.
            projection = dict(event_id=dataset["event_id"], appearances=dataset["appearances"],
                              questions={a: dict(questions[a], scenario=scenarios[a]) for a in aliases})
            try:
                row, = cooccurrence.analyze(projection, selected["request"])["results"]
            except EligibilityConflict as exc:
                conflicts.append(dict(scenarios=scenarios, reason=str(exc)))
                continue
        item = {k: row[k] for k in ("id", "scenarios", "support", "counterexamples", "unresolved")}
        item.update(counts=row["summary"]["joint"], withheld_reason=row["summary"]["withheld_reason"])
        cases.append(item)
    return dict(cases=cases, conflicts=conflicts)


def alternatives(pair, within):
    """Each side supplies its own compatible assignments, regardless of label."""
    options = {s: _options(pair[s], within[s]) for s in ("left", "right")}
    pairs = []
    for a, b in product(options["left"]["cases"], options["right"]["cases"]):
        comparison = contrast(*(c["counts"] or {"withheld_reason": "Unavailable"} for c in (a, b)))
        pairs.append(dict(left=a["id"], right=b["id"], contrast=comparison))
    return dict(joint_scenarios=options, alternatives=pairs, envelope=outer_limits(pairs))
