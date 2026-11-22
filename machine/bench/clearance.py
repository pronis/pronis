"""Fold measured coding results per model and kind, and print the `capabilities.json`
line the owner could apply to clear a model for `code` (D.150, fleet plan chunk 7).

Nothing here writes that file and nothing clears a model on its own: this prints the
evidence and a suggestion. Two sources, both read-only:

- bench results (`plan.read_rows`): the part of a row's `model` after `@` is a tier of
  `background/tiers.toml`, read here for the model it serves; `(golden)` and `(start)`
  rows are the grader's controls, not a model's attempts. A `code` or `test` task is `code`.
- the coding lane's ledger (`track_record.load_rows`): a pass is `check == "pass"` and
  `verdict == "keep"`, as `tier_selection.fold_tiers` counts it; `answered_by` wins over `model`.

A model's id is its last path part (`modeltier._name`), the key hai-context matches.

    EvolveJarvis/.venv/bin/python machine/bench/clearance.py [--results PATH ...]
        [--usage DIR] [--min-runs N] [--min-pass X]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "background"), str(ROOT / "hai-context" / "src")]

from plan import read_rows  # noqa: E402
from track_record import load_rows  # noqa: E402
from hai_context import modeltier  # noqa: E402
from hai_context.identity import KINDS  # noqa: E402

PUBLISHED = ROOT / "docs/research/data/2026-11-local-coding-bench/results.jsonl"
USAGE = ROOT / ".hai-shared/usage"
TIERS = ROOT / "background/tiers.toml"
CONTROLS = {"(golden)", "(start)"}
# Both bench task types test code work. The ledger's rows are lane runs, all code.
BENCH_KINDS = {"code": "code", "test": "code"}
CLOUD = re.compile(r"^(claude|sonnet|opus|haiku|fable)")


def _id(model: str) -> str:
    return modeltier._name(model)


def tier_models(path: Path = TIERS) -> dict[str, str]:
    """`{tier: model id}`: `hai/box/tiiny/Qwen/Qwen3.6-35B-A3B` is `qwen3.6-35b-a3b`. A tier
    that names a route (`hai/any-local`) stays under that name: the box it picked is not
    recorded in a bench row."""
    tiers = tomllib.loads(path.read_text(encoding="utf-8")).get("tiers") or {}
    return {name: _id(str(raw["model"])) for name, raw in tiers.items() if raw.get("model")}


def bench_runs(rows: list[dict], tiers: dict[str, str]) -> list[tuple[str, str, bool, bool]]:
    """`(model id, kind, passed, cloud)` per model attempt. `agent/planned-test@tiiny+test-by-x`
    and `...@tiiny+context` are the alias `tiiny`; a cloud model that only wrote the test
    does not answer."""
    out = []
    for row in rows:
        model = row.get("model")
        kind = BENCH_KINDS.get(row.get("task_type"))
        if not isinstance(model, str) or model in CONTROLS or not kind or "@" not in model:
            continue
        alias = model.rpartition("@")[2].partition("+")[0]
        name = tiers.get(alias, alias)
        out.append((name, kind, row.get("resolved") is True, bool(CLOUD.match(name))))
    return out


def ledger_runs(rows: list[dict]) -> list[tuple[str, str, bool, bool]]:
    out = []
    for row in rows:
        model = row.get("answered_by") or row.get("model")
        if not isinstance(model, str) or not model:
            continue
        name = _id(model[4:] if model.startswith("hai/") else model)
        cloud = row.get("runner") == "claude" or bool(CLOUD.match(name))
        out.append((name, "code", row["check"] == "pass" and row["verdict"] == "keep", cloud))
    return out


def fold(runs) -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    for model, kind, passed, cloud in runs:
        entry = out.setdefault((model, kind), {"runs": 0, "passes": 0, "cloud": False})
        entry["runs"] += 1
        entry["passes"] += passed
        entry["cloud"] |= cloud
    return out


def current_kinds(model: str) -> list[str]:
    """What hai-context clears this model for today, the owner's file included."""
    return [k for k in KINDS if modeltier.cleared(model, k)]


def judge(model: str, kind: str, entry: dict, min_runs: int, min_pass: float):
    """`(message, kinds or None)`: kinds is the list to put in `capabilities.json`."""
    runs, passes = entry["runs"], entry["passes"]
    if entry["cloud"]:
        return "a cloud model: hai-context's table governs local models, no line", None
    if runs < min_runs:
        return f"not enough runs to clear for {kind} (need {min_runs})", None
    have = current_kinds(model)
    if passes / runs < min_pass:
        return f"not cleared for {kind}", [k for k in have if k != kind]
    return f"cleared for {kind}", [k for k in KINDS if k in have or k == kind]


def report(folded: dict, min_runs: int, min_pass: float) -> tuple[list[str], dict]:
    lines, models = [], {}
    for (model, kind), entry in sorted(folded.items()):
        runs, passes = entry["runs"], entry["passes"]
        lines.append(f"{model}  {kind}: {passes}/{runs} ({100 * passes / runs:.0f}%)")
        message, kinds = judge(model, kind, entry, min_runs, min_pass)
        lines.append(f"  {message}")
        if kinds is not None:
            models[model] = kinds
            lines.append("  " + json.dumps({"models": {model: kinds}}))
    return lines, models


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", type=Path, nargs="+", default=[PUBLISHED])
    ap.add_argument("--usage", type=Path, default=USAGE)
    ap.add_argument("--min-runs", type=int, default=20)
    ap.add_argument("--min-pass", type=float, default=0.5)
    args = ap.parse_args(argv)
    tiers = tier_models()
    runs = [r for path in args.results for r in bench_runs(read_rows(path), tiers)]
    runs += ledger_runs(load_rows(args.usage))
    if not runs:
        print("no measured runs found", file=sys.stderr)
        return 1
    lines, models = report(fold(runs), args.min_runs, args.min_pass)
    print("\n".join(lines))
    if models:
        print("\nWhole file (WARNING: this replaces ~/.config/hai/capabilities.json, merge by hand if you have one):")
        print(json.dumps({"models": models}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
