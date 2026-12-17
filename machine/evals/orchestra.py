"""Does a planned, tiered coding run beat one model doing the whole task alone?

Every arm works on its own git copy of `fixtures/ledger`, a small Python CLI whose
`TASK.md` asks for exact decimal amounts, list filters, budgets and a monthly report.
When the arm ends, `fixtures/ledger_hidden/check_acceptance.py` is copied into a second
copy of the result and run there. No agent ever sees that file, so no run can read,
edit or overfit its grader. The score is that suite's pass count.

Arms:

- `orchestrated` runs `background/coder.orchestrate`: a planner, tiered tasks with a
  judge and escalation, then a cleanup step.
- `solo:<tier>` hands one agent of that tier `TASK.md` and the whole job in one context.

`--selfcheck` proves the grader before any arm is believed: the untouched fixture must
fail some acceptance tests, and the reference solution must pass every one.

A `local` tier step needs `PRONIS_TOKEN` in the environment: the omp profile's key and the
policy hook's credential. Launch from a unit that reads the token itself, so it never
appears on a command line:

    systemd-run --user --wait --pipe --quiet /bin/sh -c \\
      'PRONIS_TOKEN="$(cat ~/.config/pronis/tokens/gateway)" exec <python> machine/evals/orchestra.py --arm solo:local'
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from openjarvis.core.pronis import home as pronis_home

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from background import coder  # noqa: E402

# The sandboxed grader bench grades its candidates with. Loaded by path under its own name:
# this directory has a `run.py` too, and bench's modules import each other by bare name.
BENCH = ROOT / "machine" / "bench"
sys.path.append(str(BENCH))
_spec = importlib.util.spec_from_file_location("pronis_bench_run", BENCH / "run.py")
bench_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench_run)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
FIXTURE = FIXTURES / "ledger"
HIDDEN = FIXTURES / "ledger_hidden" / "check_acceptance.py"
SOLUTION = FIXTURES / "ledger_solution" / "ledger"
#: The acceptance suite's size once parametrised. A graded run that collects any other
#: number broke collection, and must not read as a partial pass.
EXPECTED = 21

#: An interpreter that has pytest. The box's system python has none, so this venv's bin
#: is also put first on PATH for the agents, whose own `python -m pytest` must work.
PYTHON = ROOT / "engine" / ".venv" / "bin" / "python"
CHECK = [str(PYTHON), "-m", "pytest", "-q", "-p", "no:cacheprovider"]
OUT = pronis_home("state") / "orchestra"
SKIP = shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache")

SOLO_PROMPT = """Do the task below in this repository, completely. Run the tests with
`{check}`: a bare `python` here may have no pytest. When you are done, reply with a short
report: what you changed and how you checked it.

{goal}"""


def prepare(dest: Path) -> Path:
    """A fresh git copy of the fixture, committed, with Python's own debris ignored so a
    test run never reads as a change."""
    shutil.copytree(FIXTURE, dest, ignore=SKIP)
    coder.git(dest, "init", "-q")
    with (dest / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("__pycache__/\n.pytest_cache/\nledger.json\n")
    coder.commit(dest, "fixture")
    return dest


def grade(repo: Path, into: Path) -> dict:
    """Run the hidden suite against a copy of `repo`, leaving the run's own tree alone.

    Collected by explicit path with the fixture's settings restated on the command line,
    so an agent that deleted `pytest.ini` or `tests/` is graded on its code, not locked out
    of the grade. The agent's code runs in bench's sandbox: no network, no token in its
    environment, only the copy writable. Its own `conftest.py` files are removed first, so
    none can change the hidden suite's settings or outcome."""
    shutil.copytree(repo, into, ignore=SKIP)
    for conftest in into.rglob("conftest.py"):
        conftest.unlink()
    (into / "tests").mkdir(exist_ok=True)
    shutil.copy(HIDDEN, into / "tests" / HIDDEN.name)
    proc = bench_run._check(
        [*CHECK, "-o", "python_files=check_*.py", f"tests/{HIDDEN.name}"],
        into,
        {"PYTHONPATH": str(into), "PYTHONDONTWRITEBYTECODE": "1"},
        timeout=300,
    )
    tail = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
    counts = {word: int(n) for n, word in re.findall(r"(\d+) (passed|failed|errors?)", tail)}
    passed = counts.get("passed", 0)
    failed = counts.get("failed", 0) + counts.get("error", 0) + counts.get("errors", 0)
    return {"passed": passed, "failed": failed, "collected": passed + failed, "summary": tail}


def selfcheck(work: Path) -> dict:
    raw = grade(prepare(work / "raw"), work / "raw-graded")
    solved = prepare(work / "solved")
    for source in SOLUTION.glob("*.py"):
        shutil.copy(source, solved / "ledger" / source.name)
    reference = grade(solved, work / "solved-graded")
    ok = (
        raw["collected"] == EXPECTED
        and raw["failed"] > 0
        and reference["passed"] == EXPECTED
    )
    return {"ok": ok, "untouched": raw, "reference": reference}


def run_arm(arm: str, out: Path, catalogue: coder.Catalogue, max_time_s: int) -> dict:
    stamp = time.strftime("%Y%m%dT%H%M%S")
    base = out / f"{stamp}-{arm.replace(':', '-')}"
    repo = prepare(base / "repo")
    goal = (repo / "TASK.md").read_text()
    sessions = base / "sessions"
    started = time.monotonic()

    if arm == "orchestrated":
        result = coder.orchestrate(
            goal, cwd=repo, session_dir=sessions, catalogue=catalogue, check=CHECK, max_time_s=max_time_s
        )
        detail = result.as_dict()
    elif arm.startswith("solo:"):
        tier = catalogue.tier(arm.removeprefix("solo:"))
        step = coder.run_tier(
            tier, SOLO_PROMPT.format(goal=goal, check=shlex.join(CHECK)), cwd=repo, session_dir=sessions,
            max_time_s=max_time_s,
        )
        coder.commit(repo, f"solo {tier.name}")
        detail = {"step": coder.step_dict(step), "cost_usd": step.cost_usd}
    else:
        raise SystemExit(f"unknown arm {arm!r}: use `orchestrated` or `solo:<tier>`")

    graded = grade(repo, base / "graded")
    row = {
        "arm": arm,
        "started": stamp,
        "seconds": round(time.monotonic() - started, 1),
        "score": f"{graded['passed']}/{EXPECTED}",
        "grade": graded,
        "detail": detail,
        "repo": str(repo),
    }
    (base / "result.json").write_text(json.dumps(row, indent=2))
    with (out / "results.jsonl").open("a") as fh:
        fh.write(json.dumps(row) + "\n")
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--arm", action="append", default=[], help="orchestrated | solo:<tier>; repeatable")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--tiers", type=Path, help="the tier catalogue (default: $PRONIS_TIERS_FILE, else tiers.toml)")
    parser.add_argument("--max-time", type=int, default=1200, help="seconds per agent step")
    parser.add_argument("--selfcheck", action="store_true", help="prove the grader, run no arm")
    args = parser.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    report = selfcheck(args.out / f"selfcheck-{time.strftime('%Y%m%dT%H%M%S')}")
    print(json.dumps({"selfcheck": report}, indent=2))
    if not report["ok"]:
        return 2
    if args.selfcheck:
        return 0

    os.environ["PATH"] = f"{PYTHON.parent}{os.pathsep}{os.environ.get('PATH', '')}"
    catalogue = coder.load_catalogue(args.tiers)
    for arm in args.arm:
        row = run_arm(arm, args.out, catalogue, args.max_time)
        print(json.dumps({k: row[k] for k in ("arm", "score", "seconds", "repo")}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
