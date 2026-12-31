"""Make what the lane comparison needs: one task per past fix, and the map of the tests at each task's start.

    engine/.venv/bin/python docs/research/data/2026-12-29-affected-tests/lane_tasks.py <worktree> <seed map> <out folder>

`<worktree>` is one `machine/scripts/worktree.py add` made: it is moved to each start commit in turn, newest first,
and each map starts as a copy of the one before, so a commit records only what differs. The prompt is the commit's
message and its change to the tests, the form in which the local model passed most tasks (`docs/research/
2026-11-local-coding-bench.md`, "test shown"). A start whose map exists is skipped, so a stopped run goes on.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[4]
sys.path[:0] = [str(ROOT / "machine/bench"), str(ROOT / "background")]
from affected import copy_map
from reconstruct import reconstruct_commit

COMMITS = ("08e6be52", "6f487a9e", "f4a154c8", "ca424c7f", "9a138e87", "1f40c328", "57c1fb54", "a8c0d2d7")
SHOWN = """

Your work is graded by this change to the tests: after you finish, these test files are replaced by the versions below \
and run, and they must pass along with the repository's other tests and lint. Write the code they call; editing the test \
files themselves changes nothing.

```diff
{diff}```"""


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True).stdout


def main(worktree, seed, out):
    worktree, last, out = Path(worktree).resolve(), Path(seed), Path(out)
    if not last.is_file():
        raise SystemExit(f"no map at {last}")
    (out / "maps").mkdir(parents=True, exist_ok=True)
    source = Path(git(worktree, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()).parent
    kept = []
    for short in COMMITS:
        golden = git(source, "rev-parse", short).strip()
        task = reconstruct_commit(source, golden)
        paths = git(source, "diff", "--name-only", task.start_sha, golden).splitlines()
        tests = [p for p in paths if Path(p).name.startswith("test_")]
        assert tests, f"{short} changed no test"
        prompt = task.prompt + SHOWN.format(diff=git(source, "diff", task.start_sha, golden, "--", *tests))
        kept.append({"source": "commit", "turn_id": golden, "repo": str(source), "start_sha": task.start_sha, "golden_commit": golden,
                     "prompt": prompt, "prompt_length": len(prompt), "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                     "diff_files": len(paths), "fidelity": task.fidelity, "task_type": "code"})
    (out / "taskset.json").write_text(json.dumps({"kept": kept, "rejected": {}}, indent=1))
    print(f"{len(kept)} tasks", flush=True)
    for record in kept:
        done = out / "maps" / f"{record['start_sha']}.sqlite"
        if not done.exists():
            began, making = time.time(), done.with_suffix(".making")
            if not making.exists():  # What a stopped run recorded is kept.
                copy_map(last, making)
            git(worktree, "checkout", "-q", "--detach", record["start_sha"])
            run = subprocess.run([str(source / "engine/.venv/bin/python"), str(ROOT / "background/affected.py"), "record", "--workers",
                                  os.environ.get("WORKERS", "3")], cwd=worktree, env={**os.environ, "PRONIS_TEST_MAP": str(making)},
                                 capture_output=True, text=True, check=False)
            print(record["turn_id"][:8], f"{time.time() - began:.0f} s", run.returncode, run.stdout.strip()[-200:], run.stderr[-300:], flush=True)
            if run.returncode:
                raise SystemExit(1)
            making.rename(done)
        last = done


if __name__ == "__main__":
    main(*sys.argv[1:])
