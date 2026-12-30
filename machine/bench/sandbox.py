"""The shared bwrap runner: a writable repo copy, nothing of his mounted beside it.

Lifted from conductor's recipe (`conductor.py` `SANDBOX` / `ALLOWED_DOMAINS`),
which confines a child's writes to one repo and gates its network to an
allowlist. One honest limit carried over from the research note, and one
correction to it:

- bwrap itself cannot filter egress by host — `--unshare-net` is all or nothing.
  An allowlist therefore means "the internet is open, and the list is handed to
  the proxy the child is pointed at"; the protection that actually holds is the
  mount set, which contains no credential to steal. The network an allowlist
  opens is pasta's, never the host's: the host's loopback services (the
  unauthenticated ActivityWatch API among them) are not on it.
- bwrap does nest — a conductor task's own sandbox runs this fine, measured
  2026-09-06 (`README.md`). Tests still assert the argv this builds, because
  that check has to hold where bwrap is simply absent; `test_sandbox_escape.py`
  adds the live half beside it.
"""

from __future__ import annotations

import ipaddress
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "background"))
from bridge import ENV_FILE, port_bridge
import vault_paths

# Merged-/usr layout (both his boxes — this one on Ubuntu, the other on Arch/
# Omarchy — use it): the toolchain is one read-only bind and four symlinks, so
# the argv does not vary with the host it is built on.
RO_BIND = ("/usr", "/etc")
# The system's display name, at `/NAME`: a sidecar at /repo reads it three levels above
# `src/<pkg>/name.py`, where its checkout inside pronis keeps it (docs/plans/2026-11-27-product-name-variable.md).
NAME_FILE = Path(__file__).resolve().parents[2] / "NAME"
# Commands every sandboxed agent gets beside the system's (`tools/micromamba`), last on PATH.
TOOLS = Path(__file__).resolve().parent / "tools"
SANDBOX_TOOLS = "/opt/pronis-tools"
# Preloaded into every program inside, so a crash there never reaches the desktop's crash
# handler (nodump/nodump.c says how); built on first use, like micromamba is fetched.
NODUMP = Path(__file__).resolve().parent / "nodump"
SANDBOX_NODUMP = "/opt/pronis-nodump.so"
SYMLINK = (("usr/bin", "/bin"), ("usr/sbin", "/sbin"), ("usr/lib", "/lib"), ("usr/lib64", "/lib64"))
# The sandbox's /dev has no GPU nodes, but glvnd still picks NVIDIA's EGL vendor
# where the host has one, and Xvfb segfaults in it: point glvnd at Mesa instead.
MESA_EGL = Path("/usr/share/glvnd/egl_vendor.d/50_mesa.json")
# Never in the mount set, at any depth. The benchmark replays his own prompts
# against other vendors' models; a transcript's repo path is attacker-adjacent
# input, so the refusal is checked rather than assumed. The vaults are added from
# the box's config on every check (`vault_paths.denied`), never named here.
DENIED = (
    ".claude",
    ".claude-conductor",
    ".ssh",
    ".gnupg",
    ".aws",
    ".config",
    "Documents/ingram",
    "Documents/GitHub/sandbox-office-vault",
)
SANDBOX_ROOT = "/repo"
# The port bridge (bridge.py): its sockets, and its own code, run by the system python.
SANDBOX_BRIDGE = "/bridge"
SANDBOX_BRIDGE_CODE = "/opt/pronis-bridge.py"
BRIDGE = Path(__file__).with_name("bridge.py")
BRIDGE_PYTHON = "/usr/bin/python3"
# An allowlisted sandbox runs in pasta's network namespace: internet through pasta,
# nothing forwarded in either direction (-t/-u/-T/-U) except a `listen` port, and no
# address remapped onto the host's loopback. Its resolver is PASTA_DNS, which pasta forwards to the host's.
# pasta carries a connection to any address on through the host's own stack, so the
# private ranges the host can reach (router, NAS, tailnet, docker, the host's own LAN
# address) would answer too. Two things close that: the namespace gets made-up addresses
# (PASTA_NET), so the real LAN is no longer on-link and the host's own addresses are not
# local; and PASTA_BLOCK routes every private, CGNAT and link-local range to
# "unreachable" before bwrap runs. The routes are installed by root of pasta's namespace;
# bwrap's --unshare-user leaves the child without the capability to delete them. The
# host's own addresses outside those ranges (a public IPv4 on a VPS or campus network)
# get a /32 route each at launch (own_addresses), passed as the script's first argument. The
# namespace has no IPv6 (-4): a home LAN's IPv6 is global, from the ISP's prefix, so no
# fixed range could cut off the host and its LAN there; programs fall back to IPv4.
PASTA_DNS = "169.254.1.1"
PASTA_NET = ("-4", "-a", "169.254.1.2", "-n", "24", "-g", PASTA_DNS)
PASTA = (
    "pasta", "--config-net", "--quiet", "--foreground",
    "--tcp-ports", "none", "--udp-ports", "none", "--tcp-ns", "none", "--udp-ns", "none",
    "--map-host-loopback", "none", "--map-guest-addr", "none", "--dns-forward", PASTA_DNS, *PASTA_NET,
)
# The more specific on-link route (169.254.1.0/24) stays, so DNS and the gateway still answer.
PASTA_BLOCK = (
    "-4 route add unreachable 10.0.0.0/8", "-4 route add unreachable 172.16.0.0/12",
    "-4 route add unreachable 192.168.0.0/16", "-4 route add unreachable 100.64.0.0/10",
    "-4 route add unreachable 169.254.0.0/16",
)
# $1 holds own_addresses(), space-separated; the rest is the command to run.
PASTA_ROUTES = (
    "set -e; " + "; ".join(f"ip {rule}" for rule in PASTA_BLOCK)
    + '; for a in $1; do ip -4 route add unreachable "$a/32"; done; shift; exec "$@"'
)
PASTA_RESOLV = Path(__file__).with_name("pasta-resolv.conf")


def own_addresses() -> str:
    """This box's global IPv4 addresses, space-separated: pasta would carry a connection to
    one of them straight to the host. Read at each launch, since a laptop changes network; a
    sandbox already running keeps the routes of its launch."""
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"],
                             capture_output=True, text=True, timeout=10, check=True).stdout
        return " ".join(sorted({str(ipaddress.IPv4Interface(line.split()[3]).ip) for line in out.splitlines()}))
    except (OSError, subprocess.SubprocessError, IndexError, ValueError) as e:
        raise SandboxRefused(f"could not list this box's addresses to cut them off: {e}") from e


def pasta_problem() -> str | None:
    """Why this box's pasta cannot hold an allowlisted sandbox, or None when it can.

    Ubuntu 24.04's passt (2024-02) predates --map-host-loopback: it exits with its
    usage text, so every allowlisted run failed with nothing saying why."""
    if shutil.which(PASTA[0]) is None:
        return "an allowlisted sandbox needs pasta (`sudo apt install passt`, `pacman -S passt`)"
    if shutil.which("ip") is None:
        return "an allowlisted sandbox needs `ip` to cut off the private networks (`sudo apt install iproute2`, `pacman -S iproute2`)"
    try:
        own_addresses()
    except SandboxRefused as e:
        return str(e)
    try:
        usage = subprocess.run([PASTA[0], "--help"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "pasta did not answer `pasta --help`"
    if "--map-host-loopback" not in usage.stdout + usage.stderr:
        return ("this box's pasta is too old for --map-host-loopback (Ubuntu 24.04's is); install"
                " a newer passt, one whose `pasta --help` lists that option")
    return None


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
    for name in (*DENIED, *vault_paths.denied()):
        root = (home / name).resolve()
        if resolved == root or root in resolved.parents or resolved in root.parents:
            return str(root)
    return None


def nodump_shim() -> Path | None:
    """`nodump.so`, built from `nodump.c` when missing or older than it.

    None, said on stderr, where it cannot be built: the sandbox still runs, and a crash
    inside can then reach the desktop's crash handler as it did before."""
    source, built = NODUMP / "nodump.c", NODUMP / "nodump.so"
    if built.exists() and built.stat().st_mtime >= source.stat().st_mtime:
        return built
    cc = shutil.which("cc")
    if cc is None:
        print("sandbox: no C compiler (cc), so a crash inside can reach the desktop's crash handler", file=sys.stderr)
        return None
    partial = built.with_name(f".nodump.{os.getpid()}.so")
    try:
        subprocess.run([cc, "-shared", "-fPIC", "-O2", "-o", str(partial), str(source)],
                       check=True, capture_output=True, text=True, timeout=60)
        os.replace(partial, built)
    except (OSError, subprocess.SubprocessError) as exc:
        partial.unlink(missing_ok=True)
        print(f"sandbox: nodump.so did not build ({exc}), so a crash inside can reach the desktop's crash handler",
              file=sys.stderr)
        return None
    return built


def etc_binds(names: Iterable[str], *, pasta_resolv: bool) -> list[str]:
    """Read-only binds of the named `/etc` entries that exist; the rest of `/etc` is absent.

    Under pasta the resolver file is the one bound over its real path further on, so here
    `/etc/resolv.conf` is only the link to it, never the host's own file.
    """
    argv: list[str] = []
    for name in names:
        if "/" in name or name in ("", ".", ".."):
            raise SandboxRefused(f"{name!r} is not a plain entry of /etc")
        path = Path("/etc") / name
        if name == "resolv.conf" and pasta_resolv and path.is_symlink():
            argv += ["--symlink", os.readlink(path), str(path)]
        elif path.exists():
            argv += ["--ro-bind", str(path), str(path)]
    return argv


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
    home: str = "/tmp",
    mount_at: str = SANDBOX_ROOT,
    new_session: bool = True,
    listen: int | None = None,
    etc: Iterable[str] | None = None,
) -> list[str]:
    """The argv that runs `cmd` over a writable `repo_copy` and nothing else.

    `bridge` is `(directory, ports)` from `bridge.port_bridge`: the sandbox gets no
    network, and inside it exactly those loopback ports reach the host's. With an
    egress allowlist as well, the network is pasta's and those ports still reach the host.

    `repo_read_only` mounts the repo read-only instead: the kernel's refusal, for an
    agent (a planner, a judge) whose tools must not be the only thing keeping it out.

    `ro_binds` is for an agent whose own program does not live under `/usr` —
    omp is a binary in `~/.bun` with a profile beside it, and without its own
    mounts there is nothing in the sandbox to exec. `rw_binds` is the same for
    what the agent must write back out, such as the transcript the judge reads.
    Both go through `denied_root` exactly like the repo does, so "the agent
    needs it" can never be the reason `~/.ssh` gets mounted.

    `home` and `mount_at` keep the host's paths for an interactive tab
    (`machine/policy/tab_sandbox.py`): HOME is an empty tmpfs at that path and the
    repo sits where it sits outside. `new_session=False` keeps the terminal's
    resize signal; only safe where the kernel refuses TIOCSTI (`legacy_tiocsti` 0).

    `listen` is one TCP port a server inside serves, forwarded from the host's loopback
    alone; it needs the allowlist's pasta network, and the server must bind 0.0.0.0 there.

    `etc` names the entries of `/etc` the sandbox sees, read-only and only those that exist
    on the host; `None` keeps the whole of `/etc`. A friend's program has no use for the
    host's `machine-id`, `hostname`, users database or service configs, so it gets a list.
    """
    repo_copy = Path(repo_copy).expanduser().resolve()
    exposed = denied_root(repo_copy)
    if exposed:
        raise SandboxRefused(f"{repo_copy} is inside or over {exposed}, which is never mounted")
    extra, inside = [], []
    for flag, entries in (("--ro-bind", ro_binds), ("--bind", rw_binds)):
        for source, target in entries:
            source = Path(source).expanduser().resolve()
            exposed = denied_root(source)
            if exposed:
                raise SandboxRefused(f"{source} is inside or over {exposed}, which is never mounted")
            # The repo's own mount would hide one that lands in it, so that one comes after.
            (inside if target.startswith(f"{mount_at}/") else extra).extend([flag, str(source), target])
    allowlist = [host for host in egress_allowlist]
    if bridge is not None:
        # With an allowlist the bridge listens on pasta's own loopback, which holds none of the host's.
        if not Path(BRIDGE_PYTHON).exists():
            raise SandboxRefused(f"{BRIDGE_PYTHON} is missing, so the port bridge cannot run inside")
        sockets, ports = bridge
        extra += ["--bind", str(sockets), SANDBOX_BRIDGE, "--ro-bind", str(BRIDGE), SANDBOX_BRIDGE_CODE]
        cmd = [BRIDGE_PYTHON, "-I", SANDBOX_BRIDGE_CODE, SANDBOX_BRIDGE, *map(str, ports), "--", *cmd]

    if listen is not None and not allowlist:
        raise SandboxRefused("a listening port needs the egress allowlist's pasta network")
    pasta = list(PASTA)
    if listen is not None:
        pasta[pasta.index("--tcp-ports") + 1] = f"127.0.0.1/{int(listen)}"
    argv = [*pasta, "--", "sh", "-c", PASTA_ROUTES, "sh", own_addresses()] if allowlist else []
    argv += ["bwrap", "--die-with-parent", *(["--new-session"] if new_session else [])]
    for ns in ("user", "ipc", "pid", "uts", "cgroup"):
        argv += [f"--unshare-{ns}"]
    argv += ["--hostname", "sandbox"]  # a new UTS namespace starts with the box's name
    if not allowlist:
        argv += ["--unshare-net"]
    argv += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    if home != "/tmp":
        argv += ["--tmpfs", home]  # before the binds that land under it
    for path in RO_BIND:
        if path == "/etc" and etc is not None:
            argv += etc_binds(etc, pasta_resolv=bool(allowlist))
        else:
            argv += ["--ro-bind", path, path]
    argv += ["--ro-bind", str(NAME_FILE), "/NAME", "--ro-bind", str(TOOLS), SANDBOX_TOOLS]
    nodump = nodump_shim()
    if nodump is not None:
        argv += ["--ro-bind", str(nodump), SANDBOX_NODUMP]
    for target, link in SYMLINK:
        argv += ["--symlink", target, link]
    argv += extra
    if allowlist:
        # Over wherever /etc/resolv.conf really lives (on systemd-resolved hosts a link
        # into /run/systemd/resolve, which bwrap creates); bwrap makes the parents.
        argv += ["--ro-bind", str(PASTA_RESOLV), os.path.realpath("/etc/resolv.conf")]
    repo_bind = "--ro-bind" if repo_read_only else "--bind"
    path = f"/usr/bin:/bin:/usr/sbin:/sbin:{SANDBOX_TOOLS}"
    if (repo_copy / ".venv" / "bin").is_dir() and mount_at != str(repo_copy):
        # uv's editable install and the venv's script shebangs name the copy's host path,
        # so the copy is mounted there too, and its venv comes first: the host's bare
        # interpreter has none of the repo's dependencies.
        argv += [repo_bind, str(repo_copy), str(repo_copy)]
    if (repo_copy / ".venv" / "bin").is_dir():
        path = f"{mount_at}/.venv/bin:{path}"
    argv += [repo_bind, str(repo_copy), mount_at, *inside, "--chdir", mount_at]
    if (repo_copy / ".git").is_file():
        # A worktree's `.git` names a git directory that is never mounted, so git fails inside;
        # read-only, an agent cannot delete it and `git init` a repo the lane cannot commit from.
        argv += ["--ro-bind", str(repo_copy / ".git"), f"{mount_at}/.git"]
    argv += ["--clearenv", "--setenv", "PATH", path]
    # HOME on the tmpfs: the child gets a writable home that is discarded with
    # the sandbox, instead of a bind of the real one.
    argv += ["--setenv", "HOME", home]
    if nodump is not None:
        # ASan refuses to start unless its runtime is loaded first, and the shim is.
        argv += ["--setenv", "LD_PRELOAD", SANDBOX_NODUMP, "--setenv", "ASAN_OPTIONS", "verify_asan_link_order=0"]
    if MESA_EGL.exists():
        argv += ["--setenv", "__EGL_VENDOR_LIBRARY_FILENAMES", str(MESA_EGL)]
    if allowlist:
        # Read by the egress proxy the child is pointed at, not by bwrap.
        argv += ["--setenv", "PRONIS_BENCH_EGRESS_ALLOWLIST", ",".join(allowlist)]
    if bridge is not None and env:
        # argv is world-readable in /proc, and env carries PRONIS_TOKEN: the bridge's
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
    egress_allowlist = list(egress_allowlist)
    if egress_allowlist and (problem := pasta_problem()):
        raise SandboxRefused(
            f"{problem}: without it the sandbox would share the host's network, loopback included"
        )
    with port_bridge([]) as handoff:
        argv = bwrap_argv(
            cmd, repo_copy, egress_allowlist, env=env, ro_binds=ro_binds, rw_binds=rw_binds,
            bridge=(handoff, []) if env else None,
        )
        # Killing pasta alone leaves bwrap running (its --die-with-parent does not
        # fire under pasta, measured 2026-10-23), so the whole group goes.
        return run_group(argv, timeout)


def run_group(argv: Sequence[str], timeout: float | None, **popen) -> subprocess.CompletedProcess:
    """`subprocess.run` with output captured, in a session of its own whose whole
    process group is killed on `timeout` (then `TimeoutExpired` carries what it
    printed). `subprocess.run`'s timeout kills the child alone and leaves a
    grandchild running: a hung check's browser or player outlives its grade."""
    with subprocess.Popen(
        argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL,
        start_new_session=True, **popen,
    ) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, err = proc.communicate()
            raise subprocess.TimeoutExpired(argv, timeout or 0, out, err) from None
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)
