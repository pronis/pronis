"""Recent commits across the composition's repositories, for Talk's `recent_commits` tool.

Read only: it runs `git log` and `git show` on the checkouts git_sync lists, never
fetches, checks out or writes. `system_status` says how many commits are waiting;
this says what they were, so the model can trace a breakage to the change behind it.
Every reply labels its fields and states an empty result outright (ENGINEERING.md).
"""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "machine/sync") not in sys.path:
    sys.path.insert(0, str(ROOT / "machine/sync"))

import git_sync

DEFAULT_COUNT, MAX_COUNT = 15, 50
DEFAULT_DAYS, MAX_DAYS = 7, 90
#: The diff of one commit is cut here: a small model's context is the limit, not git.
DIFF_MAX_CHARS = 6000
SHA = re.compile(r"[0-9a-f]{4,40}")
SEP, END = "\x03", "\x02"  # not \x1e/\x1f: str.strip() counts those as whitespace
FILES = re.compile(r"(\d+) files? changed")


def _name(repo: Path, root: Path) -> str:
    # The root checkout may be a link named anything (`root`); it is always pronis.
    return "pronis" if repo == root else repo.name


def _repos(root: Path, only: str) -> list[tuple[str, Path]]:
    named = [(_name(r, root), r) for r in git_sync.repos(root)]
    return [(n, r) for n, r in named if not only or n == only]


def _bounded(value, default: int, top: int) -> int:
    try:
        return max(1, min(top, int(value)))
    except (TypeError, ValueError):
        return default


def recent(repo: str = "", days=DEFAULT_DAYS, count=DEFAULT_COUNT, path: str = "",
           root: Path = ROOT) -> str:
    """The newest commits, newest first, across every repository or the one named."""
    days, count = _bounded(days, DEFAULT_DAYS, MAX_DAYS), _bounded(count, DEFAULT_COUNT, MAX_COUNT)
    repos = _repos(root, repo)
    if not repos:
        names = ", ".join(n for n, _ in _repos(root, ""))
        return f"No repository is named {repo!r}. The repositories are: {names}."
    found: list[tuple[str, str]] = []
    unread: list[str] = []
    args = ["log", f"--since={days} days ago", f"-n{count}", "--shortstat",
            "--format=%x02%h%x03%cI%x03%cd%x03%s", "--date=format:%Y-%m-%d %H:%M"]
    for name, checkout in repos:
        try:
            out = git_sync.git(checkout, *args, *(["--", f":(glob)**/*{path}*"] if path else []))
        except (git_sync.GitError, OSError) as exc:
            unread.append(f"{name} could not be read ({type(exc).__name__}).")
            continue
        for block in out.split(END)[1:]:
            head, _, stat = block.strip().partition("\n")
            sha, iso, date, subject = head.split(SEP, 3)
            files = FILES.search(stat)
            n = files.group(1) if files else 0
            line = f"- date {date} | repo {name} | commit {sha} | files changed {n} | subject: {subject}"
            # Parsed, not compared as text: commits from the other box can carry another offset.
            found.append((datetime.fromisoformat(iso), line))
    where = f"in {repo}" if repo else f"in any of the {len(repos)} repositories"
    touching = f" touching a path containing {path!r}" if path else ""
    if not found:
        lines = [f"No commits {where}{touching} in the last {days} days."]
    else:
        found.sort(reverse=True)
        shown = min(count, len(found))
        lines = [f"The newest {shown} commits {where}{touching} in the last {days} days, newest first:"]
        lines += [line for _, line in found[:count]]
        if len(found) >= count:
            lines.append(f"Older commits may exist past these {count}; ask with a larger count"
                         " or a repo to see them.")
    lines += unread
    lines.append("Ask with `commit` and a repo to read one commit's changed files and diff.")
    return "\n".join(lines)


def show(commit: str, repo: str = "", root: Path = ROOT) -> str:
    """One commit: its message, the files it changed, and its diff cut at DIFF_MAX_CHARS."""
    commit = commit.strip().lower()
    if not SHA.fullmatch(commit):
        return f"{commit!r} is not a commit id; ids are 4 to 40 hex characters, as the list shows."
    repos = _repos(root, repo)
    if not repos:
        names = ", ".join(n for n, _ in _repos(root, ""))
        return f"No repository is named {repo!r}. The repositories are: {names}."
    hits = [(n, r) for n, r in repos if _exists(r, commit)]
    if not hits:
        return f"No commit {commit} {'in ' + repo if repo else 'in any repository'}."
    if len(hits) > 1:
        return (f"Commit id {commit} matches in {', '.join(n for n, _ in hits)}; ask again"
                " with one of them as `repo`.")
    name, checkout = hits[0]
    try:
        head = git_sync.git(checkout, "show", "-s", "--format=%h%n%cd%n%B",
                            "--date=format:%Y-%m-%d %H:%M", commit)
        stat = git_sync.git(checkout, "show", "--format=", "--stat=120", commit)
        diff = git_sync.git(checkout, "show", "--format=", "--patch", commit)
    except (git_sync.GitError, OSError) as exc:
        return f"Commit {commit} in {name} could not be read ({type(exc).__name__})."
    sha, date, message = (head.split("\n", 2) + ["", ""])[:3]
    cut = len(diff) - DIFF_MAX_CHARS
    lines = [f"repo: {name}", f"commit: {sha}", f"date: {date}", "message:", message.strip(),
             "files changed:", stat or "(none: an empty commit)", "diff:",
             diff[:DIFF_MAX_CHARS] if diff else "(no diff)"]
    if cut > 0:
        lines.append(f"(diff cut here: {cut} more characters not shown)")
    return "\n".join(lines)


def _exists(repo: Path, commit: str) -> bool:
    try:
        git_sync.git(repo, "cat-file", "-e", f"{commit}^{{commit}}")
    except (git_sync.GitError, OSError):
        return False
    return True
