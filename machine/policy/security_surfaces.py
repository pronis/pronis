#!/usr/bin/env python3
"""Which declared security surfaces a change touched (threat-model finding T18).

Autonomous code change is an actor with commit rights on the repos that hold
every control in the threat model. The controls around that actor are process
controls, and a change that passes a repo's `.conductor-check` is not thereby a
change that preserved a security property. `security_surfaces.txt` declares the
files that *are* the controls; this reports which of them a diff touched, so the
fact reaches the batch report instead of only the diff.

**A report, not a gate.** It reverts nothing and forbids nothing. Exit 1 means
"something to surface", exit 0 means nothing matched.

    # a task's commits, from inside the repo the task ran in
    machine/policy/security_surfaces.py -C ../context abc123..HEAD

    # any diff at all
    git diff --name-only | machine/policy/security_surfaces.py -

Paths in the list are relative to the composition root. A diff taken
inside a sidecar yields repo-relative names, so `-C` re-prefixes them with the
sidecar's directory name; without `-C` the names are taken as already rooted.

stdlib only (RULES.md keeps pronis python on stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
LIST = Path(__file__).resolve().with_suffix(".txt")


def declared(path: Path = LIST) -> list[str]:
    """The declared globs, comments and blanks dropped."""
    lines = [ln.split("#", 1)[0].strip() for ln in path.read_text().splitlines()]
    return [ln for ln in lines if ln]


def prefix_for(repo: Path | None) -> str:
    """What to prepend to that repo's relative paths to root them at the composition.

    Empty for pronis itself and for anything outside it — an unknown repo's names
    are matched as given rather than guessed at.
    """
    if repo is None:
        return ""
    # abspath first: in a worktree a sidecar is a symlink to the live checkout, and
    # resolving it first would leave it outside ROOT, so its hits would go unreported.
    repo = Path(os.path.abspath(repo))
    if repo.parent != ROOT:
        repo = repo.resolve()
    if repo == ROOT or repo.parent != ROOT:
        return ""
    return f"{repo.name}/"  # the folder itself, never a link beside it: the list names folders


def touched(names, prefix: str = "", patterns: list[str] | None = None) -> list[str]:
    """The declared surfaces among `names`, rooted at the composition."""
    pats = declared() if patterns is None else patterns
    rooted = (prefix + n.strip() for n in names if n.strip())
    # PurePosixPath.match, not fnmatch: `*` must not cross a `/`, or
    # `machine/policy/*` would swallow every path under machine/.
    return sorted({p for p in rooted if any(PurePosixPath(p).match(g) for g in pats)})


def changed_names(repo: Path, rev_range: str) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", rev_range],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.splitlines()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-C", "--repo", type=Path, default=Path.cwd(),
                    help="repo the range is in (default: cwd)")
    ap.add_argument("range", nargs="?", default="HEAD~1..HEAD",
                    help="commit range, or `-` to read changed paths on stdin")
    args = ap.parse_args(argv)

    if args.range == "-":
        names, prefix = sys.stdin.read().splitlines(), prefix_for(args.repo)
    else:
        names, prefix = changed_names(args.repo, args.range), prefix_for(args.repo)

    hits = touched(names, prefix)
    if hits:
        print("security surfaces touched: " + ", ".join(hits))
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
