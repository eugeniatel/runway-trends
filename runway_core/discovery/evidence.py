"""Read current Phase 5 appearance decisions. Slots supply provenance only."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Cell:
    status: str
    adequate: bool = False
    disputed: bool = False

    @property
    def resolved(self):
        return self.status in ("present", "absent")


def label(value):
    if not isinstance(value, str) or not value or value.strip() != value or "\0" in value:
        raise ValueError("Expected a nonempty, trimmed name")
    return value


def names(items, allowed=None, *, empty=False):
    if not isinstance(items, list) or (not items and not empty):
        raise ValueError("Expected an explicit list of names")
    for item in items:
        label(item)
        if allowed is not None and item not in allowed:
            raise ValueError("Unknown name: " + item)
    if len(items) != len(set(items)):
        raise ValueError("Duplicate name")
    return items


def fields(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() <= set(required) | set(optional):
        raise ValueError(f"Expected fields {sorted(required)}, optional {sorted(optional)}")


def _index(rows):
    result = {row["slot_id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("Duplicate measurement slot")
    return result


def _revision(value):
    if type(value) is not int or not 0 < value < 2 ** 63:
        raise ValueError("Expected a positive revision number")
    return value


def _trace(event, member, opportunities, inputs, assignment):
    from ..dependencies import observation

    links = []
    for slot in names(member["slots"], opportunities):
        op = opportunities[slot]
        row = inputs[slot]
        if (op["appearance_id"] != member["appearance_id"]
                or any(row[key] != op[key] for key in ("appearance_id", "revision_id", "source", "target_id"))
                or row["stage"] != "adjudication"):
            raise ValueError("Unaligned measurement slot")
        pin = None
        if row["revision_id"] is not None:
            pin = observation(event, _revision(row["revision_id"]))
        source = row["source"]
        if source == "adjudication" and (row.get("origin") != "human" or not pin or not row["review_pins"]):
            raise ValueError("Missing human adjudication provenance")
        if (not op["exclusion"] and op["trait_status"] in ("present", "absent")
                and (source != "adjudication" or row["status"] not in ("present", "absent"))):
            raise ValueError("Unsupported trait decision")
        if row["eligibility"] == "unknown":
            included = assignment.get(row["target_id"])
            if type(included) is not bool or included == (op["exclusion"] == "scenario"):
                raise ValueError("Missing or inconsistent disputed assignment")
        usable = source == "adjudication" and not op["exclusion"]
        links.append(dict(slot_id=slot, observation_pin=pin, source=source, target_id=op["target_id"],
                          eligibility=row["eligibility"], exclusion=op["exclusion"],
                          trait_status=op["trait_status"], region=row["region"], side=row["side"],
                          state_id=row["state_id"], entity_id=row["entity_id"],
                          subject_id=row.get("subject_id"), participants=row.get("participants"),
                          owner_id=row.get("owner_id"), status=op["status"],
                          review_pins=[observation(event, _revision(r)) for r in row["review_pins"]],
                          missing=row.get("missing") if usable else None,
                          alternatives=row.get("alternatives") if usable else None,
                          evidence=row["evidence"] if usable else [], assessments=row["assessments"]))
    if member["status"] in ("present", "absent") and not any(
            link["trait_status"] == member["status"] and not link["exclusion"] for link in links):
        raise ValueError("Resolved member has no supporting opportunity")
    return links


def snapshot(event, looks, question):
    from ..dependencies import measurement

    data = question["payload"]
    pin = question["pin"]
    rev = _revision(pin["revision"])
    if (pin != measurement(event, rev) or data["event_id"] != event
            or question.get("event_id", event) != event or question.get("revision", rev) != rev
            or question.get("kind", "measurement") != "measurement" or question.get("invalid")
            or question.get("superseded_by") is not None
            or question["current"] is not True or data["stage"] != "adjudication"):
        raise ValueError("Expected a current adjudicated measurement for this event")
    scenario = label(question["scenario"])
    report = data["reports"][scenario]
    reason = (report["withheld_reason"] or data["policy"]["withheld_reason"]
              or report["counts"].get("withheld_reason"))
    if data["unit"] != "appearance" or data["basis"] != "visual":
        reason = reason or "This comparison needs visual decisions at appearance level."
    info = {key: data[key] for key in ("feature_id", "question", "unit", "level", "basis", "scope",
                                     "qualifier", "family_id", "value", "rule_revision", "methodology",
                                     "roster_revision", "policy")}
    info.update(pin=pin, method=question["method"], scenario=scenario,
                source_versions=question.get("source_versions"),
                assignments={k: v["assignment"] for k, v in sorted(data["reports"].items())},
                exclusions=report["exclusions"], gaps=report["gaps"], withheld_reason=reason,
                members=[])
    opportunities, inputs = _index(report["opportunities"]), _index(data["inputs"])
    used = set()
    cells = {}
    for member in report["members"]:
        look = member["appearance_id"]
        if look not in looks or used.intersection(member["slots"]):
            raise ValueError("Foreign appearance or repeated slot")
        used.update(member["slots"])
        links = _trace(event, member, opportunities, inputs, report["assignment"])
        info["members"].append(dict(appearance_id=look, unit_id=member["unit_id"],
                                    semantic_key=member["semantic_key"], status=member["status"],
                                    adequate=member["adequate"], slots=links))
        if data["unit"] == "appearance":
            if look in cells or member["unit_id"] != look:
                raise ValueError("Expected one decision per appearance")
            cells[look] = Cell(member["status"], member["adequate"] is True,
                               any(link["eligibility"] == "unknown" for link in links))
    if used != inputs.keys() or used != opportunities.keys():
        raise ValueError("Measurement must account for every slot")
    if data["unit"] == "appearance" and cells.keys() != set(looks):
        raise ValueError("Appearance roster disagrees with the event")
    if not reason:
        tally = coverage(cells)
        if any(tally[k] != report["counts"][k] for k in ("present", "absent", "eligible", "resolved")):
            raise ValueError("Member decisions disagree with the Phase 5 report")
    return info, cells


def merge(cells):
    """A declared category is the union of its eligible propositions."""
    active = [c for c in cells if c.status != "not_applicable"]
    if not active:
        status = "not_applicable"
    elif any(c.status == "present" for c in active):
        status = "present"
    elif all(c.status == "absent" for c in active):
        status = "absent"
    else:
        status = "unresolved"
    return Cell(status, bool(active) and all(c.adequate for c in active), any(c.disputed for c in cells))


def coverage(column):
    present = [k for k, v in column.items() if v.status == "present"]
    absent = [k for k, v in column.items() if v.status == "absent"]
    excluded = [k for k, v in column.items() if v.status == "not_applicable"]
    unknown = [k for k, v in column.items() if not v.resolved and v.status != "not_applicable"]
    eligible = len(column) - len(excluded)
    resolved = eligible - len(unknown)
    return dict(eligible=eligible, resolved=resolved, present=len(present), absent=len(absent),
                support=present, counterexamples=absent, unresolved=unknown, excluded=excluded,
                adequate=[k for k, v in column.items() if v.adequate and v.status != "not_applicable"],
                disputed=[k for k, v in column.items() if v.disputed],
                coverage=resolved / eligible if eligible else None,
                resolved_share=len(present) / resolved if resolved else None,
                bounds=[len(present) / eligible, (len(present) + len(unknown)) / eligible] if eligible else None)
