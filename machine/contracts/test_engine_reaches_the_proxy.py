"""Contract: inference reaches the model through hai-context, never around it.

Measured 2026-09-06 — with `llama-server` on `:8080`, a completion through
`jarvis serve` succeeded and llama-server logged the eval, while hai-context's
access log recorded only `GET /v1/models`. The proxy was up, hai-doctor and
hai-smoke were green, and everything the proxy exists for (the context window,
token accounting, KV-slot save/restore, the ledger, escalation) was skipped.

Why: `serve.py` selects the configured engine, then wraps it together with
*every discovered* engine in a `MultiEngine` (`cli/serve.py:252-268`), whose
model map is last-writer-wins (`engine/multi.py:37` —
``self._model_map[model_id] = engine``). `MLXEngineConfig.host` defaults to
``http://localhost:8080`` (`core/config.py:401`), so a llama-server on `:8080`
is discovered as the `mlx` engine and takes ownership of the model id the
proxy also advertises. The engine fork is not this repo's to change, so the
composition root moves the backend off every port OpenJarvis probes.
"""

from __future__ import annotations

import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from openjarvis.core.config import JarvisConfig
from openjarvis.core.registry import EngineRegistry
from openjarvis.core.types import Message, Role
from openjarvis.engine._discovery import _make_engine
from openjarvis.engine.multi import MultiEngine

UNITS = Path(__file__).resolve().parents[1] / "boot" / "units"
# The gateway's own port is excluded on purpose: `jarvis serve` runs discovery
# before it binds, so nothing is listening there to be discovered.
GATEWAY_UNIT = "pronis-gateway.service"


def _unit_ports() -> dict[str, set[int]]:
    """Every port a HAI unit is up on while the gateway runs its discovery."""
    ports: dict[str, set[int]] = {}
    for unit in sorted(UNITS.glob("pronis*.service")):  # the files; the hai-* names are links to them
        if unit.name == GATEWAY_UNIT:
            continue
        text = unit.read_text()
        literal = re.findall(r"127\.0\.0\.1:(\d+)\b", text)
        env = dict(re.findall(r"^Environment=(\w+)=(\S+)$", text, re.M))
        found_ports = ports.setdefault(unit.name, set())
        for found in literal:
            found_ports.add(int(found))
        for name, value in env.items():
            if name.endswith("_PORT"):
                found_ports.add(int(value))
    return ports


def _openjarvis_default_ports() -> dict[int, list[str]]:
    """Loopback ports OpenJarvis's engine discovery probes with no config."""
    blank = JarvisConfig()
    probed: dict[int, list[str]] = {}
    for key in EngineRegistry.keys():
        try:
            host = getattr(_make_engine(key, blank), "_host", "")
        except Exception:  # pragma: no cover — an engine that cannot be built is not probed
            continue
        parts = urlsplit(host)
        if parts.hostname in ("localhost", "127.0.0.1") and parts.port:
            probed.setdefault(parts.port, []).append(key)
    return probed


def test_no_hai_unit_sits_on_a_port_openjarvis_probes():
    probed = _openjarvis_default_ports()
    assert 8080 in probed, "engine defaults moved — re-read cli/serve.py before trusting this test"
    collisions = {
        unit: (port, probed[port])
        for unit, ports in _unit_ports().items()
        for port in ports
        if port in probed
    }
    assert not collisions, (
        f"{collisions} — OpenJarvis discovery finds these as its own engines, and "
        "MultiEngine's last-writer-wins model map routes inference straight to them, "
        "around hai-context (:18701)"
    )


def test_unit_with_two_ports_is_caught_as_a_collision(tmp_path, monkeypatch):
    """Regression: _unit_ports used to assign into a dict[str, int], so a unit's
    second port match overwrote its first. A unit whose *earlier* match collides
    with a probed port and whose *later* match (e.g. its healthz literal) does
    not would then lose the collision entirely — which is exactly how
    hai-context's real :18703 upstream vanished behind its own :18701 healthz.
    """
    monkeypatch.setattr(sys.modules[__name__], "UNITS", tmp_path)
    (tmp_path / "pronis-fixture.service").write_text(
        "[Service]\n"
        "Environment=PRONIS_FIXTURE_UPSTREAM=http://127.0.0.1:8080\n"
        "ExecStartPost=/bin/sh wait-healthy.sh http://127.0.0.1:19701/healthz 20 strict\n"
    )
    probed = _openjarvis_default_ports()
    assert 8080 in probed, "engine defaults moved — re-read cli/serve.py before trusting this test"
    collisions = {
        unit: (port, probed[port])
        for unit, ports in _unit_ports().items()
        for port in ports
        if port in probed
    }
    assert "pronis-fixture.service" in collisions


class _Recorder(BaseHTTPRequestHandler):
    """A minimal OpenAI-compatible endpoint that remembers what it was asked."""

    def log_message(self, *args):  # noqa: ANN002 — silence the stdlib access log
        pass

    def _json(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 — stdlib naming
        self.server.hits.append(f"GET {self.path}")
        self._json({"data": [{"id": "hai-test-model"}]})

    def do_POST(self):  # noqa: N802 — stdlib naming
        self.rfile.read(int(self.headers.get("content-length") or 0))
        self.server.hits.append(f"POST {self.path}")
        self._json({"choices": [{"message": {"role": "assistant", "content": "hi"}}]})


@pytest.fixture
def endpoint():
    """Start a stub engine endpoint on an ephemeral port; yield (host, hits)."""
    servers = []

    def start():
        server = HTTPServer(("127.0.0.1", 0), _Recorder)
        server.hits = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}", server.hits

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_a_second_engine_on_the_model_steals_the_completion(endpoint):
    """The mechanism the port rule guards, on the fork's own code.

    If this ever stops holding — a `MultiEngine` that keeps the selected engine,
    or a `serve.py` that stops merging discovered ones — the port rule above can
    be relaxed. Until then it is the only thing keeping the hop intact.
    """
    proxy_host, proxy_hits = endpoint()
    backend_host, backend_hits = endpoint()

    config = JarvisConfig()
    config.engine.default = "llamacpp"
    config.engine.llamacpp.host = proxy_host
    config.engine.mlx.host = backend_host

    selected = _make_engine("llamacpp", config)
    intruder = _make_engine("mlx", config)
    # serve.py's own order: the selected engine first, discovered ones after.
    multi = MultiEngine([("llamacpp", selected), ("mlx", intruder)])
    multi.generate([Message(role=Role.USER, content="hello")], model="hai-test-model")

    assert multi.engine_key_for("hai-test-model") == "mlx"
    assert not [hit for hit in proxy_hits if hit.startswith("POST")], (
        "the configured engine kept the completion — MultiEngine no longer "
        "last-writer-wins, so re-read RULES.md's llama-server port rule"
    )
    assert "POST /v1/chat/completions" in backend_hits
