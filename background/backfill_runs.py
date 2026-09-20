"""One-shot: put the bench arms that ran before `coder.RUNS` existed into it.

`run_tier` records every run it launches from 2026-09-18 on. The arms
`machine/evals/orchestra.py` ran before that are not lost — each one's
`result.json` carries the cost its runner reported, and `results.jsonl` collects
them — so this reads that file and appends the rows the panel would otherwise
never see ($1.53 of OpenRouter credit, spent on the morning of 2026-09-18).

Safe to run twice: a run already in `runs.jsonl` under the same session path is
skipped. The `orchestrated` arm has many steps and no single one to attribute, so
it is left out rather than guessed at.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from background.coder import RUNS  # noqa: E402

RESULTS = Path.home() / ".local" / "state" / "hai" / "orchestra" / "results.jsonl"


def rows_to_add(results: Path, runs: Path) -> list[dict]:
    seen = set()
    if runs.exists():
        seen = {
            json.loads(line).get("session")
            for line in runs.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
    out = []
    for line in results.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        result = json.loads(line)
        step = (result.get("detail") or {}).get("step") or {}
        if not step or step.get("session") in seen:
            continue
        stamp = result["started"]  # 20260918T105407, this box's local time
        out.append(
            {
                "at": f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}",
                "tier": step.get("tier", ""),
                "runner": "omp",
                # These arms ran before D.43 put the cloud tiers behind
                # hai-context, so they called OpenRouter directly and left no
                # ledger row. Unfenced: the panel's day total must include them.
                "fenced": False,
                "model": "",
                "cost_usd": step.get("cost_usd", 0.0),
                "seconds": step.get("seconds", 0.0),
                "session": step.get("session"),
                "backfilled": "machine/evals/orchestra.py results.jsonl",
            }
        )
    return out


def main() -> int:
    rows = rows_to_add(RESULTS, RUNS)
    RUNS.parent.mkdir(parents=True, exist_ok=True)
    with RUNS.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    print(f"{len(rows)} rows, ${sum(r['cost_usd'] for r in rows):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
