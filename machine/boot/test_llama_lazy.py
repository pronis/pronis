"""The model loads on the first request, not at login: nothing may Want the
server directly, or the socket stops being the thing that starts it."""

import re
from pathlib import Path

UNITS = Path(__file__).parent / "units"


def read(name: str) -> str:
    return (UNITS / name).read_text(encoding="utf-8")


def test_socket_owns_the_public_port_and_proxy_forwards_to_the_backend_port():
    server = read("pronis-llama-server.service")
    public = re.search(r"^Environment=LLAMA_PORT=(\d+)$", server, re.M).group(1)
    backend = re.search(r"^Environment=LLAMA_BACKEND_PORT=(\d+)$", server, re.M).group(1)
    assert public != backend
    assert f"ListenStream=127.0.0.1:{public}" in read("pronis-llama-proxy.socket")
    assert f"systemd-socket-proxyd $LLAMA_PROXY_ARGS 127.0.0.1:{backend}" in read("pronis-llama-proxy.service")
    assert '--port "$LLAMA_BACKEND_PORT"' in server


def test_nothing_starts_the_server_at_login():
    assert not re.search(r"^(WantedBy|RequiredBy)=", read("pronis-llama-server.service"), re.M)  # [Install] holds only Alias=
    for unit in UNITS.glob("pronis*"):
        for line in unit.read_text(encoding="utf-8").splitlines():
            if line.startswith(("Wants=", "Requires=")) and "pronis-llama-server.service" in line:
                assert unit.name == "pronis-llama-proxy.service", f"{unit.name} pulls the model at login"


def test_the_server_stops_when_the_idle_proxy_exits():
    """A sleeping llama-server still holds the NVIDIA card awake (measured 2026-10-07);
    only a stopped one lets it suspend. The proxy is the only unit requiring the server."""
    assert re.search(r"^StopWhenUnneeded=yes$", read("pronis-llama-server.service"), re.M)


def test_a_backend_that_cannot_start_refuses_callers_instead_of_hanging_them():
    """With Requires=, a failed backend fails the proxy on "dependency" and the socket
    holds every accepted connection unanswered: a box whose GGUF was deleted hung
    context, then the gateway's start gate, then the update (2026-12-09). Wants=
    starts the proxy anyway, which closes each connection the backend refuses."""
    for proxy, backend in (("pronis-llama-proxy.service", "pronis-llama-server.service"),
                           ("pronis-llama-embed-proxy.service", "pronis-llama-embed.service")):
        unit = read(proxy)
        assert not re.search(r"^Requires=", unit, re.M), proxy
        assert re.search(rf"^Wants={backend}$", unit, re.M), proxy
        # A model picker's restart of the backend still restarts the proxy with it.
        assert re.search(rf"^PartOf={backend}$", unit, re.M), proxy
        assert re.search(rf"^After={backend}$", unit, re.M), proxy
    # A failed start restart-loops through a start-post health wait (180 s for the chat
    # model) that each new caller's proxy start queues behind; a skipped one does not.
    for backend, model in (("pronis-llama-server.service", "LLAMA_MODEL"),
                           ("pronis-llama-embed.service", "LLAMA_EMBED_MODEL")):
        assert f"""ExecCondition=/bin/sh -c 'test -f "${model}"'""" in read(backend), backend


def test_the_gateway_start_and_status_checks_never_reach_the_engine():
    """jarvis `/health` calls engine.health(), a GET through :18703 that loads the
    model, so every login and gateway restart cold-loaded it (2026-10-07). The
    start gate and `pronis_cli status` ask `/livez`, which never leaves the process."""
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    import pronis_cli

    gate = re.search(r"wait-healthy\.sh (\S+)", read("pronis-gateway.service")).group(1)
    assert gate == "http://127.0.0.1:8000/livez"
    gateway = next(s for s in pronis_cli.SERVICES if s.unit == "pronis-gateway.service")
    assert gateway.health_url == gate


def _setting(unit: str, pattern: str) -> int:
    found = re.search(pattern, read(unit))
    assert found, f"{unit} no longer matches {pattern}"
    return int(found.group(1))


def test_the_gateway_starts_without_a_model_inside_its_start_timeout():
    """A local model is optional: jarvis used to wait for the pinned engine and exit 1
    without it, so a box with no model restart-looped in "activating" (VM run,
    2026-11-19). It now binds :8000 at once; the start timeout must still outlast the
    gate, or systemd ends the start first (D.72)."""
    unit = read("pronis-gateway.service")
    assert re.search(r"jarvis serve [^']*-e llamacpp --allow-engine-down'", unit)
    assert "OPENJARVIS_ENGINE_WAIT_S" not in unit
    gate = _setting("pronis-gateway.service", r"wait-healthy\.sh \S+ (\d+)")
    timeout = _setting("pronis-gateway.service", r"TimeoutStartSec=(\d+)")
    assert gate < timeout


def test_the_model_gets_its_cold_load_inside_the_start_timeout():
    """A cold load took over 60 s on a busy box (2026-10-07, D.72)."""
    gate = _setting("pronis-llama-server.service", r"wait-healthy\.sh \S+ (\d+)")
    timeout = _setting("pronis-llama-server.service", r"TimeoutStartSec=(\d+)")
    assert 60 < gate < timeout
