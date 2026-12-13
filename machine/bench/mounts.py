"""Read-only reference pages for a bench agent, each as it stood before the task began.

A bench agent sees only its repo copy (`sandbox.py`). The lane's own planner can search the
memoryfield; the agent it hands work to cannot. Run K (plan chunk 17) measures what the pages
are worth to the agent itself by mounting them read-only beside the repo:

- `docs`: pronis's help pages (`docs/`, `WHERE.md`, `SYSTEM.md`, `RULES.md`, `CLAUDE.md`,
  `README.md`) and every sidecar's `CLAUDE.md` and `README.md`, one folder per repo;
- `memory`: the memoryfield's pages (`memoryfield/pages/`).

Today's pages can describe the very fix a task replays, so each repo is read at its last commit
before the task's start commit (`git rev-list -1 --before=<start date>`), never its working tree.
A repo with no commit before that date contributes nothing. `leak_check.py` greps what this
builds for the golden fix's new identifiers. The bench's own published data (`ANSWER_KEY`) is never
mounted: its rows name each task's golden tests.
"""

from __future__ import annotations

import io
import shutil
import sys
import subprocess
import tarfile
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

#: The composition root these pages are read from: this file is `<root>/machine/bench/mounts.py`.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from machine.name import NAME  # noqa: E402
MEMORYFIELD = "memoryfield"
HUB_FILES = ("docs", "WHERE.md", "SYSTEM.md", "RULES.md", "CLAUDE.md", "README.md")
SIDECAR_FILES = ("CLAUDE.md", "README.md")
#: The bench's own published runs: their rows name every task's golden tests, an answer key for
#: any task newer than them, so they are never mounted.
ANSWER_KEY = Path("docs/research/data")
#: Each kind: where it appears inside the sandbox, and what the agent is told it holds.
KINDS = {
    "docs": ("/docs", (f"{NAME}'s help pages, one folder per repo: `pronis/` holds `docs/` (a page per"
                       " system), `WHERE.md` (what each directory owns), `SYSTEM.md` (processes, ports,"
                       " contracts) and `RULES.md` (fixed values); every other folder holds that repo's"
                       " `CLAUDE.md` and `README.md`")),
    "memory": ("/memory", ("the project's memoryfield: Markdown pages, one per skill, repo, tool and"
                           " script, plus facts earlier agents learned here (measured numbers, gotchas)")),
}


def _origin(repo: Path) -> str:
    got = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True)
    return got.stdout.strip() if got.returncode == 0 else ""


def sidecars(root: Path) -> list[Path]:
    """Each sidecar checkout beside `root`, by its real folder: a link left at an old name is not a second one.

    With an origin on the root, only checkouts from the same place count (`.../pronis/<name>.git`),
    so a person's own repo kept in the folder (one with no remote, or another) stays out of the bench."""
    kids = sorted((p.parent for p in root.glob("*/.git")), key=lambda p: (p.is_symlink(), p.name))
    seen = {root.resolve()}
    unique = sorted(p for p in kids if not (p.resolve() in seen or seen.add(p.resolve())))
    base = _origin(root).rpartition("/")[0]
    return [p for p in unique if _origin(p).startswith(base + "/")] if base else unique


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True)


def start_date(repo_copy: Path) -> str:
    """The committer date of the commit the task starts from (`run.checkout` detaches at it)."""
    return _git(repo_copy, "log", "-1", "--format=%cI", "HEAD").stdout.decode().strip()


def revision_before(repo: Path, date: str) -> str | None:
    """`repo`'s last commit before `date`, or None when its history starts later."""
    return _git(repo, "rev-list", "-1", f"--before={date}", "HEAD").stdout.decode().strip() or None


def extract(repo: Path, date: str, paths: tuple[str, ...], dest: Path) -> list[str]:
    """Write `paths` of `repo` as they were before `date` into `dest`; return those that existed."""
    rev = revision_before(repo, date)
    if rev is None:
        return []
    present = _git(repo, "ls-tree", "--name-only", rev, "--", *paths).stdout.decode().split()
    if present:
        archive = _git(repo, "archive", "--format=tar", rev, "--", *present).stdout
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(dest, filter="data")
    return present


def build(kind: str, date: str, dest: Path, root: Path = ROOT) -> Path:
    """The folder to mount for `kind`, built under `dest` from `root`'s repos as of `date`."""
    dest.mkdir(parents=True, exist_ok=True)
    if kind == "memory":
        extract(root / MEMORYFIELD, date, ("pages",), dest)
        (dest / "pages").mkdir(exist_ok=True)
        return dest / "pages"
    if kind == "docs":
        # Named as the context text says, whatever the checkout's folder is called.
        extract(root, date, HUB_FILES, dest / "pronis")
        shutil.rmtree(dest / "pronis" / ANSWER_KEY, ignore_errors=True)
        for sidecar in sidecars(root):
            if sidecar.name != MEMORYFIELD:
                extract(sidecar, date, SIDECAR_FILES, dest / sidecar.name)
        return dest
    raise ValueError(f"unknown mount {kind!r}; known: {sorted(KINDS)}")


@contextmanager
def time_cut(kinds: tuple[str, ...], repo_copy: Path, root: Path | None = None) -> Generator[list[tuple[Path, str, str]]]:
    """`(folder, sandbox path, what it holds)` per kind, cut at the task's start; removed on exit."""
    if not kinds:
        yield []
        return
    date = start_date(repo_copy)
    with tempfile.TemporaryDirectory(prefix="pronis-bench-mounts-") as tmp:
        yield [(build(kind, date, Path(tmp) / kind, root or ROOT), *KINDS[kind]) for kind in kinds]
