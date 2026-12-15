"""Scripted D20 cues and simulated review roles. No recognition or accuracy test."""

from runway_core import garments, observations as obs, visual
from runway_core.observations.storage import atomic


LOOKS = "abcde"
FEATURES = {"open": "toe_exposure", "split": "toe_division"}
REVIEWER = "simulated reviewer"
JUDGE = "simulated adjudicator"

# The adapter supplies discriminating cues. The garment rules decide the answers.
CUES = {
    ("open", "1"): (dict(front="peep", edge_traced=True, at_edge="skin"),
                    "Skin visible inside a narrow rim at the toe."),
    ("open", "0"): (dict(front="closed", edge_traced=True, enclosure_inspected=True),
                    "The entire toe enclosure is continuous."),
    ("open", "?"): (dict(at_edge="dark_interior"), "Shadow obscures the front edge."),
    ("split", "1"): (dict(compartments="big_toe", boundaries_traced=True),
                     "A divider separates the big toe from the other toes."),
    ("split", "0"): (dict(compartments="undivided", boundaries_traced=True,
                          all_boundaries_checked=True),
                     "All toe boundaries trace to a single compartment."),
    ("split", "?"): (dict(mark="notch"), "A notch is visible at the toe."),
}


def _plan(event_id, look, marks, rules):
    views = [dict(view_id="v-" + look, match_revision=1)]
    if (event_id, look) == ("A-2025", "b"):
        views.append(dict(view_id="detail-b", match_revision=1))
    questions, readings = [], []
    fixture = dict(inventory=dict(readings=[]), relationships=dict(readings=[]),
                   composition=dict(readings=[]))
    for name, feature in FEATURES.items():
        for side in ("left", "right"):
            key = f"{name}-{look}-{side}"
            questions.append(dict(key=key, domain="garments", feature_id=feature,
                                  rule_revision=rules[feature], entity_id="shoe-" + look,
                                  region="toe", zone="ankles_feet", side=side))
            mark = marks[name][LOOKS.index(look)] if side == "left" else "0"
            cues, clue = CUES[name, mark]
            link = dict(side=side, visibility="clear", clue=clue)
            if mark == "?":
                link.update(visibility="partial", limitation=(
                    "Compartment edges cannot be traced." if name == "split"
                    else "The edge may conceal an opening."))
            else:
                fixture["check/" + key] = dict(verdict="consistent", reason=clue)
            # The matched detail covers the left toe only.
            aliases = ("v1", "v2") if len(views) == 2 and side == "left" else ("v1",)
            readings.extend(dict(link, view=v, zone="ankles_feet") for v in aliases)
            packet = dict(cues=dict(cues, visibility=link["visibility"]),
                          evidence=[dict(link, view=v, role="support") for v in aliases])
            if mark == "0":
                packet["inspected"] = f"Wearer's {side} toe. {clue}"
            fixture["features/" + key] = packet
    for step in ("sweep", "boundaries", "verification"):
        fixture[step] = dict(readings=readings)
    return (dict(event_id=event_id, appearance_id=look, author="synthetic fixture",
                 views=views, questions=questions), visual.FixtureAdapter(fixture))


def _review(db, event_id, draft, answer, evidence, previous=(None, None)):
    """Exercise the two human-role streams together, preserving the draft pin."""
    args = dict(entity_id=draft["entity_id"], feature_id=draft["feature_id"],
                rule_revision=draft["rule_revision"], region="toe", side=draft["side"],
                origin="human", method="simulated review of synthetic cues", evidence=evidence,
                **answer)
    review = obs.record(db, event_id, stage="assisted", author=REVIEWER, previous=previous[0],
                        inputs=[draft["revision_id"]], **args)
    obs.record(db, event_id, stage="adjudication", author=JUDGE, previous=previous[1],
               inputs=[review], **args)


def inspect(db, event_id, marks, rules):
    """Run four questions per appearance, then simulate agreement with each saved draft."""
    if not isinstance(marks, dict) or set(marks) != set(FEATURES) or any(
            not isinstance(seq, str) or len(seq) != len(LOOKS) or set(seq) - set("01?")
            for seq in marks.values()):
        raise ValueError("Supply five marks (1, 0 or ?) each for open and split.")
    drafts = []
    for look in LOOKS:
        plan, adapter = _plan(event_id, look, marks, rules)
        run = visual.run(db, plan, adapter)
        drafts.extend(run["completed"]["verification"]["drafts"].values())
    _review_drafts(db, event_id, drafts)


@atomic
def _review_drafts(db, event_id, drafts):
    # Keep the visual checkpoints recoverable if a review is interrupted.
    for revision in drafts:
        draft = obs.detail(db, event_id, revision)
        answer = {k: draft[k] for k in ("status", "value", "reason", "negative_coverage",
                                        "alternatives", "missing", "uncertainty")}
        links = [{k: link[k] for k in ("view_id", "match_revision", "side", "visibility",
                                       "clue", "limitation", "role")}
                 for link in draft["evidence"]]
        _review(db, event_id, draft, answer, links)


@atomic
def correct(db, event_id, rules):
    """Reinterpret the original matched views once, leaving toe division untouched."""
    if event_id != "A-2025":
        raise ValueError("Only A-2025 has the matched toe detail.")
    rows = obs.current(db, event_id, stage="adjudication", entity_id="shoe-b",
                       feature_id="toe_exposure")
    targets = [r for r in rows if r["side"] == "left" and r["region"] == "toe"]
    if len(targets) != 1:
        raise ValueError("Expected one current left toe exposure review for A-2025 look b.")
    draft, review, judgment = obs.trace(db, event_id, targets[0]["revision_id"])
    if (judgment["rule_revision"] != rules["toe_exposure"] or judgment["status"] != "present"
            or review["author"] != REVIEWER or judgment["author"] != JUDGE
            or review["previous"] or judgment["previous"]):
        raise ValueError("Expected the initial simulated left opening in A-2025 look b.")
    answer = garments.assess("toe_exposure", dict(visibility="clear", front="closed",
                             edge_traced=True, at_edge="transparent_upper", enclosure_inspected=True))
    answer["reason"] = ("Reassessed detail-b. A transparent upper covers the visible skin "
                        "and closes the apparent opening across the entire left toe.")
    links = [
        dict(view_id="v-b", match_revision=1, side="left", role="context", visibility="partial",
             clue="Skin visible at the front.", limitation="The rim alone cannot establish a gap."),
        dict(view_id="detail-b", match_revision=1, side="left", role="support", visibility="clear",
             clue="The transparent upper is continuous across the entire left toe."),
    ]
    _review(db, event_id, draft, answer, links, (review["revision_id"], judgment["revision_id"]))
