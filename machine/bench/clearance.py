"""Fold measured coding results per model and kind, and print the `capabilities.json`
line the owner could apply to clear a model for `code` (D.150, fleet plan chunk 7).

Nothing here writes that file and nothing clears a model on its own: this prints the
evidence and a suggestion. Two sources, both read-only:

- bench results (`plan.read_rows`): the part of a row's `model` after `@` is a tier of
  `background/tiers.toml`, read here for the model it serves; `(golden)` and `(start)`
  rows are the grader's controls, not a model's attempts. A `code` or `test` task is `code`.
- the coding lane's ledger (`track_record.load_rows`): a pass is `check == "pass"` and
  `verdict == "keep"`, as `tier_selection.fold_tiers` counts it; `answered_by` wins over `model`.

A model's id is its last path part (`modeltier._name`), the key context matches.

    engine/.venv/bin/python machine/bench/clearance.py [--results PATH ...]
        [--usage DIR] [--min-runs N] [--min-pass X] [--json]

A bench row's setup is the part of its `model` before `@` (`agent/told`); a ledger row's is
`lane`. Rates are folded per model, setup and kind and shown per setup, but the verdict and
the suggested line use only the lane's rows and `JUDGED_SETUP`'s; the other setups are evidence.
`--json` prints `{"models": {id: {kinds, source, setups, verdict, suggested}}}` and nothing else.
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
sys.path[:0] = [str(HERE), str(ROOT / "background"), str(ROOT / "context" / "src")]

from plan import read_rows  # noqa: E402
sys.path.insert(0, str(ROOT))
from machine import box_paths  # noqa: E402
from track_record import load_rows  # noqa: E402
from context import modeltier  # noqa: E402
from context.identity import KINDS  # noqa: E402

PUBLISHED = ROOT / "docs/research/data/2026-11-local-coding-bench/results.jsonl"
USAGE = box_paths.shared(ROOT, "usage")
TIERS = ROOT / "background/tiers.toml"
CONTROLS = {"(golden)", "(start)"}
# Both bench task types test code work. The ledger's rows are lane runs, all code.
BENCH_KINDS = {"code": "code", "test": "code"}
#: The bench setup the verdict rests on: omp told its sandbox with the lane's own `agent_context`
#: text, the nearest bench variant to the lane's omp runner (research/2026-11-local-coding-bench.md,
#: run G: "The text it was given is the one the coding lane already gives its own agents").
JUDGED_SETUP = "agent/told"
#: The setup name of a ledger row: a real lane run.
LANE = "lane"
CLOUD = re.compile(r"^(claude|sonnet|opus|haiku|fable)")


def _id(model: str) -> str:
    return modeltier._name(model)


#: The model a tier alias named until the day its tier moved to another: a bench row records the alias,
#: never the model, so the new model must not take the old one's results. A row with no `ts` predates it.
ALIAS_UNTIL = {tier: ("2026-12-12", "qwen3.6-35b-a3b") for tier in (
    "tiiny", "tiiny-think", "tiiny-helped", "tiiny-60", "tiiny-reply16k", "tiiny-greenfield")}


def tier_models(path: Path = TIERS) -> dict[str, str]:
    """`{tier: model id}`: `hai/box/tiiny/Qwen/Qwen3.6-35B-A3B` is `qwen3.6-35b-a3b`. A tier
    that names a route (`hai/any-local`) stays under that name: the box it picked is not
    recorded in a bench row."""
    tiers = tomllib.loads(path.read_text(encoding="utf-8")).get("tiers") or {}
    return {name: _id(str(raw["model"])) for name, raw in tiers.items() if raw.get("model")}


def bench_runs(rows: list[dict], tiers: dict[str, str]) -> list[tuple[str, str, str, bool, bool]]:
    """`(model id, setup, kind, passed, cloud)` per model attempt. The setup is the part of the
    row's `model` before `@` (`agent/told`, `cli/pi:pi`). `agent/planned-test@tiiny+test-by-x`
    and `...@tiiny+context` are the alias `tiiny`; a lane cell `lane/x@opus+tiiny` is its coder
    `tiiny`; a cloud model that only wrote the test
    does not answer."""
    out = []
    for row in rows:
        model = row.get("model")
        kind = BENCH_KINDS.get(row.get("task_type"))
        if not isinstance(model, str) or model in CONTROLS or not kind or "@" not in model:
            continue
        setup, _, alias = model.partition("@")
        # A lane cell is `@<planner>+<coder>` (candidate.py): its coder wrote the fix.
        alias = alias.partition("+")[2 if setup.startswith("lane/") else 0]
        until, before = ALIAS_UNTIL.get(alias, ("", ""))
        ts = row.get("ts")
        name = before if until and not (isinstance(ts, str) and ts >= until) else tiers.get(alias, alias)
        out.append((name, setup, kind, row.get("resolved") is True, bool(CLOUD.match(name))))
    return out


def ledger_runs(rows: list[dict]) -> list[tuple[str, str, str, bool, bool]]:
    out = []
    for row in rows:
        model = row.get("answered_by") or row.get("model")
        if not isinstance(model, str) or not model:
            continue
        name = _id(model[4:] if model.startswith("hai/") else model)
        cloud = row.get("runner") == "claude" or bool(CLOUD.match(name))
        out.append((name, LANE, "code", row["check"] == "pass" and row["verdict"] == "keep", cloud))
    return out


def fold(runs) -> dict[tuple[str, str, str], dict]:
    """`{(model, setup, kind): {runs, passes, cloud}}`."""
    out: dict[tuple[str, str, str], dict] = {}
    for model, setup, kind, passed, cloud in runs:
        entry = out.setdefault((model, setup, kind), {"runs": 0, "passes": 0, "cloud": False})
        entry["runs"] += 1
        entry["passes"] += passed
        entry["cloud"] |= cloud
    return out


def judged(folded: dict, model: str, kind: str) -> dict:
    """The rows the verdict rests on: the lane's own and the judged bench setup's, pooled.
    Every other setup is evidence only. `cloud` is true if any setup saw the model as cloud."""
    entry = {"runs": 0, "passes": 0, "cloud": False}
    for (m, setup, k), e in folded.items():
        if m == model and k == kind:
            entry["cloud"] |= e["cloud"]
            if setup in (JUDGED_SETUP, LANE):
                entry["runs"] += e["runs"]
                entry["passes"] += e["passes"]
    return entry


def judge(model: str, kind: str, entry: dict, min_runs: int, min_pass: float):
    """`(message, kinds or None)`: kinds is the list to put in `capabilities.json`."""
    runs, passes = entry["runs"], entry["passes"]
    if entry["cloud"]:
        return "a cloud model: context's table governs local models, no line", None
    if runs < min_runs:
        return f"not enough runs to clear for {kind} (need {min_runs})", None
    have = sorted(modeltier.clearance(model)[0], key=KINDS.index)
    if passes / runs < min_pass:
        return f"not cleared for {kind}", [k for k in have if k != kind]
    return f"cleared for {kind}", [k for k in KINDS if k in have or k == kind]


def _rate(entry: dict) -> str:
    runs, passes = entry["runs"], entry["passes"]
    return f"{passes}/{runs}" + (f" ({100 * passes / runs:.0f}%)" if runs else "")


def report(folded: dict, min_runs: int, min_pass: float) -> tuple[list[str], dict]:
    lines, models = [], {}
    for model, kind in sorted({(m, k) for m, _, k in folded}):
        entry = judged(folded, model, kind)
        lines.append(f"{model}  {kind}: {_rate(entry)} on {JUDGED_SETUP} + {LANE}")
        for (m, setup, k), e in sorted(folded.items()):
            if m == model and k == kind:
                role = "judged" if setup in (JUDGED_SETUP, LANE) else "evidence"
                lines.append(f"  {setup}: {_rate(e)} [{role}]")
        message, kinds = judge(model, kind, entry, min_runs, min_pass)
        lines.append(f"  {message}")
        if kinds is not None:
            models[model] = kinds
            lines.append("  " + json.dumps({"models": {model: kinds}}))
    return lines, models


def as_json(folded: dict, min_runs: int, min_pass: float) -> dict:
    """The cockpit panel's input: per model what it is cleared for now, the counts per setup
    and kind, and the verdict on `code` with the kinds to set (null when none is suggested)."""
    out = {}
    for model in sorted({m for m, _, _ in folded}):
        kinds, source = modeltier.clearance(model)
        message, suggested = judge(model, "code", judged(folded, model, "code"), min_runs, min_pass)
        setups: dict[str, dict] = {}
        for (m, setup, kind), e in sorted(folded.items()):
            if m == model:
                setups.setdefault(setup, {})[kind] = {"runs": e["runs"], "passes": e["passes"]}
        out[model] = {"kinds": [k for k in KINDS if k in kinds], "source": source, "setups": setups,
                      "verdict": message, "suggested": suggested}
    return {"models": out}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", type=Path, nargs="+", default=[PUBLISHED])
    ap.add_argument("--usage", type=Path, default=USAGE)
    ap.add_argument("--min-runs", type=int, default=20)
    ap.add_argument("--min-pass", type=float, default=0.5)
    ap.add_argument("--json", action="store_true", help="print only the panel's JSON")
    args = ap.parse_args(argv)
    tiers = tier_models()
    runs = [r for path in args.results for r in bench_runs(read_rows(path), tiers)]
    runs += ledger_runs(load_rows(args.usage))
    if not runs:
        print("no measured runs found", file=sys.stderr)
        return 1
    folded = fold(runs)
    if args.json:
        print(json.dumps(as_json(folded, args.min_runs, args.min_pass)))
        return 0
    lines, models = report(folded, args.min_runs, args.min_pass)
    print("\n".join(lines))
    if models:
        print("\nWhole file (WARNING: this replaces ~/.config/pronis/capabilities.json, merge by hand if you have one):")
        print(json.dumps({"models": models}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
