"""BG3 idle-lane entrypoint: run the next unfinished slice of a bench plan.

`plan.py run_plan()` executes a whole turns x variants x repeats matrix —
hours of real `claude -p` runs for a full plan. `background/runner.py`
subprocesses a job's entrypoint and waits for it, so a job that ran the
whole matrix would block every other idle job behind it for that long. This
script runs exactly one missing cell of the plan named by `--plan` and
exits — `run_plan(..., max_cells=1)`, X5's resume support (`results.jsonl`)
is what lets the next tick pick up the next cell with no progress store of
its own.

Money safety is two layers already in place, not a third one built here:
`HarnessCandidate.max_budget_usd` (2.0 by default) caps the one `claude -p`
run a slice makes, and the `soft-budget` gate on this job's `jobs.toml`
entry — checked by `runner.py` before this script is even started — stops
the whole job, this slice included, once the day's token budget is spent.

No task set built from real transcripts is ever committed (`plan.py`'s own
docstring), so `--plan` names a file that doesn't exist yet on a fresh
checkout. That's not an error: this exits 0 having spent nothing, the same
as a plan whose matrix is already complete, until the owner drops a real
plan at `DEFAULT_PLAN`.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Callable

from candidate import Candidate
from plan import Variant, harness_candidate, load_plan, plan_rows, read_rows, report, run_plan

DEFAULT_PLAN = Path(__file__).resolve().parent / "plan.toml"


def run_one_slice(
    plan_path: Path,
    *,
    candidate_factory: Callable[[Variant], Candidate] = harness_candidate,
) -> str:
    """Run the next unfinished cell of the plan at `plan_path`, or nothing.
    Returns a one-line human-readable summary; never raises for the two
    "nothing to spend" cases (no plan file, plan already complete).
    `candidate_factory` defaults to the real `claude -p` harness; tests
    inject a stub, the same way `run_plan`'s own tests do."""
    if not plan_path.is_file():
        return f"no plan at {plan_path}, nothing to run"
    plan = load_plan(plan_path)
    before = len(plan_rows(plan, read_rows(plan.results)))
    rows = run_plan(plan, candidate_factory=candidate_factory, max_cells=1)
    if len(rows) == before:
        return f"{plan.name}: no unfinished cell left, nothing spent"
    plan.report.parent.mkdir(parents=True, exist_ok=True)
    plan.report.write_text(report(plan, rows))
    return f"{plan.name}: ran 1 cell, {len(rows)} rows total -> {plan.results}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    args = ap.parse_args(argv)
    print(run_one_slice(args.plan))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
