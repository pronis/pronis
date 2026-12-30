"""Check `background/affected.py` against past commits undone one at a time.

Each commit of `WORK/truth.json` whose code change still undoes is undone in a real worktree, `select` reads the
map `MAP` recorded on the same code, and what it would run is compared with the tests that really broke. It also
says how often the first 10 seconds of the selection, all a lane agent gets after an edit, hold a test that breaks.

    REPOS=<worktree>[:<worktree>...] WORK=<folder of plan.py and truth.py> MAP=<map> python judge.py

Every worktree is clean, at one commit, with the sidecars linked in; the commits are shared out over them, and
three take a few seconds each. What running it taught is in `docs/research/2026-12-29-affected-tests.md`.
"""
import collections
import json
import multiprocessing
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5] / "background"))
import affected  # noqa: E402

LIMIT_S = 10


def judge(repo: Path, work: Path, commits: list[str]) -> tuple[int, int, list[dict]]:
    truth = json.loads((work / "truth.json").read_text())
    known_red = set(truth["base"]) | set(truth["flaky"])

    def git(*args: str, check: bool = True) -> int:
        return subprocess.run(["git", *args], cwd=repo, check=check, capture_output=True).returncode

    def chosen() -> affected.Selection:
        map_ = affected.Map(Path(os.environ["MAP"]))
        return affected.select(map_, affected.Tree(repo, affected.python_for(repo)), affected.test_files(repo))

    assert git("diff", "--quiet", "HEAD") == 0, f"{repo} has changes"
    rest = chosen()
    rows = []
    for commit in commits:
        patch = str(work / "patch" / f"{commit}.diff")
        if git("apply", "-R", "--check", patch, check=False):
            continue
        git("apply", "-R", patch)
        try:
            out = chosen()
        finally:
            git("apply", patch)
        broke = [t for t in truth["per"][commit] if t not in known_red]
        missed = [t for t in broke if t not in out.why and t in out.files.get(t.split("::")[0], {t})]
        left, first = LIMIT_S, set()
        for test in sorted((t for t in out.why if t not in rest.why), key=lambda t: out.why[t][:2]):
            if out.why[test][1] <= left:  # As the command does: a slow test is passed over, a quick one after it still runs.
                left -= out.why[test][1]
                first.add(test)
        rows.append({"commit": commit, "new": sorted(set(out.why) - set(rest.why)), "missed": missed, "broke": broke,
                     "always": sum(t in rest.why for t in broke), "soon": bool(first & set(broke))})
    assert git("diff", "--quiet", "HEAD") == 0, f"{repo} was not put back"
    return len(rest.why), rest.fresh, rows


if __name__ == "__main__":
    work = Path(os.environ["WORK"])
    repos = [Path(r).resolve() for r in os.environ["REPOS"].split(":")]
    commits = list(json.loads((work / "truth.json").read_text())["per"])
    seconds = collections.Counter()
    for line in (work / "base.txt").read_text().splitlines():
        if m := re.match(r"([\d.]+)s (?:call|setup|teardown)\s+(\S.*)$", line):
            seconds[m[2]] += float(m[1])
    with multiprocessing.Pool(len(repos)) as pool:
        parts = pool.starmap(judge, [(repo, work, commits[i::len(repos)]) for i, repo in enumerate(repos)])
    rows = [row for part in parts for row in part[2]]
    total = sum(len(r["broke"]) for r in rows)
    assert total, "nothing was judged"
    print(f"nothing undone: {parts[0][0]} always run, {parts[0][1]} left out")
    print(f"{len(rows)} of {len(commits)} commits still undo; {total} broken tests, {sum(len(r['missed']) for r in rows)} missed, "
          f"{sum(r['always'] for r in rows)} chosen only because they always run")
    cost = sorted(sum(seconds[t] for t in r["new"]) for r in rows)
    print(f"beyond the always-run: median {statistics.median(len(r['new']) for r in rows)} tests; test-seconds of {sum(seconds.values()):.0f}: "
          f"median {statistics.median(cost):.0f}, p75 {cost[len(cost) * 3 // 4]:.0f}, p90 {cost[len(cost) * 9 // 10]:.0f}, mean {statistics.mean(cost):.0f}")
    breaking = [r for r in rows if r["broke"]]
    print(f"the first {LIMIT_S} s hold a test that breaks for {sum(r['soon'] for r in breaking)} of {len(breaking)} commits that break one")
    for row in rows:
        for test in row["missed"]:
            print("MISSED", row["commit"], test)
