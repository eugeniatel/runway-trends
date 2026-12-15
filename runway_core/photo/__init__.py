"""Local photograph intake for private, unreviewed development.

Supply one or two directories named for galleries, each containing one foreground
still per published position. Use 001.jpg, 002.jpg etc., starting at one without
gaps. Use opaque JPEG/PNG on macOS or simple 8-bit RGB P6 PPM. Images must be
unique across both galleries. Other views belong in a separate evidence record.
No download, database, permission determination or external model call is made.

From the checkout, in a private work folder or using private output paths:

    umask 077
    python3 -B -m runway_core.photo scan A B > pixels.json
    python3 -B -m runway_core.gallery overview pixels.json plan.json

An empty JSON object {} is a valid plan. The scan produces a gallery packet
with four image-grid tests. Their thresholds are exploratory. They cannot
determine clothing categories, material, wearer, feature ownership or eligibility.

To generate a reading request using 24 clothing and styling questions:

    python3 -B -m runway_core.photo prepare A B > request.json
    python3 -B -m runway_core.photo analyze request.json plan.json --folder A --folder B --answers answers.json > draft.json
    python3 -B -m runway_core.photo recheck request.json plan.json draft.json --folder A --folder B --answers answers.json

Use --definitions with prepare for a custom JSON mapping of at least two
feature names to visible tests. Use a new name for a changed definition
so it cannot trigger another question's component rules. The plan names
those same questions and has
the format documented in runway_core.gallery. Omit --answers to measure
only the pixels and show every pending visual question. A reader inspects the
foreground stills and supplies a separate JSON object using the request hash
and exact image references. For example, substituting actual hashes:

    {"request_sha256":"<request hash>","reader":"local draft pass 1","rows":[
      {"gallery":"A","number":1,"sha256":"<photograph hash>","lower":"trouser",
       "tests":{"bag":"1","ear_ornament":"x","torso_layers":"0"},
       "cues":{"bag":"Bounded pouch against the thigh",
               "ear_ornament":"Hair covers both ears",
               "torso_layers":"Single uninterrupted shirt front, both sides visible"},
       "regions":{"bag":["thigh"]}}]}

Omitted answers remain unexamined. A trusted local implementation of
visual.adapters.Adapter can provide answers through read_with. No model is
bundled. Supply --reread for a separate consistency check with the same
format. Use --views for additional records per runway_core.photo.views,
adding request_sha256 alongside version and records to bind the scope.
Optional --annotations takes request_sha256 and any of parts, locations,
matches using the corresponding modules' formats. Keep compatible feature
meanings and the same location vocabulary. Preserve unknown regions.

Use overview instead of analyze for a summary. In a full draft, packet and
image_packet are separate Phase 15 inputs. analysis holds the gallery results
for the visual readings. results holds the six photo stages and quality queue.
Use gallery, number and sha256 to locate evidence. Recheck reads the original
files and recomputes the draft. It establishes reproducibility, never approval.

The existing private pilot uses pinned local evidence, including past readings:

    python3 -B -m runway_core.photo overview work/phase13/integrated.json work/phase16/plan.json --pilot
"""

from .roster import prepare, read_with, to_packet
from .workflow import analyze, scan

__all__ = ["prepare", "read_with", "to_packet", "scan", "analyze"]
