"""Compare two planners' plans for the same tasks, by code: what each plan names and how.

Reads the `plans` files a `write_plans` lane variant wrote (goal to planner reply) and the task
set they were planned from, and prints one TSV row per task and planner:

    EvolveJarvis/.venv/bin/python machine/bench/plan_compare.py TASKSET opus=plansN-opus.json tiiny=plansN-tiiny.json

Columns: the plan's task count, its instructions' total length, the repository files it names
(a path in the task's start commit), how many of the golden commit's
files are among them, test files named, backticked names (functions, keys, flags) and how many
of them appear in the golden diff's changed lines, the skill named, and whether the plan asks
for a failing test first. A planner that did not plan a goal gets a row saying so.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

TEST_FIRST = re.compile(r"\b(failing test|test first|test-first|write (a|the) test)\b", re.IGNORECASE)
BACKTICKED = re.compile(r"`([^`\n]{2,80})`")
HEADER = ("task\tplanner\ttasks\tinstruction_chars\tfiles_named\tgolden_named\tgolden_files\ttest_files_named\t"
          "names\tnames_in_golden_diff\tskill\ttest_first")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def plan_row(text: str, files: set[str], golden: set[str], golden_diff: str) -> dict:
    """What one planner reply names, against the repository and the golden commit."""
    tasks = json.loads(text)["tasks"]
    body = "\n".join(t.get("instruction", "") for t in tasks)
    named = {f for f in files if f in body}
    names = {n.strip() for n in BACKTICKED.findall(body)} - named
    return {
        "tasks": len(tasks),
        "instruction_chars": len(body),
        "files_named": len(named),
        "golden_named": len(named & golden),
        "golden_files": len(golden),
        "test_files_named": sum(1 for f in named if re.search(r"(^|/)tests?(/|_)|_test\.", f)),
        "names": len(names),
        "names_in_golden_diff": sum(1 for n in names if n in golden_diff),
        "skill": ",".join(t["skill"] for t in tasks if t.get("skill")) or "-",
        "test_first": bool(TEST_FIRST.search(body)),
    }


def main(argv: list[str]) -> int:
    taskset, pairs = Path(argv[0]), [a.split("=", 1) for a in argv[1:]]
    data = json.loads(taskset.read_text(encoding="utf-8"))
    plans = {name: json.loads(Path(path).expanduser().read_text(encoding="utf-8")) for name, path in pairs}
    print(HEADER)
    for record in data.get("kept", data if isinstance(data, list) else []):
        repo, start, gold = Path(record["repo"]), record["start_sha"], record["golden_commit"]
        files = set(_git(repo, "ls-tree", "-r", "--name-only", start).split())
        golden = set(_git(repo, "diff", "--name-only", start, gold).split())
        changed = "\n".join(ln for ln in _git(repo, "diff", start, gold).splitlines()
                            if ln[:1] in "+-" and ln[:3] not in ("+++", "---"))
        for name, by_goal in plans.items():
            text = by_goal.get(record["prompt"])
            if text is None:
                print(f"{record['turn_id'][:7]}\t{name}\tnot planned")
                continue
            row = plan_row(text, files, golden, changed)
            print("\t".join([record["turn_id"][:7], name, *(str(v) for v in row.values())]))
    return 0


def _selfcheck() -> None:
    text = json.dumps({"tasks": [{"title": "t", "instruction": "In `serve.py` change `set_name` and add a "
                                  "failing test in tests/test_serve.py first; also read README.md."}]})
    row = plan_row(text, {"serve.py", "tests/test_serve.py", "README.md", "other.py"},
                   {"serve.py", "tests/test_serve.py"}, "+    set_name('hai-whisper')")
    assert row["files_named"] == 3 and row["golden_named"] == 2 and row["test_files_named"] == 1, row
    assert row["names"] == 1 and row["names_in_golden_diff"] == 1 and row["test_first"], row


if __name__ == "__main__":
    _selfcheck()
    sys.exit(main(sys.argv[1:]))
