"""The shared bwrap runner: a writable repo copy, nothing of his mounted beside it.

Lifted from conductor's recipe (`conductor.py` `SANDBOX` / `ALLOWED_DOMAINS`),
which confines a child's writes to one repo and gates its network to an
allowlist. One honest limit carried over from the research note, and one
correction to it:

- bwrap itself cannot filter egress by host — `--unshare-net` is all or nothing.
  An allowlist therefore means "network is open at the namespace layer, and the
  list is handed to the proxy the child is pointed at"; the protection that
  actually holds is the mount set, which contains no credential to steal.
- bwrap does nest — a conductor task's own sandbox runs this fine, measured
  2026-09-06 (`README.md`). Tests still assert the argv this builds, because
  that check has to hold where bwrap is simply absent; `test_sandbox_escape.py`
  adds the live half beside it.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from bridge import ENV_FILE, port_bridge

# Merged-/usr layout (both his boxes — this one on Ubuntu, the other on Arch/
# Omarchy — use it): the toolchain is one read-only bind and four symlinks, so
# the argv does not vary with the host it is built on.
RO_BIND = ("/usr", "/etc")
SYMLINK = (("usr/bin", "/bin"), ("usr/sbin", "/sbin"), ("usr/lib", "/lib"), ("usr/lib64", "/lib64"))
# Never in the mount set, at any depth. The benchmark replays his own prompts
# against other vendors' models; a transcript's repo path is attacker-adjacent
# input, so the refusal is checked rather than assumed.
DENIED = (
    ".claude",
    ".claude-conductor",
    ".ssh",
    ".gnupg",
    ".aws",
    ".config",
    "Documents/vault",
    "Documents/company-vault",
    "Documents/ingram",
    "Documents/GitHub/sandbox-office-vault",
)
SANDBOX_ROOT = "/repo"
# The port bridge (bridge.py): its sockets, and its own code, run by the system python.
SANDBOX_BRIDGE = "/bridge"
SANDBOX_BRIDGE_CODE = "/opt/hai-bridge.py"
BRIDGE = Path(__file__).with_name("bridge.py")
BRIDGE_PYTHON = "/usr/bin/python3"


class SandboxRefused(Exception):
    """The requested mount set would expose something that must never be inside."""


def denied_root(path: Path) -> str | None:
    """The `DENIED` entry `path` sits in or over, if any — named, never a bare bool.

    `root.resolve()` follows a symlinked denied dir (e.g. a stow/chezmoi
    `~/.config -> ~/dotfiles/config`) to the same real path `resolved` already
    followed. `resolved in root.parents` catches the reverse containment: a
    requested path that is an ancestor of a denied root would still mount that
    root at some depth once bound.
    """
    resolved = Path(path).expanduser().resolve()
    home = Path.home().resolve()
    for name in DENIED:
        root = (home / name).resolve()
        if resolved == root or root in resolved.parents or resolved in root.parents:
            return str(root)
    return None


def bwrap_argv(
    cmd: Sequence[str],
    repo_copy: Path,
    egress_allowlist: Iterable[str] = (),
    *,
    env: Mapping[str, str] | None = None,
    ro_binds: Iterable[tuple[str | Path, str]] = (),
    rw_binds: Iterable[tuple[str | Path, str]] = (),
    repo_read_only: bool = False,
    bridge: tuple[Path, Sequence[int]] | None = None,
) -> list[str]:
    """The argv that runs `cmd` over a writable `repo_copy` and nothing else.

    `bridge` is `(directory, ports)` from `bridge.port_bridge`: the sandbox gets no
    network, and inside it exactly those loopback ports reach the host's. It and an
    egress allowlist are exclusive, since the allowlist is what opens the network.

    `repo_read_only` mounts the repo read-only instead: the kernel's refusal, for an
    agent (a planner, a judge) whose tools must not be the only thing keeping it out.

    `ro_binds` is for an agent whose own program does not live under `/usr` —
    omp is a binary in `~/.bun` with a profile beside it, and without its own
    mounts there is nothing in the sandbox to exec. `rw_binds` is the same for
    what the agent must write back out, such as the transcript the judge reads.
    Both go through `denied_root` exactly like the repo does, so "the agent
    needs it" can never be the reason `~/.ssh` gets mounted.
    """
    repo_copy = Path(repo_copy).expanduser().resolve()
    exposed = denied_root(repo_copy)
    if exposed:
        raise SandboxRefused(f"{repo_copy} is inside or over {exposed}, which is never mounted")
    extra = []
    for flag, entries in (("--ro-bind", ro_binds), ("--bind", rw_binds)):
        for source, target in entries:
            source = Path(source).expanduser().resolve()
            exposed = denied_root(source)
            if exposed:
                raise SandboxRefused(f"{source} is inside or over {exposed}, which is never mounted")
            extra += [flag, str(source), target]
    allowlist = [host for host in egress_allowlist]
    if bridge is not None:
        if allowlist and bridge[1]:
            raise SandboxRefused("a bridged sandbox has no network to allowlist")
        if not Path(BRIDGE_PYTHON).exists():
            raise SandboxRefused(f"{BRIDGE_PYTHON} is missing, so the port bridge cannot run inside")
        sockets, ports = bridge
        extra += ["--bind", str(sockets), SANDBOX_BRIDGE, "--ro-bind", str(BRIDGE), SANDBOX_BRIDGE_CODE]
        cmd = [BRIDGE_PYTHON, "-I", SANDBOX_BRIDGE_CODE, SANDBOX_BRIDGE, *map(str, ports), "--", *cmd]

    argv = ["bwrap", "--die-with-parent", "--new-session"]
    for ns in ("user", "ipc", "pid", "uts", "cgroup"):
        argv += [f"--unshare-{ns}"]
    if not allowlist:
        argv += ["--unshare-net"]
    argv += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for path in RO_BIND:
        argv += ["--ro-bind", path, path]
    for target, link in SYMLINK:
        argv += ["--symlink", target, link]
    argv += extra
    argv += ["--ro-bind" if repo_read_only else "--bind", str(repo_copy), SANDBOX_ROOT, "--chdir", SANDBOX_ROOT]
    argv += ["--clearenv", "--setenv", "PATH", "/usr/bin:/bin:/usr/sbin:/sbin"]
    # HOME on the tmpfs: the child gets a writable home that is discarded with
    # the sandbox, instead of a bind of the real one.
    argv += ["--setenv", "HOME", "/tmp"]
    if allowlist:
        # Read by the egress proxy the child is pointed at, not by bwrap.
        argv += ["--setenv", "HAI_BENCH_EGRESS_ALLOWLIST", ",".join(allowlist)]
    if bridge is not None and env:
        # argv is world-readable in /proc, and env carries HAI_TOKEN: the bridge's
        # private directory hands it to the child instead (bridge.ENV_FILE).
        # A bridge with no ports is how `bwrap_run` hands over env alone.
        (Path(bridge[0]) / ENV_FILE).write_text(json.dumps(dict(env)), encoding="utf-8")
        env = None
    for key, value in sorted((env or {}).items()):
        argv += ["--setenv", key, value]
    return argv + ["--", *cmd]


def bwrap_run(
    cmd: Sequence[str],
    repo_copy: Path,
    egress_allowlist: Iterable[str] = (),
    *,
    env: Mapping[str, str] | None = None,
    ro_binds: Iterable[tuple[str | Path, str]] = (),
    rw_binds: Iterable[tuple[str | Path, str]] = (),
    timeout: int | None = None,
) -> subprocess.CompletedProcess:
    """Run `cmd` under bwrap. Nests fine inside a task's own sandbox (`README.md`).

    `env` goes through a zero-port bridge, never `--setenv`: the bench candidates
    pass API keys, and argv is readable in /proc by every user on the box."""
    with port_bridge([]) as handoff:
        argv = bwrap_argv(
            cmd, repo_copy, egress_allowlist, env=env, ro_binds=ro_binds, rw_binds=rw_binds,
            bridge=(handoff, []) if env else None,
        )
        return subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL
        )
