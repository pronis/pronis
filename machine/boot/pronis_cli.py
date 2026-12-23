#!/usr/bin/env python3
"""``pronis status`` — one line per pronis service, degraded state visible,
never silent (PRD R12). ``systemctl --user`` gives process state; a short GET
against each service's own health path (or, for a WS-only endpoint with none,
plain reachability) catches a process that is running but wedged — a state
"active" alone would miss. Voice and the MCP servers have no long-running
daemon at all (see README.md), so they carry no unit and no health probe;
listing them anyway, flagged, is the point of R12 — an unbuilt piece stays
visible rather than dropping out of the picture.

The first `status` after install also prints a one-line suggestion to run
the `pronis-scientist` interview (research), gated on a marker file so it
shows exactly once; the interview itself is never built or run from here,
and stays invocable by hand at any time regardless of the marker.

``start``/``stop``/``restart`` (``up``/``down`` alias the first two) bring
the composition up or down through `pronis.target` and, for stop, an explicit
reverse-of-start unit order (see STOP_ORDER) — never a raw `systemctl
restart pronis-surface.service`, which is what forked the tmux server into that
unit's cgroup and killed six live terminals with it on 2026-09-17
(memory: surface-restart-killed-the-terminals). `stop` says how many terminal
sessions it is about to close; it does not spare pronis-surface.service.

stdlib only (RULES.md: the root's python is stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

try:
    from openjarvis.core.pronis import env as pronis_env
    from openjarvis.core.pronis import home as pronis_home
except ModuleNotFoundError:
    # Run by its shebang's system python3, as the docs' `machine/boot/pronis_cli.py status` does: run
    # again under the engine's venv, like the `pronis` wrapper install.sh writes. A venv lacking
    # openjarvis raises rather than looping.
    _ENGINE = Path(__file__).resolve().parents[2] / "engine" / ".venv"
    if not (_ENGINE / "bin" / "python").is_file() or Path(sys.prefix).resolve() == _ENGINE.resolve():
        raise
    os.execv(_ENGINE / "bin" / "python", [str(_ENGINE / "bin" / "python"), __file__, *sys.argv[1:]])

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from machine.name import NAME  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sync"))
import git_sync  # noqa: E402 — the one resolver of the remote a box syncs with

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "background"))
from background import observe_timer  # noqa: E402
import trust  # noqa: E402

DEFAULT_RUN: Callable = subprocess.run
DEFAULT_URLOPEN: Callable = urllib.request.urlopen
DEFAULT_SLEEP: Callable = time.sleep

# Same state dir as the shared token (machine/doctor/doctor.py,
# machine/install/install.sh) — one place, not a second convention.
DEFAULT_SCIENTIST_MARKER = None

# boot/pronis_cli.py -> machine -> the composition root, same depth
# install.sh's own $ROOT resolves from (machine/boot/install.sh's HERE/../..).
DEFAULT_ROOT = Path(__file__).resolve().parent.parent.parent


@dataclass(frozen=True)
class ServiceCheck:
    name: str
    unit: str | None  # None: no systemd unit exists for this service yet
    health_url: str | None = None  # None: systemd state is the only signal
    gap: str = ""  # why there's no unit, when unit is None
    # False: `up` reports it but never waits on it. The activity sync retries
    # every minute while ActivityWatch is not up, so waiting on it only delays
    # the table and ends in "gave up".
    wait: bool = True
    # The app the unit runs, when it is an optional companion: a box without it is not
    # degraded (its unit exits 127, the shell finding no binary).
    companion: str = ""


SERVICES: tuple[ServiceCheck, ...] = (
    # The socket, not the server, and no health URL: a probe of :18703 would start
    # the model (pronis-llama-proxy.socket starts llama-server on a connection).
    ServiceCheck("llama-server", "pronis-llama-proxy.socket"),
    # Same for :18706 (D.67): probing it after `down` restarted the embedder.
    ServiceCheck("llama-embed", "pronis-llama-embed-proxy.socket"),
    ServiceCheck("context proxy", "pronis-context.service", "http://127.0.0.1:18701/healthz"),
    ServiceCheck("gateway", "pronis-gateway.service", "http://127.0.0.1:8000/livez"),
    ServiceCheck("surface gateway", "pronis-surface.service", "http://127.0.0.1:18700/"),
    ServiceCheck("senses daemon", "pronis-senses.service", "http://127.0.0.1:18702/healthz"),
    ServiceCheck("cockpit page", "pronis-cockpit.service", "http://127.0.0.1:18704/"),
    ServiceCheck("window", "pronis-window.service"),
    ServiceCheck("senses: machine", "pronis-senses-machine.service"),
    ServiceCheck("activitywatch sync", "pronis-aw-sync.service", wait=False, companion="ActivityWatch"),
    ServiceCheck("scheduler", "pronis-scheduler.timer"),
    ServiceCheck(
        "mcp servers",
        None,
        gap="`jarvis mcp serve` / `pronis-hands` speak JSON-RPC over stdio for one caller "
        "per process — a client spawns it, so there is no persistent listener to hold up",
    ),
)


def systemctl_state(unit: str, *, run: Callable = DEFAULT_RUN) -> str:
    """``active`` / ``inactive`` / ``failed`` / ... straight from systemd; never raises."""
    result = run(
        ["systemctl", "--user", "is-active", unit],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() or "unknown"


def turned_off(svc: ServiceCheck, *, run: Callable = DEFAULT_RUN) -> str | None:
    """Why a stopped unit is this box's choice rather than a fault: masked on purpose
    (as the doctor reads it), or its optional companion app not installed."""
    result = run(
        ["systemctl", "--user", "show", "-p", "UnitFileState", "-p", "ExecMainStatus", svc.unit],
        capture_output=True,
        text=True,
        check=False,
    )
    show = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if show.get("UnitFileState", "").startswith("masked"):
        return "turned off on this box"
    if svc.companion and show.get("ExecMainStatus") == "127":
        return f"{svc.companion} is not installed on this box"
    return None


def probe_health(url: str, *, urlopen: Callable = DEFAULT_URLOPEN, timeout: float = 2.0) -> str:
    """"ok" for any HTTP response at all — even a 401/403 proves the process answered,
    which is all a status probe needs (RULES.md: never handle a shared secret here).
    """
    try:
        with urlopen(url, timeout=timeout):
            return "ok"
    except urllib.error.HTTPError:
        return "ok"
    except Exception:
        return "unreachable"


def check_service(
    svc: ServiceCheck, *, run: Callable = DEFAULT_RUN, urlopen: Callable = DEFAULT_URLOPEN
) -> dict:
    if svc.unit is None:
        return {"name": svc.name, "state": "n/a", "detail": svc.gap, "ok": False}
    state = systemctl_state(svc.unit, run=run)
    why = None if state == "active" else turned_off(svc, run=run)
    if why:
        return {"name": svc.name, "state": "off", "detail": why, "ok": False}
    if svc.health_url is None:
        detail = "-"
    else:
        detail = probe_health(svc.health_url, urlopen=urlopen)
    ok = state == "active" and detail in ("-", "ok")
    return {"name": svc.name, "state": state, "detail": detail, "ok": ok}


def collect(*, run: Callable = DEFAULT_RUN, urlopen: Callable = DEFAULT_URLOPEN) -> list[dict]:
    return [check_service(svc, run=run, urlopen=urlopen) for svc in SERVICES]


#: Row states that are no fault of the box: no unit exists yet, or the box goes without it.
NOT_HERE = ("n/a", "off")


def render(rows: list[dict]) -> str:
    lines = []
    for row in rows:
        flag = "--" if row["state"] in NOT_HERE else ("OK" if row["ok"] else "!!")
        lines.append(f"{flag:<3} {row['name']:<24} {row['state']:<10} {row['detail']}")
    return "\n".join(lines)


def scientist_suggestion(*, marker: Path | None = DEFAULT_SCIENTIST_MARKER) -> str | None:
    """One-line nudge toward the `pronis-scientist` interview, shown once. The
    marker is the dismissal: present it here, write it, and every later call
    (this status check or the interview itself, run any number of times by
    hand) sees it and stays quiet. Never gates `pronis-scientist` on anything —
    it is always invocable, marker or not."""
    marker = Path(pronis_env("PRONIS_SCIENTIST_MARKER") or marker or pronis_home("config") / "scientist-suggested").expanduser()
    if marker.exists():
        return None
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("suggested\n")
    return "pronis: no profile yet — run `pronis-scientist` when you have a minute (won't ask again; re-run it anytime)."


def note(msg: str) -> str:
    """install.sh's own convention (its `note()`): one indented line, built
    as a string so the caller decides whether to print or collect it — same
    pure-builder shape `render()` above already uses."""
    return f"   {msg}"


def degraded(rows: list[dict]) -> bool:
    return any(not row["ok"] and row["state"] not in NOT_HERE for row in rows)


def has_sync_remote(root: Path, *, run: Callable = DEFAULT_RUN) -> bool:
    """No remote this box syncs (`origin`) means this composition
    root has nothing to sync against: git_sync.py would report "no sync remote, skipped" for every
    repository, quietly (machine/sync/README.md). The remote is picked by git_sync's own `pick_remote`.
    A read-only query, so it runs the same under --dry-run as install.sh's own remote checks do."""
    result = run(
        ["git", "-C", str(root), "remote"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and git_sync.pick_remote(result.stdout.split()) is not None


def start_commands(root: Path, *, run: Callable = DEFAULT_RUN) -> list[list[str]]:
    """Every systemctl call `start` will make, decided up front so a
    `--dry-run` and the real run share one source of truth."""
    commands = [["systemctl", "--user", "enable", "--now", "pronis.target"]]
    if has_sync_remote(root, run=run):
        commands.append(["systemctl", "--user", "enable", "--now", "pronis-git-sync.timer"])
    return commands


#: Stderr fragments that mean "already in the state we asked for", not a
#: failure: systemd says this for a unit whose file was never installed (this
#: box has no pronis-llama-embed.service, so every `down` exited non-zero on it),
#: and tmux says its own when there is no server left to kill (a socket file
#: with no server behind it is refused).
ALREADY_STOPPED = ("not loaded", "no server running", "No such file or directory", "Connection refused")


def run_systemctl_command(
    cmd: list[str],
    *,
    dry_run: bool,
    run: Callable = DEFAULT_RUN,
    benign: tuple[str, ...] = (),
) -> int:
    """Mirrors install.sh's own run(): the exact command printed either way,
    executed only when this is not a dry run. A failure's stderr is printed
    verbatim — never re-worded — so systemd's own message reaches the owner.
    Shared by start and stop — both are just a list of systemctl calls.
    *benign* names stderr fragments that are not failures (see ALREADY_STOPPED);
    they are still printed, so nothing is hidden, but they do not set the code."""
    rendered = " ".join(cmd)
    if dry_run:
        print(note(f"would: {rendered}"))
        return 0
    print(note(f"+ {rendered}"))
    result = run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        stderr = result.stderr or ""
        sys.stderr.write(stderr)
        if any(fragment in stderr for fragment in benign):
            return 0
        return result.returncode
    return 0


def wait_healthy(
    *,
    run: Callable = DEFAULT_RUN,
    urlopen: Callable = DEFAULT_URLOPEN,
    sleep: Callable = DEFAULT_SLEEP,
    attempts: int = 5,
    interval: float = 1.0,
) -> tuple[bool, list[dict]]:
    """`enable --now` returns before a service has opened its health path —
    poll `collect()` a few times rather than printing a table that's wrong a
    second later. Bounded: a genuinely dead service must still return control."""
    rows: list[dict] = []
    unwaited = {svc.name for svc in SERVICES if not svc.wait}
    for attempt in range(attempts):
        rows = collect(run=run, urlopen=urlopen)
        if all(row["ok"] or row["state"] in NOT_HERE or row["name"] in unwaited for row in rows):
            return True, rows
        if attempt < attempts - 1:
            sleep(interval)
    return False, rows


def cmd_start(
    *,
    dry_run: bool = False,
    root: Path = DEFAULT_ROOT,
    run: Callable = DEFAULT_RUN,
    urlopen: Callable = DEFAULT_URLOPEN,
    sleep: Callable = DEFAULT_SLEEP,
) -> int:
    for cmd in start_commands(root, run=run):
        code = run_systemctl_command(cmd, dry_run=dry_run, run=run)
        if code != 0:
            return code
    if dry_run:
        return 0
    ok, rows = wait_healthy(run=run, urlopen=urlopen, sleep=sleep)
    print(render(rows))
    if not ok:
        print(note("gave up waiting for services to come up — the table above may already be stale"))
    return 1 if degraded(rows) else 0


# Reverse of the After= chain pronis.target and each unit encode (README.md's
# "Ordering" paragraph, the units themselves): context/gateway/
# surface/cockpit/window each `After=`/`Wants=` the thing before
# it here, and the three senses adapters `After=`/`Requires=` pronis-senses.
# Reversed so nothing's Restart=on-failure races the teardown by finding its
# dependency already gone. Not a `systemctl stop pronis.target`: every unit here
# is `PartOf=pronis.target`, so a target stop would stop them all at once, with no
# order and no per-unit report.
# pronis-git-sync.timer is deliberately absent: it is not PartOf=pronis.target either
# (its unit says why), so `down` takes the interface down and leaves the
# checkouts' daily sync running.
# The messages addon's units and the activity sync are PartOf the target too (owner,
# 2026-10-24: down stops all of pronis.target); a Messages entry is a no-op on a box
# without the addon, like pronis-wake for voice. The wake-restarter goes first so it cannot
# restart a bridge being stopped; bridges (a template, stopped by glob) go before
# the Tuwunel they run against, Cinny and aw-sync depend on nothing here.
STOP_ORDER: tuple[str, ...] = (
    "pronis-bridges-resume.service",
    "pronis-bridge@*.service",
    "pronis-cinny.service",
    "pronis-tuwunel.service",
    "pronis-aw-sync.service",
    "pronis-senses-activitywatch.service",
    "pronis-senses-watchdog.service",
    "pronis-senses-machine.service",
    "pronis-senses-dbus-notify.service",
    "pronis-observe.timer",
    "pronis-observe.service",
    "pronis-scheduler.timer",
    "pronis-tiiny-login.timer",
    "pronis-night-light.service",
    "pronis-wake.service",  # the voice addon's unit: stopped here when linked, a no-op when not
    "pronis-window.service",
    "pronis-cockpit.service",
    "pronis-senses.service",
    "pronis-surface.service",
    "pronis-gateway.service",
    # the browser site (D.209) fronts context's web port: it goes first
    "pronis-web.service",
    "pronis-web-auth.service",
    "pronis-context.service",
    "pronis-whisper.socket",
    "pronis-whisper-proxy.service",
    "pronis-whisper.service",
    "pronis-llama-proxy.socket",
    "pronis-llama-proxy.service",
    "pronis-llama-server.service",
    "pronis-llama-embed-proxy.socket",
    "pronis-llama-embed-proxy.service",
    "pronis-llama-embed.service",
)

#: surface's own TMUX_SOCKET and the one an older surface used (its OLD_SOCKETS,
#: plan F5, D.196; `hai` read until R7) — this python cannot import that sidecar's
#: venv-only package (RULES.md), so they are restated, same as background/coder.py
#: and surface/terminals.toml already restate other cross-repo constants.
SURFACE_TMUX_SOCKETS = ("cockpit", "hai")


def live_terminal_sessions(*, run: Callable = DEFAULT_RUN) -> int:
    """How many cockpit terminal sessions the tmux server is holding, 0 if it
    is not running, under either socket name. Reported by `stop` before it closes
    them, so a `down` says what it is taking with it rather than doing it silently."""
    count = 0
    for socket in SURFACE_TMUX_SOCKETS:
        result = run(
            ["tmux", "-L", socket, "list-sessions"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            count += len([line for line in result.stdout.splitlines() if line.strip()])
    return count


def stop_commands() -> list[list[str]]:
    """STOP_ORDER's systemctl calls, then the tmux server itself.

    The terminals are part of the composition, so `down` takes them down with
    it rather than leaving a tmux server behind the stopped surface. Nothing
    is lost that opening the cockpit again does not bring back:
    `.hai-shared/terminals/sessions-<hostname>.json` still names every session and its
    agent's own id, and `restore_sessions` runs when a page opens the terminal
    socket (surface `terminal.py`, at the connect handler, not at startup)
    — so `pronis up` on its own leaves tmux empty until something connects.
    Verified end to end here 2026-09-22: a `down` killed hai-claude-1 and the
    next `up` brought it back resumed once the window connected. What a kill does cost is whatever an agent was
    mid-turn on, which is why the count is printed first.

    tmux is killed *after* pronis-surface.service is already stopped: the surface
    rewrites sessions-<hostname>.json as sessions come and go, so a server killed while it
    is still watching would be recorded as legitimately empty and there would
    be nothing left to restore.
    """
    # Before handoff those names can belong to the owner, not to this installation.
    adopted = observe_timer.phase() in ("trial", "verified")
    commands = [["systemctl", "--user", "stop", unit] for unit in STOP_ORDER
                if adopted or unit not in (observe_timer.TIMER, observe_timer.SERVICE)]
    # Then the target itself: by now it reaches only a box's own units, made PartOf it by a
    # drop-in and absent from STOP_ORDER (README.md, "A unit of your own").
    commands.append(["systemctl", "--user", "stop", "pronis.target"])
    commands += [["tmux", "-L", socket, "kill-server"] for socket in SURFACE_TMUX_SOCKETS]
    return commands


def cmd_stop(
    *,
    dry_run: bool = False,
    run: Callable = DEFAULT_RUN,
    urlopen: Callable = DEFAULT_URLOPEN,
) -> int:
    live = live_terminal_sessions(run=run)
    if live:
        plural = "" if live == 1 else "s"
        print(note(
            f"closing {live} cockpit terminal session{plural} with the rest of it — "
            "each is remembered in .hai-shared/terminals/sessions-<hostname>.json and comes back "
            "resumed when a cockpit page next connects, not on `up` alone; whatever an "
            "agent is mid-turn on right now is lost."
        ))
    commands = stop_commands()
    attempted_units = [cmd[-1] for cmd in commands if cmd[0] == "systemctl"]
    failed = 0
    for cmd in commands:
        code = run_systemctl_command(cmd, dry_run=dry_run, run=run, benign=ALREADY_STOPPED)
        if code != 0:
            failed = code
    if dry_run:
        return 0
    rows = collect(run=run, urlopen=urlopen)
    print(render(rows))
    still_active = [u for u in attempted_units if systemctl_state(u, run=run) == "active"]
    if still_active:
        print(note(f"still active after stop: {', '.join(still_active)}"))
    return failed or (1 if still_active else 0)


def cmd_restart(
    *,
    dry_run: bool = False,
    root: Path = DEFAULT_ROOT,
    run: Callable = DEFAULT_RUN,
    urlopen: Callable = DEFAULT_URLOPEN,
    sleep: Callable = DEFAULT_SLEEP,
) -> int:
    """Down then up through cmd_stop/cmd_start — never `systemctl restart
    pronis-surface.service` directly, which is the exact command that caused the
    2026-09-17 incident before its tmux server had a cgroup of its own."""
    print(note("-- stopping --"))
    cmd_stop(dry_run=dry_run, run=run, urlopen=urlopen)
    print(note("-- starting --"))
    return cmd_start(dry_run=dry_run, root=root, run=run, urlopen=urlopen, sleep=sleep)


#: `pronis up`/`pronis down` read better to some fingers than start/stop —
#: both spellings do the same thing, so this is just which word reaches main().
ALIASES: dict[str, str] = {"up": "start", "down": "stop"}


def cmd_trust(action: str | None) -> int:
    if action == "unlock-unsafe":
        trust.unlock_unsafe()
        print(f"unsafe unlocked on this box ({trust.unsafe_flag()}): the cockpit's trust dial can now be set to unsafe, "
              "where Claude Code can be switched to run without permission prompts. Undo with: pronis trust lock-unsafe")
        return 0
    if action == "lock-unsafe":
        trust.lock_unsafe()
        print("unsafe locked: a dial left on unsafe runs as partner until it is unlocked again")
        return 0
    if action == "claude-acts":
        trust.set_claude_acts(True)
        print("Claude Code run from Talk or @claude may now change things on this computer: run commands, edit files "
              "and reach the web, with no sandbox, once you approve its card. It does so only while the trust dial is "
              f"on unsafe ({'it is now' if trust.claude_acts() else 'it is not now, so it stays read-only'}), and never "
              "for anyone else's request. Undo with: pronis trust claude-reads")
        return 0
    if action == "claude-reads":
        trust.set_claude_acts(False)
        print("Claude Code run from Talk or @claude reads files only")
        return 0
    print("usage: pronis trust unlock-unsafe | lock-unsafe | claude-acts | claude-reads", file=sys.stderr)
    return 2


def cmd_update(dry_run: bool) -> int:
    """The setup card's Update, from a terminal: git_sync takes the code updates waiting and restarts
    what changed, never running install.sh (D.192)."""
    sync = Path(__file__).resolve().parents[1] / "sync" / "git_sync.py"
    os.execv(sys.executable, [sys.executable, str(sync), "--update", *(["--dry-run"] if dry_run else [])])
    return 1  # execv only returns by raising


def cmd_setup(dry_run: bool) -> int:
    """The setup card's Run setup, from a terminal: install.sh, the way out when an update left the
    cockpit unable to show its card."""
    install = Path(__file__).resolve().parents[1] / "install" / "install.sh"
    os.execv("/bin/sh", ["sh", str(install), *(["--dry-run"] if dry_run else [])])
    return 1  # execv only returns by raising


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"pronis — {NAME} composition control")
    parser.add_argument(
        "command",
        choices=["status", "start", "stop", "restart", "up", "down", "trust", "update", "setup", "observe-timer"],
        nargs="?",
        default="status",
    )
    parser.add_argument("action", nargs="?", choices=["unlock-unsafe", "lock-unsafe", "claude-acts", "claude-reads"],
                        help="trust: unlock or lock the cockpit's unsafe dial position; let Claude Code run from "
                             "Talk change things (on unsafe only), or only read")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="start/stop/restart/update/setup: print what would run, execute nothing",
    )
    args = parser.parse_args(argv)
    command = ALIASES.get(args.command, args.command)

    if command == "observe-timer":
        if args.dry_run:
            print("would: schedule independent snapshots after the next normal reboot")
            return 0
        try:
            return observe_timer.adopt(DEFAULT_ROOT / "background/jobs.toml")
        except (OSError, ValueError, subprocess.TimeoutExpired, trust.JobManifestError) as exc:
            print(f"observe: could not opt in: {exc}", file=sys.stderr)
            return 1
    if command == "trust":
        return cmd_trust(args.action)
    if command == "update":
        return cmd_update(dry_run=args.dry_run)
    if command == "setup":
        return cmd_setup(dry_run=args.dry_run)
    if command == "start":
        return cmd_start(dry_run=args.dry_run)
    if command == "stop":
        return cmd_stop(dry_run=args.dry_run)
    if command == "restart":
        return cmd_restart(dry_run=args.dry_run)

    rows = collect()
    print(render(rows))
    try:
        print("observe: " + observe_timer.status(DEFAULT_ROOT / "background/jobs.toml"))
    except (OSError, ValueError, subprocess.TimeoutExpired, trust.JobManifestError) as exc:
        print(f"observe: status unavailable: {exc}")
    suggestion = scientist_suggestion()
    if suggestion:
        print(suggestion)
    return 1 if degraded(rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "ALIASES",
    "SERVICES",
    "STOP_ORDER",
    "ServiceCheck",
    "check_service",
    "cmd_restart",
    "cmd_start",
    "cmd_trust",
    "cmd_stop",
    "collect",
    "degraded",
    "has_sync_remote",
    "main",
    "note",
    "render",
    "run_systemctl_command",
    "scientist_suggestion",
    "start_commands",
    "stop_commands",
    "systemctl_state",
    "probe_health",
    "wait_healthy",
]
