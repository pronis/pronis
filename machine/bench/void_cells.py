"""Move a plan's crowded cells out of its results file, so `plan.py` runs them again.

A cell is crowded in either of two ways. Another job's requests reached the model box between its
calls and none but a few of its calls were served from the KV cache: with one llama-server slot,
each such request evicts the agent's cache, and every later call prefills its whole conversation
again (run K, 2026-11-19, a classify job: 0 cache hits on every call, against 22 of 23 to 66 of 67
in clean cells). Or other callers held the box for a quarter of its clock or more (`other_held_s`,
twice over, as the box rests as long as each call worked): it waited at the box's gate, so its
clock measured the queue (run M, 2026-11-20). Such a cell measures the box's other load, not the model.
A cell is cut when hai-context cut one of its calls for the owner's own request (`owner_first`): the
agent read the refusal as the end and stopped (run R, 2026-11-28: three cells ended after 20 s to
9 minutes). A cut cell is voided whatever its result, so the reruns favour no outcome.
A cell is unloaded when the box answered one of its calls 404 "is not loaded": its model was swapped
out under the run (owner_swap), and the agent ended without it (run R's reruns, 2026-11-28: 3 s, no edit).
A cell is unanswered when the box answered none of its calls: its first request waited out the cell's
whole clock behind another caller (run W, 2026-12-02: a scheduler request held the box for two hours,
then its rest, and seven cells ran 30 minutes each with no reply).
Its row is appended to `--void` and dropped from the results file, written atomically.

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
    cold = trace["calls"] > 0 and trace["other_calls"] > 0 and trace["cache_hit_calls"] * 2 < trace["calls"]
    # Others held the box for a quarter of the cell's clock or more: the box rests as long as each
    # call worked, so each costs the agent twice its length (run M, 2026-11-20: 49% beside the
    # engine's calls, 9 calls in 32 minutes).
    held = trace.get("other_held_s", 0)
    starved = trace["calls"] > 0 and held > 0 and 2 * held >= 0.25 * float(trace.get("wall_clock_s") or 0)
    return cold or starved


def unanswered(trace: dict) -> bool:
    return trace["calls"] == 0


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
        why = ""
        if ours and row.get("ts", "") >= args.since:
            trace = cells.rebuild(row, prompts.get(row["turn_id"], ""), args.db)
            why = ("crowded" if crowded(trace) else "cut" if trace.get("cut_calls")
                   else "unloaded" if trace.get("unloaded_calls")
                   else "unanswered" if unanswered(trace) else "")
        (moved if why else keep).append(line)
        if why:
            print(f"{why}: {row['variant']} {row['turn_id'][:7]} r{row.get('repeat', 0)} {row['ts']}")
    print(f"{len(moved)} voided of {mine} rows of {plan.name}")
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
    waited = {"calls": 9, "cache_hit_calls": 6, "other_calls": 53, "wall_clock_s": 1923}
    assert crowded({**waited, "other_held_s": 935}) and not crowded({**waited, "other_held_s": 83})
    assert not crowded({"calls": 0, "cache_hit_calls": 0, "other_calls": 0, "wall_clock_s": 600, "other_held_s": 300})
    assert unanswered({"calls": 0, "wall_clock_s": 1803}) and not unanswered({"calls": 3, "wall_clock_s": 80})
    sys.exit(main())
