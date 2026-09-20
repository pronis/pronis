#!/usr/bin/env python3
"""Keep this box's checkouts level with the Forgejo instance, both ways.

Syncthing used to carry the `.git` directories between the two boxes, which is
how a ref could arrive before its objects and how an index could be swapped out
from under a running command. Git is the right transport for git; this is what
replaces it. Syncthing keeps the per-box state that has no history.

What it will do, per repository, on the branch that is already checked out:

* fetch from the `forgejo` remote;
* fast-forward the branch to the remote, but only when the worktree has no
  modified tracked file and no operation is in progress;
* push commits that exist here and not there, never forced.

What it will never do, because an unattended process doing any of it is how
work disappears: commit, merge non-trivially, rebase, reset, checkout a
different branch, stash, or force a push. Anything it cannot do safely it
reports and skips, and a skip is not a failure.

`EvolveJarvis` is why this only ever touches the current branch: `main` there
tracks the OpenJarvis upstream and the box works on `evolve`. A sync that
assumed `main` would fight the upstream fast-forward described in RULES.md.

Run it from a timer (`machine/sync/hai-git-sync.timer`) or by hand:

    machine/sync/git_sync.py            # sync every repo it finds
    machine/sync/git_sync.py --dry-run  # say what it would do, change nothing
"""

from __future__ import annotations

import argparse
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

#: The composition root, then every sidecar checkout inside it. Discovered
#: rather than listed: a tenth repository should be carried the day it is
#: cloned, and a list here would silently not carry it.
ROOT = Path(__file__).resolve().parents[2]

#: The remote every checkout is expected to share. A repository without it is
#: skipped rather than guessed at — a checkout with only a GitHub `origin` is
#: somebody else's repository that happens to live here.
REMOTE = "forgejo"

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
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if check and done.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {done.stderr.strip() or done.returncode}")
    return done.stdout.strip()


def repos(root: Path = ROOT) -> list[Path]:
    """The composition root and every sidecar checkout beside it, sorted."""
    found = [root] if (root / ".git").exists() else []
    found += sorted(p.parent for p in root.glob("*/.git"))
    return found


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


def dirty(repo: Path) -> bool:
    """Whether a tracked file differs from HEAD.

    Untracked and ignored files do not count: these checkouts are full of them
    by design — virtualenvs, model output, the per-box files Syncthing carries
    — and none of them is touched by a fast-forward.
    """
    return bool(git(repo, "status", "--porcelain", "--untracked-files=no"))


def sync(repo: Path, dry_run: bool = False) -> str:
    """Bring one repository level with its remote. Returns a one-line report."""
    name = repo.name
    if REMOTE not in git(repo, "remote").split():
        return f"{name}: no {REMOTE} remote, skipped"

    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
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

    if behind != "0" and ahead != "0":
        return (f"{name}: diverged, {ahead} here and {behind} there — "
                f"needs a person, skipped")

    if behind != "0":
        reason = busy(repo)
        if reason:
            return f"{name}: {behind} behind but {reason}, skipped"
        if dirty(repo):
            return f"{name}: {behind} behind but the worktree has changes, skipped"
        if dry_run:
            return f"{name}: would fast-forward {behind} commit(s)"
        git(repo, "merge", "--ff-only", "--quiet", f"{REMOTE}/{branch}")
        return f"{name}: fast-forwarded {behind} commit(s) to {remote[:7]}"

    if dry_run:
        return f"{name}: would push {ahead} commit(s)"
    try:
        git(repo, "push", REMOTE, branch)
    except (GitError, subprocess.TimeoutExpired) as exc:
        return f"{name}: push failed ({exc}), skipped"
    return f"{name}: pushed {ahead} commit(s)"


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
    args = parser.parse_args(argv)

    found = repos(args.root)
    probe = next((r for r in found
                  if REMOTE in git(r, "remote", check=False).split()), None)
    if probe is not None and not server_answers(probe):
        print(f"{REMOTE} is not answering — the server is probably asleep; "
              f"nothing done", flush=True)
        return 0

    for repo in found:
        try:
            print(sync(repo, dry_run=args.dry_run), flush=True)
        except (GitError, subprocess.TimeoutExpired) as exc:
            print(f"{repo.name}: {exc}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
