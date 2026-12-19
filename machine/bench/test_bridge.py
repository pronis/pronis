"""The port bridge, live: a bridged sandbox reaches the ports it names and nothing else."""

from __future__ import annotations

import http.server
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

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
    probe = "import os, sys; sys.exit(0 if os.environ.get('PRONIS_TOKEN') == sys.argv[1][::-1] else 9)"
    with port_bridge([]) as sockets:
        argv = bwrap_argv(
            [BRIDGE_PYTHON, "-I", "-c", probe, secret[::-1]], tmp_path,
            env={"PRONIS_TOKEN": secret}, bridge=(sockets, []),
        )
        assert not any(secret in arg for arg in argv), argv
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        assert done.returncode == 0, done.stderr
        assert not list(sockets.iterdir()), "the env file outlived the bridge's start"


needs_pasta = pytest.mark.skipif(
    shutil.which("bwrap") is None or __import__("sandbox").pasta_problem() is not None,
    reason="no pasta that can hold an allowlisted sandbox")


@needs_pasta
def test_bwrap_run_keeps_a_key_off_the_argv_on_an_allowlisted_sandbox(tmp_path, monkeypatch):
    # The bench candidates pass OPENROUTER_API_KEY and ANTHROPIC_API_KEY this way.
    import sandbox

    secret = "sk-not-on-the-command-line"
    seen = []
    real_popen = subprocess.Popen
    monkeypatch.setattr(sandbox.subprocess, "Popen", lambda argv, **kw: seen.append(argv) or real_popen(argv, **kw))
    probe = "import os, sys; sys.exit(0 if os.environ.get('KEY') == sys.argv[1][::-1] else 9)"
    done = sandbox.bwrap_run(
        [BRIDGE_PYTHON, "-I", "-c", probe, secret[::-1]], tmp_path, ("127.0.0.1",), env={"KEY": secret}, timeout=60,
    )
    assert seen and not any(secret in arg for arg in seen[0]), seen
    assert done.returncode == 0, done.stderr




@needs_pasta
def test_an_allowlisted_sandbox_has_a_network_without_the_hosts_loopback(tmp_path, servers):
    # The scout's install step and the bench candidates: internet yes, ActivityWatch no.
    probe = (
        "import socket, sys\n"
        "try:\n    socket.create_connection(('127.0.0.1', int(sys.argv[1])), timeout=3).close()\n"
        "except OSError:\n    sys.exit(7)\n"
        "sys.exit('reached the host loopback')\n"
    )
    done = sandbox_run([BRIDGE_PYTHON, "-I", "-c", probe, str(servers[0])], tmp_path)
    assert done.returncode == 7, done.stderr
    assert done.args[0] == "pasta"


@needs_pasta
def test_an_allowlisted_sandbox_resolves_through_pastas_forwarder(tmp_path):
    done = sandbox_run(["cat", "/etc/resolv.conf"], tmp_path)
    assert done.returncode == 0, done.stderr
    assert "nameserver 169.254.1.1" in done.stdout


@needs_pasta
def test_a_timed_out_sandbox_leaves_nothing_running(tmp_path):
    # Killing pasta alone left bwrap and its child alive; argv is unique to this test.
    # A leaked child also holds the output pipes, so the call hangs instead of raising.
    marker = ["sleep", "3599.25"]
    raised = []
    call = threading.Thread(target=lambda: raised.append(timed_out(marker, tmp_path)), daemon=True)
    call.start()
    call.join(30)
    time.sleep(0.5)
    alive = []
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            if cmdline.read_bytes().split(b"\0")[:2] == [m.encode() for m in marker]:
                alive.append(int(cmdline.parent.name))
        except OSError:
            pass
    for pid in alive:
        os.kill(pid, signal.SIGKILL)
    assert raised == [True] and not alive, f"raised={raised} left running: {alive}"


def timed_out(cmd, repo):
    try:
        sandbox_run(cmd, repo, timeout=2)
    except subprocess.TimeoutExpired:
        return True
    return False


def test_an_allowlist_without_pasta_is_refused(tmp_path, monkeypatch):
    import sandbox
    from sandbox import SandboxRefused

    monkeypatch.setattr(sandbox.shutil, "which", lambda name: None)
    with pytest.raises(SandboxRefused, match="pasta"):
        sandbox.bwrap_run(["true"], tmp_path, ("pypi.org",))


def test_a_pasta_too_old_for_the_loopback_flag_is_refused_by_name(tmp_path, monkeypatch):
    import sandbox
    from sandbox import SandboxRefused

    old = subprocess.CompletedProcess([], 0, stdout="Usage: pasta [OPTION]...\n  -t, --tcp-ports SPEC\n", stderr="")
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: "/usr/bin/pasta")
    addrs = subprocess.CompletedProcess([], 0, stdout="2: eth0    inet 192.0.2.7/24 brd 192.0.2.255 scope global eth0\n", stderr="")
    monkeypatch.setattr(sandbox.subprocess, "run", lambda argv, *a, **k: addrs if argv[0] == "ip" else old)
    with pytest.raises(SandboxRefused, match="too old for --map-host-loopback"):
        sandbox.bwrap_run(["true"], tmp_path, ("pypi.org",))


def sandbox_run(cmd, repo, timeout=60):
    import sandbox

    return sandbox.bwrap_run(cmd, repo, ("pypi.org",), timeout=timeout)


def test_closing_the_bridge_ends_its_threads(servers):
    before = threading.active_count()
    with port_bridge(servers):
        assert threading.active_count() == before + len(servers)
    deadline = time.monotonic() + 5
    while threading.active_count() > before and time.monotonic() < deadline:
        time.sleep(0.05)
    assert threading.active_count() == before


@needs_pasta
def test_a_bridged_allowlisted_sandbox_reaches_its_ports_and_not_the_rest_of_the_loopback(tmp_path, servers):
    # An agent given the web still reaches context through the bridge, and still not ActivityWatch.
    bridged, unbridged = servers
    probe = (
        "import socket, sys, urllib.request\n"
        "assert urllib.request.urlopen(f'http://127.0.0.1:{sys.argv[1]}/', timeout=5).read() == b'from the host'\n"
        "try:\n    socket.create_connection(('127.0.0.1', int(sys.argv[2])), timeout=3).close()\n"
        "except OSError:\n    sys.exit(7)\n"
        "sys.exit('reached the host loopback')\n"
    )
    with port_bridge([bridged]) as sockets:
        argv = bwrap_argv([BRIDGE_PYTHON, "-I", "-c", probe, str(bridged), str(unbridged)], tmp_path,
                          ("*",), bridge=(sockets, [bridged]))
        assert argv[0] == "pasta" and "--unshare-net" not in argv
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert done.returncode == 7, done.stderr


def test_a_listening_port_is_forwarded_from_the_host_loopback_alone(tmp_path):
    argv = bwrap_argv(["true"], tmp_path, ["*"], listen=18999)
    at = argv.index("--tcp-ports") + 1
    assert argv[at] == "127.0.0.1/18999"
    assert argv[argv.index("--udp-ports") + 1] == "none"
    assert bwrap_argv(["true"], tmp_path, ["*"])[at] == "none"


def test_a_listening_port_without_pasta_is_refused(tmp_path):
    from sandbox import SandboxRefused

    with pytest.raises(SandboxRefused):
        bwrap_argv(["true"], tmp_path, listen=18999)
