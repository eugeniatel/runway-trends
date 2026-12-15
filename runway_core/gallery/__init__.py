"""Reproducible, private analysis of one or two *annotated* published galleries.

    python3 -B -m runway_core.gallery analyze INPUT.json PLAN.json
    python3 -B -m runway_core.gallery overview INPUT.json PLAN.json
    python3 -B -m runway_core.gallery recheck INPUT.json PLAN.json DRAFT.json

An input file declares a single shared vocabulary and ordered galleries.
Each position represents the foreground presentation in a single view.
For example, with synthetic image references:

    {"version":1, "features":["opening","stripe"],
     "definitions":{"opening":"Separated outer fronts over clothing",
                    "stripe":"Repeated stripe field in clothing"},
     "galleries":[{"id":"demo","rows":[
       {"number":1,"source":"still-1","lower":"trouser",
        "sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "tests":{"opening":"1","stripe":"1"},
        "regions":{"opening":["torso"],"stripe":["torso","sleeve"]}},
       {"number":2,"source":"still-2","lower":"skirt/dress",
        "sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        "tests":{"opening":"?","stripe":"0"},"conflicts":["stripe"]}]}]}

Test codes are 1 (visible), 0 (no visible cue), ? (uncertain), x (insufficient
view), u (unexamined), all strings. Keep each unknown position. Conflicts
reopen prior disagreements. Region lists indicate supported visible locations
only. "whole" and "unspecified" carry no localized evidence.
Co-presence cannot establish physical ownership. Supply the same
definitions, opportunities and lower-form classification in both galleries.
Definitions may be omitted for exploration. Generic references and image
digests are supplied by the operator and are not paths to read or download.

All plan fields are optional for ordinary inputs. A pair is directional for
conditional rates. Positions are one-based, intervals inclusive. Family
scenarios are supplied by the analyst, never inferred physical identities.

    {"pairs":[["opening","stripe"]],"windows":[1,3],"limit":10,
     "subset":"skirt/dress","intervals":{"demo":[[1,2]]},
     "families":{"close":{"demo":[[1,2]]}}}

For the private integrated packet, add --pilot and supply input_sha256 in
the plan. This verifies the integrated bytes, all domain inventories,
predecessors and original photographs. Run from the project folder:

    python3 -B -m runway_core.gallery overview work/phase13/integrated.json work/phase15/plan.json --pilot

The overview shows counts for individual features and directed questions,
both across the full gallery and within the chosen lower-form subset. It
also tests every contiguous omission of one third of the full gallery.
In the complete draft, follow a ranked key into results.discovery.findings,
then use the gallery name and one-based number in evidence to identify
each supporting, contrary or unresolved image. The ranking is exploratory.

Only analyze emits the complete draft for recheck. Use private storage
(umask 077). Replay detects changed inputs or results, not authorship.
All commands are read-only. No database access, review, licence grant,
independent validation, history, wearer classification or release.
"""

from .workflow import analyze, recheck

__all__ = ["analyze", "recheck"]
