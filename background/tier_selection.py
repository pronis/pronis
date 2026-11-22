"""Which tier a planned task runs on, decided by plain code from the ledger (D.83).

The planner names a tier per task, and a model's opinion of its own fit is the least
reliable number in the lane. So the plan is corrected afterwards from two things that
can be counted: the task's `kind` sets the weakest tier allowed, and the ledger says
which tiers have actually kept work of this class. Every number is a setting in
`tiers.toml [selection]`.

stdlib only; `coder` imports this, so it takes the catalogue and the task as they come
and imports neither.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import track_record

#: What a task does: use something that exists, write new code, or change an interface
#: other code depends on. The planner sets it; `build` is the default.
KINDS = ("adopt", "build", "interface")
#: A ctx tier shows the model the files the instruction names and nothing else.
_NAMES_A_FILE = re.compile(r"[\w./-]*[\w-]/[\w./-]*\w|\b[\w-]+\.(?:py|md|toml|json|js|ts|sh|yml|yaml|cfg|txt)\b")


@dataclass(frozen=True)
class Selection:
    """`tiers.toml [selection]`. An empty `order` switches selection off."""

    #: Tiers from cheapest to strongest.
    order: tuple[str, ...] = ()
    #: kind -> the weakest tier a task of that kind may run on.
    floor: dict[str, str] = field(default_factory=dict)
    min_runs: int = 2
    min_pass: float = 0.5
    prefer_pass: float = 0.8


def fold_tiers(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """The ledger as `{(class, tier): {"runs", "passes", "mean_cost_usd"}}`.

    A row that names the model that answered (`answered_by`, D.150) is keyed
    `(class, "<tier>@<model>")`, so `any-local` on the Tiiny and on the laptop are two
    records; a row from before that stays under the bare tier. `_record` and `record_lines`
    read the keys back together by tier name.

    A pass is a check that passed and a judge that said keep, as in `track_record`.
    A control run is a real attempt on its tier, so it counts."""
    out: dict[tuple[str, str], dict] = {}
    for row in rows:
        klass, tier = row.get("class"), row.get("tier")
        if not klass or not tier:
            continue
        if row.get("answered_by"):
            tier = f"{tier}@{row['answered_by']}"
        entry = out.setdefault((str(klass), str(tier)), {"runs": 0, "passes": 0, "cost": 0.0})
        entry["runs"] += 1
        entry["passes"] += row["check"] == "pass" and row["verdict"] == "keep"
        entry["cost"] += float(row.get("cost_usd") or 0)
    return {k: {"runs": v["runs"], "passes": v["passes"], "mean_cost_usd": v["cost"] / v["runs"]}
            for k, v in out.items()}


def load_records(directory: Path) -> dict[tuple[str, str], dict]:
    return fold_tiers(track_record.load_rows(directory))


def record_lines(tier: str, records: dict) -> list[str]:
    """One line per class this tier has run, for the planner to read beside its `use_for`."""
    return [
        f"{klass}{f' ({name.partition('@')[2]})' if '@' in name else ''}: {r['runs']} runs,"
        f" {r['passes']} kept, ${r['mean_cost_usd']:.2f} mean"
        for (klass, name), r in sorted(records.items()) if name.partition("@")[0] == tier
    ]


def _record(records: dict, klass: str, tier: str) -> dict | None:
    """The tier's record for a class: of the models that answered it, the one with the
    most runs (the model that mostly answers that route), or the bare-tier record."""
    found = [r for (k, name), r in records.items() if k == klass and name.partition("@")[0] == tier]
    return max(found, key=lambda r: r["runs"], default=None)


def _rate(records: dict, klass: str, tier: str, sel: Selection) -> float | None:
    """The pass rate once the record is long enough to trust, else None."""
    r = _record(records, klass, tier)
    return r["passes"] / r["runs"] if r and r["runs"] >= sel.min_runs else None


def failing(records: dict, klass: str, tier: str, sel: Selection) -> bool:
    rate = _rate(records, klass, tier, sel)
    return rate is not None and rate < sel.min_pass


def choose_tier(task, catalogue, records: dict, selection: Selection) -> tuple[str, str]:
    """(tier to run on, one-line reason) for a planned task. `task` has `tier`, `klass`,
    `kind` and `instruction`; the caller skips this when the owner pinned a tier."""
    order = [t for t in selection.order if t in catalogue.tiers]
    tier = task.tier
    if tier not in order:
        return tier, "kept: not in the selection order"

    def usable(name: str) -> bool:
        t = catalogue.tiers[name]
        # A ctx tier cannot look anything up: it needs a file named to show the model.
        return not t.blocked and (t.runner != "ctx" or bool(_NAMES_A_FILE.search(task.instruction)))

    floor = selection.floor.get(task.kind)
    low = order.index(floor) if floor in order else 0
    reason = "kept: the planner's pick"
    at = order.index(tier)
    if at < low:
        at, reason = low, f"raised to {order[low]}: the floor for a {task.kind} task"
    # (b) skip upward past tiers that keep failing this class; stay put when none is left.
    for i in range(at, len(order)):
        if usable(order[i]) and not failing(records, task.klass, order[i], selection):
            if i != at:
                reason = f"{order[at]} kept {task.klass} work in under {selection.min_pass:.0%} of its runs; moved up to {order[i]}"
            at = i
            break
    # (c) the cheapest tier below that has proven itself on this class.
    for i in range(low, at):
        rate = _rate(records, task.klass, order[i], selection)
        if usable(order[i]) and rate is not None and rate >= selection.prefer_pass:
            return order[i], f"{order[i]} kept {task.klass} work in {rate:.0%} of its runs; cheaper than {order[at]}"
    return order[at], reason


def attempts_after_skips(attempts: list[str], start: str, klass: str, records: dict, sel: Selection) -> list[str]:
    """The ladder climb without the rungs that keep failing this class."""
    return [t for t in attempts if t == start or not failing(records, klass, t, sel)]
