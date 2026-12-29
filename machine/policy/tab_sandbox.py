"""Runs a cockpit tab's agent inside the bench sandbox, with the paths it has outside.

    python3 tab_sandbox.py -- omp --profile door ...

The cockpit puts this in front of a launcher marked `sandbox = true` in
`terminals.toml` (`omp-door`). Inside, the agent sees:

- its tab's folder, writable, at the same path;
- the composition root (its hooks, the memoryfield, context's venv), read-only;
- `~/.bun` (omp and bun) read-only, and its omp profile (`--profile <name>`) writable;
- the memoryfield's search index, and the local embedder through a proxy that adds its
  key outside (`embed_proxy`), for the memory server's read-only tools;
- a home folder that is otherwise empty and thrown away when the tab closes, so
  `~/.ssh`, `~/.config/pronis` (the tokens and keys) and the rest of the owner's files are not there;
- the internet, through pasta; on loopback, only the ports its model and its gate
  answer on (`machine/bench/bridge.py`).

The tab's working/waiting/done dot is set through tmux, whose socket would let the
agent type into every other tab; `pane_state.js` writes each call to a relay file
instead, and this process, outside, runs the allowed ones (`relay`).

`PRONIS_TAB_SANDBOX=0` runs the command as it is; the cockpit reads the same switch
from its own environment and then leaves this out (`terminals/tmux.py` `_argv_for`).
Without pasta the tab still runs sandboxed, with no internet, and says so.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "machine" / "bench"))

from bridge import loopback_ports, port_bridge
from machine.addons.addons import switched_off
from machine.pronis_env import env as pronis_env, home as pronis_home
from sandbox import RO_BIND, bwrap_argv, pasta_problem

PANE_STATE = ROOT / "machine" / "policy" / "pane_state.sh"
#: What the agent may ask the relay to run: `pane_state.sh`'s own verbs, nothing else.
RELAYED = {"working", "waiting", "done", "compact-start", "compact-end", "session",
           "subagent-start", "subagent-stop"}
RELAY_INSIDE = "/run/pronis-pane"
#: Passed through to the agent, by name: a tab's environment also holds whatever the
#: tmux server started with, keys included (`PRONIS_SURFACE_UPSTREAM_KEY`, measured).
PASSED = re.compile(r"^(TERM|COLORTERM|LANG|LC_[A-Z]+|TZ|NO_COLOR|TMUX_PANE|OMP_[A-Z_]+|PRONIS_(TOKEN|POLICY_URL"
                    r"|POLICY_AGENT|POLICY_CONTEXT|CONTEXT_URL|MEMORY_TOOLS|PREFILL))$")
#: context, the gate, and the embedder the memory MCP server searches with.
DEFAULT_PORTS = {"PRONIS_CONTEXT_URL": 18701, "PRONIS_POLICY_URL": 8000, "PRONIS_LLAMACPP_EMBED_URL": 18706}
EMBED_PORT = DEFAULT_PORTS["PRONIS_LLAMACPP_EMBED_URL"]
#: context's `config.DEFAULT_BACKEND_KEY_FILE`: the key every local llama-server asks.
LLAMA_KEY_FILE = str(pronis_home("config") / "credentials/llama")


def profile_dir(cmd: list[str], home: Path) -> Path:
    """The omp profile the command names: `~/.omp/profiles/<name>`, or `~/.omp/agent`."""
    for flag, value in zip(cmd, [*cmd[1:], ""]):
        name = value if flag == "--profile" else flag.partition("=")[2] if flag.startswith("--profile=") else ""
        if name:
            return home / ".omp" / "profiles" / name
    return home / ".omp" / "agent"


def ports(profile: Path, env: dict[str, str]) -> list[int]:
    """The loopback ports the agent needs: each model's in its profile, and the gate's."""
    found = set()
    for models in profile.rglob("models.yml"):
        found |= loopback_ports(models.read_text(encoding="utf-8"))
    for key, default in DEFAULT_PORTS.items():
        match = re.match(r"http://(?:127\.0\.0\.1|localhost):(\d+)", env.get(key, ""))
        found.add(int(match.group(1)) if match else default)
    return sorted(found)


def relay(path: Path, env: dict[str, str], stop: threading.Event) -> None:
    """Runs each allowed `pane_state.sh` call the agent wrote to `path`, in order."""
    offset = 0
    while not stop.is_set():
        try:
            data = path.read_bytes()[offset:]
        except FileNotFoundError:
            data = b""
        lines = data.split(b"\n")
        for line in lines[:-1]:
            offset += len(line) + 1
            try:
                call = json.loads(line)
                args, stdin = [str(a) for a in call["args"]], str(call.get("input", ""))
            except (ValueError, KeyError, TypeError):
                continue
            if len(args) == 1 and args[0] in RELAYED:
                subprocess.run(["sh", str(PANE_STATE), *args], input=stdin, text=True, env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
        stop.wait(0.2)


class _UnixHTTPServer(ThreadingHTTPServer):
    address_family = socket.AF_UNIX
    daemon_threads = True

    def server_bind(self) -> None:  # HTTPServer's own reads a host and port off the address
        self.socket.bind(self.server_address)
        self.server_name, self.server_port = "localhost", 0


@contextmanager
def embed_proxy(sockets: Path, port: int = EMBED_PORT) -> Iterator[None]:
    """Serves `<sockets>/<port>.sock`: each `POST /v1/embeddings` goes on to the local
    embedder with the llama key added here, outside, so the key never enters the
    sandbox (whose mounts refuse `~/.config`) and the agent gets embeddings, nothing more."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            # Read before any refusal: a client still sending would get a broken pipe, not the 404.
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path != "/v1/embeddings":
                self.send_error(404)
                return
            headers = {"Content-Type": "application/json"}
            try:
                key = Path(pronis_env("PRONIS_LLAMA_KEY_FILE", LLAMA_KEY_FILE)).expanduser().read_text().strip()
                headers["Authorization"] = f"Bearer {key}"
            except FileNotFoundError:
                pass  # a box that mints no key runs its embedder without one
            request = urllib.request.Request(f"http://127.0.0.1:{port}/v1/embeddings", body, headers)
            try:
                with urllib.request.urlopen(request, timeout=60) as reply:
                    status, data = reply.status, reply.read()
            except urllib.error.HTTPError as exc:
                status, data = exc.code, exc.read()
            except OSError:
                self.send_error(502, "the local embedder is not answering")
                return
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args: object) -> None:
            pass  # the tab's terminal is the agent's screen

    server = _UnixHTTPServer(str(sockets / f"{port}.sock"), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield
    finally:
        server.shutdown()
        server.server_close()


def pane_name(env: dict[str, str]) -> str:
    if not env.get("TMUX_PANE"):
        return ""
    out = subprocess.run(["sh", str(PANE_STATE), "name"], env=env, capture_output=True, text=True, check=False)
    return out.stdout.strip()


def binds(cmd: list[str], home: Path, cwd: Path) -> tuple[list[tuple[Path, str]], list[tuple[Path, str]]]:
    """Read-only and writable mounts, each at the path it has outside."""
    ro = [(ROOT, str(ROOT))]
    link = home / ".local" / "share" / "pronis" / "root"
    if link.is_symlink() and link.resolve() == ROOT:
        ro.append((ROOT, str(link)))  # the hooks are named by the link's path in terminals.toml
    # A link to the checkout under another name (a venv's shebang may carry it) is mounted at that name too.
    ro += [(ROOT, str(alias)) for alias in ROOT.parent.iterdir()
           if alias.is_symlink() and alias.resolve() == ROOT]
    # The memoryfield's search index, read-only: the tab's memory tools only search and read.
    for extra in (home / ".bun", home / ".omp" / "natives", home / ".local" / "share" / "uv" / "python",
                  home / ".local" / "state" / "pronis" / "memoryfield"):
        if extra.exists():
            ro.append((extra, str(extra)))
    program = shutil.which(cmd[0])
    # One under /usr is already in, and binding over its symlink (sh -> bash) is refused.
    if program and not any(Path(program).resolve().is_relative_to(d) for d in (home / ".bun", *RO_BIND)):
        ro.append((Path(program).resolve(), program))
    profile = profile_dir(cmd, home)
    profile.mkdir(parents=True, exist_ok=True)
    rw = [(profile, str(profile))]
    # A profile's models.yml or config.yml is often a link into a checkout, by a path
    # that exists nowhere inside: each such target goes in, read-only, at that path.
    for link in [*profile.glob("*"), *profile.glob("agent/*")]:
        if link.is_symlink() and link.exists() and not link.resolve().is_relative_to(profile.resolve()):
            target = os.readlink(link)
            ro.append((link.resolve(), target if os.path.isabs(target) else str(link.parent / target)))
    return ro, rw


def main(argv: list[str]) -> int:
    if "--" not in argv:
        print("usage: tab_sandbox.py -- <command> [args...]", file=sys.stderr)
        return 2
    cmd = argv[argv.index("--") + 1:]
    if pronis_env("PRONIS_TAB_SANDBOX") == "0":
        os.execvp(cmd[0], cmd)
    home, cwd = Path.home(), Path.cwd().resolve()
    problem = pasta_problem()
    if problem:
        print(f"tab sandbox: {problem}; this tab has no internet.", file=sys.stderr)
    ro, rw = binds(cmd, home, cwd)
    env = {k: v for k, v in os.environ.items() if PASSED.match(k)}
    # The switch is a file under ~/.config/pronis, which stays outside, so the memory server is told
    # instead (context's `addon_off`). A tab already open keeps the answer it started with.
    if switched_off("memory"):
        env["PRONIS_ADDONS_OFF"] = "memory"
    if not shutil.which(cmd[0]):
        print(f"tab sandbox: {cmd[0]} is not installed", file=sys.stderr)
        return 127
    cmd = [shutil.which(cmd[0]), *cmd[1:]]
    tiocsti = Path("/proc/sys/dev/tty/legacy_tiocsti")
    # Without --new-session the tab keeps its resize signal; only safe where the
    # kernel refuses TIOCSTI, which would let the agent type into the terminal outside.
    new_session = not (tiocsti.exists() and tiocsti.read_text().strip() == "0")
    stop = threading.Event()
    with ExitStack() as scope:
        relay_dir = Path(scope.enter_context(tempfile.TemporaryDirectory(
            prefix="pronis-pane-", dir=os.environ.get("XDG_RUNTIME_DIR") or None)))
        relay_file = relay_dir / "relay"
        relay_file.touch()
        if env.get("TMUX_PANE"):
            env["PRONIS_PANE_RELAY"] = f"{RELAY_INSIDE}/relay"
            env["PRONIS_PANE_NAME"] = pane_name(dict(os.environ))
            threading.Thread(target=relay, args=(relay_file, dict(os.environ), stop), daemon=True).start()
        open_ports = ports(profile_dir(cmd, home), env)
        sockets = scope.enter_context(port_bridge([p for p in open_ports if p != EMBED_PORT]))
        scope.enter_context(embed_proxy(sockets))
        full = bwrap_argv(
            cmd, cwd, () if problem else ("*",),
            env=env, ro_binds=ro, rw_binds=[*rw, (relay_dir, RELAY_INSIDE)],
            bridge=(sockets, open_ports), home=str(home), mount_at=str(cwd), new_session=new_session,
        )
        child = subprocess.Popen(full)
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, lambda s, _f: child.send_signal(s))
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # the agent reads ^C from the terminal itself
        code = child.wait()
        time.sleep(0.3)  # the last state the agent wrote, usually `done`
        stop.set()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
