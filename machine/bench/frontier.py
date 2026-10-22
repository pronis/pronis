"""Pick the frontier of a calibration run: tasks the cheap configuration mostly
fails and the ceiling can solve.

A task whose start state already passes is trivial. A task the cheap lane already passes cannot show what a setup unlocks (it
saturates), and one even the ceiling fails is impossible or has a broken
grader. Only what is left can flip, so the real plan runs on that set alone.

Reads the calibration plan's results through `plan.py`'s own parser and writes a
task set in the shape `plan.load_tasks` reads: `taskset.py`'s `{"kept", "rejected"}`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from plan import GOLDEN, START, PlanError, load_plan, load_tasks, plan_rows, read_rows, task_counts

DEFAULT_MAX_PASS = 0.34


def select(
    taskset: dict,
    counts: dict[str, dict[str, tuple[int, int]]],
    cheap: str,
    ceiling: str,
    max_pass: float,
) -> tuple[dict, dict[str, str]]:
    """The task set cut to its frontier, and {turn_id: reason} for every drop."""
    kept, dropped = [], {}
    for record in taskset["kept"]:
        by = counts.get(record["turn_id"], {})
        low, top = by.get(cheap), by.get(ceiling)
        if not low or not top:
            dropped[record["turn_id"]] = "not run on both"
        elif START not in by:
            dropped[record["turn_id"]] = "start state not checked"
        elif by[START][0]:
            dropped[record["turn_id"]] = "trivial (start state passes)"
        elif not by.get(GOLDEN, (0, 0))[0]:
            dropped[record["turn_id"]] = "grader fails the golden patch"
        elif low[0] / low[1] > max_pass:
            dropped[record["turn_id"]] = f"saturated (cheap {low[0]}/{low[1]})"
        elif top[0] == 0:
            dropped[record["turn_id"]] = f"ceiling failed ({top[0]}/{top[1]})"
        else:
            kept.append(record)
    return {**taskset, "kept": kept}, dropped


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("plan", type=Path, help="the calibration plan TOML")
    ap.add_argument("--cheap", required=True, help="variant name of the cheap configuration")
    ap.add_argument("--ceiling", required=True, help="variant name of the ceiling (e.g. Opus alone)")
    ap.add_argument("--max-pass", type=float, default=DEFAULT_MAX_PASS,
                    help="highest cheap pass rate still counted as frontier (default %(default)s)")
    ap.add_argument("--out", type=Path, help="write the frontier task set here (else stdout)")
    args = ap.parse_args(argv)
    try:
        plan = load_plan(args.plan)
        load_tasks(plan.taskset)  # same validation the real run applies
    except PlanError as exc:
        print(f"bad plan: {exc}", file=sys.stderr)
        return 2
    names = {v.name for v in plan.variants}
    for flag, name in (("--cheap", args.cheap), ("--ceiling", args.ceiling)):
        if name not in names:
            print(f"{flag} {name!r} is not a variant of the plan: {sorted(names)}", file=sys.stderr)
            return 2
    counts = task_counts(plan_rows(plan, read_rows(plan.results)))
    frontier, dropped = select(json.loads(plan.taskset.read_text()), counts, args.cheap, args.ceiling, args.max_pass)
    for turn, reason in dropped.items():
        print(f"dropped {turn}: {reason}", file=sys.stderr)
    print(f"frontier={len(frontier['kept'])} dropped={len(dropped)}", file=sys.stderr)
    text = json.dumps(frontier, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
