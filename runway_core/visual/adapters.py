"""Offline request/response protocol. Implement version and respond(request).

For a trusted stateless local model use JsonAdapter(version, exchange) where
exchange consumes one JSON string and returns one JSON string with the same
request_id and a result object. No network, files or model runtime are opened
by this adapter. Keep the transport private and ephemeral. Adapter calls can
repeat after interruptions, so they must be safe to retry.
"""

from copy import deepcopy
import hashlib
import json
from typing import Protocol

from ..observations.storage import dump, text


def digest(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def parse(raw):
    def pairs(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("Duplicate JSON field")
        return obj
    value = json.loads(raw, object_pairs_hook=pairs)
    dump(value)  # prohibit non-finite numbers
    return value


def fields(item, required, optional=()):
    if not isinstance(item, dict) or not set(required) <= item.keys() <= set(required) | set(optional):
        raise ValueError("Expected object with fields " + ", ".join(sorted(required))
                         + (" and optional " + ", ".join(sorted(optional)) if optional else ""))


class Adapter(Protocol):
    version: str

    def respond(self, request: dict) -> dict:
        """Return {request_id, result}. Treat each request as a fresh interaction."""
        ...


class JsonAdapter:
    def __init__(self, version, exchange):
        text(version)
        if not callable(exchange):
            raise ValueError("Expected a local JSON exchange function")
        self.version = "json-v1/" + version
        self.exchange = exchange

    def respond(self, request):
        return parse(self.exchange(dump(request)))


class FixtureAdapter:
    """Strict, deterministic responses keyed by call name, for synthetic tests only."""

    def __init__(self, responses):
        if not isinstance(responses, dict):
            raise ValueError("Expected a fixture object keyed by call")
        text(*responses)
        self._responses = parse(dump(responses))
        self.version = "synthetic-fixture-v1/" + digest(self._responses)

    def respond(self, request):
        call = request["call"]
        if call not in self._responses:
            raise ValueError("Missing fixture for " + call)
        return dict(request_id=request["request_id"], result=deepcopy(self._responses[call]))


def dispatch(adapter, request):
    """Bind model output to the precise prompt, context and original media."""
    expected = digest(request)
    try:
        envelope = adapter.respond(dict(request, request_id=expected))
    except Exception as exc:
        # An arbitrary model/transport exception can contain media or source text.
        raise ValueError("Adapter failed at " + request["call"]) from exc
    fields(envelope, {"request_id", "result"})
    if envelope["request_id"] != expected:
        raise ValueError("Mismatched model response")
    result = envelope["result"]
    if not isinstance(result, dict) or parse(dump(result)) != result:
        raise ValueError("Expected a JSON result object")
    return deepcopy(result), expected
