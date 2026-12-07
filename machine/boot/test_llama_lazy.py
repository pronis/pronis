"""The model loads on the first request, not at login: nothing may Want the
server directly, or the socket stops being the thing that starts it."""

import re
from pathlib import Path

UNITS = Path(__file__).parent / "units"


def read(name: str) -> str:
    return (UNITS / name).read_text(encoding="utf-8")


def test_socket_owns_the_public_port_and_proxy_forwards_to_the_backend_port():
    server = read("hai-llama-server.service")
    public = re.search(r"^Environment=LLAMA_PORT=(\d+)$", server, re.M).group(1)
    backend = re.search(r"^Environment=LLAMA_BACKEND_PORT=(\d+)$", server, re.M).group(1)
    assert public != backend
    assert f"ListenStream=127.0.0.1:{public}" in read("hai-llama-proxy.socket")
    assert f"systemd-socket-proxyd $LLAMA_PROXY_ARGS 127.0.0.1:{backend}" in read("hai-llama-proxy.service")
    assert '--port "$LLAMA_BACKEND_PORT"' in server


def test_nothing_starts_the_server_at_login():
    assert not re.search(r"^(WantedBy|RequiredBy)=", read("hai-llama-server.service"), re.M)  # [Install] holds only Alias=
    for unit in UNITS.glob("hai*"):  # units name each other by the old name until R7
        for line in unit.read_text(encoding="utf-8").splitlines():
            if line.startswith(("Wants=", "Requires=")) and "hai-llama-server.service" in line:
                assert unit.name == "hai-llama-proxy.service", f"{unit.name} pulls the model at login"


def test_the_server_stops_when_the_idle_proxy_exits():
    """A sleeping llama-server still holds the NVIDIA card awake (measured 2026-10-07);
    only a stopped one lets it suspend. The proxy is the only unit requiring the server."""
    assert re.search(r"^StopWhenUnneeded=yes$", read("hai-llama-server.service"), re.M)


def test_the_gateway_start_and_status_checks_never_reach_the_engine():
    """jarvis `/health` calls engine.health(), a GET through :18703 that loads the
    model, so every login and gateway restart cold-loaded it (2026-10-07). The
    start gate and `haictl status` ask `/livez`, which never leaves the process."""
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    import haictl

    gate = re.search(r"wait-healthy\.sh (\S+)", read("hai-gateway.service")).group(1)
    assert gate == "http://127.0.0.1:8000/livez"
    gateway = next(s for s in haictl.SERVICES if s.unit == "hai-gateway.service")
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
    unit = read("hai-gateway.service")
    assert re.search(r"jarvis serve [^']*-e llamacpp --allow-engine-down'", unit)
    assert "OPENJARVIS_ENGINE_WAIT_S" not in unit
    gate = _setting("hai-gateway.service", r"wait-healthy\.sh \S+ (\d+)")
    timeout = _setting("hai-gateway.service", r"TimeoutStartSec=(\d+)")
    assert gate < timeout


def test_the_model_gets_its_cold_load_inside_the_start_timeout():
    """A cold load took over 60 s on a busy box (2026-10-07, D.72)."""
    gate = _setting("hai-llama-server.service", r"wait-healthy\.sh \S+ (\d+)")
    timeout = _setting("hai-llama-server.service", r"TimeoutStartSec=(\d+)")
    assert 60 < gate < timeout
