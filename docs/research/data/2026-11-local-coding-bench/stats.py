"""Statistics for the local coding bench, from results.jsonl and cells.tsv in this folder.

Prints Markdown tables: (1) per-variant pass rate with Wilson 95% interval and per-run counts,
(2) run-to-run noise, (3) paired comparisons on shared tasks (sign test, paired bootstrap),
(4) failure taxonomy of failed cells. A "run" is one (plan, repeat); cells are pooled by variant
name across plans that share a task set and a sandbox (runs A to E ran in the sandbox whose test
command failed, hai-os 3bc9c33), so a variant name is listed once per such group. Controls (variant
starting with "(") are dropped. Standard library only.

    EvolveJarvis/.venv/bin/python docs/research/data/2026-11-local-coding-bench/stats.py
"""
from __future__ import annotations

import csv
import json
import math
import random
from collections import defaultdict
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Run L reused the name `told` for a different agent (asked to write a failing test first);
# without this it would pool with run G's and Q's `told`.
RENAME = {("L", "told"): "told-testfirst-runL"}
# How each plan's task set reads in the tables; the testfirst set is the symptom set with a
# test-first request in the prompt, and the rejected set reruns run N's rejected lane cells.
SETS = {"taskset-candidates.json": "message", "taskset-spec.json": "test shown",
        "taskset-spec-rejected.json": "test shown, rejected rerun",
        "taskset-symptoms.json": "symptom", "taskset-symptoms-testfirst.json": "symptom"}
OLD_SANDBOX = set("ABCDE")
S, T = "symptom", "test shown"
PAIRS = [(("told", S), ("noted", S)), (("opus-test-told", S), ("told", S)),
         (("tiiny-test-told", S), ("told", S)), (("tdd-told", S), ("told", S)),
         (("told-docs", S), ("told", S)), (("tdd-after", S), ("told", S)), (("tdd-after", S), ("tdd-told", S)),
         (("planned-test", S), ("noted", S)), (("coder-reply16k", T), ("coder-context", T)),
         (("lane-tiiny-plan-d", T), ("lane-tiiny-plan", T))]
PAIRS = [tuple(f"{v} ({s})" for v, s in pair) for pair in PAIRS]


def task_set(letter: str) -> str:
    """The plan file of run <letter> (runA's is runA4.toml) names its task set."""
    plan = HERE / "plans" / f"run{letter}.toml"
    if not plan.exists():
        (plan,) = (HERE / "plans").glob(f"run{letter}[0-9]*.toml")
    name = next(ln.split("=")[1].strip().strip('"') for ln in plan.read_text().splitlines()
                if ln.startswith("taskset"))
    return SETS[name] + (", old sandbox" if letter in OLD_SANDBOX else "")


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def sign_p(a: int, b: int) -> float:
    n, k = a + b, min(a, b)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


def boot_ci(diffs: list[float], n: int = 10_000) -> tuple[float, float]:
    rng = random.Random(0)
    m = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=m)) / m for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def load():
    rows = []
    for line in (HERE / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["variant"].startswith("("):
            continue
        r["ok"] = str(r["resolved"]).lower() == "true"
        r["rep"] = int(r.get("repeat") or 0)
        r["letter"] = r["plan"].split("-")[1].removeprefix("run")
        r["name"] = RENAME.get((r["letter"], r["variant"]), r["variant"])
        r["name"] += f" ({task_set(r['letter'])})"
        r["run"] = (r["letter"], r["rep"])
        rows.append(r)
    # cells.tsv: repeats of a (plan, variant, task) key follow results.jsonl's order.
    cells = defaultdict(list)
    with open(HERE / "cells.tsv") as f:
        for c in csv.DictReader(f, delimiter="\t"):
            cells[(c["plan"], c["variant"], c["task"])].append(c)
    seen = defaultdict(int)
    for r in rows:
        key = (r["plan"], r["variant"], r["turn_id"][:7])
        r["cell"] = cells[key][seen[key]] if seen[key] < len(cells[key]) else None
        seen[key] += 1
    return rows


def by_variant(rows):
    d = defaultdict(list)
    for r in rows:
        d[r["name"]].append(r)
    return d


def table1(V):
    print("## 1. Pass rate per variant (pooled over runs and repeats)\n")
    print("| variant | cells | passes | rate | Wilson 95% | runs | passes per run |\n|---|---|---|---|---|---|---|")
    for v, rs in sorted(V.items()):
        runs = defaultdict(int)
        for r in rs:
            runs[r["run"]] += r["ok"]
        k = sum(r["ok"] for r in rs)
        lo, hi = wilson(k, len(rs))
        per = ", ".join(str(runs[x]) for x in sorted(runs))
        print(f"| {v} | {len(rs)} | {k} | {k/len(rs):.2f} | {lo:.2f}-{hi:.2f} | {len(runs)} | {per} |")


def per_run(rs):
    d = defaultdict(dict)
    for r in rs:
        d[r["run"]][r["turn_id"]] = r["ok"]
    return d


def table2(V):
    print("\n## 2. Run-to-run noise (variants with 2+ runs; pairs compared on their shared tasks)\n")
    print("| variant | runs | run pairs | tasks changed (mean) | passes per run (min-max, sd) |\n|---|---|---|---|---|")
    for v, rs in sorted(V.items()):
        runs = per_run(rs)
        sh = [sum(a[t] != b[t] for t in a.keys() & b.keys()) / len(a.keys() & b.keys())
              for a, b in combinations(runs.values(), 2) if a.keys() & b.keys()]
        if len(runs) < 2 or not sh:
            continue
        cnt = [sum(x.values()) for x in runs.values()]
        mu = sum(cnt) / len(cnt)
        sd = math.sqrt(sum((c - mu) ** 2 for c in cnt) / (len(cnt) - 1))
        print(f"| {v} | {len(runs)} | {len(sh)} | {sum(sh)/len(sh):.0%} | {min(cnt)}-{max(cnt)}, sd {sd:.1f} |")


def table3(V):
    print("\n## 3. Paired comparisons on shared tasks (repeats pooled per task)\n")
    print("| A vs B | shared tasks | A>B | A<B | ties | sign test p | A rate | B rate | A-B (95% bootstrap) |\n|---|---|---|---|---|---|---|---|---|")
    for a, b in PAIRS:
        if a not in V or b not in V:
            print(f"| {a} vs {b} | absent | | | | | | | |")
            continue
        rate = {}
        for v in (a, b):
            d = defaultdict(list)
            for r in V[v]:
                d[r["turn_id"]].append(r["ok"])
            rate[v] = {t: sum(x) / len(x) for t, x in d.items()}
        ts = sorted(rate[a].keys() & rate[b].keys())
        if not ts:
            print(f"| {a} vs {b} | 0 | | | | | | | |")
            continue
        diffs = [rate[a][t] - rate[b][t] for t in ts]
        w, l = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
        lo, hi = boot_ci(diffs)
        ma, mb = (sum(rate[v][t] for t in ts) / len(ts) for v in (a, b))
        print(f"| {a} vs {b} | {len(ts)} | {w} | {l} | {len(ts)-w-l} | {sign_p(w, l):.3f} | {ma:.2f} | {mb:.2f} | {ma-mb:+.2f} ({lo:+.2f} to {hi:+.2f}) |")


def table4(V):
    print("\n## 4. Failure taxonomy (failed cells; categories overlap, so rows need not sum to the failed count)\n")
    print("| variant | failed | 30-min limit | run monitor | false pass | no edit | other | no cells.tsv line |\n|---|---|---|---|---|---|---|---|")
    for v, rs in sorted(V.items()):
        n = [0] * 7
        for r in rs:
            if r["ok"]:
                continue
            c = r["cell"]
            t = (r["wall_clock_s"] >= 1790, "run monitor stopped" in (r.get("candidate_tail") or ""),
                 bool(c) and "passed" in c["last_test"] and "failed" not in c["last_test"],
                 r["diff_lines_changed"] == 0)
            n[0] += 1
            for i, x in enumerate(t):
                n[i + 1] += x
            n[5] += not any(t)
            n[6] += c is None
        print(f"| {v} | " + " | ".join(map(str, n)) + " |")


def _selfcheck(rows) -> None:
    assert abs(sign_p(5, 0) - 0.0625) < 1e-12 and sign_p(3, 3) == 1.0 and sign_p(0, 0) == 1.0
    assert wilson(0, 10)[0] == 0 and abs(wilson(0, 10)[1] - 0.2775) < 1e-3
    assert abs(wilson(5, 10)[0] - 0.2366) < 1e-3
    assert rows, "no graded rows parsed"
    assert task_set("A") == "message, old sandbox" and task_set("L60") == "symptom"


if __name__ == "__main__":
    rows = load()
    _selfcheck(rows)
    V = by_variant(rows)
    print(f"{len(rows)} graded non-control cells, {len(V)} variants, pooled by variant name within a task set and sandbox.\n")
    table1(V); table2(V); table3(V); table4(V)
