"""Complete publisher references before intake, with no asset reads or writes."""

from copy import deepcopy

from ._base import text
from .intake import preview


_SLOT_FIELDS = {"sha256", "width", "height", "local_path"}
_VIEW_FIELDS = {"angle", "usable", "limitation", "anchors"}
_IDENTITY = {"slot_id", "view_id", "asset_url"}


def enrich_legacy_packet(db, packet, updates):
    """Return a checked copy of a legacy_packet with supplied metadata only.

    Each update identifies the exact slot_id, view_id and asset_url. Supply
    sha256, width, height, local_path, angle, usable, limitation and/or anchors.
    For local paths first register the event and source without slots and
    obtain storage permission. No access decision, digest, usability judgment,
    or appearance match is inferred. Call intake separately on the result.
    """
    if (not isinstance(packet, dict) or not isinstance(packet.get("event"), dict)
            or not isinstance(packet.get("slots"), list) or not isinstance(updates, list)):
        raise ValueError("Expected a legacy evidence packet and a list of metadata updates")
    result = deepcopy(packet)
    event = text(result["event"].get("event_id"))
    slots = {}
    for slot in result["slots"]:
        if (not isinstance(slot, dict) or slot.get("kind") != "photo"
                or not isinstance(slot.get("views"), list) or len(slot["views"]) != 1
                or not isinstance(slot["views"][0], dict)):
            raise ValueError("Expected one primary subject per legacy photograph")
        key = text(slot.get("slot_id"))
        if key in slots:
            raise ValueError("Repeated legacy slot")
        slots[key] = slot
    for update in updates:
        if (not isinstance(update, dict) or not _IDENTITY < update.keys()
                or update.keys() - _IDENTITY - _SLOT_FIELDS - _VIEW_FIELDS):
            raise ValueError("Identify the exact photograph and supply only missing metadata")
        key = text(update["slot_id"])
        slot = slots.pop(key, None)
        if (not slot or text(update["asset_url"]) != slot.get("asset_url")
                or text(update["view_id"]) != slot["views"][0].get("view_id")):
            raise ValueError("Unknown, repeated or mismatched legacy photograph")
        if db.execute("SELECT 1 FROM evidence_slots WHERE event_id=? AND slot_id=?",
                      (event, key)).fetchone():
            raise ValueError("Already ingested. Registered slots are immutable")
        for field in update.keys() - _IDENTITY:
            target = slot if field in _SLOT_FIELDS else slot["views"][0]
            if target.get(field) is not None or update[field] is None:
                raise ValueError("Supply missing metadata only")
            target[field] = deepcopy(update[field])
        if slot.get("local_path") and not slot.get("sha256"):
            raise ValueError("Local photographs require a SHA-256")
    # Reuse the real intake constraints, including URL identity, duplicate
    # checks, permitted storage and types. Preview rolls its writes back.
    preview(db, result)
    return result
