"""Verify the private inputs before enriching the unchanged Phase 13 stills."""

from pathlib import Path

from ..gallery import phase13
from ..visual.adapters import fields
from .roster import positions, prepare, to_packet


def load(path, config):
    """The project-relative filenames are fixed here, never taken from a supplied packet."""
    path = Path(path).absolute()
    if path.parts[-3:] != ("work", "phase13", "integrated.json"):
        raise ValueError("Expected the Phase 13 integration packet")
    root = path.parents[2]
    fields(config, {"version", "inputs"})
    if config["version"] != "photo-pilot-v1":
        raise ValueError("Unsupported photo pilot configuration")
    pins = config["inputs"]
    fields(pins, {"plan", "locations", "matches", "reread"}, {"parts"})
    plan = phase13._read(root, "work/phase15/plan.json", pins["plan"])
    if not isinstance(plan, dict) or "input_sha256" not in plan:
        raise ValueError("Expected a pinned Phase 15 plan")
    integrated_hash = plan.pop("input_sha256")
    packet, provenance = phase13.load(path, integrated_hash)
    context = dict(notes={}, metadata={}, paths={})
    for domain in ("integrated", "garments", "surfaces", "accessories", "styling", "evidence"):
        relative = f"work/phase13/{domain}.json"
        expected = (integrated_hash if domain == "integrated"
                    else provenance["verified_sources"][relative])
        stream = phase13._read(root, relative, expected)
        context["metadata"][domain] = stream["metadata"]
        for record in stream["rows"]:
            context["notes"].setdefault(record["sha256"], {})[domain] = record

    for name, row in positions(packet):
        key = row["sha256"]
        context["paths"][key] = str(root / "work" / "phase11" / name / f'{row["number"]:03d}.jpg')
        for note in context["notes"][key].values():
            if (note["gallery"], note["number"]) != (name, row["number"]):
                raise ValueError("Misaligned input note")
    for section in ("locations", "matches", "parts"):
        if section in pins:
            context[section] = phase13._read(root, f"work/phase16/{section}.json", pins[section])
    check = phase13._read(root, "work/phase16/reread.json", pins["reread"])
    fields(check, {"definitions", "answers"})
    fields(check["definitions"], set(), packet["features"])
    if any(packet["definitions"][f] != value for f, value in check["definitions"].items()):
        raise ValueError("The comparison uses different question definitions")
    folders = [root / "work" / "phase11" / g["id"] for g in packet["galleries"]]
    request, _ = prepare(folders, check["definitions"])
    other = to_packet(request, check["answers"])
    provenance["photo_inputs"] = pins
    provenance["reread_scope"] = "Separate feature prompts without the earlier domain-wide notes."
    return packet, plan, context, provenance, other
