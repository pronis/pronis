"""Check the finished `background/affected.py` against the 59 undone commits.

`judge.py` graded the prototype on snapshots. This one drives the code that ships: each commit is undone in a
real worktree (`REPO`, clean, at the snapshot's commit, with the sidecars linked in), `select` reads the map
`MAP` recorded there, and what it would run is compared with the tests that really broke (`WORK/truth.json`).

    REPO=<worktree> WORK=<folder of truth.json, base.txt, patch/> MAP=<map> python judge_built.py
"""
import collections, json, os, re, statistics, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5] / "background"))
import affected  # noqa: E402

work, repo = Path(os.environ["WORK"]), Path(os.environ["REPO"]).resolve()
truth = json.loads((work / "truth.json").read_text())
known_red = set(truth["base"]) | set(truth["flaky"])
seconds = collections.Counter()
for line in (work / "base.txt").read_text().splitlines():
    if m := re.match(r"([\d.]+)s (?:call|setup|teardown)\s+(\S.*)$", line):
        seconds[m[2]] += float(m[1])


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def chosen() -> tuple[affected.Selection, float]:
    began = time.monotonic()
    map_ = affected.Map(Path(os.environ["MAP"]))
    tree = affected.Tree(repo, affected.python_for(repo), map_.known)
    return affected.select(map_, tree, affected.test_files(repo)), time.monotonic() - began


assert not git("status", "--porcelain", "--untracked-files=no"), "the worktree has changes"
rest, took = chosen()
always = set(rest.why)
print(f"nothing undone: {len(always)} run, {rest.fresh} left out, chosen in {took:.2f} s")
rows, missed, only_always = [], [], 0
for commit, broke in truth["per"].items():
    broke = [t for t in broke if t not in known_red]
    patch = str(work / "patch" / f"{commit}.diff")
    git("apply", "-R", patch)
    try:
        out, took = chosen()
    finally:
        git("apply", patch)
    for test in broke:
        file = test.split("::")[0]
        if test in out.why or file in out.files and test not in out.files[file]:
            only_always += test in always
        else:
            missed.append((commit, test))
    new = set(out.why) - always
    rows.append((len(new), sum(seconds[t] for t in new), took, len(broke)))
assert not git("status", "--porcelain", "--untracked-files=no"), "the worktree was not put back"
assert len(rows) == 59 and sum(r[3] for r in rows), "nothing was judged"
total = sum(r[3] for r in rows)
print(f"{len(rows)} commits, {total} broken tests, {total - len(missed)} chosen ({only_always} of them only because they always run), {len(missed)} missed")
print(f"chosen beyond the always-run: median {statistics.median(r[0] for r in rows)} tests, {statistics.median(r[1] for r in rows):.1f} s of {sum(seconds.values()):.0f} s; "
      f"p90 {sorted(r[1] for r in rows)[53]:.1f} s; choosing took {statistics.median(r[2] for r in rows):.2f} s, worst {max(r[2] for r in rows):.2f} s")
for row in missed:
    print("MISSED", *row)
