#!/usr/bin/env python3
"""Keep this box's checkouts level with the git server.

Syncthing used to carry the `.git` directories between the two boxes, which is
how a ref could arrive before its objects and how an index could be swapped out
from under a running command. Git is the right transport for git; this is what
replaces it. Syncthing keeps the per-box state that has no history.

What it will do, per repository, on the branch that is already checked out:

* fetch from the box's remote (`origin`, see `remote_of`);
* fast-forward the branch to the remote, unless an operation is in progress
  or an incoming commit touches a file with an uncommitted edit here;
* code goes one way, from the server down: a box never pushes a code repository.
  Its own commits reach `main` through a pull request, or a push its person makes
  (a `fix:`); until then the checkout is left as it is and says so, and once the server has everything the
  box committed, the branch moves onto the server's (`held_back`);
* the memoryfield (`PUSHED`) still goes both ways, so the pages agents write reach
  every box: when both sides committed, merge the remote in and push, but only when
  `git merge-tree` shows the merge applies cleanly, and push commits that exist here
  and not there, never forced — unless the checkout says `git config hai.push false`.
  Only its `pages/` leave a box by themselves: a change beside them (a rule, hook or
  skill, which every box runs) waits for a pull request, and the pages go up alone;
* restart each running systemd unit whose code changed after it started
  (`restart_stale`, see machine/sync/README.md), even when the server is asleep.

What it will never do, because an unattended process doing any of it is how
work disappears: resolve a conflict, rebase, reset (save `held_back`'s
`--keep` onto a server that already holds every local change, and HEAD's copy
of a tracked file .gitignore names, which a build rewrites), checkout a
different branch, stash, or force a push. A conflict — an incoming change to a file
edited here, or a merge that would not apply cleanly — is the one case that
needs a person: it is left untouched and notified, a merge at once and an edit after
two hours, since an agent at work commits its own. Every other skip is
routine or clears by itself, and is heard about only if it keeps repeating
(T12, see `machine/notify.py`): a server asleep, a rejected push, a fetch that
failed, a commit not pushed yet or an operation in progress goes through `notify.notice()` with an hour
of grace, then every few hours while it persists, never on every tick. A clean merge of a divergence is one low-urgency notice, so the owner
knows his boxes had diverged.

`EvolveJarvis` is why this only ever touches the current branch: `main` there
tracks the OpenJarvis upstream and the box works on `evolve`. A sync that
assumed `main` would fight the upstream fast-forward described in RULES.md.

Run it from a timer (`machine/sync/pronis-git-sync.timer`) or by hand:

    machine/sync/git_sync.py            # sync every repo it finds
    machine/sync/git_sync.py --dry-run  # say what it would do, change nothing
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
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
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

#: The composition root, then every sidecar checkout inside it. Discovered
#: rather than listed: a tenth repository should be carried the day it is
#: cloned, and a list here would silently not carry it.
ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "machine" / "install"))
import companions  # noqa: E402 — the repo-to-GitHub-name map lives there, once
import migrate_pronis  # noqa: E402
from machine import box_paths, notify  # noqa: E402 — needs ROOT on sys.path first
from machine.addons.addons import manifest_file, switched_off  # noqa: E402 — stdlib only, like this file
from machine.name import NAME  # noqa: E402
from machine.pronis_env import env as pronis_env  # noqa: E402 — stdlib: runs before the engine is pulled
from machine.pronis_env import home as pronis_home  # noqa: E402



def remote_of(repo: Path) -> str | None:
    """The remote this box syncs `repo` with, or None."""
    return pick_remote(git(repo, "remote", check=False).split())


def pick_remote(names: list[str]) -> str | None:
    """`remote_of` for a checkout whose remote names are already known (pronis_cli reads them through its own runner)."""
    return "origin" if "origin" in names else None


def root_link() -> Path:
    """The one stable path every unit and config names, wherever the checkout is."""
    return pronis_home("share") / "root"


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
    """Start again each failed `pronis-*` unit that failed before the root link existed.

    A box that pulled the link and the units naming it in one pass had those units
    restarted by the old code onto a missing path. The unit's `ExecStartPre` or this
    pass made the link since, so the link's own time tells those failures apart from
    one that happened with the link in place, which is left for a person.
    """
    try:
        made = root_link().lstat().st_mtime
    except FileNotFoundError:
        return []
    listed = systemctl("list-units", "--state=failed", "--plain", "--no-legend", "pronis-*")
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
LOCK = "git-sync.lock"
#: The lock's name before the rename: a pass or an install still running the old code holds this one, so both are taken.
OLD_LOCK = "hai-git-sync.lock"
#: Held by whichever pass is restarting units; a second one waits for it (`restart_stale`).
RESTART_LOCK = "restart.lock"


#: The only repositories a box pushes: the shared pages. Code leaves a box by hand (D.185).
PUSHED = ("memoryfield",)
#: Within those, the only folder that leaves a box by itself: rules, hooks and skills beside it run on
#: every box, so they reach the server through a pull request, like code (D.185).
PAGES = "pages/"


def pages_alone(repo: Path, upstream: str, tip: str) -> str:
    """The tree of `upstream` with `tip`'s pages folder in place of its own."""
    folder = PAGES.rstrip("/")
    entries = [line for line in git(repo, "ls-tree", upstream).splitlines() if line.split("\t", 1)[1] != folder]
    if mine := git(repo, "ls-tree", tip, folder):
        entries.append(mine)
    done = subprocess.run(
        ["git", "-C", str(repo), "mktree"], input="".join(f"{e}\n" for e in entries),
        capture_output=True, text=True, timeout=TIMEOUT, check=True,
    )
    return done.stdout.strip()


def pushes(repo: Path) -> bool:
    """False when the checkout opted out of publishing (`git config hai.push false`)."""
    return git(repo, "config", "--bool", "--get", "hai.push", check=False) != "false"


def held_back(repo: Path, rname: str, branch: str, behind: str, ahead: str, dry_run: bool) -> str:
    """A code checkout with commits of its own: never merged into, never pushed. Once the
    server holds everything they changed (the pull request was merged, under other hashes),
    the branch moves onto the server's with `reset --keep`, which refuses to touch an
    uncommitted edit; until then it waits for that pull request."""
    name, upstream = repo.name, f"{rname}/{branch}"
    trial = subprocess.run(
        ["git", "-C", str(repo), "merge-tree", "--write-tree", "--no-messages", branch, upstream],
        capture_output=True, text=True, timeout=TIMEOUT, check=False,
    )
    tree = trial.stdout.split("\n", 1)[0].strip()
    if trial.returncode != 0 or tree != git(repo, "rev-parse", f"{upstream}^{{tree}}"):
        return (f"{name}: {ahead} local commit(s) not on {rname}: push a fix yourself, or open a pull request "
                f"from a branch; {behind} incoming commit(s) wait until they are there")
    if reason := busy(repo):
        return f"{name}: {behind} behind but {reason}, skipped"
    if dry_run:
        return f"{name}: would move onto {upstream}, which holds the {ahead} local commit(s)"
    try:
        git(repo, "reset", "--keep", upstream)
    except GitError as exc:
        return f"{name}: {upstream} holds the local commits, but moving onto it stopped ({exc}) — needs a person, skipped"
    return f"{name}: {ahead} local commit(s) are on {rname} now, moved onto it at {git(repo, 'rev-parse', '--short', 'HEAD')}"


#: Substrings of a `sync()` report line that name a condition the owner must
#: see, mapped to a short, stable slug used in the notice key — never the
#: line itself, which carries a commit count that would mint a fresh key
#: every tick and defeat suppression. Order matters: "behind but" lines match
#: two entries ("behind but the worktree has changes" also contains "behind
#: but"), so the more specific reason markers come first. Anything not
#: matched here (level, fast-forwarded, pushed, no remote, a dry-run
#: "would ...") is routine and never notifies.
NOTICE_MARKERS: tuple[tuple[str, str], ...] = (
    ("behind and uncommitted edits to", "edits"),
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
    ("open a pull request", "pull-request"),
    ("detached HEAD", "detached"),
    (": git clone failed", "addon-not-installed"),
    (": git checkout failed", "addon-not-installed"),
    ("restart failed", "restart-failed"),
    ("dependencies not synced", "deps-failed"),
    ("restart deferred", "held"),
)


#: Conditions that usually clear by themselves within a tick or two — a
#: server asleep, a push racing the other box, a person mid-operation, a commit its
#: session has not pushed yet — are
#: heard only when they outlast this; a conflict is heard at once.
TRANSIENT = {"busy", "fetch-failed", "push-failed", "pull-request", "held"}
GRACE_S = 3600.0
#: An uncommitted edit in the way of an update is mostly an agent at work, and gone once it commits:
#: the notice and the setup card wait this long (owner, 2026-12-15).
EDITS_GRACE_S = 2 * 3600.0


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
    # A rename leaves the old directory name as a symlink to the new: one checkout is one repository,
    # named by its real folder.
    kids = sorted((p.parent for p in root.glob("*/.git")), key=lambda p: (p.is_symlink(), p.name))
    seen: set[Path] = {p.resolve() for p in found}
    found += sorted(p for p in kids if not (p.resolve() in seen or seen.add(p.resolve())))
    return found


#: Checkouts every instance should have beside the composition root, cloned from
#: the same server as pronis when absent. The shared memoryfield (D.52) is the
#: one repository a box gains after it was set up, so without this a second box
#: would need a hand-run clone or a reinstall to ever see it. It also carries the
#: owner's skills (D.56): `~/.claude/skills` links into it, and Syncthing brings
#: those links to a box before any clone would.
CLONED = ("memoryfield",)


def clone_missing(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Clone each `CLONED` repository that has no directory yet; one line per clone.

    Only an absent path is cloned into, so nothing on disk is ever replaced. A
    server without the repository (a collaborator's own git server) is
    a quiet report line, never a notice: pages simply stay on that box.
    """
    remote = remote_of(root)
    url = git(root, "remote", "get-url", remote, check=False) if remote else ""
    server = url.removesuffix("/pronis.git")
    if server == url:
        return []
    reports = []
    for name in CLONED:
        target = root / name
        # A box that skipped the folder move holds it as `hai-<name>`; a second clone would strand its unpushed pages.
        if target.exists() or (root / f"hai-{name}").exists():
            continue
        source = f"{server}/{companions.repo_name(name, server)}.git"
        if dry_run:
            reports.append(f"{name}: would clone {source}")
            continue
        try:
            git(root, "clone", "--quiet", "--origin", remote, source, str(target))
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
    "pronis-gateway": (("engine", "src/"), ("engine", "uv.lock"),
                    ("context", "src/"), ("research", "src/"),
                    ("senses", "src/"), (".", "background/")),
    "pronis-context": (("context", "src/"), ("context", "uv.lock")),
    "pronis-senses": (("senses", "src/"), ("senses", "uv.lock")),
    "pronis-senses-activitywatch": (("senses-sources", "adapters/"), ("senses-sources", "desktop_senses/"),
                    ("senses", "uv.lock")),
    "pronis-senses-dbus-notify": (("senses-sources", "adapters/"), ("senses-sources", "desktop_senses/"),
                    ("senses", "uv.lock")),
    "pronis-senses-watchdog": (("senses-sources", "adapters/"), ("senses-sources", "desktop_senses/"),
                    ("senses", "uv.lock")),
    "pronis-senses-machine": (("senses", "adapters/"), ("senses", "src/")),
    "pronis-surface": (("surface", "src/"), ("surface", "uv.lock"),
                    ("surface", "terminal.tmux.conf"),
                    # The morning and backup addons' handlers, which addons.py unit_inputs leaves to this row.
                    ("surface", "addons/"), (".", "machine/backup/pronis_recovery/")),
    # Only the files the window process loads: window/ also holds its checks
    # (test_git_sync.py walks window.py's imports against this list).
    # snapshot.js too: the page keeps the JS it loaded, and since 0ff80b5 an old
    # copy polls the token-gated data/ without a token, so the board goes stale.
    "pronis-window": tuple(("surface", f"window/{m}.py") for m in (
        "window", "cards", "cinnamon", "hypr", "kde", "kwin", "messages", "music", "name", "pages", "placement",
        "pick_path", "pronis_env", "shared", "tray")) + (("surface", "cockpit/snapshot.js"),),
    # An addon's unit (the voice addon's): the engines it runs are core's checkout, its own unit
    # file is an `addons.py inputs` entry, not a path under machine/boot/units.
    "pronis-wake": (("voice", "src/"), ("voice", "uv.lock")),
    # The server process, not the files it serves: those are read per request.
    "pronis-cockpit": ((".", "machine/boot/cockpit_server.py"),),
    # Their own unit file is always added below; these are the scripts it runs. A
    # restart reloads the model, but a server that never idles would otherwise keep
    # running without the key it now asks (llama-key.sh) until the next reboot.
    "pronis-llama-server": ((".", "machine/boot/llama-key.sh"),),
    "pronis-llama-embed": ((".", "machine/boot/llama-key.sh"), (".", "machine/boot/llama-embed.sh")),
}

#: Extras `uv sync` must keep, restated from install.sh's `extras_for`.
EXTRAS = {"engine": ("--extra", "server", "--extra", "documents", "--extra", "browser"),
          "senses": ("--extra", "bridge")}

#: voice's engines live in their own environment, restated from install.sh's
#: step 3: `uv sync` prunes what the groups it is given do not name (voice
#: README, "Run a live session").
ENVIRONMENTS = {"voice": (".venv-live", ("--group", "live", "--group", "stt"))}

#: The Playwright version whose headless Chromium the engine's browser tools last got,
#: restated from install.sh's step 3. Neither a missing extra nor a new browser build
#: changes a file git_sync watches, so this stamp is what catches a box up.
BROWSER_STAMP = ".venv/.browser"

#: The engine's compiled extension, restated from install.sh's step 3. `uv sync`
#: never rebuilds it, so a change under `rust/` would otherwise leave the old
#: build loaded on every box but the one that compiled it by hand.
RUST_CRATE = "rust/crates/openjarvis-python/Cargo.toml"
#: The `rust/` tree the installed build was compiled from, written after each
#: build. A mismatch is what makes the build stale — not a change since the unit
#: started — so a box that pulled Rust changes before this check existed, or
#: whose last build failed, is still caught up.
RUST_STAMP = ".venv/.rust-build"


def _read_stamp(repo: Path, stamp: str) -> str:
    """A stamp's text; one an install or pass from before the rename wrote (`.venv/.hai-<name>`) counts until the new one exists."""
    new = repo / stamp
    return (new if new.exists() else new.with_name(".hai-" + new.name.lstrip("."))).read_text().strip()

#: In a sidecar's venv: the engine `src/` tree its copy of openjarvis was installed from.
ENGINE_STAMP = ".pronis-engine-src"

#: A process in a unit's cgroup that means a restart would kill work in flight:
#: a coding run the gateway's `code` tool started. The restart waits a tick.
BUSY_PROGRAMS = ("omp", "claude")

#: How long after a guest's last answer context counts as in use (`guest_chatting`).
GUEST_QUIET = timedelta(minutes=5)
GUEST_QUEUE_URL = "http://127.0.0.1:18701/v1/guests/queue"

#: The units an `@jarvis` turn runs through: surface runs it, the engine streams it and
#: context carries its model calls. A restart of any of them cuts the turn off.
JARVIS_UNITS = ("pronis-surface", "pronis-gateway", "pronis-context")
#: A hit seen longer ago than this no longer defers a restart, so a row a crash left `running`
#: cannot hold the units on old code forever.
JARVIS_TURN_MAX = timedelta(minutes=15)
#: The engine's own bound on a `running` agent (`AgentManager._STALE_TICK_SECONDS`, restated): a
#: row not updated for this long is a tick that died, which the next tick takes over.
AGENT_TICK_STALE = timedelta(minutes=10)

#: The run ledgers git_sync reads, under `$XDG_STATE_HOME/pronis` (surface's `runs.SOURCES`,
#: restated: this file imports nothing from a sidecar). A `running` row whose process is still
#: the one it recorded is work in flight.
LEDGERS = {
    "research": "research/runs.jsonl",
    "goal": "coder/goals.jsonl",
    # The messages addon's bridge installs; a state path, so core imports nothing of the addon.
    "bridge": "bridges/runs.jsonl",
    "job": "jobs/runs.jsonl",
    # surface's `runs.TALK_TURNS`: kept for this file alone, not one of `SOURCES`.
    "talk": "talk/turns.jsonl",
}

#: Work inside each unit that a restart would cut off, beyond `unit_busy` and `unit_sounding`,
#: which every unit gets: (probe, reason, *probe arguments). Every unit in `RUNS` is listed, so
#: a new unit needs a decision here (test_git_sync checks both sets are the same).
UNIT_HOLDERS: dict[str, tuple[tuple[str, ...], ...]] = {
    # A research run, a coding goal and a bridge install (the messages addon, a QR or login the owner
    # is in the middle of) run in surface's cgroup; the first two call context between steps.
    # Held only while the run lives in surface's cgroup: a lane started as its own unit outlives it.
    "pronis-surface": (("ledger_running", "a research run is live", "research", "pronis-surface"),
                    ("ledger_running", "a coding goal is running", "goal", "pronis-surface"),
                    ("ledger_running", "a bridge install is running", "bridge", "pronis-surface"),
                    ("talk_turn_running", "a Talk turn is running"),
                    ("jarvis_turn_running", "an @jarvis turn is running"),
                    ("brief_writing", "a Morning page text is being written")),
    "pronis-context": (("model_in_flight", "a model call is in flight"),
                    ("bench_running", "a model bench is running"),
                    ("ledger_running", "a research run is live", "research"),
                    ("ledger_running", "a coding goal is running", "goal"),
                    ("ledger_running", "a scheduled job is running", "job"),
                    ("talk_turn_running", "a Talk turn is running"),
                    ("guest_chatting", "a guest is chatting"),
                    ("jarvis_turn_running", "an @jarvis turn is running")),
    "pronis-gateway": (("agent_ticking", "a managed agent is running"),
                    ("bench_running", "a model bench is running"),
                    ("talk_turn_running", "a Talk turn is running"),
                    ("jarvis_turn_running", "an @jarvis turn is running")),
    # A question being recorded is lost, and asked again: nothing to hold for.
    "pronis-wake": (),
    # Playback is `unit_sounding`; nothing else in the window outlasts a click.
    "pronis-window": (),
    # The sense queue is durable and re-delivers; the adapters only poll.
    "pronis-senses": (),
    "pronis-senses-activitywatch": (),
    "pronis-senses-dbus-notify": (),
    "pronis-senses-watchdog": (),
    "pronis-senses-machine": (),
    # A static file server.
    "pronis-cockpit": (),
    # Their callers come through context, which holds for every call in flight.
    "pronis-llama-server": (),
    "pronis-llama-embed": (),
}


def systemctl(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["systemctl", "--user", *args],
                              capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        # A unit slow to stop must not abort the pass: the rest of its restarts still run.
        return subprocess.CompletedProcess(args, 1, "", f"systemctl timed out after {TIMEOUT} s")


#: A model bench (`machine/scripts/tiiny_night.sh`, a split's launcher) runs in a transient
#: user unit named this way. Its lane calls context between steps and its omp tools go
#: through the gateway's gate, so restarting either voids the cell (split4, 2026-11-13).
#: The prefix is reserved for benches: a long-lived helper named tiiny-* holds every restart.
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
                              capture_output=True, text=True, timeout=TIMEOUT, check=False)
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
    """context's owner-only `/v1/guests/queue`: each model lane (`card`, `boxes`) and the
    cloud calls in flight; empty when it cannot be read (context down, no surface token)."""
    token_dir = Path(pronis_env("PRONIS_TOKEN_DIR", str(pronis_home("config") / "tokens"))).expanduser()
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
    """Whether a model call that is not a guest's is in flight through context: one of the
    owner's (a chat, a coding or research step), a scheduled job's, or one to the cloud. A
    restart answers it with a 500."""
    queue = model_queue()
    return bool(queue.get("cloud_in_flight")) or any(
        lane.get("owner_requests") or lane.get("background") for lane in model_lanes(queue))


def _state_home() -> Path:
    """The state folder under `$XDG_STATE_HOME`."""
    return Path(os.environ.get("XDG_STATE_HOME") or "~/.local/state").expanduser() / "pronis"


def _ledger(lane: str) -> dict[str, dict]:
    """The newest row of each run in `lane`'s ledger (`LEDGERS`), by the run's id."""
    last: dict[str, dict] = {}
    try:
        for line in (_state_home() / LEDGERS[lane]).read_text(encoding="utf-8").splitlines():
            with contextlib.suppress(ValueError):
                row = json.loads(line)
                if isinstance(row, dict):
                    last[str(row.get("id"))] = row
    except OSError:
        return {}
    return last


def _row_live(row: dict) -> bool:
    """Whether a ledger row's run is in flight: it says `running` and its pid still runs the argv
    it recorded. A row without an argv predates the field and holds nothing, so a pid reused since
    cannot hold a unit forever. A recorded `<question>` stands for a guest's question research
    kept out of the record."""
    pid, argv = row.get("pid"), row.get("argv")
    if row.get("status") != "running" or type(pid) is not int or not isinstance(argv, list):
        return False
    try:
        live = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")[:-1]
    except OSError:
        return False
    return len(live) == len(argv) and all(want in (got, "<question>") for want, got in zip(argv, live))


def ledger_running(lane: str, unit: str = "") -> bool:
    """Whether `lane`'s ledger has a run in flight; with `unit`, only a run inside that unit's
    cgroup counts, since a restart of the unit cannot cut off one outside it."""
    return any(_row_live(row) and (not unit or str(row["pid"]) in unit_pids(unit)) for row in _ledger(lane).values())


def _package_folders(run: Path) -> list[Path]:
    """The package environments installed under a coding run: a conda or micromamba prefix (an
    install cut off midway has its package records and no `history` yet) or a Python venv. Never a
    checkout's own root, and never through a link, which could lead to the owner's own."""
    found = []
    for at, folders, files in os.walk(run):
        if ".git" in files or ".git" in folders:
            continue
        with contextlib.suppress(OSError):
            if "pyvenv.cfg" in files or ("conda-meta" in folders and any(
                    name == "history" or name.endswith(".json") for name in os.listdir(Path(at, "conda-meta")))):
                found.append(Path(at))
                folders.clear()
    return found


def coder_leftovers(dry_run: bool = False) -> list[str]:
    """Remove the packages that coding runs cut off midway (a restart, memory, power) had installed.

    A run that ends removes its own worktree; a killed one kept 1.3 to 1.8 GB for good, 12.1 GB
    over eight runs (2026-12-15). Only the installed packages go, which a new run downloads again:
    the worktree can hold the only copy of uncommitted work, so it stays, as do the sessions. A run
    with no row yet may be starting, so it is left alone."""
    reports = []
    for run, row in _ledger("goal").items():
        folder = _state_home() / "coder" / "runs" / run
        if Path(run).name != run or not folder.is_dir() or _row_live(row):
            continue
        gone = _package_folders(folder)
        if not dry_run:
            for path in gone:
                shutil.rmtree(path, ignore_errors=True)
            gone = [path for path in gone if not path.exists()]
        if gone:
            names = ", ".join(str(path.relative_to(folder)) for path in gone)
            reports.append(f"coding run {run}: {'would remove' if dry_run else 'removed'} {len(gone)} package "
                           f"folders it left when it was cut off ({names}); its work is kept in {folder}")
    return reports


def guest_chatting() -> bool:
    """Whether a guest is chatting through context's door: a chat queued or running on any
    model (the owner-only `/v1/guests/queue`), or a `guest_usage` row under `GUEST_QUIET` old
    (read-only; a chat that just ended, or one on a path the queue does not show). A queue that
    cannot be read (context down) does not count: the unit is not serving anyone then."""
    if any(lane.get("running") or lane.get("waiting") for lane in model_lanes(model_queue())):
        return True
    path = Path(pronis_env("PRONIS_CONTEXT_DB",
                               str(pronis_home("share") / "context/transcripts.sqlite3"))).expanduser()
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
    """Whether an `@jarvis` hit is waiting or running: a `new` or `running` row of surface's
    `hits.db` (read-only) seen under `JARVIS_TURN_MAX` ago. No store, or one that cannot be read,
    is no turn."""
    path = _state_home() / "jarvis" / "hits.db"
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
    """Whether a Morning page text is being written in surface: one of its
    `pronis/brief/.<part>.generating` files is locked (`brief._generating`). A chat reading
    keeps nothing until it ends, so a restart mid-way started it over (2026-11-16)."""
    for path in (_state_home() / "brief").glob(".*.generating"):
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
    surface, streams from the engine and calls context between tool runs."""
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


def _user_units() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd/user"


def unit_aliases(unit: Path) -> list[str]:
    """Names from the `Alias=` lines of a unit file: a symlink install never runs `systemctl enable`,
    which would create them, so both installers link them (boot/install.sh does the same)."""
    names: list[str] = []
    for line in unit.read_text().splitlines():
        if line.startswith("Alias="):
            names += line.removeprefix("Alias=").split()
    return names


def _enable_new_unit(root: Path, name: str) -> bool:
    """Link one unit a pull brought and enable it; boot/install.sh is not run by a sync."""
    unit, dest = (root / "machine/boot/units" / name).resolve(), _user_units()
    if not unit.is_file():
        return False
    dest.mkdir(parents=True, exist_ok=True)
    (dest / unit.name).unlink(missing_ok=True)
    (dest / unit.name).symlink_to(unit)
    for alias in unit_aliases(unit):
        # Relative, as boot/install.sh writes it: only that makes systemd load one unit, not two.
        (dest / alias).unlink(missing_ok=True)
        (dest / alias).symlink_to(unit.name)
    systemctl("daemon-reload")
    return systemctl("enable", "--now", unit.name).returncode == 0


def addon_sync(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Run each enabled addon's `[sync] script` (`addons.py sync-scripts`) after the pull: what an addon
    needs kept in line with its code (a venv, a config, a unit restart) is its own, core knows only
    that the script exists. A script prints one report line per change; a failing or hung one is one
    line and never stops the tick."""
    script = root / "machine/addons/addons.py"
    if not script.is_file() or unit_started("pronis.target") is None:
        return []
    try:
        done = subprocess.run([sys.executable, str(script), "sync-scripts"], capture_output=True, text=True, timeout=TIMEOUT)
        scripts = done.stdout.splitlines() if done.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        return []
    reports: list[str] = []
    for path in scripts:
        cmd = [sys.executable, path, "--root", str(root), *(["--dry-run"] if dry_run else [])]
        try:
            ran = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.SubprocessError) as exc:
            reports.append(f"addon sync {Path(path).name}: {str(exc)[:200]}")
            continue
        reports += [line for line in ran.stdout.splitlines() if line.strip()]
        if ran.returncode:
            tail = (ran.stderr or ran.stdout).strip().splitlines()
            reports.append(f"addon sync {Path(path).name}: exit {ran.returncode}" + (f" ({tail[-1][:200]})" if tail else ""))
    return reports


def addons_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Bring the enabled addons in line with what the pull brought, before any unit restarts: clone a
    missing one and rewrite addons.env and the target drop-in (`addons.py sync`). The gateway's core
    PYTHONPATH lives in its unit, so a pull that changes it would otherwise restart the gateway onto
    a stale addons.env, or none, and drop every addon's plugin."""
    script = root / "machine/addons/addons.py"
    if dry_run or not script.is_file() or unit_started("pronis.target") is None:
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


#: A companion app the heal tried is not tried again for this long, whether it worked or not.
HEAL_RETRY_S = 3600.0
#: The transient unit the heal worker runs in: git-sync's own is a oneshot and its cgroup is cleared when
#: the tick ends, so a download that outlives the tick needs a unit of its own (and the name is the guard
#: against a second one).
HEAL_UNIT = "pronis-companions-heal"
#: Longest one app may take (voice is 1.7 GB).
HEAL_APP_TIMEOUT_S = 3600


def _state_dir() -> Path:
    return _state_home()


def companions_lock_path() -> Path:
    """companions.sh's lock (`PRONIS_COMPANIONS_LOCK`, else `companions.lock` in the state dir): held by a
    heal worker, by the gateway's Marketplace run and by every hand-run companions.sh while it works."""
    return Path(pronis_env("PRONIS_COMPANIONS_LOCK") or _state_dir() / "companions.lock")


def heal_state_path() -> Path:
    return _state_dir() / "companions-heal.json"


def _try_lock():
    """The companions lock held (the caller closes it), or None when someone else holds it."""
    path = companions_lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def _heal_state() -> dict:
    """`{app id: {at, ok, what, reason, reported}}`; a missing file is empty, a corrupt one raises ValueError."""
    try:
        state = json.loads(heal_state_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"{heal_state_path()} is unreadable ({exc})") from exc
    if not isinstance(state, dict):
        raise ValueError(f"{heal_state_path()} is not a table")
    return state


def _heal_write(state: dict) -> None:
    path = heal_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def _companion_rows(root: Path) -> list[dict]:
    done = subprocess.run([sys.executable, str(root / "machine/install/companions.py"), "read"],
                          capture_output=True, text=True, timeout=TIMEOUT)
    if done.returncode:
        raise ValueError((done.stderr or done.stdout).strip().splitlines()[-1:] or f"exit {done.returncode}")
    return json.loads(done.stdout)["companions"]


def _needs_heal(row: dict) -> bool:
    """A ticked app that is missing, or any installed one older than its pin; never one that needs sudo."""
    return not row["needs_sudo"] and ((row["chosen"] and not row["installed"]) or row["outdated"])


def _spawn_heal(root: Path, ids: list[str]) -> None:
    """Start the worker in a transient user unit, so it survives this tick."""
    env = [f"--setenv={k}={os.environ[k]}" for k in ("XDG_STATE_HOME", "PRONIS_COMPANIONS_LOCK", "PRONIS_GIT_BASE") if k in os.environ]
    done = subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={HEAL_UNIT}", *env, "--",
                           sys.executable, str(root / "machine/sync/git_sync.py"), "--root", str(root),
                           "--heal-companions", *ids], capture_output=True, text=True, timeout=TIMEOUT)
    if done.returncode:
        raise OSError((done.stderr or done.stdout).strip() or f"systemd-run exit {done.returncode}")


def companions_heal(root: Path = ROOT, dry_run: bool = False, now: float | None = None, spawn=None) -> list[str]:
    """Every ticked companion that is missing is installed and every installed one older than its pin is
    updated, in the background (D.158): this only decides and starts `heal_worker` in its own unit, so the
    tick never waits on a download. Never while the companions lock is held (a Marketplace run, a hand run
    or an earlier heal): that tick is skipped and says so. An app that needs sudo is never attempted; one
    tried less than an hour ago is not tried again, whatever came of it. Reports last tick's outcomes."""
    script = root / "machine/install/companions.py"
    if dry_run or not script.is_file() or unit_started("pronis.target") is None:
        return []
    try:
        wanted = [r["id"] for r in _companion_rows(root) if _needs_heal(r)]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        return [f"companions: heal skipped, the catalogue was not readable ({str(exc)[:200]})"]
    lock = _try_lock()
    if lock is None:
        return ["companions: heal deferred, an install is running"] if wanted else []
    try:
        try:
            state = _heal_state()
        except ValueError as exc:
            return [f"companions: heal stopped, {exc}; fix or remove it"]
        now = time.time() if now is None else now
        reports = []
        for app, row in sorted(state.items()):
            if row.get("reported"):
                continue
            row["reported"] = True
            reports.append(f"companions: {row.get('what', 'installed')} {app}" if row.get("ok")
                           else f"companions: {app} {row.get('what', 'install')} failed, {row.get('reason', 'unknown')}; next try in an hour")
        todo = [a for a in wanted if now - state.get(a, {}).get("at", 0) >= HEAL_RETRY_S]
        if reports:
            _heal_write(state)
    finally:
        lock.close()
    if todo:
        try:
            (spawn or _spawn_heal)(root, todo)
            reports.append(f"companions: healing {', '.join(todo)} in the background")
        except (OSError, subprocess.SubprocessError) as exc:
            reports.append(f"companions: could not start the heal ({str(exc)[:200]})")
    return reports


def heal_worker(root: Path, ids: list[str], now=time.time) -> int:
    """The detached half of `companions_heal`: `companions.sh --update --only ID` for each app, one after
    another, holding the companions lock throughout (companions.sh is told, so it does not wait on it). Each
    app is stamped before it runs, so a crash or a failure waits out the hour like any other."""
    lock = _try_lock()
    if lock is None:
        print("companions heal: an install is running; nothing started", flush=True)
        return 0
    env = {**os.environ, "PRONIS_COMPANIONS_LOCK_HELD": "1", "PRONIS_PYTHON": sys.executable,
           "PATH": f"{Path.home() / '.local/bin'}:{os.environ.get('PATH', '')}"}
    try:
        had = {r["id"]: r["installed"] for r in _companion_rows(root)}
        for app in ids:
            what = "updated" if had.get(app) else "installed"
            state = _heal_state()
            state[app] = {"at": now(), "ok": False, "what": what, "reason": "interrupted", "reported": False}
            _heal_write(state)
            reason = _heal_one(root, app, env)
            state = _heal_state()
            state[app] = {"at": state[app]["at"], "ok": reason is None, "what": what, "reason": reason, "reported": False}
            _heal_write(state)
    finally:
        lock.close()
    return 0


def _heal_one(root: Path, app: str, env: dict) -> str | None:
    """Run companions.sh for one app; why it did not end up current, or None when it did."""
    cmd = ["bash", str(root / "machine/install/companions.sh"), "--update", "--only", app]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=HEAL_APP_TIMEOUT_S, env=env,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return f"timed out after {HEAL_APP_TIMEOUT_S // 60} minutes"
    except OSError as exc:
        return str(exc)[:200]
    prefixes = (f"companions: FAIL — {app}: ", f"hai-companions: FAIL — {app}: ")  # companions.sh before the rename wrote the second
    said = next((line[len(p):] for line in reversed(done.stderr.splitlines()) for p in prefixes if line.startswith(p)), None)
    if done.returncode:
        return (said or f"companions.sh exited {done.returncode}")[:300]
    try:
        row = next(r for r in _companion_rows(root) if r["id"] == app)
    except (StopIteration, OSError, ValueError, subprocess.SubprocessError):
        return "could not check it afterwards"
    return "still not current after the install (see companions.sh)" if _needs_heal(row) else None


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


def env_files(root: Path, unit: str) -> list[str]:
    """The `EnvironmentFile=` paths of the unit's tracked file, `%h` expanded. systemd reads them
    only at start, so an edit after it (a `PRONIS_EDITOR` line) leaves the unit on the old values."""
    try:
        text = (root / "machine/boot/units" / f"{unit}.service").read_text()
    except FileNotFoundError:
        return []
    return [line.split("=", 1)[1].lstrip("-").replace("%h", str(Path.home()))
            for line in text.splitlines() if line.startswith("EnvironmentFile=")]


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
    if dry_run or unit_started("pronis.target") is None:
        return []
    reports = []
    canonical, live = root / "machine/sync/pronis.stignore", root / ".stignore"
    wanted = box_paths.stignore(root).encode() if canonical.is_file() else b""  # names the shared folder this box has
    if canonical.is_file() and live.is_file() and live.read_bytes() != wanted:
        tmp = live.with_name(".stignore.tmp")
        tmp.write_bytes(wanted)
        tmp.replace(live)
        reports.append("syncthing: installed machine/sync/pronis.stignore")
    # Once linked it is pronis.target's to start; a box without aw-sync is not asked again.
    for unit, why in (("pronis-aw-sync", "ActivityWatch shared between boxes"),
                      ("pronis-senses-machine", "the box's vitals reach the senses")):
        if not (_user_units() / f"{unit}.service").is_symlink() and _enable_new_unit(root, f"{unit}.service"):
            reports.append(f"{unit}: enabled — {why}")
    return reports


def config_private(dry_run: bool = False, folder: Path | None = None) -> list[str]:
    """Lock `~/.config/pronis` to its owner; one line when it changed anything.

    It holds the owner's settings and tokens; its writers use the default umask.
    install.sh locks a new box, this one installed before. Not part of
    `restart_stale`, which tests run against the home.
    """
    folder = folder or pronis_home("config")
    try:
        mode = folder.stat().st_mode & 0o777
    except OSError:
        return []
    if not mode & 0o077:
        return []
    if not dry_run:
        folder.chmod(0o700)
    return [f"config: {folder} locked to its owner (was {mode:o})"]


def restart_stale(root: Path = ROOT, dry_run: bool = False, from_chat: bool = False,
                  force: bool = False) -> list[str]:
    """Restart the stale units (`_restart_units`), then the enabled addons' own sync scripts (`addon_sync`)
    and the pieces shared between boxes (`shared_stale`).

    Two at once (a tick, the cockpit's restart button, install.sh) would each `uv sync` the same
    venv, and the loser leaves its unit "on its old code": the second waits, then finds less stale."""
    if dry_run:
        return _restart_all(root, dry_run, from_chat, force)
    _state_dir().mkdir(parents=True, exist_ok=True)
    with open(_state_dir() / RESTART_LOCK, "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        return _restart_all(root, dry_run, from_chat, force)


def _restart_all(root: Path, dry_run: bool, from_chat: bool, force: bool) -> list[str]:
    return (addons_stale(root, dry_run) + companions_heal(root, dry_run) + scripts_stale(root, dry_run)
            + engine_copies_stale(root, dry_run) + _restart_units(root, dry_run, from_chat, force)
            + addon_sync(root, dry_run)
            + shared_stale(root, dry_run) + browser_stale(root, dry_run) + personas_stale(root, dry_run)
            + script_pages_stale(root, dry_run) + web_site_stale(root, dry_run))


def web_site_stale(root: Path = ROOT, dry_run: bool = False, folder: Path | None = None) -> list[str]:
    """Rebuild the browser site (D.209) once the frontend changed; one line when it rebuilt.

    Only on a box whose site is on (`web.env`, written by machine/install/web.sh). The build is
    build-webui.sh, the same step install.sh runs, with the same settings; Caddy serves the new
    files at once, so nothing restarts. A failed build keeps the old site and is retried next tick.
    """
    env = (folder or pronis_home("config")) / "web.env"
    try:
        lines = env.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    values = dict(line.split("=", 1) for line in lines if "=" in line)
    domain, site = values.get("WEB_DOMAIN", ""), values.get("WEB_SITE", "")
    if not domain or not site:
        return []
    if dry_run:
        return [f"web: would rebuild the browser site for {domain} if the frontend changed"]
    build = [str(root / "machine/boot/build-webui.sh"), site, "VITE_REMOTE_AGENT=1", f"VITE_API_URL=https://{domain}/agent"]
    try:
        done = subprocess.run(["sh", *build], capture_output=True, text=True, timeout=900,
                              env={**os.environ, "PRONIS_PUBLIC_BUILD": "1"})
    except subprocess.TimeoutExpired:
        return ["web: the browser site's build ran past 15 minutes, retried next tick"]
    said = done.stdout.strip().splitlines()[-1:] or [""]
    if done.returncode != 0:
        return [f"web: the browser site did not rebuild ({said[0]}), retried next tick"]
    return ["web: the browser site rebuilt"] if said[0] == "web UI built" else []


def personas_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Recompose the engine's personas when a pull changed what they are made from; one line.

    Only install.sh and a cockpit SOUL save ran compose.py, so another box kept
    the previous constitution after a pull changed SOUL.shared.md (the product
    rename, 2026-11-27). The engine reads the files on each turn: no restart.
    """
    alignment = root / "machine/alignment"
    target = Path.home() / ".openjarvis/personas/owner/SOUL.md"  # compose.PERSONAS
    # A box install.sh never composed on is not this step's to start.
    if dry_run or not target.is_file():
        return []
    inputs = [alignment / "compose.py", *(alignment / "proposals").glob("*.md")]
    if not _newer([str(p) for p in inputs], target.stat().st_mtime):
        return []
    try:
        done = subprocess.run([sys.executable, str(alignment / "compose.py")],
                              capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return ["personas: compose timed out, retried next tick"]
    if done.returncode:
        tail = (done.stderr or done.stdout).strip().splitlines()
        return ["personas: compose failed, retried next tick" + (f" ({tail[-1][:200]})" if tail else "")]
    return ["personas: recomposed from machine/alignment"]


SCRIPT_PAGES_MARKER = "script-pages-seeded"
SCRIPT_SEED_UNIT = "pronis-script-pages-seed"
EMBEDDER_HEALTH = "http://127.0.0.1:18706/health"


def _scanned_scripts(root: Path) -> list[str]:
    """What `pronis-memory seed` writes the script pages from (context's `code_seed.discover_repo_scripts`):
    the scripts and the seed's own code, so a box whose context arrives after this file seeds again. Files
    only, sorted: a folder's mtime moves with every file written in it (the jobs' status file in
    `background/`), and the marker holds this list, so a deleted or added script shows as a changed list."""
    folders = [root / "machine/scripts", root / "machine/evals", root / "background"]
    try:
        folders += [p / "scripts" for p in sorted(root.iterdir()) if p.is_dir() and not p.name.startswith(".")]
    except OSError:
        return []
    found = [str(root / "context/src/context/memory/code_seed.py")]
    for folder in folders:
        try:
            found += [str(p) for p in folder.iterdir() if p.suffix in (".py", ".sh") and p.is_file()]
        except OSError:
            continue
    return sorted(set(found))


def _embedder_up() -> bool:
    try:
        with urllib.request.urlopen(EMBEDDER_HEALTH, timeout=3):
            return True
    except OSError:
        return False


def _spawn_script_seed(command: list[str], env: dict[str, str]) -> None:
    """Start the seed in a transient user unit: systemd kills what is left in this tick's own unit
    when the tick ends, so a detached child would die with it. The fixed name refuses a second one."""
    done = subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={SCRIPT_SEED_UNIT}",
                           "-p", "RuntimeMaxSec=1800", *[f"--setenv={k}={v}" for k, v in env.items()], "--", *command],
                          capture_output=True, text=True, timeout=TIMEOUT)
    if done.returncode:
        raise OSError((done.stderr or done.stdout).strip() or f"systemd-run exit {done.returncode}")


def script_pages_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Write the memoryfield's script pages again when a pull changed a script they describe; one line.

    The pages come from each script's own docstring, so a pull that edits one leaves its page
    stale until something seeds. In its own unit: the pass never waits on the embedder. The
    marker moves only when the seed succeeded, so a failure is tried again next tick. A box
    with no marker was never seeded here.
    """
    state = pronis_home("state") / "memory"
    marker = state / SCRIPT_PAGES_MARKER
    scanned = _scanned_scripts(root)
    listing = "\n".join(scanned) + "\n"
    try:
        if marker.read_text() == listing and not _newer(scanned, marker.stat().st_mtime):
            return []
    except OSError:
        pass
    cli = pronis_env("PRONIS_MEMORY_CLI") or str(root / "context" / ".venv" / "bin" / "pronis-memory")
    if not os.access(cli, os.X_OK):
        return []
    if dry_run:
        return ["memoryfield: would write the script pages again"]
    if not _embedder_up():
        return ["memoryfield: script pages pending, the embedder is not up (retried next tick)"]
    state.mkdir(parents=True, exist_ok=True)
    started = state / (SCRIPT_PAGES_MARKER + ".started")
    field = pronis_env("PRONIS_MEMORYFIELD_ROOT") or str(box_paths.shared(root, "memoryfield"))
    # The marker takes the time the seed began, so a script saved while it ran is seeded next tick,
    # and the list it seeded, so a script deleted or added since is seeded too. Written inside the
    # unit: a tick refused because a seed still runs must not stamp that seed with its own list.
    command = ["sh", "-c", 'printf %s "$4" > "$1" && "$2" seed && mv "$1" "$3"', "sh", str(started), cli,
               str(marker), listing]
    try:
        _spawn_script_seed(command, {"PRONIS_MEMORYFIELD_ROOT": field})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"memoryfield: the script pages seed did not start ({exc}), retried next tick"]
    return [f"memoryfield: script pages being written again (journalctl --user -u {SCRIPT_SEED_UNIT})"]


def browser_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Give the engine's browser tools their Playwright and headless Chromium; one line.

    No restart: the tools import Playwright on each call. A failed download leaves
    them erroring and is tried again next tick.
    """
    engine = root / "engine"
    if not _browser_stale(engine):
        return []
    if dry_run:
        return ["engine: would install the browser tools' Playwright and Chromium"]
    if _browser_version(engine) is None and not _uv_sync(engine, EXTRAS["engine"]):
        return ["engine: the browser tools' Playwright did not install, retried next tick"]
    if not _browser_install(engine):
        return ["engine: the browser tools' Chromium did not download, retried next tick"]
    return ["engine: the browser tools' Playwright and Chromium installed"]


def engine_copies_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Reinstall openjarvis in each sidecar that copies it from ../engine once the engine's src/ moved; one line each.

    A uv path source is copied into the venv, and `uv sync` keeps it while its version stays put, so a
    sidecar whose own uv.lock never moved kept the engine it first got: texting's bridges-update died
    importing coder for 16 hours (2026-12-11). A unit running from that sidecar's venv (a RUNS row naming
    its uv.lock) is restarted; one a holder keeps busy defers the whole sidecar to the next tick, so no
    process runs beside a new copy. The gateway only imports research's src/ from the engine's venv,
    so it is `_restart_units`' to restart, after the engine's own sync and build.
    """
    tree = _git_tree(root / "engine", "src")
    if tree is None:
        return []
    reports = []
    for repo in sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink()):
        try:
            project = tomllib.loads((repo / "pyproject.toml").read_text())
        except (OSError, tomllib.TOMLDecodeError):
            continue
        source = project.get("tool", {}).get("uv", {}).get("sources", {}).get("openjarvis")
        if not isinstance(source, dict) or source.get("path") != "../engine":
            continue
        environment, groups = ENVIRONMENTS.get(repo.name, (None, EXTRAS.get(repo.name, ())))
        # An extra install.sh never asks for is one a sync leaves as it is, so a copy behind it was put by hand.
        optional = project.get("project", {}).get("optional-dependencies", {})
        needs = [*project.get("project", {}).get("dependencies", []),
                 *(d for e in groups[1::2] for d in optional.get(e, []))]
        if not any(re.match(r"openjarvis\b", d) for d in needs):
            continue
        venv = repo / (environment or ".venv")
        if not any(venv.glob("lib/python*/site-packages/openjarvis-*.dist-info")):
            continue  # not installed on this box (an extra), or never set up: install.sh's step
        try:
            if (venv / ENGINE_STAMP).read_text().strip() == tree:
                continue
        except OSError:
            pass
        if dry_run:
            reports.append(f"{repo.name}: would reinstall the engine it copies")
            continue
        units = [u for u, pairs in RUNS.items() if (repo.name, "uv.lock") in pairs and unit_started(u) is not None]
        held = [f"{u}: {'; '.join(h)}" for u in units if (h := holders(u))]
        if held:
            reports.append(f"{repo.name}: engine copy left as it is, retried next tick — {'; '.join(held)}")
            continue
        if not _uv_sync(repo, groups, environment, reinstall="openjarvis"):
            reports.append(f"{repo.name}: the engine it copies did not reinstall, retried next tick")
            continue
        (venv / ENGINE_STAMP).write_text(tree + "\n")
        for unit in units:
            systemctl("try-restart", f"{unit}.service")
        reports.append(f"{repo.name}: reinstalled the engine it copies")
    return reports


def scripts_stale(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """Put back the console scripts a unit's checkout declares and its venv lacks; one line each.

    An exact `uv sync` of a renamed package (install.sh before 59300991) deleted the old-name
    scripts the units exec, so they crash-looped; the inexact sync a pull runs never writes them
    back, and the cockpit that would say "run setup" is one of those units. A unit that gave up
    meanwhile is started again; one still retrying picks the script up on its own.
    """
    reports = []
    for name in dict.fromkeys(n for pairs in RUNS.values() for n, _ in pairs if n != "."):
        environment, groups = ENVIRONMENTS.get(name, (None, EXTRAS.get(name, ())))
        bin_dir = root / name / (environment or ".venv") / "bin"
        try:
            project = tomllib.loads((root / name / "pyproject.toml").read_text())["project"]
        except (OSError, KeyError):
            continue
        if not bin_dir.is_dir():  # never installed here: install.sh's step, not a heal
            continue
        missing = sorted(s for s in project.get("scripts", {}) if not (bin_dir / s).exists())
        if not missing:
            continue
        if dry_run:
            reports.append(f"{name}: would put back {', '.join(missing)}")
            continue
        if not _uv_sync(root / name, groups, environment, reinstall=project["name"]):
            reports.append(f"{name}: {', '.join(missing)} missing, reinstall failed, retried next tick")
            continue
        for unit, pairs in RUNS.items():
            if any(n == name for n, _ in pairs) and systemctl("is-failed", "--quiet", f"{unit}.service").returncode == 0:
                systemctl("reset-failed", f"{unit}.service")
                systemctl("start", f"{unit}.service")
        reports.append(f"{name}: put back {', '.join(missing)}")
    return reports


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
        if unit == "pronis-gateway" and _rust_stale(root / "engine"):
            by_repo.setdefault("engine", []).append("rust/ (build out of date)")
        if newer := _newer(inputs.get(unit, []), started):
            by_repo["addons"] = newer
        if settings := _newer([p for p in env_files(root, unit) if p not in inputs.get(unit, [])], started):
            by_repo[", ".join(settings)] = settings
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


def _uv_sync(repo: Path, extras: tuple[str, ...], environment: str | None = None,
             reinstall: str | None = None) -> bool:
    uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": environment} if environment else None
    again = ("--reinstall-package", reinstall) if reinstall else ()
    try:
        done = subprocess.run([uv, "sync", "--locked", "--inexact", "--quiet", *extras, *again],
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
        return _read_stamp(repo, BROWSER_STAMP) != _browser_version(repo)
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


def _git_tree(repo: Path, path: str) -> str | None:
    """The checked-out tree of `path` in `repo`, None when there is none to read."""
    if not (repo / ".git").exists():
        return None
    try:
        return git(repo, "rev-parse", f"HEAD:{path}").strip() or None
    except (GitError, subprocess.TimeoutExpired):
        return None


def _rust_tree(repo: Path) -> str | None:
    return _git_tree(repo, "rust")


def _rust_stale(repo: Path) -> bool:
    """Whether the engine's compiled extension predates its checked-out `rust/`."""
    if not (repo / ".venv").is_dir() or (tree := _rust_tree(repo)) is None:
        return False
    try:
        return _read_stamp(repo, RUST_STAMP) != tree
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


def overlapping_edits(repo: Path, branch: str, upstream: str) -> set[str]:
    """Uncommitted edits to files an incoming commit also changes. Only these can block the pull;
    anywhere else git carries an edit across untouched."""
    base = git(repo, "merge-base", branch, upstream)
    return changed(repo) & changed(repo, base, upstream)


def build_output(repo: Path, paths: set[str]) -> set[str]:
    """The tracked `paths` the repo's .gitignore names: build output committed by mistake, which
    every build rewrites (the engine's frontend/tsconfig.tsbuildinfo held a box back, 2026-12-14)."""
    if not paths:
        return set()
    return set(git(repo, "check-ignore", "--no-index", "--", *sorted(paths), check=False).splitlines())


def clashing_edits(repo: Path, branch: str, upstream: str) -> list[str]:
    """The overlapping edits a person must settle: build output is not one, since sync() puts
    HEAD's copy back before pulling. The setup card reads the same answer (setup_state.py)."""
    edits = overlapping_edits(repo, branch, upstream)
    return sorted(edits - build_output(repo, edits))


def last_edited(repo: Path, paths: list[str]) -> str:
    """" (last edited 15 Dec 18:43)" for the newest of `paths`, which tells an edit being made from one
    left behind; "" when every one was deleted."""
    times = []
    for path in paths:
        with contextlib.suppress(OSError):
            times.append((repo / path).lstat().st_mtime)
    return f" (last edited {datetime.fromtimestamp(max(times)):%-d %b %H:%M})" if times else ""


def edits_overdue(name: str) -> bool:
    """Whether the sync has met uncommitted edits in `name`'s way for EDITS_GRACE_S: the clock its notice runs on."""
    since = notify.first_seen(f"git_sync:{name}:edits")
    return since is not None and time.time() - since >= EDITS_GRACE_S


def track(repo: Path, remote: str, branch: str) -> None:
    """Give the branch its upstream when it has none: a plain `git push` refuses without one and
    `git status` shows no ahead/behind."""
    if not git(repo, "config", f"branch.{branch}.merge", check=False):
        git(repo, "branch", "--set-upstream-to", f"{remote}/{branch}", branch, check=False)


#: This box's own sync settings (`auto_update = true` takes code updates on every pass).
SETTINGS = Path("~/.config/pronis/sync.toml")


def auto_update() -> bool:
    """Whether this box takes code updates without being asked; read on every call, false when unset
    or unreadable: an update waits for Run setup unless the person ticked "Update automatically"."""
    try:
        return tomllib.loads(SETTINGS.expanduser().read_text()).get("auto_update") is True
    except (OSError, tomllib.TOMLDecodeError):
        return False


def set_auto_update(on: bool) -> None:
    """The setup card's "Update automatically" tick: this box's one sync setting, written whole
    and renamed into place, so a pass reading it never sees half a file."""
    path = SETTINGS.expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"auto_update = {'true' if on else 'false'}\n")
    tmp.replace(path)


#: Where install.sh records the root commit it last finished on (`setup_changed`).
SETUP_HEAD = Path("~/.local/state/pronis/setup-head")
#: What install.sh runs, as pathspecs: a root commit touching these changed setup. Its tests and notes do not,
#: nor the tools beside it that the cockpit runs live (the setup card's reader, the model panel's writer).
SETUP_PATHS = ("machine/install/", "machine/boot/install.sh",
               ":(exclude,glob)**/test_*", ":(exclude,glob)**/*.md",
               ":(exclude)machine/install/setup_state.py", ":(exclude)machine/install/capabilities.py")


def setup_changed(root: Path = ROOT, paths: tuple[str, ...] = SETUP_PATHS) -> list[str]:
    """Titles of the root commits that changed setup since install.sh last finished, newest first;
    with `paths=()`, of every root commit since then. Empty with no stamp (a box set up before
    install.sh wrote one) or one this checkout lacks."""
    try:
        stamp = SETUP_HEAD.expanduser().read_text().strip()
    except OSError:
        return []
    if not stamp:
        return []
    out = git(root, "log", "--format=%s", f"{stamp}..HEAD", "--", *paths, check=False)
    return out.splitlines()


#: The transient unit install.sh runs in when an update changed setup on a box that takes updates.
SETUP_UNIT = "pronis-setup"
#: The root commit that unit was last started for: one start per commit, so a run that failed is
#: not retried every tick; Run setup (or a newer commit) tries again.
SETUP_ATTEMPT = Path("~/.local/state/pronis/setup-attempt")
#: A run for another cause than the commit (`key`: the browser site's saved settings) is recorded apart, by
#: its key alone: the two never erase each other's record, and a new commit never retries a failed key.
SETUP_ATTEMPT_KEYED = Path("~/.local/state/pronis/setup-attempt-keyed")
#: The checkout this box runs (install.sh's ROOT_LINK): setup starts by itself only for it, never for a
#: worktree whose own tests or doctor read its setup state.
BOX_ROOT = Path("~/.local/share/pronis/root")
#: The cockpit's terminal tabs: each tmux socket its server may run on, newest first, with the session name
#: of its `install` launcher's tabs there (surface terminals.toml), so a run started here reads as that
#: launcher's tab. A cockpit started before the rename (D.196) still runs `hai` with `hai-` names until setup ends
#: that server, and surface follows it there: an install already running in it must be seen.
TAB_SOCKETS = {"cockpit": "install", "hai": "hai-install"}
SETUP_WHERE = f"in an install.sh tab in the cockpit, or journalctl --user -u {SETUP_UNIT} with the cockpit down"


def _tab_server() -> tuple[str, list[tuple[str, bool]]]:
    """The socket the cockpit's tmux answers on and `(name, still running)` of each of its tabs; `("", [])`
    when it is down."""
    for sock in TAB_SOCKETS:
        try:
            done = subprocess.run(["tmux", "-L", sock, "list-panes", "-a", "-F", "#{session_name}\t#{pane_dead}"],
                                  capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return "", []
        if not done.returncode:
            return sock, [(name, dead != "1") for name, _, dead in (line.partition("\t") for line in done.stdout.splitlines())]
    return "", []


def _tab_sessions() -> list[tuple[str, bool]]:
    """`(name, still running)` of each of the cockpit's terminal tabs; none when its tmux is down."""
    return _tab_server()[1]


#: How many of an update's titles its started notice names; the rest are counted.
SHOWN = 5


def updating(titles: list[str]) -> str:
    """What an update brings, for its started notice: the first few commit titles by name, the rest
    counted, so the line (a command-line argument) stays short however old the stamp is."""
    if not titles:
        return ""
    more = len(titles) - SHOWN
    return "Updating: " + "; ".join(t[:100] for t in titles[:SHOWN]) + (f"; and {more} more" if more > 0 else "") + ". "


def _spawn_setup(root: Path, line: str) -> None:
    """Start install.sh, through `setup_run.py` (its start and end notices), so it outlives this pass and
    waits for its lock: in a cockpit terminal tab the cockpit lists without switching to it, else, with
    the cockpit's tmux down, in a transient user unit. The tab joins the running tmux server, which
    lives in its own scope, so this oneshot unit ending never takes it down. `line`, what the update
    brings (`updating`), opens its started notice."""
    argv = [sys.executable, str(root / "machine/sync/setup_run.py"), line]
    sock, tabs = _tab_server()
    if tabs:
        used, tab = {name for name, _ in tabs}, TAB_SOCKETS[sock]
        n = next(n for n in range(1, len(used) + 2) if f"{tab}-{n}" not in used)
        cmd = ["tmux", "-L", sock, "new-session", "-d", "-s", f"{tab}-{n}", "-c", str(root), "--", *argv]
    else:
        cmd = ["systemd-run", "--user", "--quiet", "--collect", f"--unit={SETUP_UNIT}",
               "-p", "StandardInput=null", "--", *argv]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    if done.returncode:
        raise OSError((done.stderr or done.stdout).strip() or f"{cmd[0]} exit {done.returncode}")


def setup_started_for(root: Path, key: str = "") -> bool:
    """Whether `setup_by_itself` already started install.sh for the root's current commit (with `key`,
    for that cause on it: the browser site's saved settings)."""
    try:
        if key:
            return SETUP_ATTEMPT_KEYED.expanduser().read_text().strip() == key
        return SETUP_ATTEMPT.expanduser().read_text().strip() == git(root, "rev-parse", "HEAD", check=False)
    except OSError:
        return False


def setup_running() -> bool:
    """Whether an install.sh run is still going: in a cockpit tab, or in the unit `setup_by_itself` starts."""
    if any(running and name.startswith(tuple(f"{tab}-" for tab in TAB_SOCKETS.values()))
           for name, running in _tab_sessions()):
        return True
    try:
        return subprocess.run(["systemctl", "--user", "is-active", "--quiet", f"{SETUP_UNIT}.service"],
                              timeout=10, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def setup_by_itself(root: Path, pending: list[str], dry_run: bool = False, key: str = "") -> str:
    """Run install.sh in the background for an update that changed setup, once per root commit (D.193).
    Its last step (`--restart-only`) restarts only the units with nothing running in them; the rest
    wait for a later tick or the cockpit's restart button."""
    head = git(root, "rev-parse", "HEAD")  # raises outside a checkout
    attempt = (SETUP_ATTEMPT_KEYED if key else SETUP_ATTEMPT).expanduser()
    titles = "; ".join(pending)
    box = BOX_ROOT.expanduser()
    if box.exists() and box.resolve() != root.resolve():
        return (f"{root.name}: this update changed setup ({titles}): this box runs {box.resolve()}, "
                "so setup starts by itself only from there")
    # A run still going (this pass's earlier one, or a Run setup tab) is never joined by a second: the
    # stamp it writes at its end releases the restarts, and HEAD may have moved since it started.
    if setup_running():
        return (f"{root.name}: this update changed setup ({titles}): setup is already running "
                f"({SETUP_WHERE}); the restarts wait for it to finish")
    if setup_started_for(root, key):
        return (f"{root.name}: setup for this update already started by itself ({SETUP_WHERE}); "
                "the restarts wait for it to finish; Run setup if it did not")
    if dry_run:
        return f"{root.name}: this update changed setup ({titles}): would run setup by itself"
    # Recorded before the start, so a write that fails never lets the next tick start a second run.
    attempt.parent.mkdir(parents=True, exist_ok=True)
    tmp = attempt.with_suffix(".tmp")
    tmp.write_text((key or head) + "\n")
    os.replace(tmp, attempt)
    try:
        _spawn_setup(root, updating(setup_changed(root, paths=())))
    except (OSError, subprocess.TimeoutExpired) as exc:
        attempt.unlink(missing_ok=True)  # never started: the next tick tries again
        return f"{root.name}: this update changed setup ({titles}): setup could not start by itself ({exc}): Run setup to finish it"
    return (f"{root.name}: this update changed setup ({titles}): setup runs by itself "
            f"({SETUP_WHERE}), then restarts what is idle")


#: The report kinds (`notice_reason`) that mean a checkout could not take the commits waiting for it.
STUCK = {"conflict", "edits", "busy", "pull-request"}


def stuck_behind(repo: Path, report: str) -> str:
    """Why `repo` could not take its remote's commits this pass, from its own report line; "" when
    it is level, waiting for Update, or took them. Read after the pass, so a pull that landed shows."""
    if notice_reason(report) not in STUCK:
        return ""
    rname = remote_of(repo)
    try:
        branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        behind = int(git(repo, "rev-list", "--count", f"{branch}..{rname}/{branch}"))
    except (GitError, subprocess.TimeoutExpired, ValueError):
        return ""
    return report.partition(": ")[2] if behind else ""


def sync(repo: Path, dry_run: bool = False, update: bool = False) -> str:
    """Bring one repository level with its remote. Returns a one-line report.

    A code checkout is fast-forwarded only when `update` (the setup card's Update, `pronis update`)
    or `auto_update()`; otherwise its incoming commits wait (D.192)."""
    return _sync(repo, dry_run, update)


def _sync(repo: Path, dry_run: bool, update: bool = False) -> str:
    name = repo.name
    rname = remote_of(repo)
    if rname is None:
        return f"{name}: no sync remote, skipped"

    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        if manifest_file(repo):
            # An addon cloned from the catalogue sits on its pin; `addons.py sync` moves it, not a pull.
            return f"{name}: at its addons catalogue pin"
        return f"{name}: detached HEAD, skipped"

    try:
        git(repo, "fetch", "--quiet", rname, branch)
    except (GitError, subprocess.TimeoutExpired) as exc:
        return f"{name}: fetch failed ({exc}), skipped"

    track(repo, rname, branch)
    local = git(repo, "rev-parse", branch)
    remote = git(repo, "rev-parse", f"{rname}/{branch}")
    if local == remote:
        return f"{name}: level at {local[:7]}"

    behind = git(repo, "rev-list", "--count", f"{branch}..{rname}/{branch}")
    ahead = git(repo, "rev-list", "--count", f"{rname}/{branch}..{branch}")

    if ahead != "0" and name not in PUSHED:
        return held_back(repo, rname, branch, behind, ahead, dry_run)

    merged, tip = "", branch
    if behind != "0" and ahead == "0" and name not in PUSHED and not (update or auto_update()):
        return f"{name}: {behind} update(s) waiting for Update"
    if behind != "0":
        reason = busy(repo)
        if reason:
            return f"{name}: {behind} behind but {reason}, skipped"
        edits = overlapping_edits(repo, branch, f"{rname}/{branch}")
        build = build_output(repo, edits)
        clash = sorted(edits - build)
        if clash:
            return (f"{name}: {behind} behind and uncommitted edits to "
                    f"{', '.join(clash)}{last_edited(repo, clash)} conflict with them — needs a person, skipped")
        if build and not dry_run:
            # The next build writes it again; only HEAD's copy lets the pull land.
            git(repo, "checkout", "--", *sorted(build))
        if ahead == "0":
            if dry_run:
                return f"{name}: would fast-forward {behind} commit(s)"
            git(repo, "merge", "--ff-only", "--quiet", f"{rname}/{branch}")
            return f"{name}: fast-forwarded {behind} commit(s) to {remote[:7]}"
        # Both sides committed. merge-tree answers whether a merge would
        # conflict without touching the worktree or the index, so a conflict
        # is handed back with nothing to undo.
        trial = subprocess.run(
            ["git", "-C", str(repo), "merge-tree", "--write-tree", "--name-only",
             "--no-messages", branch, f"{rname}/{branch}"],
            capture_output=True, text=True, timeout=TIMEOUT, check=False,
        )
        if trial.returncode == 1:
            files = ", ".join(trial.stdout.splitlines()[1:]) or "unknown files"
            return (f"{name}: diverged, {ahead} here and {behind} there, and the "
                    f"merge conflicts in {files} — needs a person, skipped")
        if trial.returncode != 0:
            raise GitError(f"git merge-tree: {trial.stderr.strip() or trial.returncode}")
        if dry_run:
            # The tree the merge would make stands in for it below.
            tip, merged = trial.stdout.split("\n", 1)[0].strip(), f"merge {behind} commit(s) and "
        else:
            # A merge, not a rebase: the local commits keep their hashes, which
            # commit messages and notes on this box may already cite.
            try:
                git(repo, "merge", "--no-edit", "--quiet", f"{rname}/{branch}")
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
            merged = f"merged {behind} commit(s) from {rname} under {ahead} local, then "

    if not pushes(repo):
        return f"{name}: {merged}{ahead} local commit(s) kept here (hai.push is false)"
    upstream = f"{rname}/{branch}"
    mine = git(repo, "diff", "--name-only", upstream, tip).splitlines()
    if not mine:  # a pull request carried the rest: nothing here the server lacks
        if dry_run:
            return f"{name}: would {merged}move onto {upstream}, which holds the local commits"
        try:
            git(repo, "reset", "--keep", upstream)
        except GitError as exc:
            return f"{name}: {upstream} holds the local commits, but moving onto it stopped ({exc}) — needs a person, skipped"
        return f"{name}: {merged}moved onto {upstream}, which holds the local commits"
    rest = [f for f in mine if not f.startswith(PAGES)]
    off = switched_off("memory")
    if off and not rest:
        return f"{name}: {merged}{ahead} local commit(s) kept here (Shared memory is off)"
    if not rest:
        if dry_run:
            return f"{name}: would {merged}push {ahead} commit(s)"
        try:
            git(repo, "push", rname, branch)
        except (GitError, subprocess.TimeoutExpired) as exc:
            return f"{name}: {merged}push failed ({exc}), skipped"
        return f"{name}: {merged}pushed {ahead} commit(s)"
    # Rules, hooks and skills wait for a pull request; the pages beside them go up alone, in a
    # commit of their own on the server's tip. The local branch keeps its commits until the
    # pull request lands and the branch moves onto the server's (above).
    held = (f"{len(rest)} changed file(s) outside {PAGES} ({', '.join(rest[:3])}) stay here: "
            f"open a pull request with them")
    pages = len(mine) - len(rest)
    if off and pages:
        return f"{name}: {merged}its pages stay here (Shared memory is off); {held}"
    if dry_run:
        return f"{name}: would {merged}push {pages} page change(s) alone; {held}"
    if not pages:
        return f"{name}: {merged}pushed nothing; {held}"
    commit = git(repo, "commit-tree", pages_alone(repo, upstream, tip), "-p", upstream,
                 "-m", f"pages: {pages} change(s) from a box whose other changes wait for a pull request")
    try:
        git(repo, "push", rname, f"{commit}:refs/heads/{branch}")
    except (GitError, subprocess.TimeoutExpired) as exc:
        return f"{name}: {merged}push failed ({exc}), skipped"
    return f"{name}: {merged}pushed {pages} page change(s) alone; {held}"


#: The person's own repositories, kept level beside this one: `folder` holds them, `repos` names the ones to sync;
#: any other is never touched. In the shared folder, so one file sets every box that shares it; absent, as on a new
#: box, nothing is synced.
PROJECTS_FILE = "projects.toml"
#: Fetches at once: each is a second of waiting on the network, one after the other half a minute.
PROJECT_FETCHES = 8
#: The states a person has to settle, each notified once while it stands. `busy` past the grace is a lock left behind.
PROJECT_NOTICES = {"unpushed", "diverged", "edits", "stopped", "busy"}


#: A repository's own hooks are the person's, for when they are at the keyboard.
NO_HOOKS = ("-c", "core.hooksPath=/dev/null")


def project_repos(root: Path = ROOT) -> list[Path]:
    """The repositories `projects.toml` names in its folder that this box has, without this composition, a link
    or a worktree (its `.git` is a file). Raises ValueError on a file or folder that cannot be read."""
    try:
        said = tomllib.loads(box_paths.shared(root, PROJECTS_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    folder, chosen = said.get("folder"), said.get("repos")
    if not isinstance(folder, str) or not folder or not isinstance(chosen, list):
        raise ValueError('needs folder = "<path>" and repos = ["<name>"], the ones to sync')
    try:
        code = Path(folder).expanduser()
    except RuntimeError as exc:  # "~name" of nobody on this box
        raise ValueError(f"{folder}: {exc}") from exc
    if not code.is_dir():
        raise ValueError(f"{folder} is not a folder on this computer")
    return sorted(p for p in code.glob("*")
                  if (p / ".git").is_dir() and not p.is_symlink() and p.name in chosen
                  and p.resolve() != root.resolve())


def project_sync(repo: Path, dry_run: bool = False) -> dict:
    """Fast-forward the branch `repo` is on, or say why not: `{state, branch, head, count, text}`.

    Narrower than `sync`: never a push (one can deploy), a merge, a build file put back, or a reset that changes a file."""
    try:
        return _project_sync(repo, dry_run)
    except (GitError, subprocess.TimeoutExpired, OSError, ValueError) as exc:  # one repository never ends the pass
        return {"state": "stopped", "text": f"could not be updated ({exc})"}


def _project_sync(repo: Path, dry_run: bool) -> dict:
    if Path(git(repo, "rev-parse", "--absolute-git-dir")).resolve() != (repo / ".git").resolve():
        raise GitError("git cannot read it")  # and took a repository around it instead
    head = git(repo, "rev-parse", "--short", "--verify", "--quiet", "HEAD", check=False)
    branch = git(repo, "symbolic-ref", "--quiet", "HEAD", check=False).removeprefix("refs/heads/")

    def said(state: str, text: str, count: int = 0) -> dict:
        return {"state": state, "branch": branch, "head": head, "count": count, "text": text}

    remote = remote_of(repo)
    if remote is None:
        return said("local", "has no origin, exists only here")
    if not head:
        return said("empty", "has no commit yet")
    if not branch:
        return said("detached", "is on no branch, left alone")
    try:
        git(repo, *NO_HOOKS, "fetch", "--quiet", remote)
    except (GitError, subprocess.TimeoutExpired) as exc:
        return said("fetch-failed", f"fetch failed ({exc})")
    upstream = f"refs/remotes/{remote}/{branch}"
    # Only here: on no branch of any remote, so a commit pushed under another name is not called unpushed.
    mine = git(repo, "rev-list", "HEAD", "--not", "--remotes").split()
    if mine:
        # The server may hold them all the same: on a branch this clone does not fetch, or as the head of a pull
        # request, which GitHub keeps when it was squash-merged, its branch deleted or pushed to a fork.
        try:
            heads = set(git(repo, "ls-remote", remote, "refs/heads/*", "refs/pull/*/head").split())
        except (GitError, subprocess.TimeoutExpired) as exc:
            return said("fetch-failed", f"fetch failed ({exc})")
        mine = git(repo, "rev-list", "HEAD", "--not", "--remotes", *heads.intersection(mine)).split()
    own = len(mine)
    if not git(repo, "rev-parse", "--verify", "--quiet", upstream, check=False):
        if own:
            return said("unpushed", f"{own} commit(s) only here, on {branch}, which {remote} does not have", own)
        return said("no-upstream", f"is on {branch}, which {remote} does not have")
    ahead, behind = (int(n) for n in git(repo, "rev-list", "--left-right", "--count", f"HEAD...{upstream}").split())
    if ahead and behind and git(repo, "rev-parse", "HEAD^{tree}") == git(repo, "rev-parse", f"{upstream}^{{tree}}"):
        # Amended, rebased or squashed elsewhere: the same files, so only the branch moves and no file or index does.
        if reason := busy(repo):
            return said("busy", f"{behind} behind but {reason}", behind)
        if dry_run:
            return said("behind", f"would move onto {remote}/{branch}, which has the same files", behind)
        git(repo, *NO_HOOKS, "reset", "--soft", upstream)
        head = git(repo, "rev-parse", "--short", "HEAD")
        return said("level", f"moved onto {remote}/{branch} at {head}, which has the same files")
    if ahead and not own:
        return said("elsewhere", f"left alone: {ahead} commit(s) of {branch} are on the server under another branch or pull request")
    if ahead and behind:
        return said("diverged", f"{own} commit(s) only here and {behind} only on {remote}/{branch}: merge or rebase it", own)
    if ahead:
        return said("unpushed", f"{own} commit(s) only here, on {branch}: push them", own)
    if not behind:
        return said("level", f"level at {head}")
    if reason := busy(repo):
        return said("busy", f"{behind} behind but {reason}", behind)
    # A submodule left at its old commit by the last update is nobody's edit, and git keeps it as it is.
    if edits := sorted(changed(repo, "--ignore-submodules", "HEAD") & changed(repo, "HEAD", upstream)):
        return said("edits", f"{behind} behind, held by uncommitted edits to {', '.join(edits)}"
                             f"{last_edited(repo, edits)}", behind)
    if dry_run:
        return said("behind", f"would fast-forward {behind} commit(s)", behind)
    # git's defaults would replace a local file that .gitignore names (a `.env`) with an incoming one of the
    # same path and unstage work through merge.autostash.
    git(repo, *NO_HOOKS, "merge", "--ff-only", "--no-overwrite-ignore", "--no-autostash",
        "--quiet", upstream)
    head = git(repo, "rev-parse", "--short", "HEAD")
    return said("level", f"fast-forwarded {behind} commit(s) to {head}")


def sync_projects(root: Path = ROOT, dry_run: bool = False) -> list[str]:
    """`project_sync` over the person's repositories; one line each.

    What each stands at goes in `projects/<host>.json` in the shared folder, one writer per file, so another box
    can say which commits are still only here. Rewritten only when something moved: Syncthing carries each write."""
    path = box_paths.shared(root, "projects", f"{socket.gethostname()}.json")
    try:
        found = project_repos(root)
        lines = []
    except (OSError, ValueError) as exc:
        found, lines = [], [f"{PROJECTS_FILE}: {exc}; your own repositories are not synced"]
    if not found:
        if not dry_run:
            with contextlib.suppress(OSError):  # the other boxes must not go on reading old counts
                path.unlink()
            # Not for a typo or an unmounted drive: what was said stays said.
            if not lines and path.parent.is_dir():
                notify.clear_resolved(set(), prefix="projects:")
        return lines
    with ThreadPoolExecutor(max_workers=PROJECT_FETCHES) as pool:
        states = dict(zip((r.name for r in found), pool.map(lambda r: project_sync(r, dry_run), found), strict=True))
    lines = [f"project {name}: {s['text']}" for name, s in states.items()]
    if dry_run:
        return lines
    keep = {name: {k: s.get(k) for k in ("state", "branch", "head", "count")} for name, s in states.items()}
    text = json.dumps({"repos": keep}, indent=1) + "\n"
    try:
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
    except OSError as exc:
        lines.append(f"projects: what they stand at was not written ({exc})")
    # No commit in a key: with one, a repository committed to every day would restart its grace each time and
    # never be said. Nothing repeats a key either, so one left diverged for a year is said once.
    active, failed = set(), {}
    for name, s in states.items():
        key = f"projects:{name}:{s['state']}"
        if s["state"] == "fetch-failed":  # not looked at, so what stood before still stands
            active |= {key} | {f"projects:{name}:{state}" for state in PROJECT_NOTICES}
            if notify.notice(key, name, s["text"], grace_s=GRACE_S, escalate_s=float("inf"), send=lambda *a, **k: None):
                failed[name] = key
        elif s["state"] in PROJECT_NOTICES:
            active.add(key)
            notify.notice(key, f"{name}: not level with the server", s["text"], grace_s=GRACE_S, escalate_s=float("inf"))
    if failed:
        # Counted one by one, said together: a server that is down fails every repository on it.
        try:
            notify.send("Some of your repositories could not be fetched", ", ".join(failed), key="projects:fetch-failed")
        except Exception as exc:  # noqa: BLE001 - as in notify.notice: never ends the pass, and said again later
            active -= set(failed.values())
            lines.append(f"projects: the notice was not sent ({exc})")
    notify.clear_resolved(active, prefix="projects:")
    return lines


def server_answers(repo: Path, timeout: float = 5.0) -> bool:
    """Whether the host behind `repo`'s remote accepts a connection right now.

    Checked once before the loop because the server is a laptop that sleeps.
    Without this, nine fetches each wait out their own timeout and a run that
    should take two seconds takes minutes, with the next tick queued behind it.
    """
    remote = remote_of(repo)
    url = git(repo, "remote", "get-url", remote, check=False) if remote else ""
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
    parser.add_argument("--update", action="store_true",
                        help="take the code updates waiting, as the setup card's Update and `pronis update` do")
    parser.add_argument("--heal-companions", nargs="+", metavar="ID",
                        help="the detached worker `companions_heal` starts: install or update these apps")
    args = parser.parse_args(argv)
    if args.heal_companions:
        return heal_worker(args.root, args.heal_companions)

    if not args.dry_run and not args.restart_only:
        # Kept open for the whole pass; the kernel drops the lock when the process ends.
        held = [open(args.root / ".git" / name, "w") for name in (LOCK, OLD_LOCK)]
        try:
            for each in held:
                fcntl.flock(each, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not args.update:
                print("another sync or an install is updating the checkouts; this pass is skipped",
                      flush=True)
                return 0
            # A person pressed Update: they wait for the other pass rather than get nothing.
            print("another sync or an install is updating the checkouts; waiting for it to finish",
                  flush=True)
            for each in held:
                fcntl.flock(each, fcntl.LOCK_EX)

    reports: list[str] = []
    if not args.dry_run:
        for line in migrate_pronis.bridge(Path.home()):  # before this pass writes anything under `pronis`
            print(line, flush=True)
        try:
            if linked := ensure_root_link(args.root):
                print(linked, flush=True)
        except OSError as exc:  # the pass still syncs; the link is retried next tick
            print(f"root link: {exc}", flush=True)
        for report in heal_link_failures():
            print(report, flush=True)
    synced = False
    found = repos(args.root)
    probe = next((r for r in found if remote_of(r)), None)
    if args.restart_only:
        pass  # install.sh has just cloned and synced; only the restarts are left
    elif probe is not None and not server_answers(probe):
        line = f"the git server is not answering — the server is probably asleep; nothing synced"
        print(line, flush=True)
        if not args.dry_run:
            notify.notice("git_sync:_server:asleep", "git sync: remote unreachable", line,
                          grace_s=GRACE_S)
    else:
        synced = True
        for report in clone_missing(args.root, dry_run=args.dry_run):
            print(report, flush=True)
        blocked = False
        went = []  # the repos this pass really synced
        for repo in found:
            # The sidecars run against the root's code: one pulled past a root that cannot move would
            # run ahead of it (the memoryfield's pages are a separate sync and still go).
            if blocked and repo.name not in PUSHED:
                continue
            went.append(repo.name)
            try:
                reports.append(sync(repo, dry_run=args.dry_run, update=args.update))
            except (GitError, subprocess.TimeoutExpired) as exc:
                reports.append(f"{repo.name}: {exc}")
            print(reports[-1], flush=True)
            if repo == found[0] and (why := stuck_behind(repo, reports[-1])):
                blocked = True
                print(f"{repo.name}: cannot take its waiting commits ({why}); the sidecars are not pulled "
                      f"this pass, so none runs ahead of it", flush=True)

    # After the pulls, and even when the server is asleep: a local commit makes
    # a running unit just as stale as a fast-forward does. Code whose setup has not run yet is
    # not restarted onto (units crash-looped so, 2026-12-07): install.sh's last step does it.
    pending = [] if args.restart_only else setup_changed(args.root)
    if pending and (args.update or auto_update()):
        # The box takes updates, so it takes their setup too (owner, 2026-12-08).
        print(setup_by_itself(args.root, pending, dry_run=args.dry_run), flush=True)
    elif pending:
        print(f"{args.root.name}: this update changed setup ({'; '.join(pending)}): Run setup to finish it; "
              "the restarts wait for it", flush=True)
    else:
        for report in restart_stale(args.root, dry_run=args.dry_run, from_chat=args.from_chat,
                                    force=args.force):
            reports.append(report)
            print(report, flush=True)
    for report in config_private(dry_run=args.dry_run):
        print(report, flush=True)  # done, nothing to escalate
    if not args.restart_only:
        for report in coder_leftovers(dry_run=args.dry_run):
            print(report, flush=True)

    if args.dry_run:
        if synced:
            for report in sync_projects(args.root, dry_run=True):
                print(report, flush=True)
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
                notify.send(f"{NAME} addons", report.removeprefix("addon news: "))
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
        elif reason == "edits":
            notify.notice(key, f"git sync: {name} needs you", report, urgency="critical", grace_s=EDITS_GRACE_S)
        else:
            notify.notice(key, f"git sync: {name} needs a look", report,
                          grace_s=GRACE_S if reason in TRANSIENT else 0.0)
    # Only a full pass has seen every condition, so only it may call the rest resolved.
    if synced and not blocked:
        notify.clear_resolved(active_keys, prefix="git_sync:")
    elif synced:  # a skipped sidecar's standing notice is not resolved: prune only what was looked at
        for name in went:
            notify.clear_resolved(active_keys, prefix=f"git_sync:{name}:")
    if args.update:
        if not args.dry_run:
            # The setup card re-checks when the stamp's mtime moves; the commit inside stays install.sh's.
            with contextlib.suppress(OSError):
                os.utime(SETUP_HEAD.expanduser())
        print("pronis update: done", flush=True)  # the line the person waits for in the Update tab
    elif synced:
        # Last, so a slow server among a person's own repositories does not hold up this pass's restarts.
        for report in sync_projects(args.root):
            print(report, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
