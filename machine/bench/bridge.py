"""Named loopback ports into a sandbox that has no network of its own.

`--unshare-net` is all or nothing, and an agent that must call two local services
(hai-context for the model, the gateway for its gate) used to get the host's whole
network instead: the internet by IP, and every loopback service that answers
without a credential (plans/2026-10-22-local-model-hardening.md, F1). This hands
it exactly the ports it names and nothing else.

Two halves, both stdlib, one per side of the namespace:

- `port_bridge` runs in the caller: one Unix socket per port in a fresh directory,
  each connection relayed to `127.0.0.1:<port>` on the host.
- `main` runs inside the sandbox (`python3 -I bridge.py <dir> <port>... -- cmd`):
  it listens on `127.0.0.1:<port>` in the sandbox's own loopback, relays each
  connection to `<dir>/<port>.sock`, runs `cmd`, and exits with its code. So the
  child keeps the URLs it already had.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Generator, Sequence
from pathlib import Path

#: The child's environment, written by `sandbox.bwrap_argv` into the bridge's
#: private directory because a `--setenv` value is readable in /proc by every user.
ENV_FILE = "env"
#: A model catalogue's (omp's `models.yml`) loopback `baseUrl`: the ports to bridge.
LOOPBACK_URL = re.compile(r"\bbaseUrl:\s*['\"]?http://(?:127\.0\.0\.1|localhost):(\d+)")


def loopback_ports(catalogue: str) -> set[int]:
    """The loopback ports a model catalogue's providers answer on."""
    return {int(port) for port in LOOPBACK_URL.findall(catalogue)}


def _pump(src: socket.socket, dst: socket.socket) -> None:
    try:
        while data := src.recv(65536):
            dst.sendall(data)
    except OSError:
        pass
    finally:
        # Half-close, so a request body's end reaches the server while the reply streams back.
        with contextlib.suppress(OSError):
            dst.shutdown(socket.SHUT_WR)


def _serve(listener: socket.socket, connect: Callable[[], socket.socket]) -> None:
    while True:
        try:
            client, _ = listener.accept()
        except OSError:
            return  # closed: the bridge is over
        try:
            upstream = connect()
        except OSError:
            client.close()
            continue
        threading.Thread(target=_relay, args=(client, upstream), daemon=True).start()


def _relay(client: socket.socket, upstream: socket.socket) -> None:
    out = threading.Thread(target=_pump, args=(client, upstream), daemon=True)
    out.start()
    _pump(upstream, client)
    out.join()
    client.close()
    upstream.close()


def _start(listener: socket.socket, connect: Callable[[], socket.socket]) -> None:
    threading.Thread(target=_serve, args=(listener, connect), daemon=True).start()


@contextlib.contextmanager
def port_bridge(ports: Sequence[int]) -> Generator[Path]:
    """The directory of `<port>.sock` sockets, each relayed to that host loopback port."""
    # The runtime dir when there is one: private to the user, and short, since a socket
    # path over 107 bytes cannot be bound at all.
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    with tempfile.TemporaryDirectory(prefix="hai-bridge-", dir=runtime or None) as root:
        listeners = []
        try:
            for port in ports:
                listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                listener.bind(f"{root}/{port}.sock")
                listener.listen()
                listeners.append(listener)
                _start(listener, lambda port=port: socket.create_connection(("127.0.0.1", port)))
            yield Path(root)
        finally:
            for listener in listeners:
                # shutdown, not close alone: only it wakes the accept() blocked in _serve.
                with contextlib.suppress(OSError):
                    listener.shutdown(socket.SHUT_RDWR)
                listener.close()


def _unix(path: str) -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(path)
    except OSError:
        sock.close()
        raise
    return sock


def main(argv: Sequence[str]) -> int:
    """`<dir> <port>... -- cmd...`: serve the ports inside, run cmd, return its exit code."""
    split = list(argv).index("--")
    root, ports, cmd = argv[0], [int(p) for p in argv[1:split]], list(argv[split + 1:])
    for port in ports:
        listener = socket.create_server(("127.0.0.1", port))
        _start(listener, lambda port=port: _unix(f"{root}/{port}.sock"))
    env = dict(os.environ)
    env_file = Path(root) / ENV_FILE
    if env_file.exists():
        env.update(json.loads(env_file.read_text(encoding="utf-8")))
        env_file.unlink()  # the child holds it now; nothing in the sandbox rereads it
    child = subprocess.Popen(cmd, env=env)
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, lambda signum, _: child.send_signal(signum))
    code = child.wait()
    return 128 - code if code < 0 else code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
