"""The port bridge, live: a bridged sandbox reaches the ports it names and nothing else."""

from __future__ import annotations

import http.server
import shutil
import subprocess
import threading
import time

import pytest

from bridge import port_bridge
from sandbox import BRIDGE_PYTHON, bwrap_argv

pytestmark = pytest.mark.skipif(shutil.which("bwrap") is None, reason="bwrap is not installed")

PROBE = """
import socket, sys, urllib.request
bridged, unbridged = int(sys.argv[1]), int(sys.argv[2])
body = urllib.request.urlopen(f"http://127.0.0.1:{bridged}/", timeout=5).read()
assert body == b"from the host", body
for host, port in (("127.0.0.1", unbridged), ("1.1.1.1", 80)):
    try:
        socket.create_connection((host, port), timeout=3).close()
        sys.exit(f"reached {host}:{port}")
    except OSError:
        pass
sys.exit(7)
"""


class Hello(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"from the host")

    def log_message(self, format, *args):
        pass


@pytest.fixture
def servers():
    made = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hello) for _ in range(2)]
    for server in made:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield [server.server_address[1] for server in made]
    for server in made:
        server.shutdown()


def test_a_bridged_sandbox_reaches_only_its_ports(tmp_path, servers):
    bridged, unbridged = servers
    with port_bridge([bridged]) as sockets:
        argv = bwrap_argv(
            [BRIDGE_PYTHON, "-I", "-c", PROBE, str(bridged), str(unbridged)],
            tmp_path,
            bridge=(sockets, [bridged]),
        )
        assert "--unshare-net" in argv
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    # 7 is the probe's own code: every check passed, and the exit code came through the relay.
    assert done.returncode == 7, done.stderr


def test_a_bridged_env_reaches_the_child_but_never_the_argv(tmp_path):
    # Every user on the box reads argv in /proc; the token must not be in it.
    secret = "not-on-the-command-line"
    probe = "import os, sys; sys.exit(0 if os.environ.get('HAI_TOKEN') == sys.argv[1][::-1] else 9)"
    with port_bridge([]) as sockets:
        argv = bwrap_argv(
            [BRIDGE_PYTHON, "-I", "-c", probe, secret[::-1]], tmp_path,
            env={"HAI_TOKEN": secret}, bridge=(sockets, []),
        )
        assert not any(secret in arg for arg in argv), argv
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        assert done.returncode == 0, done.stderr
        assert not list(sockets.iterdir()), "the env file outlived the bridge's start"


def test_bwrap_run_keeps_a_key_off_the_argv_on_an_allowlisted_sandbox(tmp_path, monkeypatch):
    # The bench candidates pass OPENROUTER_API_KEY and ANTHROPIC_API_KEY this way.
    import sandbox

    secret = "sk-not-on-the-command-line"
    seen = []
    real_run = subprocess.run
    monkeypatch.setattr(sandbox.subprocess, "run", lambda argv, **kw: seen.append(argv) or real_run(argv, **kw))
    probe = "import os, sys; sys.exit(0 if os.environ.get('KEY') == sys.argv[1][::-1] else 9)"
    done = sandbox.bwrap_run(
        [BRIDGE_PYTHON, "-I", "-c", probe, secret[::-1]], tmp_path, ("127.0.0.1",), env={"KEY": secret}, timeout=60,
    )
    assert seen and not any(secret in arg for arg in seen[0]), seen
    assert done.returncode == 0, done.stderr


def test_closing_the_bridge_ends_its_threads(servers):
    before = threading.active_count()
    with port_bridge(servers):
        assert threading.active_count() == before + len(servers)
    deadline = time.monotonic() + 5
    while threading.active_count() > before and time.monotonic() < deadline:
        time.sleep(0.05)
    assert threading.active_count() == before


def test_a_bridge_and_an_allowlist_are_exclusive(tmp_path):
    from sandbox import SandboxRefused

    with pytest.raises(SandboxRefused):
        bwrap_argv(["true"], tmp_path, ("127.0.0.1",), bridge=(tmp_path, [1]))
