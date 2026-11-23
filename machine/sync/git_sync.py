#!/usr/bin/env python3
"""Keep this box's checkouts level with the Forgejo instance, both ways.

Syncthing used to carry the `.git` directories between the two boxes, which is
how a ref could arrive before its objects and how an index could be swapped out
from under a running command. Git is the right transport for git; this is what
replaces it. Syncthing keeps the per-box state that has no history.

What it will do, per repository, on the branch that is already checked out:

* fetch from the `forgejo` remote;
* fast-forward the branch to the remote, unless an operation is in progress
  or an incoming commit touches a file with an uncommitted edit here;
* when both sides committed, merge the remote in and push, but only when
  `git merge-tree` shows the merge applies cleanly;
* push commits that exist here and not there, never forced — unless the checkout
  says `git config hai.push false`, for a repository this box may read but not
  write (a Forgejo branch its account is not allowed to push): it is then still
  fetched and merged, and its own commits stay here without a notice;
* restart each running systemd unit whose code changed after it started
  (`restart_stale`, see machine/sync/README.md), even when the server is asleep.

What it will never do, because an unattended process doing any of it is how
work disappears: resolve a conflict, rebase, reset, checkout a different
branch, stash, or force a push. A conflict — an incoming change to a file
edited here, or a merge that would not apply cleanly — is the one case that
needs a person: it is left untouched and notified at once. Every other skip is
routine or clears by itself, and is heard about only if it keeps repeating
(T12, see `machine/notify.py`): a server asleep, a rejected push, a fetch that
failed or an operation in progress goes through `notify.notice()` with an hour
of grace, then every few hours while it persists, never on every 15-minute
tick. A clean merge of a divergence is one low-urgency notice, so the owner
knows his boxes had diverged.

`EvolveJarvis` is why this only ever touches the current branch: `main` there
tracks the OpenJarvis upstream and the box works on `evolve`. A sync that
assumed `main` would fight the upstream fast-forward described in RULES.md.

Run it from a timer (`machine/sync/hai-git-sync.timer`) or by hand:

    machine/sync/git_sync.py            # sync every repo it finds
    machine/sync/git_sync.py --dry-run  # say what it would do, change nothing
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import tomllib
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

#: The composition root, then every sidecar checkout inside it. Discovered
#: rather than listed: a tenth repository should be carried the day it is
#: cloned, and a list here would silently not carry it.
ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
from machine import notify  # noqa: E402 — needs ROOT on sys.path first

#: The remote every checkout is expected to share. A repository without it is
#: skipped rather than guessed at — a checkout with only a GitHub `origin` is
#: somebody else's repository that happens to live here.
REMOTE = "forgejo"


def root_link() -> Path:
    """The one stable path every unit and config names, wherever the checkout is."""
    return Path.home() / ".local" / "share" / "hai" / "root"


def ensure_root_link(root: Path = ROOT) -> str | None:
    """Point the root link at `root`; a report line when it changed.

    Run at the start of every pass, before any unit restarts, so a box has the
    link before a pull lands units that name it (DECISIONS D.122).
    Swapped in by rename, so a unit starting meanwhile never sees it missing."""
    link = root_link()
    target = str(root.resolve())
    if link.is_symlink() and os.readlink(link) == target:
        return None
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.exists() and not link.is_symlink():
        # A unit wrote into the missing link and made it a directory; kept, not deleted.
        link.rename(link.with_name(f"{link.name}.stale.{os.getpid()}"))
    temp = link.with_name(f".{link.name}.{os.getpid()}")
    temp.unlink(missing_ok=True)
    temp.symlink_to(target)
    temp.replace(link)
    return f"root link: {link} now points at {target}"


def heal_link_failures() -> list[str]:
    """Start again each failed `hai-*` unit that failed before the root link existed.

    A box that pulled the link and the units naming it in one pass had those units
    restarted by the old code onto a missing path. The unit's `ExecStartPre` or this
    pass made the link since, so the link's own time tells those failures apart from
    one that happened with the link in place, which is left for a person.
    """
    try:
        made = root_link().lstat().st_mtime
    except FileNotFoundError:
        return []
    listed = systemctl("list-units", "--state=failed", "--plain", "--no-legend", "hai-*")
    failed = [line.split()[0] for line in listed.stdout.splitlines() if line.strip()]
    healed = []
    for unit in failed:
        shown = systemctl("show", "--timestamp=unix", "-p", "Type", "-p", "InactiveEnterTimestamp", unit)
        fields = dict(line.split("=", 1) for line in shown.stdout.splitlines() if "=" in line)
        stamp = fields.get("InactiveEnterTimestamp", "")
        # A oneshot (the scheduler) runs on its timer; started here it would run a job off schedule.
        if fields.get("Type") != "oneshot" and stamp.startswith("@") and int(stamp[1:]) <= made:
            healed.append(unit)
    if healed:
        systemctl("daemon-reload")
        for unit in healed:
            systemctl("reset-failed", unit)
            systemctl("start", "--no-block", unit)
    return [f"{unit}: failed before the root link existed; started again" for unit in healed]

#: Held under the root's `.git` for a whole pass, and by install.sh for its
#: repositories step: two fetches into one checkout at once fail with
#: `cannot lock ref` (2026-10-31, an install run during a timer pass).
LOCK = "hai-git-sync.lock"


def pushes(repo: Path) -> bool:
    """False when the checkout opted out of publishing (`git config hai.push false`)."""
    return git(repo, "config", "--bool", "--get", "hai.push", check=False) != "false"


#: Substrings of a `sync()` report line that name a condition the owner must
#: see, mapped to a short, stable slug used in the notice key — never the
#: line itself, which carries a commit count that would mint a fresh key
#: every tick and defeat suppression. Order matters: "behind but" lines match
#: two entries ("behind but the worktree has changes" also contains "behind
#: but"), so the more specific reason markers come first. Anything not
#: matched here (level, fast-forwarded, pushed, no remote, a dry-run
#: "would ...") is routine and never notifies.
NOTICE_MARKERS: tuple[tuple[str, str], ...] = (
    ("needs a person", "conflict"),
    # git refusing a pull over an untracked file the incoming commits add.
    ("would be overwritten", "conflict"),
    ("rebase is in progress", "busy"),
    ("merge is in progress", "busy"),
    ("cherry-pick is in progress", "busy"),
    ("holds the index", "busy"),
    ("waiting on local changes", "busy"),
    ("fetch failed", "fetch-failed"),
    ("push failed", "push-failed"),
    ("detached HEAD", "detached"),
    (": git clone failed", "addon-not-installed"),
    (": git checkout failed", "addon-not-installed"),
    ("restart failed", "restart-failed"),
    ("dependencies not synced", "deps-failed"),
    ("restart deferred", "held"),
)


#: Conditions that usually clear by themselves within a tick or two — a
#: server asleep, a push racing the other box, a person mid-operation — are
#: heard only when they outlast this; a conflict is heard at once.
TRANSIENT = {"busy", "fetch-failed", "push-failed", "held"}
GRACE_S = 3600.0


def notice_reason(report: str) -> str | None:
    """The slug `report` matches, or None when it is routine. `dry_run` output
    ("would push ...", "would fast-forward ...") never contains any marker
    above, so a `--dry-run` call never notifies — checking on it by hand
    must never itself trigger a notice."""
    for marker, slug in NOTICE_MARKERS:
        if marker in report:
            return slug
    return None

#: Longest a single git call may take. A fetch against a sleeping laptop hangs
#: on the TCP connect, and an unattended job that hangs is worse than one that
#: fails: the timer's next tick piles up behind it.
TIMEOUT = 120


class GitError(RuntimeError):
    """A git call this script depends on failed for a reason worth reporting."""


def git(repo: Path, *args: str, check: bool = True) -> str:
    """Run one git command in `repo` and return its stdout, stripped."""
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=TIMEOUT,
        # Nothing here is attended, so a remote that wants a password must fail
        # rather than block: without this git opens /dev/tty and waits forever
        # under a timer, and the next tick queues up behind it.
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"},
    )
    if check and done.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {done.stderr.strip() or done.returncode}")
    return done.stdout.strip()


def repos(root: Path = ROOT) -> list[Path]:
    """The composition root and every sidecar checkout beside it, sorted."""
    found = [root] if (root / ".git").exists() else []
    found += sorted(p.parent for p in root.glob("*/.git"))
    return found


#: Checkouts every instance should have beside the composition root, cloned from
#: the same server as hai-os when absent. The shared memoryfield (D.52) is the
#: one repository a box gains after it was set up, so without this a second box
#: would need a hand-run clone or a reinstall to ever see it. It also carries the
#: owner's skills (D.56): `~/.claude/skills` links into it, and Syncthing brings
#: those links to a box before any clone would.
CLONED = ("hai-memoryfield",)


def clone_missing(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Clone each `CLONED` repository that has no directory yet; one line per clone.

    Only an absent path is cloned into, so nothing on disk is ever replaced. A
    server without the repository (a collaborator's Forgejo, a GitHub base) is
    a quiet report line, never a notice: pages simply stay on that box.
    """
    url = git(root, "remote", "get-url", REMOTE, check=False)
    if not url.endswith("/hai-os.git"):
        return []
    reports = []
    for name in CLONED:
        target = root / name
        if target.exists():
            continue
        source = f"{url.removesuffix('hai-os.git')}{name}.git"
        if dry_run:
            reports.append(f"{name}: would clone {source}")
            continue
        try:
            git(root, "clone", "--quiet", "--origin", REMOTE, source, str(target))
            reports.append(f"{name}: cloned from {source}")
        except (GitError, subprocess.TimeoutExpired) as exc:
            reports.append(f"{name}: not cloned — {exc}")
    return reports


#: What each long-running unit executes, as (checkout, path prefix) pairs: "." is
#: the composition root. A change under one of them after the unit started means
#: the process is running code that is no longer on disk. Oneshot units (this
#: sync, the scheduler) and the static cockpit read from disk on every start, and
#: the memoryfield's pages are caught up per search, so none of those is listed.
RUNS: dict[str, tuple[tuple[str, str], ...]] = {
    "hai-gateway": (("EvolveJarvis", "src/"), ("EvolveJarvis", "uv.lock"),
                    ("hai-context", "src/"), ("hai-research", "src/"),
                    ("hai-senses", "src/"), (".", "background/")),
    "hai-context": (("hai-context", "src/"), ("hai-context", "uv.lock")),
    "hai-senses": (("hai-senses", "src/"), ("hai-senses", "uv.lock")),
    "hai-senses-activitywatch": (("hai-senses", "adapters/"),),
    "hai-senses-dbus-notify": (("hai-senses", "adapters/"),),
    "hai-senses-watchdog": (("hai-senses", "adapters/"),),
    "hai-senses-machine": (("hai-senses", "adapters/"), ("hai-senses", "src/")),
    "hai-surface": (("hai-surface", "src/"), ("hai-surface", "uv.lock"),
                    ("hai-surface", "terminal.tmux.conf")),
    # Only the files the window process loads: window/ also holds its checks
    # (test_git_sync.py walks hai_window.py's imports against this list).
    # snapshot.js too: the page keeps the JS it loaded, and since 0ff80b5 an old
    # copy polls the token-gated data/ without a token, so the board goes stale.
    "hai-window": tuple(("hai-surface", f"window/{m}.py") for m in (
        "hai_window", "cards", "cinnamon", "hypr", "kde", "kwin", "messages", "music", "pages", "placement",
        "shared", "tray")) + (("hai-surface", "cockpit/snapshot.js"),),
    # An addon's unit (the voice addon's): the engines it runs are core's checkout, its own unit
    # file is an `addons.py inputs` entry, not a path under machine/boot/units.
    "hai-wake": (("hai-voice", "src/"), ("hai-voice", "uv.lock")),
    # The server process, not the files it serves: those are read per request.
    "hai-cockpit": ((".", "machine/boot/cockpit_server.py"),),
    # Their own unit file is always added below; these are the scripts it runs. A
    # restart reloads the model, but a server that never idles would otherwise keep
    # running without the key it now asks (llama-key.sh) until the next reboot.
    "hai-llama-server": ((".", "machine/boot/llama-key.sh"),),
    "hai-llama-embed": ((".", "machine/boot/llama-key.sh"), (".", "machine/boot/llama-embed.sh")),
}

#: Extras `uv sync` must keep, restated from install.sh's `extras_for`.
EXTRAS = {"EvolveJarvis": ("--extra", "server", "--extra", "documents", "--extra", "browser")}

#: hai-voice's engines live in their own environment, restated from install.sh's
#: step 3: `uv sync` prunes what the groups it is given do not name (hai-voice
#: README, "Run a live session").
ENVIRONMENTS = {"hai-voice": (".venv-live", ("--group", "live", "--group", "stt"))}

#: The Playwright version whose headless Chromium the engine's browser tools last got,
#: restated from install.sh's step 3. Neither a missing extra nor a new browser build
#: changes a file git_sync watches, so this stamp is what catches a box up.
BROWSER_STAMP = ".venv/.hai-browser"

#: The engine's compiled extension, restated from install.sh's step 3. `uv sync`
#: never rebuilds it, so a change under `rust/` would otherwise leave the old
#: build loaded on every box but the one that compiled it by hand.
RUST_CRATE = "rust/crates/openjarvis-python/Cargo.toml"
#: The `rust/` tree the installed build was compiled from, written after each
#: build. A mismatch is what makes the build stale — not a change since the unit
#: started — so a box that pulled Rust changes before this check existed, or
#: whose last build failed, is still caught up.
RUST_STAMP = ".venv/.hai-rust-build"

#: A process in a unit's cgroup that means a restart would kill work in flight:
#: a coding run the gateway's `code` tool started. The restart waits a tick.
BUSY_PROGRAMS = ("omp", "claude")

#: How long after a guest's last answer hai-context counts as in use (`guest_chatting`).
GUEST_QUIET = timedelta(minutes=5)
GUEST_QUEUE_URL = "http://127.0.0.1:18701/v1/guests/queue"

#: The units an `@jarvis` turn runs through: hai-surface runs it, the engine streams it and
#: hai-context carries its model calls. A restart of any of them cuts the turn off.
JARVIS_UNITS = ("hai-surface", "hai-gateway", "hai-context")
#: A hit seen longer ago than this no longer defers a restart, so a row a crash left `running`
#: cannot hold the units on old code forever.
JARVIS_TURN_MAX = timedelta(minutes=15)
#: The engine's own bound on a `running` agent (`AgentManager._STALE_TICK_SECONDS`, restated): a
#: row not updated for this long is a tick that died, which the next tick takes over.
AGENT_TICK_STALE = timedelta(minutes=10)

#: The run ledgers git_sync reads, under `$XDG_STATE_HOME/hai` (hai-surface's `runs.SOURCES`,
#: restated: this file imports nothing from a sidecar). A `running` row whose process is still
#: the one it recorded is work in flight.
LEDGERS = {
    "research": "research/runs.jsonl",
    "goal": "coder/goals.jsonl",
    "bridge": "bridges/runs.jsonl",
    "job": "jobs/runs.jsonl",
    # hai-surface's `runs.TALK_TURNS`: kept for this file alone, not one of `SOURCES`.
    "talk": "talk/turns.jsonl",
}

#: Work inside each unit that a restart would cut off, beyond `unit_busy` and `unit_sounding`,
#: which every unit gets: (probe, reason, *probe arguments). Every unit in `RUNS` is listed, so
#: a new unit needs a decision here (test_git_sync checks both sets are the same).
UNIT_HOLDERS: dict[str, tuple[tuple[str, ...], ...]] = {
    # A research run, a coding goal and a bridge install run in hai-surface's cgroup; the first
    # two call hai-context between steps, as a scheduled job does.
    "hai-surface": (("ledger_running", "a research run is live", "research"),
                    ("ledger_running", "a coding goal is running", "goal"),
                    ("ledger_running", "a bridge install is running", "bridge"),
                    ("talk_turn_running", "a Talk turn is running"),
                    ("jarvis_turn_running", "an @jarvis turn is running"),
                    ("brief_writing", "a Morning page text is being written")),
    "hai-context": (("model_in_flight", "a model call is in flight"),
                    ("bench_running", "a model bench is running"),
                    ("ledger_running", "a research run is live", "research"),
                    ("ledger_running", "a coding goal is running", "goal"),
                    ("ledger_running", "a scheduled job is running", "job"),
                    ("talk_turn_running", "a Talk turn is running"),
                    ("guest_chatting", "a guest is chatting"),
                    ("jarvis_turn_running", "an @jarvis turn is running")),
    "hai-gateway": (("agent_ticking", "a managed agent is running"),
                    ("bench_running", "a model bench is running"),
                    ("talk_turn_running", "a Talk turn is running"),
                    ("jarvis_turn_running", "an @jarvis turn is running")),
    # A question being recorded is lost, and asked again: nothing to hold for.
    "hai-wake": (),
    # Playback is `unit_sounding`; nothing else in the window outlasts a click.
    "hai-window": (),
    # The sense queue is durable and re-delivers; the adapters only poll.
    "hai-senses": (),
    "hai-senses-activitywatch": (),
    "hai-senses-dbus-notify": (),
    "hai-senses-watchdog": (),
    "hai-senses-machine": (),
    # A static file server.
    "hai-cockpit": (),
    # Their callers come through hai-context, which holds for every call in flight.
    "hai-llama-server": (),
    "hai-llama-embed": (),
}


def systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args],
                          capture_output=True, text=True, timeout=TIMEOUT)


#: A model bench (`machine/scripts/tiiny_night.sh`, a split's launcher) runs in a transient
#: user unit named this way. Its lane calls hai-context between steps and its omp tools go
#: through the gateway's gate, so restarting either voids the cell (split4, 2026-11-13).
BENCH_UNITS = "tiiny-*.service"


def bench_running() -> bool:
    """Whether a `BENCH_UNITS` unit is active; a systemctl that fails reads as none."""
    done = systemctl("list-units", "--state=active", "--no-legend", "--plain", BENCH_UNITS)
    return done.returncode == 0 and bool(done.stdout.strip())


def unit_started(unit: str) -> int | None:
    """When `unit` last became active, in unix seconds; None when it is not running.

    The earlier of two readings. The wall-clock stamp is as wrong as the clock was then (an
    hour ahead after one boot, 2026-11-08, so no unit was restarted after a merge); the one
    rebuilt from the monotonic clock is too late by any suspend since. A start read too early
    costs a spare restart, one read too late leaves old code running.
    """
    done = systemctl("show", "--timestamp=unix", "-p", "ActiveState", "-p", "ActiveEnterTimestamp",
                     "-p", "ActiveEnterTimestampMonotonic", unit)
    fields = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
    stamp = fields.get("ActiveEnterTimestamp", "")
    if fields.get("ActiveState") != "active" or not stamp.startswith("@"):
        return None
    started = int(stamp[1:])
    mono = fields.get("ActiveEnterTimestampMonotonic", "")
    if mono.isdigit() and int(mono):
        awake = time.clock_gettime(time.CLOCK_MONOTONIC) - int(mono) / 1e6
        started = min(started, int(time.time() - awake))
    return started


def unit_pids(unit: str) -> list[str]:
    """The processes in `unit`'s cgroup; empty when it has none or cannot be read."""
    group = systemctl("show", "-p", "ControlGroup", "--value", unit).stdout.strip()
    try:
        return Path(f"/sys/fs/cgroup{group}/cgroup.procs").read_text().split()
    except OSError:
        return []


def unit_busy(unit: str) -> bool:
    """Whether a `BUSY_PROGRAMS` process runs inside `unit`'s cgroup."""
    for pid in unit_pids(unit):
        try:
            argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if any(Path(arg.decode(errors="replace")).name in BUSY_PROGRAMS for arg in argv[:2]):
            return True
    return False


def sink_inputs() -> list[dict]:
    """PipeWire/PulseAudio's playback streams; empty when `pactl` is missing or fails."""
    try:
        done = subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"],
                              capture_output=True, text=True, timeout=TIMEOUT)
        return json.loads(done.stdout) if done.returncode == 0 else []
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return []


def unit_sounding(unit: str) -> bool:
    """Whether a process in `unit` has a playback stream that is not paused (corked).

    The window plays the music and the voice in its own process, so restarting it
    cuts them off mid-track. A page's Web Audio stream is left out: WebKit keeps it uncorked
    while nothing plays, and the window's own sound comes from GStreamer, not a page.
    """
    pids = set(unit_pids(unit))
    return any(not s.get("corked") and props.get("application.process.id") in pids
               and props.get("media.role") != "webaudio"
               for s in sink_inputs() for props in [s.get("properties", {})])


def model_queue() -> dict:
    """hai-context's owner-only `/v1/guests/queue`: each model lane (`card`, `boxes`) and the
    cloud calls in flight; empty when it cannot be read (hai-context down, no surface token)."""
    token_dir = Path(os.environ.get("HAI_TOKEN_DIR", "~/.config/hai/tokens")).expanduser()
    try:
        request = urllib.request.Request(
            GUEST_QUEUE_URL,
            headers={"Authorization": f"Bearer {(token_dir / 'surface').read_text().strip()}"})
        with urllib.request.urlopen(request, timeout=5) as answer:
            queue = json.load(answer)
        return queue if isinstance(queue, dict) else {}
    except (OSError, ValueError):  # urllib errors are OSErrors
        return {}


def model_lanes(queue: dict) -> list[dict]:
    """The card's lane, then each box's; none when the queue has a shape this does not know."""
    try:
        return [queue["card"], *queue["boxes"].values()]
    except (KeyError, AttributeError, TypeError):
        return []


def model_in_flight() -> bool:
    """Whether a model call that is not a guest's is in flight through hai-context: one of the
    owner's (a chat, a coding or research step), a scheduled job's, or one to the cloud. A
    restart answers it with a 500."""
    queue = model_queue()
    return bool(queue.get("cloud_in_flight")) or any(
        lane.get("owner_requests") or lane.get("background") for lane in model_lanes(queue))


def ledger_running(lane: str) -> bool:
    """Whether `lane`'s ledger (`LEDGERS`) has a run in flight: the newest row for its id says
    `running` and its pid still runs the argv it recorded. A row without an argv predates the
    field and holds nothing, so a pid reused since cannot hold a unit forever. A recorded
    `<question>` stands for a guest's question research kept out of the record."""
    base = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    path = Path(base).expanduser() / "hai" / LEDGERS[lane]
    last: dict[str, dict] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            with contextlib.suppress(ValueError):
                row = json.loads(line)
                if isinstance(row, dict):
                    last[str(row.get("id"))] = row
    except OSError:
        return False
    for row in last.values():
        pid, argv = row.get("pid"), row.get("argv")
        if row.get("status") != "running" or type(pid) is not int or not isinstance(argv, list):
            continue
        try:
            live = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")[:-1]
        except OSError:
            continue
        if len(live) == len(argv) and all(want in (got, "<question>") for want, got in zip(argv, live)):
            return True
    return False


def guest_chatting() -> bool:
    """Whether a guest is chatting through hai-context's door: a chat queued or running on any
    model (the owner-only `/v1/guests/queue`), or a `guest_usage` row under `GUEST_QUIET` old
    (read-only; a chat that just ended, or one on a path the queue does not show). A queue that
    cannot be read (hai-context down) does not count: the unit is not serving anyone then."""
    if any(lane.get("running") or lane.get("waiting") for lane in model_lanes(model_queue())):
        return True
    path = Path(os.environ.get("HAI_CONTEXT_DB",
                               "~/.local/share/hai/context/transcripts.sqlite3")).expanduser()
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            (last,) = db.execute("SELECT max(at) FROM guest_usage").fetchone()
        finally:
            db.close()
        return last is not None and datetime.now(UTC) - datetime.fromisoformat(last) < GUEST_QUIET
    except (sqlite3.Error, ValueError):
        return False


def holders(unit: str) -> list[str]:
    """Why `unit` must not restart now: one reason per live piece of work a restart would cut
    off, none when it is free. Probes are looked up by name when called, so a test can stand
    one in."""
    found = [reason for probe, reason in (("unit_busy", "a coding run is live"),
                                          ("unit_sounding", "sound is playing"))
             if globals()[probe](unit)]
    return found + [reason for probe, reason, *args in UNIT_HOLDERS.get(unit, ())
                    if globals()[probe](*args)]


def jarvis_turn_running() -> bool:
    """Whether an `@jarvis` hit is waiting or running: a `new` or `running` row of hai-surface's
    `hits.db` (read-only) seen under `JARVIS_TURN_MAX` ago. No store, or one that cannot be read,
    is no turn."""
    base = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    path = Path(base).expanduser() / "hai" / "jarvis" / "hits.db"
    since = int((datetime.now(UTC) - JARVIS_TURN_MAX).timestamp() * 1000)
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            return db.execute("SELECT 1 FROM hits WHERE status IN ('new', 'running') "
                              "AND seen_at >= ? LIMIT 1", (since,)).fetchone() is not None
        finally:
            db.close()
    except sqlite3.Error:
        return False


def engine_home() -> Path:
    """The engine's root directory, as `openjarvis.core.paths.get_config_dir` resolves it."""
    if os.environ.get("OPENJARVIS_HOME"):
        return Path(os.environ["OPENJARVIS_HOME"]).expanduser()
    if os.environ.get("XDG_DATA_HOME"):
        return Path(os.environ["XDG_DATA_HOME"]).expanduser() / "openjarvis"
    return Path.home() / ".openjarvis"


def approval_pending() -> bool:
    """Whether the engine is waiting on the owner: a `pending` row not yet expired in its
    approval store (`approvals.db` in its home, opened read-only). The owner ruled that a turn
    parked on an approval does not hold a restart (2026-11-14). The store does not say which
    turn waits, so any pending approval releases every turn holder."""
    now = datetime.now(UTC).isoformat()
    try:
        db = sqlite3.connect(f"file:{engine_home() / 'approvals.db'}?mode=ro", uri=True, timeout=5)
        try:
            return db.execute("SELECT 1 FROM pending_actions WHERE status = 'pending' "
                              "AND expires_at > ? LIMIT 1", (now,)).fetchone() is not None
        finally:
            db.close()
    except sqlite3.Error:
        return False


def brief_writing() -> bool:
    """Whether a Morning page text is being written in hai-surface: one of its
    `hai/brief/.<part>.generating` files is locked (`brief._generating`). A chat reading
    keeps nothing until it ends, so a restart mid-way started it over (2026-11-16)."""
    base = Path(os.environ.get("XDG_STATE_HOME") or "~/.local/state").expanduser()
    for path in (base / "hai" / "brief").glob(".*.generating"):
        try:
            with open(path) as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:
            continue
    return False


def talk_turn_running() -> bool:
    """Whether a cockpit Talk turn is in flight and not parked on an approval. It runs in
    hai-surface, streams from the engine and calls hai-context between tool runs."""
    return ledger_running("talk") and not approval_pending()


def agent_ticking() -> bool:
    """Whether one of the engine's managed agents is mid-tick: a `managed_agents` row `running`
    and updated under `AGENT_TICK_STALE` ago, in the store `[agent_manager] db_path` names in the
    engine's config (default `agents.db` in its home), opened read-only, while no approval is
    pending (`approval_pending`). No store is no tick."""
    if approval_pending():
        return False
    home = engine_home()
    try:
        config = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        config = {}
    section = config.get("agent_manager")
    named = section.get("db_path") if isinstance(section, dict) else None
    path = Path(named).expanduser() if isinstance(named, str) and named else home / "agents.db"
    since = (datetime.now(UTC) - AGENT_TICK_STALE).timestamp()
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            return db.execute("SELECT 1 FROM managed_agents WHERE status = 'running' "
                              "AND updated_at > ? LIMIT 1", (since,)).fetchone() is not None
        finally:
            db.close()
    except sqlite3.Error:
        return False


def changed_since(repo: Path, when: int, prefixes: list[str]) -> list[str]:
    """Paths under `prefixes` that HEAD changed after `when`, tests and docs left out.

    `HEAD@{@when}` is the reflog's answer to "what was checked out then", so a
    fast-forward, a local commit and a pull all count, and a box whose reflog
    starts later (a fresh clone) compares against its oldest entry.
    """
    try:
        names = git(repo, "diff", "--name-only", f"HEAD@{{@{when}}}", "HEAD", "--", *prefixes)
    except (GitError, subprocess.TimeoutExpired):
        return []
    return [p for p in names.splitlines()
            if not p.endswith(".md") and not Path(p).name.startswith("test_")
            and "/tests/" not in f"/{p}"]


def texting(root: Path, *args: str) -> subprocess.CompletedProcess:
    """`hai-texting matrix <args>` from that checkout's own venv."""
    py = root / "hai-texting/.venv/bin/python"
    cmd = [str(py), "-m", "hai_texting.cli", "matrix", *args]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        # A missing venv or a hang is reported by the caller's "failed (...)" line;
        # letting it out aborted the whole tick before the notices were written.
        return subprocess.CompletedProcess(cmd, 1, "", str(exc))


#: The hash of the `uv.lock` hai-texting's venv was last synced to. hai-texting runs no
#: unit of its own, so `_restart_units` never syncs it.
TEXTING_STAMP = ".venv/.hai-uv-lock"


def texting_synced(repo: Path) -> bool:
    """`uv sync` hai-texting's venv once its `uv.lock` differs from the last one synced."""
    lock, stamp = repo / "uv.lock", repo / TEXTING_STAMP
    if not lock.is_file() or not stamp.parent.is_dir():
        return True
    want = hashlib.sha256(lock.read_bytes()).hexdigest()
    if stamp.is_file() and stamp.read_text().strip() == want:
        return True
    if not _uv_sync(repo, ()):
        return False
    stamp.write_text(want + "\n")
    return True


def messages_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Catch the Messages pieces a pull left behind; one line each.

    An enabled bridge whose binary is not the pinned one (`bridges.toml`), or
    whose `bridge_run.py` changed since its unit started, is re-enabled (replaces
    the binary, keeps its secrets, rewrites the config) and restarted. Cinny's
    install is a no-op unless its pin moved, so a running `hai-cinny` simply asks.
    A running `hai-tuwunel` whose `matrix.py` changed since it started gets `init`
    (rewrites its config) and a `try-restart` only when `tuwunel.toml` came out different.
    A running `hai-tuwunel` also gets `backup-keys` every tick: the bridges' megolm keys
    go into the owner's server-side key backup, so no Cinny device can lose the history.
    """
    texting_repo = root / "hai-texting"
    if not (texting_repo / ".git").exists():
        return []
    reports = []
    if not dry_run and not texting_synced(texting_repo):
        reports.append("hai-texting: dependencies not synced (uv sync failed)")
    data = Path.home() / ".local/share/hai-texting/bridges"
    try:
        pins = tomllib.loads((texting_repo / "src/hai_texting/bridges.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        pins = {}
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(os.uname().machine, "")
    bridged = False
    for net in sorted(d.name for d in data.iterdir()) if data.is_dir() else []:
        d = data / net
        unit = f"hai-bridge@{net}"
        if not (d / ".registered.sha256").is_file() or (started := unit_started(unit)) is None:
            continue
        bridged = True
        want = pins.get(net, {}).get("sha256", {}).get(arch)
        stamp = d / ".binary.sha256"
        old_pin = bool(want) and (not stamp.is_file() or stamp.read_text().strip() != want)
        if not old_pin and not changed_since(texting_repo, started,
                                             ["src/hai_texting/bridge_run.py"]):
            continue
        if dry_run:
            reports.append(f"{unit}: would re-enable — its pin or config shape changed")
            continue
        done = texting(root, "bridges", "enable", net)
        if done.returncode != 0:
            reports.append(f"{unit}: re-enable failed ({(done.stderr or done.stdout).strip()[:200]})")
            continue
        systemctl("try-restart", f"{unit}.service")
        reports.append(f"{unit}: re-enabled and restarted — its pin or config shape changed")
    started = unit_started("hai-tuwunel")
    if started is not None and changed_since(texting_repo, started, ["src/hai_texting/matrix.py"]):
        if dry_run:
            reports.append("hai-tuwunel: would re-render its config — matrix.py changed")
        else:
            toml = Path.home() / ".config/hai/tuwunel/tuwunel.toml"
            before = toml.read_bytes() if toml.is_file() else None
            done = texting(root, "init")
            if done.returncode != 0:
                reports.append(f"hai-tuwunel: init failed ({(done.stderr or done.stdout).strip()[:200]})")
            elif (toml.read_bytes() if toml.is_file() else None) != before:
                systemctl("try-restart", "hai-tuwunel.service")
                reports.append("hai-tuwunel: config rewritten and restarted — matrix.py changed")
    if started is not None and not dry_run:
        # Every tick: the command is incremental and prints "uploaded N" first.
        done = texting(root, "backup-keys")
        first = (done.stdout.split("\n", 1)[0]).strip()
        if done.returncode != 0:
            reports.append(f"hai-tuwunel: key backup failed ({(done.stderr or done.stdout).strip()[:200]})")
        elif first.startswith("uploaded ") and first != "uploaded 0":
            reports.append(f"hai-tuwunel: {first} room keys to the server backup")
    if unit_started("hai-cinny") is not None and not dry_run:
        done = texting(root, "install-cinny")
        if done.returncode != 0:
            reports.append(f"hai-cinny: install failed ({(done.stderr or done.stdout).strip()[:200]})")
        elif done.stdout.startswith("installed"):
            reports.append(f"hai-cinny: {done.stdout.strip()}")
        # A box that enabled hai-cinny before B11 has neither the unit's link nor its enablement.
        if (done.returncode == 0 and unit_started("hai-cinny-other") is None
                and _enable_new_unit(root, "hai-cinny-other.service")):
            reports.append("hai-cinny-other: enabled — the owner's other Matrix account")
    # A box running a bridge gets the restart-after-wake unit once (bridges-resume.sh).
    if (bridged and not dry_run and not (_user_units() / "hai-bridges-resume.service").is_symlink()
            and _enable_new_unit(root, "hai-bridges-resume.service")):
        reports.append("hai-bridges-resume: enabled — the bridges reconnect after the box wakes")
    return reports


def _user_units() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd/user"


def _enable_new_unit(root: Path, name: str) -> bool:
    """Link one unit a pull brought and enable it; boot/install.sh is not run by a sync."""
    unit, dest = root / "machine/boot/units" / name, _user_units()
    if not unit.is_file():
        return False
    dest.mkdir(parents=True, exist_ok=True)
    (dest / unit.name).unlink(missing_ok=True)
    (dest / unit.name).symlink_to(unit)
    systemctl("daemon-reload")
    return systemctl("enable", "--now", unit.name).returncode == 0


def addons_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Bring the enabled addons in line with what the pull brought, before any unit restarts: clone a
    missing one and rewrite addons.env and the target drop-in (`addons.py sync`). The gateway's core
    PYTHONPATH lives in its unit, so a pull that changes it would otherwise restart the gateway onto
    a stale addons.env, or none, and drop every addon's plugin."""
    script = root / "machine/addons/addons.py"
    if dry_run or not script.is_file() or unit_started("hai.target") is None:
        return []
    try:
        done = subprocess.run([sys.executable, str(script), "sync"], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return ["addons: sync timed out"]
    if done.returncode:
        tail = (done.stderr or done.stdout).strip().splitlines()
        return [f"addons: sync failed — {tail[-1] if tail else f'exit {done.returncode}'}"]
    out = json.loads(done.stdout)
    # "addon news:" lines are one-off notices (main); "addon <id>:" names the addon a failure is about.
    lines = [f"addon news: {n}" for n in out.get("news", [])]
    lines += [f"addons: cloned {', '.join(out['cloned'])}"] if out["cloned"] else []
    lines += [f"addons: moved {', '.join(out['pinned'])} to the catalogue pin"] if out.get("pinned") else []
    lines += [f"addon {e}; this box's git login may have no access to that repository" if " clone failed" in e
              else f"addon {e}" for e in out["errors"]]
    return lines + (["addons: applied"] if out["applied"] and not out["cloned"] else [])


def addon_inputs(root: Path = ROOT) -> dict[str, list[str]]:
    """`addons.py inputs`: per unit, the files whose change after its start leaves it on addon code it
    never loaded. A commit-based check misses these: a newly enabled addon's checkout holds commits
    older than the unit, and an enable is no commit at all. A failing seam answers nothing here;
    `addons_stale` already reports it."""
    script = root / "machine/addons/addons.py"
    if not script.is_file():
        return {}
    try:
        done = subprocess.run([sys.executable, str(script), "inputs"], capture_output=True, text=True, timeout=TIMEOUT)
        return json.loads(done.stdout) if done.returncode == 0 else {}
    except (subprocess.TimeoutExpired, ValueError):
        return {}


def _newer(paths: list[str], when: int) -> list[str]:
    out = []
    for p in paths:
        try:
            if os.stat(p).st_mtime > when:
                out.append(Path(p).name)
        except FileNotFoundError:
            continue
    return out


def shared_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """What a box running the composition needs and a pull alone does not install:
    Syncthing's ignore list and the aw-sync unit (D.93), and the machine senses unit."""
    if dry_run or unit_started("hai.target") is None:
        return []
    reports = []
    canonical, live = root / "machine/sync/hai-os.stignore", root / ".stignore"
    if canonical.is_file() and live.is_file() and live.read_bytes() != canonical.read_bytes():
        tmp = live.with_name(".stignore.tmp")
        tmp.write_bytes(canonical.read_bytes())
        tmp.replace(live)
        reports.append("syncthing: installed machine/sync/hai-os.stignore")
    # Once linked it is hai.target's to start; a box without aw-sync is not asked again.
    for unit, why in (("hai-aw-sync", "ActivityWatch shared between boxes"),
                      ("hai-senses-machine", "the box's vitals reach the senses")):
        if (not (_user_units() / f"{unit}.service").is_symlink()
                and _enable_new_unit(root, f"{unit}.service")):
            reports.append(f"{unit}: enabled — {why}")
    return reports


def restart_stale(root: Path = ROOT, dry_run: bool = False, from_chat: bool = False,
                  force: bool = False) -> list[str]:
    """Restart the stale units (`_restart_units`), then catch up Messages (`messages_stale`)
    and the pieces shared between boxes (`shared_stale`)."""
    return (addons_stale(root, dry_run) + _restart_units(root, dry_run, from_chat, force) + messages_stale(root, dry_run)
            + shared_stale(root, dry_run) + browser_stale(root, dry_run))


def browser_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Give the engine's browser tools their Playwright and headless Chromium; one line.

    No restart: the tools import Playwright on each call. A failed download leaves
    them erroring and is tried again next tick.
    """
    engine = root / "EvolveJarvis"
    if not _browser_stale(engine):
        return []
    if dry_run:
        return ["EvolveJarvis: would install the browser tools' Playwright and Chromium"]
    if _browser_version(engine) is None and not _uv_sync(engine, EXTRAS["EvolveJarvis"]):
        return ["EvolveJarvis: the browser tools' Playwright did not install, retried next tick"]
    if not _browser_install(engine):
        return ["EvolveJarvis: the browser tools' Chromium did not download, retried next tick"]
    return ["EvolveJarvis: the browser tools' Playwright and Chromium installed"]


def _restart_units(root: Path = ROOT, dry_run: bool = False, from_chat: bool = False,
                   force: bool = False) -> list[str]:
    """Restart every running unit whose code changed after it started; one line each.

    A lock file among the changes runs `uv sync --locked --inexact` in that
    checkout first (`--inexact` so nothing installed by hand is removed), and a
    change under `rust/` rebuilds the compiled extension after it. A failed sync
    or build leaves the unit on its old code rather than restarting it onto
    dependencies it does not have. `from_chat` (the engine's `git_sync` tool) leaves
    `JARVIS_UNITS` to the next tick: the chat that asked runs through them. A unit with live
    `holders` waits for a later tick, unless `force` (the owner's restart button), which
    restarts it anyway and names what it cut off.
    """
    stale: dict[str, dict[str, list[str]]] = {}
    inputs = addon_inputs(root)
    for unit, pairs in RUNS.items():
        pairs = (*pairs, (".", f"machine/boot/units/{unit}.service"))
        present = [(name, prefix) for name, prefix in pairs if (root / name / ".git").exists()]
        started = unit_started(unit)
        if started is None:
            continue
        by_repo: dict[str, list[str]] = {}
        for name in dict.fromkeys(name for name, _ in present):
            prefixes = [prefix for n, prefix in present if n == name]
            if changed := changed_since(root / name, started, prefixes):
                by_repo[name] = changed
        if unit == "hai-gateway" and _rust_stale(root / "EvolveJarvis"):
            by_repo.setdefault("EvolveJarvis", []).append("rust/ (build out of date)")
        if newer := _newer(inputs.get(unit, []), started):
            by_repo["addons"] = newer
        if by_repo:
            stale[unit] = by_repo
    if not stale:
        return []

    reports = []
    synced: dict[str, bool] = {}
    if not dry_run:
        systemctl("daemon-reload")
    for unit, by_repo in stale.items():
        what = ", ".join(root.name if name == "." else name for name in by_repo)
        if dry_run:
            # The cockpit's restart button forces, so it reads what it would cut off here.
            held = holders(unit)
            cut = f"; would cut off: {'; '.join(held)}" if held else ""
            reports.append(f"{unit}: would restart — {what} changed since it started{cut}")
            continue
        held = holders(unit)
        if held and not force:
            reports.append(f"{unit}: {what} changed, restart deferred — {'; '.join(held)}")
            continue
        if unit in JARVIS_UNITS and from_chat:
            reports.append(f"{unit}: {what} changed, restart left to the next tick — the chat that"
                           f" asked for this sync runs on it")
            continue
        for name, paths in by_repo.items():
            if name in synced:
                continue
            ok = True
            if "uv.lock" in paths:
                environment, groups = ENVIRONMENTS.get(name, (None, EXTRAS.get(name, ())))
                ok = _uv_sync(root / name, groups, environment)
            if ok and any(p.startswith("rust/") for p in paths):
                ok = _rust_build(root / name)
            if "uv.lock" in paths or any(p.startswith("rust/") for p in paths):
                synced[name] = ok
        unsynced = [n for n in by_repo if synced.get(n) is False]
        if unsynced:
            reports.append(f"{unit}: dependencies not synced in {', '.join(unsynced)}, "
                           f"left on its old code")
            continue
        done = systemctl("try-restart", f"{unit}.service")
        if done.returncode != 0:
            reports.append(f"{unit}: restart failed ({done.stderr.strip()})")
        else:
            cut = f"; cut off: {'; '.join(held)}" if held else ""
            reports.append(f"{unit}: restarted — {what} changed since it started{cut}")
    return reports


def _uv_sync(repo: Path, extras: tuple[str, ...], environment: str | None = None) -> bool:
    uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": environment} if environment else None
    try:
        done = subprocess.run([uv, "sync", "--locked", "--inexact", "--quiet", *extras],
                              cwd=repo, capture_output=True, timeout=600, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def _browser_version(repo: Path) -> str | None:
    """The Playwright version in the engine's venv, None when the extra is missing."""
    found = sorted((repo / ".venv").glob("lib/python*/site-packages/playwright-*.dist-info"))
    return found[-1].name.removeprefix("playwright-").removesuffix(".dist-info") if found else None


def _browser_stale(repo: Path) -> bool:
    """Whether the engine's browser tools lack their package or its Chromium build."""
    if not (repo / ".venv").is_dir():
        return False
    try:
        return (repo / BROWSER_STAMP).read_text().strip() != _browser_version(repo)
    except OSError:
        return True


def _browser_install(repo: Path) -> bool:
    """Download the headless Chromium this Playwright drives; a no-op once it is there."""
    if (version := _browser_version(repo)) is None:
        return False
    try:
        done = subprocess.run([str(repo / ".venv" / "bin" / "python"), "-m", "playwright",
                               "install", "--only-shell", "chromium"],
                              cwd=repo, capture_output=True, timeout=900)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if done.returncode != 0:
        return False
    (repo / BROWSER_STAMP).write_text(version + "\n")
    return True


def _rust_tree(repo: Path) -> str | None:
    try:
        return git(repo, "rev-parse", "HEAD:rust").strip() or None
    except (GitError, subprocess.TimeoutExpired):
        return None


def _rust_stale(repo: Path) -> bool:
    """Whether the engine's compiled extension predates its checked-out `rust/`."""
    if not (repo / ".venv").is_dir() or (tree := _rust_tree(repo)) is None:
        return False
    try:
        return (repo / RUST_STAMP).read_text().strip() != tree
    except OSError:
        return True


def _rust_build(repo: Path) -> bool:
    uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    cargo = Path(shutil.which("cargo") or Path.home() / ".cargo" / "bin" / "cargo").parent
    # A timer's PATH holds neither; without uv on it maturin falls back to pip,
    # which a uv venv does not have.
    env = {**os.environ, "PATH": f"{cargo}:{Path(uv).parent}:{os.environ.get('PATH', '')}"}
    try:
        done = subprocess.run([uv, "run", "--no-sync", "maturin", "develop", "--uv",
                               "--release", "-m", RUST_CRATE], cwd=repo, env=env,
                              capture_output=True, timeout=1800)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if done.returncode != 0:
        return False
    if tree := _rust_tree(repo):
        (repo / RUST_STAMP).write_text(tree + "\n")
    return True


def busy(repo: Path) -> str | None:
    """Why this repository must be left alone, or None when it is quiet.

    A rebase or merge half-done, or an index another process is holding, means
    someone — a person or an agent — is mid-operation. Fast-forwarding under
    them would be the unattended equivalent of pulling the desk away.
    """
    git_dir = Path(git(repo, "rev-parse", "--absolute-git-dir"))
    for marker, what in (
        ("rebase-merge", "a rebase is in progress"),
        ("rebase-apply", "a rebase is in progress"),
        ("MERGE_HEAD", "a merge is in progress"),
        ("CHERRY_PICK_HEAD", "a cherry-pick is in progress"),
        ("index.lock", "another git process holds the index"),
    ):
        if (git_dir / marker).exists():
            return what
    return None


def changed(repo: Path, *span: str) -> set[str]:
    """Tracked paths that differ between the two commits of `span`, or, with
    no span, between HEAD and the worktree (an uncommitted edit)."""
    out = git(repo, "diff", "--name-only", *(span or ("HEAD",)))
    return set(out.splitlines())


def sync(repo: Path, dry_run: bool = False) -> str:
    """Bring one repository level with its remote. Returns a one-line report."""
    name = repo.name
    if REMOTE not in git(repo, "remote").split():
        return f"{name}: no {REMOTE} remote, skipped"

    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        if (repo / "hai-addon.toml").is_file():
            # An addon cloned from the catalogue sits on its pin; `addons.py sync` moves it, not a pull.
            return f"{name}: at its addons catalogue pin"
        return f"{name}: detached HEAD, skipped"

    try:
        git(repo, "fetch", "--quiet", REMOTE, branch)
    except (GitError, subprocess.TimeoutExpired) as exc:
        return f"{name}: fetch failed ({exc}), skipped"

    local = git(repo, "rev-parse", branch)
    remote = git(repo, "rev-parse", f"{REMOTE}/{branch}")
    if local == remote:
        return f"{name}: level at {local[:7]}"

    behind = git(repo, "rev-list", "--count", f"{branch}..{REMOTE}/{branch}")
    ahead = git(repo, "rev-list", "--count", f"{REMOTE}/{branch}..{branch}")

    merged = ""
    if behind != "0":
        reason = busy(repo)
        if reason:
            return f"{name}: {behind} behind but {reason}, skipped"
        # An uncommitted edit only blocks the pull when an incoming commit
        # touches the same file; anywhere else git carries it across untouched.
        base = git(repo, "merge-base", branch, f"{REMOTE}/{branch}")
        clash = sorted(changed(repo) & changed(repo, base, f"{REMOTE}/{branch}"))
        if clash:
            return (f"{name}: {behind} behind and uncommitted edits to "
                    f"{', '.join(clash)} conflict with them — needs a person, skipped")
        if ahead == "0":
            if dry_run:
                return f"{name}: would fast-forward {behind} commit(s)"
            git(repo, "merge", "--ff-only", "--quiet", f"{REMOTE}/{branch}")
            return f"{name}: fast-forwarded {behind} commit(s) to {remote[:7]}"
        # Both sides committed. merge-tree answers whether a merge would
        # conflict without touching the worktree or the index, so a conflict
        # is handed back with nothing to undo.
        trial = subprocess.run(
            ["git", "-C", str(repo), "merge-tree", "--write-tree", "--name-only",
             "--no-messages", branch, f"{REMOTE}/{branch}"],
            capture_output=True, text=True, timeout=TIMEOUT, check=False,
        )
        if trial.returncode == 1:
            files = ", ".join(trial.stdout.splitlines()[1:]) or "unknown files"
            return (f"{name}: diverged, {ahead} here and {behind} there, and the "
                    f"merge conflicts in {files} — needs a person, skipped")
        if trial.returncode != 0:
            raise GitError(f"git merge-tree: {trial.stderr.strip() or trial.returncode}")
        if dry_run:
            return f"{name}: would merge {behind} commit(s) and push {ahead}"
        # A merge, not a rebase: the local commits keep their hashes, which
        # commit messages and notes on this box may already cite.
        try:
            git(repo, "merge", "--no-edit", "--quiet", f"{REMOTE}/{branch}")
        except (GitError, subprocess.TimeoutExpired) as exc:
            # A hook or an untracked file stopped what merge-tree called clean;
            # never leave a half-merge behind for the next tick to trip on.
            git(repo, "merge", "--abort", check=False)
            if "Your local changes to the following files" in str(exc):
                # A peer session staged or edited a file the incoming commits touch,
                # after the clash check above: it clears when they commit or revert.
                return (f"{name}: diverged, but the merge is waiting on local changes "
                        f"a peer left in files the incoming commits touch, skipped")
            return f"{name}: diverged and the merge stopped ({exc}) — needs a person, skipped"
        merged = f"merged {behind} commit(s) from {REMOTE} under {ahead} local, then "

    if not pushes(repo):
        return f"{name}: {merged}{ahead} local commit(s) kept here (hai.push is false)"
    if dry_run:
        return f"{name}: would push {ahead} commit(s)"
    try:
        git(repo, "push", REMOTE, branch)
    except (GitError, subprocess.TimeoutExpired) as exc:
        return f"{name}: {merged}push failed ({exc}), skipped"
    return f"{name}: {merged}pushed {ahead} commit(s)"


def server_answers(repo: Path, timeout: float = 5.0) -> bool:
    """Whether the host behind `repo`'s remote accepts a connection right now.

    Checked once before the loop because the server is a laptop that sleeps.
    Without this, nine fetches each wait out their own timeout and a run that
    should take two seconds takes minutes, with the next tick queued behind it.
    """
    url = git(repo, "remote", "get-url", REMOTE, check=False)
    match = re.match(r"https?://(?:[^@/]+@)?([^/:]+)(?::(\d+))?", url)
    if not match:
        return True  # not a URL we can probe; let the fetch decide
    host, port = match.group(1), int(match.group(2) or 443)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true",
                        help="report what would happen and change nothing")
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="composition root to scan (default: this checkout)")
    parser.add_argument("--restart-only", action="store_true",
                        help="only restart the units whose code changed (install.sh's last step)")
    parser.add_argument("--from-chat", action="store_true",
                        help="leave the units a chat runs through for the next tick (the engine's git_sync tool)")
    parser.add_argument("--force", action="store_true",
                        help="restart even units with work in flight (the owner's restart button)")
    args = parser.parse_args(argv)

    if not args.dry_run and not args.restart_only:
        # Kept open for the whole pass; the kernel drops the lock when the process ends.
        held = open(args.root / ".git" / LOCK, "w")
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("another sync or an install is updating the checkouts; this pass is skipped",
                  flush=True)
            return 0

    reports: list[str] = []
    if not args.dry_run:
        try:
            if linked := ensure_root_link(args.root):
                print(linked, flush=True)
        except OSError as exc:  # the pass still syncs; the link is retried next tick
            print(f"root link: {exc}", flush=True)
        for report in heal_link_failures():
            print(report, flush=True)
    synced = False
    found = repos(args.root)
    probe = next((r for r in found
                  if REMOTE in git(r, "remote", check=False).split()), None)
    if args.restart_only:
        pass  # install.sh has just cloned and synced; only the restarts are left
    elif probe is not None and not server_answers(probe):
        line = f"{REMOTE} is not answering — the server is probably asleep; nothing synced"
        print(line, flush=True)
        if not args.dry_run:
            notify.notice("git_sync:_server:asleep", "git sync: remote unreachable", line,
                          grace_s=GRACE_S)
    else:
        synced = True
        for report in clone_missing(args.root, dry_run=args.dry_run):
            print(report, flush=True)
        for repo in found:
            try:
                reports.append(sync(repo, dry_run=args.dry_run))
            except (GitError, subprocess.TimeoutExpired) as exc:
                reports.append(f"{repo.name}: {exc}")
            print(reports[-1], flush=True)

    # After the pulls, and even when the server is asleep: a local commit makes
    # a running unit just as stale as a fast-forward does.
    for report in restart_stale(args.root, dry_run=args.dry_run, from_chat=args.from_chat,
                                force=args.force):
        reports.append(report)
        print(report, flush=True)

    if args.dry_run:
        return 0
    # Keys reported this tick — anything reported before and not reported
    # again this time has resolved, so it is pruned below rather than left to
    # silently keep escalating from whenever it first happened. Every report
    # line starts with the repository or unit it is about.
    active_keys: set[str] = set()
    for report in reports:
        name = report.split(":", 1)[0]
        if ": merged " in report:
            # Handled, nothing to act on, but the owner should know his two
            # boxes had diverged: a one-off, not a condition to escalate.
            try:
                notify.send(f"git sync: {name} merged", report, "low")
            except Exception as exc:  # noqa: BLE001 - a lost notice must not stop the sync
                print(f"{name}: merge notice not sent ({exc})", flush=True)
        if report.startswith("addon news: "):
            try:
                notify.send("HAI OS addons", report.removeprefix("addon news: "))
            except Exception as exc:  # noqa: BLE001 - a lost notice must not stop the sync
                print(f"addon news not sent ({exc})", flush=True)
            continue
        reason = notice_reason(report)
        if reason is None:
            continue
        key = f"git_sync:{name}:{reason}"
        active_keys.add(key)
        if reason == "conflict":
            notify.notice(key, f"git sync: {name} needs you", report, urgency="critical")
        else:
            notify.notice(key, f"git sync: {name} needs a look", report,
                          grace_s=GRACE_S if reason in TRANSIENT else 0.0)
    # Only a full pass has seen every condition, so only it may call the rest resolved.
    if synced:
        notify.clear_resolved(active_keys, prefix="git_sync:")
    return 0


if __name__ == "__main__":
    sys.exit(main())
