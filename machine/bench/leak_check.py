"""Does a task's reference mount name its fix? Grep each mount for the golden diff's new identifiers.

`mounts.py` cuts every page set at the task's start commit, so nothing written after the fix can be
in it. This checks the cut held, and counts what a page written before the fix already gave away:
the code-shaped identifiers (an underscore or an inner capital) the golden diff adds that the repo at
its start commit does not contain anywhere (a new function, flag or constant), each searched as a whole
word in every mounted page.

    EvolveJarvis/.venv/bin/python machine/bench/leak_check.py <taskset.json> [--kinds docs memory]

Prints one tab-separated row per task and mount: golden commit, mount, how many new identifiers
the fix adds, and `page:identifier` for each hit (empty when none). A hit is not proof of a leak,
since a page may use the same word for something else: read the page.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import mounts

IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{5,}")
#: Code-shaped: an underscore or an inner capital. A plain word ("partial", "greeting") added in a comment
#: or a message is in half the pages for other reasons and says nothing about the fix.
CODE_SHAPED = re.compile(r"_|[a-z][A-Z]")


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout


def new_identifiers(repo: Path, start: str, golden: str) -> set[str]:
    """Identifiers on the golden diff's added lines that appear nowhere in the start tree."""
    diff = _git(repo, "diff", "--unified=0", f"{start}..{golden}").decode(errors="replace")
    added = {word for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")
             for word in IDENTIFIER.findall(line) if CODE_SHAPED.search(word)}
    seen: set[str] = set()
    with tarfile.open(fileobj=io.BytesIO(_git(repo, "archive", "--format=tar", start))) as tar:
        for member in tar:
            if member.isfile() and (handle := tar.extractfile(member)):
                seen.update(IDENTIFIER.findall(handle.read().decode(errors="replace")))
    return added - seen


def hits(folder: Path, words: set[str]) -> list[str]:
    """`page:identifier` for each whole-word occurrence of a word in a page under `folder`."""
    if not words:
        return []
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, sorted(words))) + r")\b")
    found = set()
    for page in sorted(p for p in folder.rglob("*") if p.is_file()):
        for word in pattern.findall(page.read_text(errors="replace")):
            found.add(f"{page.relative_to(folder)}:{word}")
    return sorted(found)


def check(tasks: list[dict], kinds: tuple[str, ...], root: Path) -> list[tuple[str, str, int, list[str]]]:
    rows = []
    for task in tasks:
        repo = Path(task["repo"])
        words = new_identifiers(repo, task["start_sha"], task["golden_commit"])
        date = _git(repo, "log", "-1", "--format=%cI", task["start_sha"]).decode().strip()
        with tempfile.TemporaryDirectory(prefix="hai-bench-leak-") as tmp:
            for kind in kinds:
                folder = mounts.build(kind, date, Path(tmp) / kind, root)
                rows.append((task["golden_commit"][:7], kind, len(words), hits(folder, words)))
    return rows


def _selfcheck() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "p.md").write_text("call wake_box_now here; wake_boxes is another word\n")
        assert hits(Path(tmp), {"wake_box_now", "wake_box"}) == ["p.md:wake_box_now"]
        assert hits(Path(tmp), set()) == []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("taskset", type=Path)
    ap.add_argument("--kinds", nargs="+", default=list(mounts.KINDS), choices=sorted(mounts.KINDS))
    ap.add_argument("--root", type=Path, default=mounts.ROOT)
    args = ap.parse_args(argv)
    _selfcheck()
    tasks = json.loads(args.taskset.read_text())["kept"]
    if not tasks:
        raise SystemExit(f"{args.taskset} holds no kept task")
    print("golden\tmount\tnew_identifiers\thits")
    for golden, kind, count, found in check(tasks, tuple(args.kinds), args.root):
        print(f"{golden}\t{kind}\t{count}\t{' '.join(found)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
