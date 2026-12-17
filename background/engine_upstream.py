"""Job `engine-upstream`: say when OpenJarvis, which the engine is a fork of, has changes the fork lacks.

The fork takes OpenJarvis by a merge a person reads (`engine/CLAUDE.md`; the first one, 328
commits in, met 56 conflicts in files that hold our security patches), so this job merges
nothing. It fetches OpenJarvis's `main` into a ref of its own, counts the commits the fork
lacks, picks out those whose subject reads like a security fix, tries the merge in memory
(`git merge-tree`: no file or branch moves) to name the files that would conflict, and puts
that in one Activity notice. The same list is told once; a change to it is told again.

    engine/.venv/bin/python background/engine_upstream.py

Plain code, no model. Off by default: only the box that maintains the fork needs it, and the
Background panel switches it on. `PRONIS_ENGINE_UPSTREAM` names another repository or branch
(`<url>#<branch>`). Exit 0: told, or nothing new. Exit 1: the fetch or git failed.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openjarvis.core.pronis import env as pronis_env  # noqa: E402

from machine import notify  # noqa: E402

UPSTREAM = "https://github.com/open-jarvis/OpenJarvis.git#main"
#: The job's own ref, so no branch, tag or remote of the checkout changes.
REF = "refs/pronis/upstream"
#: Subjects of commits that change nothing a fork wants (OpenJarvis commits its traffic counts daily).
NOISE = re.compile(r"\[skip ci\]", re.I)
#: A subject that reads like a security fix. A hint for what to read first, not a verdict.
SECURITY = re.compile(
    r"secur|advisor|vulnerab|\bcve\b|audit|inject|ssrf|travers|escape|permission|\bauth|redact|sandbox|taint|non-local",
    re.I)
#: Locks are regenerated after a merge, never merged by hand, so a conflict in one is no work.
LOCKS = ("uv.lock", "Cargo.lock", "package-lock.json")
SHOWN = 12
NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}


class UpstreamError(Exception):
    """OpenJarvis or the checkout could not be read: no answer, which is not "nothing new"."""


def git(repo: Path, *args: str, ok: tuple[int, ...] = (0,)) -> str:
    try:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                              timeout=600, env=os.environ | NO_PROMPT, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpstreamError(f"git {args[0]} did not run: {exc}") from exc
    if done.returncode not in ok:
        raise UpstreamError(f"git {args[0]} failed: {(done.stderr or done.stdout).strip()[:300]}")
    return done.stdout


def missing(repo: Path) -> list[tuple[str, str]]:
    """(commit, subject) of each upstream commit HEAD lacks, newest first, without merges and noise."""
    # --cherry-pick leaves out a commit the fork already took under another hash. Split on "\n" alone: a title can
    # hold a character `splitlines` also breaks at.
    rows = git(repo, "log", "--no-merges", "--cherry-pick", "--right-only", "--format=%H%x09%s",
               f"HEAD...{REF}").strip("\n").split("\n")
    pairs = [tuple(row.split("\t", 1)) for row in rows if row]
    return [(c, s) for c, s in pairs if not NOISE.search(s)]


def conflicts(repo: Path) -> list[str]:
    """Files a merge of upstream would leave to a person, lock files left out."""
    # Exit 1 is "merged with conflicts"; the first line is the tree, then one path a line.
    out = git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", "HEAD", REF, ok=(0, 1))
    return [f for f in out.splitlines()[1:] if f and Path(f).name not in LOCKS]


def _listed(items: list[str]) -> str:
    more = len(items) - SHOWN
    return "\n".join(f"- {i}" for i in items[:SHOWN]) + (f"\n- and {more} more" if more > 0 else "")


def describe(repo: Path, new: list[tuple[str, str]]) -> tuple[str, str]:
    """(title, body) of the notice."""
    security = [s for _, s in new if SECURITY.search(s)]
    clash = conflicts(repo)
    since = git(repo, "log", "-1", "--format=%cs", git(repo, "merge-base", "HEAD", REF).strip()).strip()
    title = f"OpenJarvis has {len(new)} change{'s' if len(new) != 1 else ''} the engine lacks"
    body = [f"Last taken up to {since}."]
    body.append(f"{len(security)} read like security fixes:\n{_listed(security)}" if security
                else "None reads like a security fix by its title.")
    body.append(f"A merge would conflict in {len(clash)} file{'s' if len(clash) != 1 else ''}:\n{_listed(clash)}" if clash
                else "A merge would have no conflict outside lock files.")
    body.append("Nothing was merged. To take them, ask a coding session to merge OpenJarvis into the engine (engine/CLAUDE.md).")
    return title, "\n".join(body)


def run(repo: Path, upstream: str = UPSTREAM, notice: Callable[..., bool] = notify.notice) -> tuple[int, str]:
    url, _, branch = upstream.partition("#")
    try:
        git(repo, "fetch", "-q", "--no-tags", "--no-write-fetch-head", url, f"+{branch or 'main'}:{REF}")
        new = missing(repo)
        if not new:
            return 0, "The engine has everything OpenJarvis has."
        title, body = describe(repo, new)
    except UpstreamError as err:
        return 1, str(err)
    # Keyed by the whole set: told once, and again when any change joins it (a merge can bring one older than the newest).
    key = hashlib.sha256("\n".join(sorted(c for c, _ in new)).encode()).hexdigest()[:12]
    notice(f"engine-upstream:{key}", title, body, escalate_s=365 * 86400.0)
    return 0, f"{title}\n{body}"


if __name__ == "__main__":
    code, said = run(ROOT / "engine", pronis_env("PRONIS_ENGINE_UPSTREAM", "").strip() or UPSTREAM)
    print(said)
    sys.exit(code)
