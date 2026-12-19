"""An allowlisted sandbox reaches the internet and its bridged port, never the host's private networks."""

from __future__ import annotations

import http.server
import os
import shutil
import subprocess
import threading

import pytest

from bridge import port_bridge
from sandbox import BRIDGE_PYTHON, PASTA, PASTA_ROUTES, bwrap_argv, own_addresses, pasta_problem

pytestmark = pytest.mark.skipif(
    shutil.which("bwrap") is None or pasta_problem() is not None, reason="bwrap or pasta is unusable here"
)

# Never-assigned addresses in each blocked range: no host answers them, so only the
# routes can make the connect fail at once with "network/host unreachable" (ENETUNREACH 101, EHOSTUNREACH 113).
RANGES = ("10.255.255.1", "172.31.255.1", "192.168.255.254", "100.64.0.1", "169.254.169.254", "fd7a:115c:a1e0::1", "fd12::1")
PROBE = """
import errno, socket, sys
port, github = int(sys.argv[1]), sys.argv[2]
blocked = sys.argv[3:]
for host in blocked:
    try:
        socket.create_connection((host, port if ":" not in host or host.startswith("fd7a") else 80), timeout=3).close()
        sys.exit(f"reached {host}")
    except OSError as e:
        if e.errno not in (errno.ENETUNREACH, errno.EHOSTUNREACH):
            sys.exit(f"{host}: {e!r}, not cut off by a route")
socket.create_connection((github, 443), timeout=10).close()
"""


class Hello(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"from the host")

    def log_message(self, format, *args):
        pass


def host_addresses() -> list[str]:
    """This box's own non-loopback addresses: where a service bound to every interface also
    answers. Its global IPv6 ones come from the ISP's prefix, the one range no fixed route covers."""
    v4 = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True, check=True).stdout
    v6 = subprocess.run(["ip", "-6", "-o", "addr", "show", "scope", "global"], capture_output=True, text=True).stdout
    return [line.split()[3].split("/")[0] for line in (v4 + v6).splitlines() if " lo " not in line]


@pytest.fixture
def server():
    made = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Hello)
    threading.Thread(target=made.serve_forever, daemon=True).start()
    yield made.server_address[1]
    made.shutdown()


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)


def test_a_confined_child_cannot_reach_the_hosts_own_networks(tmp_path, server):
    github = socket_resolve("github.com")
    if github is None:
        pytest.skip("this box cannot resolve github.com")
    own = host_addresses()
    assert own, "the box has no non-loopback address to try"
    done = run(bwrap_argv(["/usr/bin/python3", "-I", "-c", PROBE, str(server), github, *own, *RANGES], tmp_path, ["*"]))
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_confined_child_cannot_delete_the_routes(tmp_path):
    # Whether `ip` is refused or not, the range must still be cut off afterwards.
    script = (
        "ip route del unreachable 10.0.0.0/8 2>/dev/null; ip route flush table main 2>/dev/null; "
        "/usr/bin/python3 -I -c \"import socket; socket.create_connection(('10.255.255.1', 80), timeout=3)\" 2>&1"
    )
    done = run(bwrap_argv(["sh", "-c", script], tmp_path, ["*"]))
    assert "No route to host" in done.stdout or "unreachable" in done.stdout, done.stdout + done.stderr


def test_an_allowlisted_bridge_and_resolver_still_work(tmp_path, server):
    probe = (
        "import socket, sys, urllib.request\n"
        "socket.getaddrinfo('github.com', 443)\n"
        f"assert urllib.request.urlopen('http://127.0.0.1:{server}/', timeout=5).read() == b'from the host'\n"
    )
    with port_bridge([server]) as sockets:
        argv = bwrap_argv([BRIDGE_PYTHON, "-I", "-c", probe], tmp_path, ["*"], bridge=(sockets, [server]))
        done = run(argv)
    assert done.returncode == 0, done.stderr


def socket_resolve(name: str) -> str | None:
    import socket

    try:
        return socket.gethostbyname(name)
    except OSError:
        return None


def test_a_box_with_ipv6_off_still_starts_the_sandbox():
    # IPv6 is switched off inside pasta's namespace before the route step runs, as on a box booted without it.
    off = "for f in /proc/sys/net/ipv6/conf/*/disable_ipv6; do echo 1 > $f; done; exec sh -c \"$0\" sh '' true"
    run = subprocess.run([*PASTA, "--", "sh", "-c", off, PASTA_ROUTES], capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr


def test_each_own_address_gets_its_own_route(tmp_path):
    # A public IPv4 on the host sits in no blocked range; only its /32 route keeps pasta from carrying a connection to it.
    own = own_addresses().split()
    assert own, "the box has no global IPv4 address to check"
    run = subprocess.run(bwrap_argv(["ip", "-4", "route", "show"], tmp_path, ["*"]), capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr
    unreachable = [line.split()[1] for line in run.stdout.splitlines() if line.startswith("unreachable")]
    assert set(own) <= set(unreachable), run.stdout


def test_a_box_whose_addresses_cannot_be_listed_has_no_usable_pasta(tmp_path, monkeypatch):
    # Callers (the tab launcher, guest engines) fall back on pasta_problem(); a launch must never fail later on it.
    fake = tmp_path / "ip"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    assert "could not list this box's addresses" in (pasta_problem() or "")
