"""Local CPU recognition for one or two ordered folders. Unreviewed private evidence only.

Core tests and CLI help need no optional packages or model. For inference,
start at the checkout root with a fresh private CPython 3.12 environment.
The software never retrieves weights or sends images. For authorized local
use, place Xenova/segformer_b2_clothes at work/phase17/model.onnx from
https://huggingface.co/Xenova/segformer_b2_clothes/resolve/cb6ac44e641faa309f29561c1afe08d87ef52631/onnx/model.onnx
The reader checks the pinned SHA-256 before opening a session. Keep weights,
images, generated data and the environment outside version control.

    umask 077
    mkdir -p work/phase17
    python3.12 -m venv work/phase17/env
    py=work/phase17/env/bin/python
    "$py" -m pip install --only-binary=:all: -r requirements-recognition.txt
    "$py" -m pip check
    "$py" -B -m runway_core.recognition analyze A B > work/phase17/new.json
    "$py" -B -m runway_core.recognition recheck A B --draft work/phase17/new.json

Use fresh output paths. Replace A and B with local folders with different
names and consecutively numbered, unique opaque JPEG or PNG stills starting from 1.
Omit B for one gallery. Supply --model for another location of the same
weights. Use --plan with a JSON gallery plan keyed to workflow.definitions().
Use overview for a smaller result or packet for gallery input. Every command
reruns inference. To reproduce the private pilot only, use the two Phase 11
folders in order and add --compare work/phase16/plan.json to both commands.
Historical readings are loaded only after freezing all new measurements.

Read review.queue in order and follow (gallery, number, sha256) to rows.
Check each cue and the underlying evidence against the photograph. Raw
section evidence precedes the foreground veto. The final tests, answers
and packet include that veto. A 1 supports the specified detector, a 0
falls short under its rule, ? is ambiguous, x lacks usable evidence and u
is unexamined. Retain uncertain and missing cells in all denominators.
The answers are also compatible with photo.roster.to_packet(request, answers).
Keep a separate review under a distinct reader. Do not overwrite the draft.
Use similarity.pairs with the zero-based row indexes for candidate retrieval
only. The previous section checks agreement on exposed readings, with no
independent labels, training, permission checks or approval of observations.
"""
