"""Eight offline checkpoints. Only verification writes observations, in one transaction."""

import base64
from collections import Counter, defaultdict
from copy import deepcopy

from .. import observations as obs, runs
from ..observations.definitions import EDITION
from ..observations.registry import REGISTER
from ..observations.storage import dump, head, text
from . import prompts
from .adapters import digest, dispatch, parse
from .answers import RESOLVED, candidate, checked, readings, sweep_coverage
from .domains import guide
from .evidence import temporal_changes
from .media import permissions, read_media
from .scope import inspect, pins


def _versions():
    return dict(protocol=prompts.VERSION, prompts=digest([prompts.COMMON, prompts.PROMPTS,
                prompts.ZONES, prompts.READINGS, prompts.CUES, prompts.CHECK]),
                register=digest({p.name: p.read_text(encoding="utf-8")
                                 for p in sorted(REGISTER.parent.glob("*.md"))}))


def start(db, plan, adapter, *, retrieve=None):
    """Freeze a plan without reading media. The optional offline retriever must expose version."""
    text(adapter.version)
    if not callable(getattr(adapter, "respond", None)):
        raise ValueError("Expected a model adapter")
    versions = {"adapter": adapter.version}
    if retrieve is not None:
        text(retrieve.version)
        versions["retriever"] = retrieve.version
    plan = parse(dump(plan))
    scope = inspect(db, plan)
    if any(v["mode"] == "retrieval" for v in scope["bindings"].values()) and retrieve is None:
        raise ValueError("Supply an offline retriever or select a registered local file")
    frozen = pins(scope)
    manifest = dict(collection=plan["event_id"], scope="visual/" + plan["appearance_id"],
                    input_version=digest(plan), software_version="auto", method_version=EDITION,
                    sources={"evidence": frozen["inputs"]}, models=versions,
                    settings=dict(plan=plan, pins=frozen, **_versions()), steps=list(prompts.PASSES))
    return runs.start(db, manifest)


def _plan(manifest):
    settings = manifest["settings"]
    if (manifest["steps"] != list(prompts.PASSES) or settings.get("protocol") != prompts.VERSION
            or manifest["method_version"] != EDITION or not manifest["scope"].startswith("visual/")):
        raise ValueError("Not a compatible visual run")
    plan = settings["plan"]
    if (manifest["input_version"] != digest(plan) or manifest["collection"] != plan["event_id"]
            or manifest["scope"] != "visual/" + plan["appearance_id"]):
        raise ValueError("Invalid visual plan")
    return plan


def status(db, run_id):
    """Distinguish revoked evidence from changes to the model's other inputs.

    current_drafts follows recorded observation dependencies. A changed
    non-cited view prompts reinspection without becoming evidence for a draft.
    """
    with runs._transaction(db, write=False):
        state = runs._status(db, run_id)
        plan = _plan(state["manifest"])
        result = state["completed"].get("verification", {})
        current = {row[0] for row in db.execute(
            "SELECT revision_id FROM obs_current_readings WHERE run_id=? AND stage='draft'", (run_id,))}
        state["input_changes"] = _input_changes(db, state, plan, result)
        state["current_drafts"] = {k: v in current and "temporal" not in state["input_changes"][k]
                                   for k, v in result.get("drafts", {}).items()}
        state["requires_reinspection"] = {k: any(v.values())
                                           for k, v in state["input_changes"].items()}
        return state


def _input_changes(db, state, plan, result):
    if not result.get("drafts"):
        return {}
    event = plan["event_id"]
    invalid = temporal_changes(db, event)
    matches = dict(db.execute("""SELECT view_id,match_revision FROM evidence_current_matches
                              WHERE event_id=? AND appearance_id=?""", (event, plan["appearance_id"])))
    cited = defaultdict(set)
    for revision, view, match in db.execute("""SELECT revision_id,view_id,match_revision
            FROM obs_evidence JOIN obs_revisions USING(event_id,revision_id)
            WHERE event_id=? AND run_id=?""", (event, state["run_id"])):
        cited[revision].add((view, match))
    pins = state["manifest"]["settings"]["pins"]
    inputs = {f"v{i}": (p["view_id"], p["match_revision"]) for i, p in enumerate(plan["views"], 1)}
    changes = {}
    for question in plan["questions"]:
        key = question["key"]
        revision = result["drafts"][key]
        # Older runs did not log per-question aliases. Limit the reconstruction
        # to usable inputs of the recorded pass, excluding withheld views.
        aliases = result.get("input_views", {}).get(key)
        if aliases is None:
            if question.get("claims"):
                aliases = []
            elif key in state["completed"]["motion"]["questions"]:
                aliases = [k for group in pins["motion"] for k in group]
            else:
                aliases = list(pins["views"])
        changes[key] = dict(cited=[], context=[])
        if revision in invalid:
            changes[key]["temporal"] = invalid[revision]
        for view, match in sorted(cited[revision] | {inputs[k] for k in aliases}):
            if matches.get(view) != match:
                role = "cited" if (view, match) in cited[revision] else "context"
                changes[key][role].append(dict(view_id=view, match_revision=match,
                                               current_match_revision=matches.get(view)))
    return changes


def _heads(db, plan, scope):
    for details in scope["questions"].values():
        q = details["scope"]
        stream = dump([[q["entity_id"], q["feature_id"], q["region"], q["side"], plan.get("state_id"),
                        q["family_id"], q["qualifier"], q["basis"]], "draft", None])
        if head(db, plan["event_id"], "observation", stream) != q["previous"]:
            raise ValueError(f"Reconcile the previous draft for {q['key']} before analysis")


def _target(details):
    q = details["scope"]
    return dict(question={k: q[k] for k in ("domain", "feature_id", "region", "zone", "side",
                                             "qualifier", "rule_revision")},
                definition=details["rule"], entity=details["target"],
                participants=details["participants"], family=details["family"],
                cue_guide=guide(q["domain"], q["feature_id"]))


class _Pass:
    def __init__(self, db, state, adapter, retrieve, media):
        manifest = state["manifest"]
        self.plan = _plan(manifest)
        self.event = self.plan["event_id"]
        self.run_id = state["run_id"]
        self.history = state["completed"]
        self.db, self.adapter, self.retrieve, self.media = db, adapter, retrieve, media
        self.model = manifest["models"]["adapter"]
        self.retriever_version = manifest["models"].get("retriever")
        self.scope = inspect(db, self.plan)
        if pins(self.scope) != manifest["settings"]["pins"]:
            raise ValueError("Evidence, permission or scope changed. Start a new run.")
        _heads(db, self.plan, self.scope)
        self.calls = {}
        self.views = self.scope["views"]
        self.motion = {v: self.views[v] for group in self.scope["motion"] for v in group}

    def _authorize(self):
        if (self.model != self.adapter.version
                or self.retriever_version != getattr(self.retrieve, "version", None)):
            raise ValueError("Model or retriever version changed")
        for binding in [*self.scope["bindings"].values(), *self.scope["questions"].values()]:
            for source, revisions in binding["rights"].items():
                if revisions != permissions(self.db, self.event, source, *revisions):
                    raise ValueError("Permission revision changed")

    def _request(self, prompt, call, output, views, **context):
        # A run step owns a write transaction. Rights and matches cannot change
        # underneath it. Recheck expiry before I/O and again before dispatch.
        for key in views:
            if key not in self.media:
                self._authorize()
                data = read_media(self.scope["bindings"][key], self.retrieve, db=self.db)
                self.media[key] = base64.b64encode(data).decode("ascii")
        request = dict(protocol=prompts.VERSION, model=self.model, call=call, run_id=self.run_id,
                       prompt=prompts.COMMON + " " + prompts.PROMPTS[prompt],
                       output=output, context=context,
                       views={k: dict(v, data_base64=self.media[k]) for k, v in views.items()})
        self._authorize()
        result, request_id = dispatch(self.adapter, deepcopy(request))
        self.calls[call] = request_id
        return result

    def _scan(self, step):
        relevant = self.motion if step == "motion" else self.views
        if not relevant:
            return []
        context = dict(zones=list(prompts.ZONES))
        if step == "sweep":
            context["zones"] = prompts.ZONES
        if step == "boundaries":
            context.update({s: self.history[s]["readings"] for s in ("inventory", "sweep")})
        if step == "relationships":
            context["boundaries"] = self.history["boundaries"]["readings"]
        if step == "motion":
            context["tracks"] = self.scope["motion"]
        if step == "composition":
            context.update({s: self.history[s]["readings"] for s in ("boundaries", "relationships", "motion")})
            context["drafts"] = {k: v["proposal"]["answer"] for s in ("features", "relationships", "motion")
                                 for k, v in self.history[s]["questions"].items()}
        # Inventory, the regional sweep and fresh verification receive no previous
        # proposals, registered entity labels, publisher captions or source claims.
        response = self._request(step, step, prompts.READINGS, relevant, **context)
        return readings(response, relevant)

    def _propose(self, step, key, details):
        relevant = self.motion if step == "motion" else self.views
        context = _target(details)
        if step == "motion":
            context["tracks"] = self.scope["motion"]
        if step in ("features", "relationships"):
            context["boundaries"] = self.history["boundaries"]["readings"]
        raw = self._request(step, f"{step}/{key}", prompts.CUES, relevant, **context) if relevant else None
        proposal = candidate(self.db, self.plan, self.scope, details, raw, relevant)
        return dict(response=raw, proposal=proposal)

    def _verify(self, key, details, fresh):
        q = details["scope"]
        if q["claims"]:
            self._authorize()
            return candidate(self.db, self.plan, self.scope, details, None, {}), None
        step = q["pass"]
        stored = self.history[step]["questions"][key]
        raw = stored["response"]
        relevant = self.motion if step == "motion" else self.views
        proposed = candidate(self.db, self.plan, self.scope, details, raw, relevant)
        if proposed != stored["proposal"]:
            raise ValueError("Checkpoint no longer matches its evidence")
        if proposed["answer"]["status"] not in RESOLVED:
            return proposed, None
        review = self._request("check", "check/" + key, prompts.CHECK, relevant, **_target(details),
                               proposal=proposed["answer"], inspection=raw, fresh=fresh)
        return checked(proposed, review, q, raw, fresh), review

    def _finish(self, fresh):
        drafts, checks, routes, counts = {}, {}, {}, Counter()
        input_views = {}
        for key, details in self.scope["questions"].items():
            q = details["scope"]
            result, review = self._verify(key, details, fresh)
            aliases = set(self.motion if q["pass"] == "motion" else self.views)
            if review:
                aliases.update(r["view"] for r in fresh)
            input_views[key] = [] if q["claims"] else sorted(aliases)
            answer = result["answer"]
            status = answer["status"]
            counts[status] += 1
            if review:
                checks[key] = review
            if status not in RESOLVED:
                routes[key] = dict(status=status, need=answer.get("missing") or answer["reason"],
                                   seek=details["rule"]["supporting"], fallback=details["rule"]["fallback"])
            kwargs = {k: q[k] for k in ("entity_id", "feature_id", "region", "side", "rule_revision",
                                        "basis", "family_id", "qualifier", "previous")}
            drafts[key] = obs.record(
                self.db, self.event, **kwargs, **answer, run_id=self.run_id,
                state_id=self.plan.get("state_id"), stage="draft", author=self.plan["author"],
                method=prompts.VERSION + "/" + ("mapped-source" if q["claims"] else self.model),
                origin="software" if q["claims"] else "machine",
                evidence=result["evidence"], claims=result["claims"])
        self._authorize()
        return dict(drafts=drafts, checks=checks, routes=routes, input_views=input_views,
                    coverage=dict(questions=sum(counts.values()), by_status=dict(counts),
                                  unexamined_regions=[k for k, row in self.history["sweep"]["coverage"].items()
                                                      if not row["examined"]],
                                  omitted=self.scope["omitted"], withheld=self.scope["skipped"]))

    def execute(self, step):
        result = dict(calls=self.calls)
        if step != "features":
            result["readings"] = self._scan(step)
        if step == "sweep":
            result["coverage"] = sweep_coverage(self.history["inventory"]["readings"],
                                                result["readings"], self.views)
        if step == "motion":
            result["tracks"] = self.scope["motion"]
            result["inspection"] = (self.scope["motion_gap"] if not self.motion else
                                    "examined" if result["readings"] else "not_examined")
        if step == "verification":
            result.update(self._finish(result["readings"]))
        else:
            result["questions"] = {key: self._propose(step, key, details)
                                   for key, details in self.scope["questions"].items()
                                   if details["scope"]["pass"] == step}
        return result


def resume(db, run_id, adapter, *, retry=False, through=None, retrieve=None):
    """Resume pending passes using the original plan. Explicit retry preserves failure history."""
    state = status(db, run_id)
    manifest = state["manifest"]
    if through is not None and through not in prompts.PASSES:
        raise ValueError("Unknown pass")
    versions = {"adapter": adapter.version}
    if retrieve is not None:
        versions["retriever"] = retrieve.version
    if versions != manifest["models"]:
        raise ValueError("Model or retriever version changed")
    if not state["next_step"] or through in state["completed"]:
        return state
    if any(manifest["settings"].get(k) != v for k, v in _versions().items()):
        raise ValueError("Prompt or written method changed")
    if state["failed"] and retry:
        runs.retry(db, run_id, state["next_step"])
        state = status(db, run_id)
    media = {}
    while state["next_step"] and through not in state["completed"]:
        step = state["next_step"]
        runs.perform(db, run_id, step,
                     lambda work: _Pass(work, state, adapter, retrieve, media).execute(step))
        state = status(db, run_id)
    return state


def run(db, plan, adapter, *, retry=False, through=None, retrieve=None):
    """Start or recover this exact plan, and process until through or completion."""
    run_id = start(db, plan, adapter, retrieve=retrieve)
    return resume(db, run_id, adapter, retry=retry, through=through, retrieve=retrieve)
