"""Nothing the composition ships names one box's home directory.

A second box installed the composition for the first time on 2026-09-18 and
found the coding lane, the gated terminal and the cockpit's agent tabs all
naming `/home/<the author>/…`: paths that exist on exactly one machine. The
units say `%h`, `terminals.toml` says `~`, and the local model is reached by
the alias `hai-local` rather than by its file path — this is what holds that.

One deliberate exception: test files, whose fake homes (`/home/someone`,
`/home/x`) are fixtures.

`.mcp.json` was a second one until 2026-09-21, on the belief that a command a
client spawns verbatim could only be box-independent by being relative. It
can be `${HOME}/…`: Claude Code expands `${HOME}` in `command` and `env` alike,
measured by connecting a server so configured with nothing else set. What it
does not expand is a `${VAR}` nested in a `:-` default — `${X:-${HOME}/y}`
reaches the spawn as `${X}/y}` — which is why the file's old
`${PRONIS_MEMORY_BIN:-/home/<author>/…}` could not simply be rewritten in place.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: An absolute home directory of a named user, which is what never survives a
#: move to another box. `/home/` alone would also catch prose about the shape.
HOME_PATH = re.compile(r"/home/([a-z][a-z0-9_-]*)/")

#: Stand-in home directories: a fixture's box, a doc's example, a self-check's
#: input. They name nobody, so they move between machines unharmed.
FIXTURE_HOMES = {"x", "box", "owner", "someone", "you", "user", "test", "alice", "bob"}

SHIPPED_SUFFIXES = {".toml", ".yml", ".yaml", ".service", ".target", ".sh", ".js", ".py", ".json"}

ALLOWED: set[str] = set()


def _checkouts() -> list[Path]:
    """This repo and every sidecar beside it — each one is its own checkout, so
    a single `git ls-files` here sees none of `surface/terminals.toml`."""
    # An old `hai-*` link beside a folder is the same checkout: one entry each, under the folder's name.
    repos = {p.parent.resolve(): p.parent for p in sorted(ROOT.glob("*/.git"), reverse=True)}
    repos.pop((ROOT / "engine").resolve(), None)
    return [ROOT, *sorted(repos.values())]


def _shipped_files() -> list[Path]:
    """Tracked files only: an untracked scratch file is nobody's install."""
    files = []
    for root in _checkouts():
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True, text=True, check=True,
        ).stdout
        for name in out.split("\0"):
            if not name or name.startswith("engine/"):
                continue  # the engine fork is upstream's, not this composition's
            rel = (root / name).relative_to(ROOT)
            path = Path(name)
            if path.suffix not in SHIPPED_SUFFIXES or str(rel) in ALLOWED:
                continue
            if path.name.startswith("test_") or path.name.endswith("_test.py"):
                continue
            files.append(rel)
    return files


def test_no_shipped_file_names_a_particular_box_s_home() -> None:
    shipped = _shipped_files()
    assert len(shipped) > 100, "the file sweep found almost nothing — it is not reading the repo"
    offenders = []
    for rel in shipped:
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            hit = HOME_PATH.search(line)
            if hit and hit.group(1) not in FIXTURE_HOMES:
                offenders.append(f"{rel}:{number}: {line.strip()[:100]}")
    assert not offenders, "these run on one box only:\n" + "\n".join(offenders)
