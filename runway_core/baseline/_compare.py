"""Compare counts only on matched populations. Report competing changes separately."""

from ..observations.storage import dump
from ..visual.adapters import digest, fields
from ._verify import STATUS


# Directions for operator attention, never scores for model correctness.
_LOWER = {"resolved", "usable", "usable_upper", "usable_lower", "jointly_resolved",
          "scored", "either_top5", "mutual_top5"}
_HIGHER = {"insufficient", "unexamined", "with_open", "with_veto", "opposites",
           "without_model_positive", "model_negative"}
_SKIP = {"denominator": "denominator changed",
         "population_sha256": "jointly resolved cells changed",
         "pool_sha256": "scored neighbors changed"}


def _blocks(node, path):
    """Index each block by path segments so gallery names cannot collide with field names."""
    if not isinstance(node, dict):
        raise ValueError("Invalid metric group")
    if type(node.get("denominator")) is int:
        fields(node, {"denominator", "counts"}, {"population_sha256", "pool_sha256"})
        n = node["denominator"]
        if (n < 0 or not isinstance(node["counts"], dict) or not node["counts"]
                or any(type(v) is not int or not 0 <= v <= n for v in node["counts"].values())):
            raise ValueError("Invalid counts or denominator")
        yield path, node
    else:
        for name, group in node.items():
            yield from _blocks(group, path + (name,))


def _verify(baseline):
    fields(baseline, {"version", "status", "baseline_sha256", "capture", "source", "history",
                      "metrics", "exposed", "limits"})
    if baseline["version"] != "recognition-baseline-v1" or baseline["status"] != STATUS:
        raise ValueError("Expected a private recognition-baseline-v1 capture")
    if digest({k: v for k, v in baseline.items() if k != "baseline_sha256"}) != baseline["baseline_sha256"]:
        raise ValueError("Baseline checksum mismatch")
    fields(baseline["capture"], {"software_version", "methodology", "runtime"})
    fields(baseline["source"], {
        "version", "draft_sha256", "automatic_sha256", "previous_sha256", "input_sha256",
        "questions_sha256", "request_sha256", "plan_sha256", "similarity_sha256",
        "model", "model_metadata_sha256", "settings", "runtime",
        "producer_software_version", "producer_methodology"})
    fields(baseline["source"]["model"], {"source", "revision", "sha256"})
    fields(baseline["metrics"], {"overall", "galleries", "cross_gallery_similarity"})
    blocks = dict(_blocks(baseline["metrics"], ("metrics",)))
    if baseline["history"] is not None:
        fields(baseline["history"], {"reference_sha256", "source_sha256", "config_sha256",
                                    "mapped_inputs_sha256", "selection_sha256"})
        fields(baseline["exposed"], {"overall", "galleries"})
        blocks.update(_blocks(baseline["exposed"], ("exposed",)))
    elif baseline["exposed"] is not None:
        raise ValueError("Missing history for exposed checks")
    if not blocks:
        raise ValueError("Empty baseline")
    return blocks


def _difference(path, old, new, report):
    if old["counts"].keys() != new["counts"].keys():
        raise ValueError("Mismatched metric definitions")
    for key, reason in _SKIP.items():
        if old.get(key) != new.get(key):
            report["skipped"].append(dict(path=list(path), reason=reason, before=old, after=new))
            return
    for metric in sorted(old["counts"]):
        a, b = old["counts"][metric], new["counts"][metric]
        if a != b:
            flag = (metric in _HIGHER and b > a) or (metric in _LOWER and b < a)
            if path[-1] == "ranking" and path[-2] != "configuration":
                flag = False
            report["changes"].append(dict(path=list(path), metric=metric, denominator=old["denominator"],
                                          before=a, after=b, delta=b - a, possible_regression=flag))


def compare(before, after):
    """Compare two parsed captures. No access to the current checkout or source drafts."""
    old, new = _verify(before), _verify(after)
    outputs = ("draft_sha256", "automatic_sha256", "previous_sha256")
    changed = [k for k in outputs if before["source"][k] != after["source"][k]]
    drift = [section + "." + k for section in ("capture", "source")
             for k in sorted(before[section]) if k not in outputs
             and dump(before[section][k]) != dump(after[section][k])]
    if before["history"] != after["history"]:
        drift.append("history")
    missing = any(not s["model"]["sha256"] or not s["settings"] or not s["runtime"]
                  for s in (before["source"], after["source"]))
    unknown = any(not s["producer_software_version"] or not s["producer_methodology"]
                  for s in (before["source"], after["source"]))
    report = dict(version="recognition-comparison-v1", status="comparable",
                  incomplete_producer=unknown,
                  before_sha256=before["baseline_sha256"], after_sha256=after["baseline_sha256"],
                  changed_outputs=changed, drift=drift, incomplete_model_metadata=missing,
                  changes=[], skipped=[],
                  scope="Private exposed development counts only. Positive delta means more. "
                        "Flags indicate potential operational regressions, never accuracy. "
                        "Original software and methodology provenance remain unverified.")
    blocked = {"source.version", "source.request_sha256", "source.input_sha256",
               "source.questions_sha256", "capture.methodology", "source.similarity_sha256"}
    if not unknown:
        blocked.add("source.producer_methodology")
    if blocked.intersection(drift):
        report["status"] = "incomparable"
        report["skipped"].append(dict(path=[], reason="Changed population, questions or method"))
        return report
    if "history" in drift:
        report["skipped"].append(dict(path=["exposed"], reason="Changed or missing historical inputs"))
        old, new = ({p: b for p, b in side.items() if p[0] != "exposed"} for side in (old, new))
    if old.keys() != new.keys():
        raise ValueError("Mismatched count blocks for the same inputs")
    for path in sorted(old):
        _difference(path, old[path], new[path], report)
    if drift or missing or unknown or report["skipped"]:
        report["status"] = "qualified"
    return report
