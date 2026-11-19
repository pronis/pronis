"""Move a plan's crowded cells out of its results file, so `plan.py` runs them again.

A cell is crowded when another job's requests reached the model box between its calls and none
but a few of its calls were served from the KV cache: with one llama-server slot, each such request evicts
the agent's cache, and every later call prefills its whole conversation again (run K, 2026-11-19,
a classify job: 0 cache hits on every call, against 22 of 23 to 66 of 67 in clean cells). Such a
cell measures the box's other load, not the model. Its row is appended to `--void` and dropped
from the results file, written atomically.

    python void_cells.py <plan.toml> --void <file.jsonl> [--since 2026-11-19T08:00] [--dry-run]

Run it only while no `plan.py` writes the same results file.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import cells


def crowded(trace: dict) -> bool:
    # Clean cells read 95 to 100% of their calls from the cache; a crowded one almost none.
    return trace["calls"] > 0 and trace["other_calls"] > 0 and trace["cache_hit_calls"] * 2 < trace["calls"]


def main(argv: list[str] | None = None) -> int:
    import plan as plans

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", type=Path)
    ap.add_argument("--void", type=Path, required=True)
    ap.add_argument("--since", default="", help="only rows written at or after this UTC time")
    ap.add_argument("--db", type=Path, default=cells.DB)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    plan = plans.load_plan(args.plan)
    prompts = cells._prompts(plan)
    keep, moved, mine = [], [], 0
    for line in plan.results.read_text(encoding="utf-8").splitlines(keepends=True):
        row = json.loads(line) if line.strip() else {}
        ours = bool(plans.plan_rows(plan, [row])) and not row["variant"].startswith("(")
        mine += ours
        hit = (ours and row.get("ts", "") >= args.since
               and crowded(cells.rebuild(row, prompts.get(row["turn_id"], ""), args.db)))
        (moved if hit else keep).append(line)
        if hit:
            print(f"crowded: {row['variant']} {row['turn_id'][:7]} r{row.get('repeat', 0)} {row['ts']}")
    print(f"{len(moved)} crowded of {mine} rows of {plan.name}")
    if moved and not args.dry_run:
        with args.void.open("a", encoding="utf-8") as handle:
            handle.writelines(moved)
        tmp = plan.results.with_name(plan.results.name + ".tmp")
        tmp.write_text("".join(keep), encoding="utf-8")
        os.replace(tmp, plan.results)
    return 0


if __name__ == "__main__":
    assert crowded({"calls": 20, "cache_hit_calls": 0, "other_calls": 26})
    assert not crowded({"calls": 35, "cache_hit_calls": 34, "other_calls": 9})  # a guest's call, cache kept
    assert not crowded({"calls": 0, "cache_hit_calls": 0, "other_calls": 3})
    assert crowded({"calls": 41, "cache_hit_calls": 1, "other_calls": 40})  # the first call after a restart hit
    sys.exit(main())
