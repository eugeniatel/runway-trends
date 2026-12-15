"""Explicit Phase 4 extension points. Never import a module named by model output."""

from importlib import import_module

from .. import observations as obs
from ..observations.definitions import DEFINITIONS, EDITION
from ..observations.registry import _validate
from ..observations.storage import atomic, text


DOMAINS = ("garments", "geometry", "surfaces", "styling", "beauty")
ANSWER_FIELDS = {"status", "reason", "value", "missing", "alternatives",
                 "negative_coverage", "uncertainty"}


def load(name):
    if name not in DOMAINS:
        raise ValueError(f"Unknown visual domain {name}")
    path = "runway_core." + name
    try:
        module = import_module(path)
    except ModuleNotFoundError as exc:
        if exc.name != path:
            raise
        return None
    if getattr(module, "__file__", None) is None:  # Unfinished namespace directory
        return None
    if (not isinstance(getattr(module, "FEATURES", None), dict) or not module.FEATURES
            or not all(callable(getattr(module, f, None)) for f in ("assess", "examples"))):
        raise ValueError(f"Incomplete visual domain {name}")
    return module


def definition(name, module, feature):
    text(feature)
    if feature not in module.FEATURES:
        raise ValueError(f"Unknown {name} feature {feature}")
    rule = module.FEATURES[feature]
    if feature in DEFINITIONS:
        if DEFINITIONS[feature] != rule:
            raise ValueError(f"Changed starter definition {feature}")
    elif not feature.startswith(name + "_"):
        raise ValueError(f"Unscoped feature {feature}")
    _validate(rule)
    return rule


def catalog(domains=None):
    """Report available domains and any absent packages. Fail if a requested one is missing."""
    if domains is not None:
        if not isinstance(domains, (tuple, list)) or not domains:
            raise ValueError("Supply a nonempty list of visual domains")
        text(*domains)
        if len(set(domains)) != len(domains):
            raise ValueError("Duplicate domain")
    features, missing, owners = {}, [], {}
    for name in domains or DOMAINS:
        module = load(name)
        if module is None:
            missing.append(name)
            continue
        features[name] = sorted(module.FEATURES)
        for feature in features[name]:
            definition(name, module, feature)
            if feature in owners:
                raise ValueError(f"Duplicate feature {feature} in {name} and {owners[feature]}")
            owners[feature] = name
    if domains and missing:
        raise ValueError("Missing visual domains: " + ", ".join(missing))
    return dict(domains=features, missing=missing, unassigned=sorted(DEFINITIONS.keys() - owners.keys()))


@atomic
def install_rules(db, domains=None):
    """Seed missing rules only. Report incompatible heads without discarding local work."""
    result = catalog(domains)
    obs.install_rules(db)
    revisions, incompatible = {}, {}
    for name, features in result["domains"].items():
        module = load(name)
        for feature in features:
            rule = module.FEATURES[feature]
            if not db.execute("SELECT 1 FROM obs_rules WHERE feature_id=?", (feature,)).fetchone():
                obs.define_rule(db, feature, rule, author="runway_core." + name,
                                reason="Phase 4 recording question from the written register")
            saved = obs.rule(db, feature)
            target = revisions if compatible(saved, rule) else incompatible
            target[feature] = saved["rule_revision"]
    return dict(result, revisions=revisions, incompatible=incompatible)


def compatible(saved, rule):
    return (saved["previous"] is None and saved["methodology"] == EDITION
            and saved["definition"] == rule)


def guide(name, feature):
    """Use the package's executable cue vocabulary where exposed. Never send example answers."""
    module = load(name)
    if callable(getattr(module, "question", None)):
        result = dict(module.question(feature))
        result.pop("definition", None)
        return result
    if callable(getattr(module, "criteria", None)):
        return dict(fields=["visibility", "signs", "limitation", "coverage", "inapplicable"],
                    signs=module.criteria(feature))
    if name == "surfaces":
        test = getattr(module, "TESTS", {}).get(feature[len("surfaces_"):])
        if test:
            return dict(booleans=test[2].split(), optional_text=["limitation", "inspected_scope",
                                                                "contrary_evidence"])
    if name == "beauty":
        test = getattr(module, "TESTS", {}).get(feature)
        if test:
            return dict(fields=["visibility", "observed", "limitation", "note", "negative_coverage"],
                        observed=dict(context=test.context.split(), positive=test.positive.split(),
                                      negative=test.negative))
    if name == "styling":
        rules = getattr(module, "assessments", None)
        schema = getattr(rules, "_SCHEMAS", {}).get(feature)
        if schema:
            fields = dict(getattr(rules, "_CONTROLS", {}), **schema)
            return dict(fields={k: v.split() if isinstance(v, str) else v.__name__.strip("_")
                                for k, v in fields.items()})
    return dict(interface=name + ".assess", feature_id=feature)


def assess(name, feature, cues):
    """Only a domain may produce an answer, never scope, provenance or review fields."""
    module = load(name)
    if module is None:
        raise ValueError(f"Missing visual domain {name}")
    answer = module.assess(feature, cues)
    if (not isinstance(answer, dict) or answer.keys() - ANSWER_FIELDS
            or answer.get("status") not in obs.STATUSES):
        raise ValueError("Invalid domain answer")
    text(answer.get("reason"))
    if "alternatives" in answer:
        if not isinstance(answer["alternatives"], list):
            raise ValueError("Expected an array of alternatives")
        text(*answer["alternatives"])
    for field in ("value", "missing", "uncertainty", "negative_coverage"):
        if answer.get(field) is not None:
            text(answer[field])
    if answer["status"] != "present" and answer.get("value") is not None:
        raise ValueError("Only a positive answer can have a value")
    return answer
