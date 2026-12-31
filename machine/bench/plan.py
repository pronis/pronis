"""A plan file, the full matrix, and a report that refuses to name a winner it
cannot see.

`run.py`'s `bench()` is one turn against one candidate: one row. One row is not
a result. A model run is nondeterministic, so a single run of variant A beating
a single run of variant B is noise, and a harness that reports that as a finding
will confidently recommend harness changes that do nothing.

So a plan (TOML, the same house shape as `background/jobs.toml`: a `[plan]`
table and one `[variants.<name>]` table per lane) names a task set built by
`taskset.py`, the harness variants to compare, and a repeat count. `run_plan`
executes the whole matrix of turns x variants x repeats, appending every row to
`results.jsonl`, and `report()` reads those rows back.

Two things make the report honest:

- **The self-comparison lane.** On by default, the first variant is cloned under
  a second name and run as its own competitor. It cannot be better than itself,
  so whatever difference shows up between the two IS the noise floor of this
  sample size. Any claimed difference at or below that floor is not a finding,
  and the verdict says "no difference detectable at this sample size" instead of
  naming a winner.
- **Spread, not just the mean.** Every observable `run.py` records is reported as
  n / mean / low / high, because a mean with no spread beside it hides exactly
  the variance this file exists to measure.

Resume is not a nicety: a matrix of real `claude -p` runs costs money and hours,
and a killed one must not start from zero. Every row is stamped with the cell
(plan, turn, variant, repeat) that produced it, so a rerun reads `results.jsonl`,
skips the cells already in it, and runs only what is missing.
"""

from __future__ import annotations

import argparse
import json
import os
from openjarvis.core.pronis import env as pronis_env
import statistics
import subprocess
import sys
import time
import tomllib
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

from candidate import (
    AgentCandidate, Candidate, HarnessCandidate, StubCandidate, HarnessVariant, Lane, LaneCandidate, _coder,
    pinned_catalogue,
)
from reconstruct import reconstruct_task
from run import RESULTS, append_row, bench, golden_patch

#: The observables `run.py` writes beside the gate. `resolved` is not here: it
#: is the floor, reported as a pass rate, never averaged in with the rest.
MEASURES = (
    "cost_usd",
    "turns",
    "wall_clock_s",
    "diff_files_touched",
    "diff_lines_changed",
    "file_overlap_precision",
    "file_overlap_recall",
)

#: Suffix of the lane a plan clones for itself. It competes under its own name
#: and is excluded from the ranking — a variant cannot beat itself.
TWIN_SUFFIX = "-selfcheck"

#: The variant name of a task's start-state check: the untouched start graded by
#: the same grader, no candidate. A start that already passes cannot show a flip.
START = "(start)"

#: The variant name of a task's grader check: the golden patch graded the same way.
#: A grader the reference solution fails grades every candidate as failing.
GOLDEN = "(golden)"

#: Rows that grade the task, not a candidate; kept out of every summary.
CHECKS = (START, GOLDEN)

NO_DIFFERENCE = "no difference detectable at this sample size"


class PlanError(Exception):
    """The plan file named something this runner does not know how to run."""


@dataclass(frozen=True)
class Variant:
    """One lane of the matrix: an X4 harness variant plus its lane name."""

    name: str
    model: str = ""
    claude_md: str | None = None
    skills: Mapping[str, Path] = field(default_factory=dict)
    settings: Mapping[str, object] | None = None
    config_dir: Path | None = None
    twin_of: str | None = None
    #: The coding lane (`coder.orchestrate`) instead of `claude -p`; excludes the fields above.
    lane: Lane | None = None
    #: One agent on this tier of `tiers.toml` with no lane around it (bare omp); excludes the fields above.
    agent: str = ""
    #: With `agent`: an outside harness (`cli_agent.BINARIES`) runs that tier instead of omp.
    harness: str = ""
    #: With `agent` (omp): a tier that first writes a failing test for the goal, which `agent` then makes pass.
    test_by: str = ""
    #: With `agent` (omp): the goal is followed by what the lane tells its agents about where they run.
    context: bool = False
    #: With `context`: reference pages mounted read-only beside the repo (`mounts.KINDS`), cut at the task's start.
    mounts: tuple[str, ...] = ()
    #: With `agent` (omp): a skill from `coder.skill_catalogue`, inlined after the goal as the lane does.
    skill: str = ""
    #: With `skill` and `context`: the skill follows the sandbox text instead of preceding it (run W).
    skill_after: bool = False
    #: With `agent` (omp) and `context`: a folder of test maps (`background/affected.py`), one `<start commit>.sqlite` a
    #: task. The agent then runs only the tests its change can affect, and sees them after each edit as in the lane.
    test_maps: Path | None = None
    #: The variant the per-task flips compare this one with; None means the first variant.
    baseline: str | None = None

    def as_harness_variant(self) -> HarnessVariant:
        return HarnessVariant(
            name=self.name,
            model=self.model,
            claude_md=self.claude_md,
            skills=dict(self.skills),
            settings=self.settings,
            config_dir=self.config_dir,
        )


@dataclass(frozen=True)
class Task:
    """One gradeable task out of a `taskset.py` task set: a past turn, or with no
    transcript, the commit `turn_id` names."""

    turn_id: str
    repo: Path
    transcript: Path | None
    task_type: str = "code"
    #: The record's own prompt, which replaces the commit's: a bug told as its symptom.
    prompt: str = ""


@dataclass(frozen=True)
class Plan:
    name: str
    taskset: Path
    variants: tuple[Variant, ...]
    repeats: int
    results: Path
    report: Path
    max_tasks: int | None = None


def _resolve(base: Path, value: str) -> Path:
    """A plan's paths read relative to the plan file, `~` expanded."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else (base / path).resolve()


#: What configures `claude -p`; a `lane` variant sets none of it.
HARNESS_KEYS = ("model", "claude_md", "skills", "settings", "config_dir")


def _lane(name: str, table: object) -> Lane:
    if not isinstance(table, dict) or set(table) - {"planner", "coder", "judge", "setup", "plans", "write_plans"}:
        raise PlanError(f"variant {name!r}: `lane` is a table of planner, coder, judge, setup, plans and write_plans only")
    lane = Lane(
        planner=table.get("planner", ""), coder=table.get("coder", ""), setup=table.get("setup", True),
        plans=table.get("plans", ""), judge=table.get("judge", ""),
        write_plans=table.get("write_plans", ""),
    )
    if not isinstance(lane.planner, str) or not isinstance(lane.coder, str) or not isinstance(lane.setup, bool) or not isinstance(lane.judge, str):
        raise PlanError(f"variant {name!r}: lane planner/coder/judge are tier names, setup is true or false")
    if not isinstance(lane.plans, str) or not isinstance(lane.write_plans, str):
        raise PlanError(f"variant {name!r}: lane plans and write_plans are paths of JSON files")
    if lane.plans and lane.write_plans:
        raise PlanError(f"variant {name!r}: a lane either replays plans or write_plans them, not both")
    if lane.plans:
        try:
            plans = json.loads(Path(lane.plans).expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PlanError(f"variant {name!r}: lane plans {lane.plans}: {exc}") from exc
        if not isinstance(plans, dict) or not plans or not all(isinstance(v, str) for v in plans.values()):
            raise PlanError(f"variant {name!r}: lane plans is a JSON object of goal to plan text")
    try:
        pinned_catalogue(lane)
    except Exception as exc:  # noqa: BLE001 - CoderError lives in a module imported late
        raise PlanError(f"variant {name!r}: {exc}") from exc
    return lane


def _cli_harnesses() -> dict:
    # Imported late: it loads the port bridge, which only a harness variant needs.
    from cli_agent import BINARIES

    return BINARIES


def _variant(name: str, table: Mapping[str, object], base: Path) -> Variant:
    unknown = set(table) - {*HARNESS_KEYS, "lane", "agent", "harness", "test_by", "context", "mounts", "skill", "skill_after", "test_maps", "baseline"}
    if unknown:
        raise PlanError(f"variant {name!r} names unknown key(s): {sorted(unknown)}")
    baseline = table.get("baseline")
    if baseline is not None and (not isinstance(baseline, str) or baseline == name):
        raise PlanError(f"variant {name!r}: `baseline` must name another variant")
    for key in ("harness", "test_by", "context", "mounts", "skill", "skill_after", "test_maps"):
        if key in table and "agent" not in table:
            raise PlanError(f"variant {name!r} sets `{key}` without `agent`, the tier it runs")
    if "agent" in table:
        clash = sorted(set(table) & {*HARNESS_KEYS, "lane"})
        if clash:
            raise PlanError(f"variant {name!r} sets `agent` and also {clash}: it runs that one tier alone")
        agent = table["agent"]
        if not isinstance(agent, str) or not agent:
            raise PlanError(f"variant {name!r}: `agent` is a tier name")
        test_by = table.get("test_by", "")
        if not isinstance(test_by, str):
            raise PlanError(f"variant {name!r}: `test_by` is a tier name")
        try:
            for tier in filter(None, (agent, test_by)):
                _coder().load_catalogue().tier(tier)
        except Exception as exc:  # noqa: BLE001 - CoderError lives in a module imported late
            raise PlanError(f"variant {name!r}: {exc}") from exc
        harness = table.get("harness", "")
        if harness and harness not in _cli_harnesses():
            raise PlanError(f"variant {name!r}: `harness` is one of {sorted(_cli_harnesses())}, not {harness!r}")
        if harness and test_by:
            raise PlanError(f"variant {name!r}: `test_by` runs before an omp agent, not an outside harness")
        context = table.get("context", not harness)
        if not isinstance(context, bool) or (context and harness):
            raise PlanError(f"variant {name!r}: `context` is true or false, on an omp agent only")
        from mounts import KINDS

        mounts = table.get("mounts", [])
        if (not isinstance(mounts, list) or not all(isinstance(m, str) for m in mounts)
                or not set(mounts) <= set(KINDS) or len(set(mounts)) != len(mounts)):
            raise PlanError(f"variant {name!r}: `mounts` is a list of distinct names from {sorted(KINDS)}")
        if mounts and not context:
            # An agent never told about a mount would find it only by chance (ENGINEERING.md).
            raise PlanError(f"variant {name!r}: `mounts` needs `context = true`, which tells the agent they are there")
        skill = table.get("skill", "")
        if not isinstance(skill, str) or (skill and harness):
            raise PlanError(f"variant {name!r}: `skill` names one skill, on an omp agent only")
        if skill and skill not in _coder().skill_catalogue():
            raise PlanError(f"variant {name!r}: no skill {skill!r} in the lane's skill catalogue")
        skill_after = table.get("skill_after", False)
        if not isinstance(skill_after, bool) or (skill_after and not (skill and context)):
            raise PlanError(f"variant {name!r}: `skill_after` is true or false, and needs `skill` and `context = true`")
        test_maps = table.get("test_maps")
        if test_maps is not None:
            if not isinstance(test_maps, str) or not context:
                raise PlanError(f"variant {name!r}: `test_maps` is a folder's path, and needs `context = true`, which tells the agent")
            if test_by or _coder().load_catalogue().tier(agent).runner != "omp":
                raise PlanError(f"variant {name!r}: `test_maps` needs an omp tier, the only one shown tests after an edit, and no `test_by`")
            if os.environ.get("PRONIS_TEST_MAP"):
                raise PlanError(f"variant {name!r}: unset PRONIS_TEST_MAP, which would give every variant that one map")
            test_maps = _resolve(base, test_maps)
            if not any(test_maps.glob("*.sqlite")):
                raise PlanError(f"variant {name!r}: no <start commit>.sqlite in `test_maps` {test_maps}")
        return Variant(name=name, agent=agent, harness=harness, test_by=test_by, context=context,
                       mounts=tuple(mounts), skill=skill, skill_after=skill_after, test_maps=test_maps, baseline=baseline)
    if "lane" in table:
        clash = sorted(set(table) & set(HARNESS_KEYS))
        if clash:
            raise PlanError(f"variant {name!r} sets `lane` and also {clash}: the lane runs omp, not claude")
        return Variant(name=name, lane=_lane(name, table["lane"]), baseline=baseline)
    model = table.get("model")
    if not isinstance(model, str) or not model:
        raise PlanError(f"variant {name!r} needs a `model`")
    claude_md = table.get("claude_md")
    if claude_md is not None and not isinstance(claude_md, str):
        raise PlanError(f"variant {name!r}: `claude_md` must be a string")
    skills_table = table.get("skills") or {}
    if not isinstance(skills_table, dict):
        raise PlanError(f"variant {name!r}: `skills` must be a table of name = path")
    settings = table.get("settings")
    if settings is not None and not isinstance(settings, dict):
        raise PlanError(f"variant {name!r}: `settings` must be a table")
    config_dir = table.get("config_dir")
    if config_dir is not None and not isinstance(config_dir, str):
        raise PlanError(f"variant {name!r}: `config_dir` must be a path string")
    return Variant(
        name=name,
        model=model,
        claude_md=claude_md,
        skills={k: _resolve(base, str(v)) for k, v in skills_table.items()},
        settings=settings,
        config_dir=_resolve(base, config_dir) if config_dir else None,
        baseline=baseline,
    )


def load_plan(path: Path) -> Plan:
    """Parse a plan file. Every path in it resolves against the plan's own dir."""
    path = Path(path).resolve()
    base = path.parent
    try:
        raw = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as exc:
        raise PlanError(f"{path} is not valid TOML: {exc}") from exc
    head = raw.get("plan") or {}
    variants_table = raw.get("variants") or {}
    if not variants_table:
        raise PlanError(f"{path} declares no [variants.<name>] table")
    unknown = set(head) - {
        "name", "taskset", "repeats", "results", "report", "self_comparison", "max_tasks"
    }
    if unknown:
        raise PlanError(f"[plan] names unknown key(s): {sorted(unknown)}")
    if "taskset" not in head:
        raise PlanError("[plan] needs `taskset` — the JSON taskset.py writes")
    repeats = head.get("repeats", 1)
    if not isinstance(repeats, int) or repeats < 1:
        raise PlanError(f"[plan] repeats must be an integer >= 1, got {repeats!r}")
    max_tasks = head.get("max_tasks")
    if max_tasks is not None and (not isinstance(max_tasks, int) or max_tasks < 1):
        raise PlanError(f"[plan] max_tasks must be an integer >= 1, got {max_tasks!r}")

    variants = [_variant(name, table, base) for name, table in variants_table.items()]
    for v in variants:
        if v.baseline is not None and v.baseline not in variants_table:
            raise PlanError(f"variant {v.name!r}: baseline {v.baseline!r} is not a variant of this plan")
    if head.get("self_comparison", True):
        first = variants[0]
        twin_name = f"{first.name}{TWIN_SUFFIX}"
        if any(v.name == twin_name for v in variants):
            raise PlanError(f"variant {twin_name!r} collides with the self-comparison lane")
        variants.append(
            Variant(
                name=twin_name,
                model=first.model,
                claude_md=first.claude_md,
                skills=first.skills,
                settings=first.settings,
                config_dir=first.config_dir,
                lane=first.lane,
                agent=first.agent,
                harness=first.harness,
                test_by=first.test_by,
                context=first.context,
                mounts=first.mounts,
                skill=first.skill,
                skill_after=first.skill_after,
                test_maps=first.test_maps,
                twin_of=first.name,
            )
        )
    return Plan(
        name=str(head.get("name") or path.stem),
        taskset=_resolve(base, str(head["taskset"])),
        variants=tuple(variants),
        repeats=repeats,
        results=_resolve(base, str(head.get("results", RESULTS.name))),
        report=_resolve(base, str(head.get("report", "report.md"))),
        max_tasks=max_tasks,
    )


def load_tasks(taskset: Path, *, limit: int | None = None) -> list[Task]:
    """The `kept` turns of a `taskset.py` task set, in file order."""
    data = json.loads(Path(taskset).read_text())
    kept = data.get("kept", data if isinstance(data, list) else [])
    tasks = []
    for record in kept:
        commit = record.get("source") == "commit"
        missing = ({"turn_id", "repo"} | (set() if commit else {"transcript"})) - set(record)
        if missing:
            raise PlanError(f"task set record lacks {sorted(missing)}; rebuild it with taskset.py")
        tasks.append(
            Task(
                turn_id=record["turn_id"],
                repo=Path(record["repo"]),
                transcript=None if commit else Path(record["transcript"]),
                task_type=record.get("task_type", "code"),
                prompt=record.get("prompt", ""),
            )
        )
    return tasks[:limit] if limit else tasks


def read_rows(results: Path) -> list[dict]:
    """Every row in `results.jsonl`, skipping a torn last line — a killed run
    can leave one, and it must not stop the rerun that resumes it."""
    path = Path(results)
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def cell(row: Mapping[str, object]) -> tuple:
    return (row.get("plan"), row.get("turn_id"), row.get("variant"), row.get("repeat"))


def plan_rows(plan: Plan, rows: Iterable[Mapping]) -> list[dict]:
    """Only this plan's own rows — `results.jsonl` is shared with one-off
    `bench()` runs and with every other plan ever run against it."""
    names = {v.name for v in plan.variants} | set(CHECKS)
    return [dict(r) for r in rows if r.get("plan") == plan.name and r.get("variant") in names]


TIERS = Path(__file__).resolve().parents[2] / "background" / "tiers.toml"

#: What a cell is guessed to take before the plan has rows of its own: the agent's 30-minute clock.
CELL_GUESS_S = 1800.0

#: Set by a runner that declares the box busy over several plans: each plan then leaves it alone.
BUSY_OWNED = "PRONIS_BUSY_DECLARED"


def boxes_used(plan: Plan, tiers: Path = TIERS) -> set[str]:
    """The model boxes (a tier whose model is `hai/box/<name>/...`) this plan's variants call."""
    return set(box_models(plan, tiers))


def box_models(plan: Plan, tiers: Path = TIERS) -> dict[str, set[str]]:
    """Per model box this plan's variants call, the box's model ids its tiers name."""
    table = tomllib.loads(Path(pronis_env("PRONIS_TIERS_FILE") or tiers).read_text(encoding="utf-8")).get("tiers", {})
    named = set()
    for v in plan.variants:
        named |= {v.agent, v.test_by}
        if v.lane is not None:
            named |= {v.lane.planner, v.lane.coder, v.lane.judge}
    models = [str(table.get(n, {}).get("model", "")) for n in named - {""}]
    used: dict[str, set[str]] = {}
    for m in models:
        if m.startswith("hai/box/") and m.count("/") >= 3:
            _, _, box, model = m.split("/", 3)
            used.setdefault(box, set()).add(model)
    return used


def seconds_left(plan: Plan, tasks: Sequence[Task], rows: Iterable[Mapping]) -> float:
    """The cells still to run times this plan's median cell so far (`CELL_GUESS_S` before
    any). It counts every missing cell, the ones the checks will skip too, so it errs long."""
    mine = plan_rows(plan, rows)
    done = {cell(r) for r in mine}
    left = sum((plan.name, t.turn_id, v.name, rep) not in done
               for rep in range(plan.repeats) for t in tasks for v in plan.variants)  # fmt: skip
    walls = [r["wall_clock_s"] for r in mine if r.get("variant") not in CHECKS
             and isinstance(r.get("wall_clock_s"), (int, float))]  # fmt: skip
    return left * (statistics.median(walls) if walls else CELL_GUESS_S)


def declare_busy(plan: Plan, seconds: float | None) -> None:
    """Tell context when each box this plan uses frees (None clears it), so the owner's
    other boxes and his friends see `busy until HH:MM` on its models. A refusal is printed,
    never fatal: the bench runs the same without it. A runner that declared a longer end
    around this plan (`clearance_bench.run`, a chain of plans) sets `PRONIS_BUSY_DECLARED` to keep it."""
    if pronis_env(BUSY_OWNED):
        return
    import clearance_bench  # here: it imports this module

    for box, models in sorted(box_models(plan).items()):
        said = clearance_bench.declare(box, seconds, label=f"bench {plan.name}", models=sorted(models))
        if "error" in said:
            print(f"busy-until for {box} not declared: {said['error']}", file=sys.stderr)


#: How long one cell's hold on a box lasts if the bench dies before clearing it; run U's longest
#: lane cell took 46 min (2026-11-30).
CELL_HOLD_S = 2 * 3600

#: How long taking a hold may wait: a friend's answer in the gap, then the box's models put back.
HOLD_WAIT_S = 1800


def hold_boxes(plan: Plan, held: bool) -> None:
    """Hold each box this plan uses for one cell (`held`), or free it between cells, so a friend
    who picks another model waits for the gap instead of swapping it mid-cell; taking the hold
    returns once the box runs its models again. A refusal is printed, never fatal."""
    import clearance_bench  # here: it imports this module

    until = time.time() + CELL_HOLD_S if held else None
    for box in sorted(boxes_used(plan)):
        try:
            clearance_bench.context_call("POST", "/v1/guests/hold", {"box": box, "until": until},
                                         timeout=HOLD_WAIT_S)
        except (clearance_bench.Refused, ConnectionError) as exc:
            print(f"hold on {box} not {'taken' if held else 'freed'}: {exc}", file=sys.stderr)


def harness_candidate(variant: Variant) -> Candidate:
    """The default: `claude -p` configured by the variant, model held fixed. A lane
    variant runs the coding lane instead — in no bench sandbox: omp and the claude
    tiers fence themselves, and the claude login is never copied for it."""
    if variant.lane is not None:
        return LaneCandidate(variant.lane, label=variant.name)
    if variant.agent and variant.harness:
        from cli_agent import CliAgentCandidate

        return CliAgentCandidate(variant.harness, variant.agent, label=variant.name)
    if variant.agent:
        return AgentCandidate(variant.agent, label=variant.name, test_by=variant.test_by, context=variant.context,
                              mounts=variant.mounts, skill=variant.skill,
                              skill_after=variant.skill_after, test_maps=variant.test_maps)
    return HarnessCandidate(variant.as_harness_variant())


#: The services every model call of a cell goes through: one that restarts mid-cell cuts a call, and
#: the row would grade the cut, not the model (the owner's forced restarts, 2026-11-23, 08:22 and 10:03).
CUT_BY = ("pronis-context",)

#: How many times a cut cell runs again in the same run; after that it is left for the next resume.
CUT_RETRIES = 2


def service_starts() -> tuple[str, ...] | None:
    """When each of `CUT_BY` last started (systemd's monotonic stamp; "0" while it is down), or
    None where systemctl cannot say, so a box without systemd runs every cell once, unchecked."""
    try:
        done = subprocess.run(
            ["systemctl", "--user", "show", *CUT_BY, "-p", "ExecMainStartTimestampMonotonic", "--value"],
            capture_output=True, text=True, timeout=10, check=False,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    return tuple(done.stdout.split()) if done.returncode == 0 else None


def run_plan(
    plan: Plan,
    *,
    candidate_factory: Callable[[Variant], Candidate] = harness_candidate,
    tasks: Sequence[Task] | None = None,
    file_history_root: Path | None = None,
    on_error: Callable[[Task, Variant, int, Exception], None] | None = None,
    max_cells: int | None = None,
    checks_only: bool = False,
    hold: Callable[[bool], None] | None = None,
) -> list[dict]:
    """Run every missing cell of turns x variants x repeats; return this plan's
    rows, the resumed ones included.

    Repeat is the outer loop on purpose: a run killed part way through then holds
    a complete pass over every turn and variant rather than an exhaustive study
    of the first turn and nothing about the rest.

    `max_cells` stops after that many cells actually run (skipped/already-done
    cells don't count) rather than raising: the caller reads back however many
    rows resulted. This is `slice.py`'s hook — one bench-slice invocation runs
    one cell of a matrix that can otherwise be hours long, and resumes the rest
    next time it's offered.

    `hold(True)` runs before each model cell and `hold(False)` after it (`hold_boxes`).
    """
    tasks = list(tasks) if tasks is not None else load_tasks(plan.taskset, limit=plan.max_tasks)
    if not tasks:
        raise PlanError(f"{plan.taskset} holds no gradeable turns")
    previous = read_rows(plan.results)
    done = {cell(r) for r in previous}
    # turn_id -> variant -> resolved, for this plan's check rows only.
    checks = {}
    # turn_id -> the tests the gate fails on the golden patch: what no grade blames.
    baselines: dict[str, list[str]] = {}
    for r in previous:
        if r.get("plan") == plan.name and r.get("variant") in CHECKS:
            checks.setdefault(r.get("turn_id"), {})[r["variant"]] = bool(r.get("resolved"))
            if r["variant"] == GOLDEN:
                baselines[r["turn_id"]] = r.get("gate_failing") or []
    ran = 0

    def attempt(task: Task, candidate: Candidate, variant: Variant, repeat: int) -> dict | None:
        if variant.name == GOLDEN:
            graded = {"reference": True}
        else:
            graded = {"baseline": baselines.get(task.turn_id, [])}
        # The row lands in a scratch file first, and in the results only if no service every
        # call goes through restarted meanwhile; a cut row goes to `<results>.cut.jsonl` instead.
        scratch = plan.results.with_name(plan.results.name + ".cell")
        cut = plan.results.with_name(plan.results.stem + ".cut.jsonl")
        held = hold is not None and variant.name not in CHECKS
        if held:
            hold(True)
        try:
            for _ in range(CUT_RETRIES + 1):
                before = service_starts() if variant.name not in CHECKS else None
                scratch.unlink(missing_ok=True)
                row = bench(
                    task.transcript,
                    task.repo,
                    candidate,
                    task_type=task.task_type,
                    turn_id=task.turn_id,
                    results=scratch,
                    file_history_root=file_history_root,
                    extra={"plan": plan.name, "variant": variant.name, "repeat": repeat},
                    prompt=task.prompt or None,
                    **graded,
                )
                scratch.unlink(missing_ok=True)
                if before is None or service_starts() == before:
                    return append_row(row, plan.results)
                append_row({**row, "cut_by_restart": list(CUT_BY)}, cut)
                print(f"cell cut by a restart of {', '.join(CUT_BY)}: {task.turn_id} {variant.name}"
                      f" #{repeat}; running it again", file=sys.stderr)  # fmt: skip
            print(f"cell cut {CUT_RETRIES + 1} times, left for the next resume: {task.turn_id}"
                  f" {variant.name} #{repeat}", file=sys.stderr)  # fmt: skip
            return None
        except Exception as exc:  # noqa: BLE001 - one dead cell must not kill the matrix
            # No row is written, so the next resume retries this cell.
            if on_error is not None:
                on_error(task, variant, repeat, exc)
            else:
                # The whole trace: a bare message ("'str' object has no attribute 'get'",
                # 2026-11-16) left a void cell's cause unreadable.
                print(f"cell failed: {task.turn_id} {variant.name} #{repeat}: {exc}", file=sys.stderr)
                traceback.print_exc(file=sys.stderr)
            return None
        finally:
            if held:
                hold(False)

    def golden(task: Task) -> Candidate:
        # A turn that cannot be reconstructed has no golden patch: graded as the
        # start, it fails and the task is skipped rather than the matrix dying.
        try:
            found = reconstruct_task(task.transcript, task.repo, turn_id=task.turn_id, file_history_root=file_history_root)
            patch = golden_patch(task.repo, found.start_sha, found.golden_commit) if found.golden_commit else ""
        except (ValueError, subprocess.CalledProcessError):
            patch = ""
        return StubCandidate(patch, name=GOLDEN)

    for repeat in range(plan.repeats):
        for task in tasks:
            mine = checks.setdefault(task.turn_id, {})
            # Golden first: its gate failures are the baseline the start is graded on.
            for name, make in ((GOLDEN, golden), (START, lambda t: StubCandidate(name=START))):
                if repeat == 0 and (plan.name, task.turn_id, name, 0) not in done:
                    row = attempt(task, make(task), Variant(name=name), 0)
                    done.add((plan.name, task.turn_id, name, 0))
                    if row is not None:
                        mine[name] = bool(row["resolved"])
                        if name == GOLDEN:
                            baselines[task.turn_id] = row.get("gate_failing") or []
            # No candidate is paid for on a task nothing can flip: a start that
            # already passes, or a golden patch the grader fails (or never graded).
            if checks_only or mine.get(START, True) or not mine.get(GOLDEN, False):
                continue
            for variant in plan.variants:
                key = (plan.name, task.turn_id, variant.name, repeat)
                if key in done:
                    continue
                if max_cells is not None and ran >= max_cells:
                    return plan_rows(plan, read_rows(plan.results))
                attempt(task, candidate_factory(variant), variant, repeat)
                done.add(key)
                ran += 1
    return plan_rows(plan, read_rows(plan.results))


@dataclass(frozen=True)
class Spread:
    n: int
    mean: float
    low: float
    high: float

    @property
    def spread(self) -> float:
        return self.high - self.low


def spread_of(values: Iterable[float | None]) -> Spread | None:
    """None where nothing numeric was recorded — never a misleading 0.0."""
    seen = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if not seen:
        return None
    return Spread(n=len(seen), mean=sum(seen) / len(seen), low=min(seen), high=max(seen))


@dataclass(frozen=True)
class LaneSummary:
    name: str
    runs: int
    passed: int
    per_repeat_pass_rate: tuple[float, ...]
    measures: Mapping[str, Spread | None]
    twin_of: str | None = None

    @property
    def pass_rate(self) -> float:
        return self.passed / self.runs if self.runs else 0.0


def summarize(plan: Plan, rows: Sequence[Mapping]) -> dict[str, LaneSummary]:
    by_variant: dict[str, list[Mapping]] = {v.name: [] for v in plan.variants}
    for row in rows:
        if row.get("variant") not in CHECKS:
            by_variant.setdefault(str(row.get("variant")), []).append(row)
    twins = {v.name: v.twin_of for v in plan.variants}
    summaries = {}
    for name, lane in by_variant.items():
        per_repeat = []
        for repeat in sorted({r.get("repeat") for r in lane}, key=lambda x: (x is None, x)):
            group = [r for r in lane if r.get("repeat") == repeat]
            per_repeat.append(sum(1 for r in group if r.get("resolved")) / len(group))
        summaries[name] = LaneSummary(
            name=name,
            runs=len(lane),
            passed=sum(1 for r in lane if r.get("resolved")),
            per_repeat_pass_rate=tuple(per_repeat),
            measures={m: spread_of(r.get(m) for r in lane) for m in MEASURES},
            twin_of=twins.get(name),
        )
    return summaries


@dataclass(frozen=True)
class NoiseFloor:
    """What a single configuration's own run-to-run variation looks like. The
    lane and its twin are the same configuration under two names, so every
    difference between them — and every difference between repeats within
    them — is noise by construction."""

    pair: tuple[str, str] | None
    pass_rate: float | None
    measures: Mapping[str, float]
    reason: str = ""


def noise_floor(plan: Plan, summaries: Mapping[str, LaneSummary]) -> NoiseFloor:
    twin = next((v for v in plan.variants if v.twin_of), None)
    if twin is None:
        return NoiseFloor(None, None, {}, "no self-comparison lane in this plan")
    a, b = summaries.get(twin.twin_of), summaries.get(twin.name)
    if a is None or b is None or not a.runs or not b.runs:
        return NoiseFloor(None, None, {}, "the self-comparison lane produced no rows")
    pooled = a.per_repeat_pass_rate + b.per_repeat_pass_rate
    floor = max(
        abs(a.pass_rate - b.pass_rate),
        max(pooled) - min(pooled) if pooled else 0.0,
    )
    measures = {}
    for name in MEASURES:
        left, right = a.measures.get(name), b.measures.get(name)
        if left is None or right is None:
            continue
        pooled_low = min(left.low, right.low)
        pooled_high = max(left.high, right.high)
        measures[name] = max(abs(left.mean - right.mean), pooled_high - pooled_low)
    return NoiseFloor((a.name, b.name), floor, measures)


def verdict(plan: Plan, summaries: Mapping[str, LaneSummary], floor: NoiseFloor) -> list[str]:
    """Plain language, and it says nothing it cannot see at this sample size."""
    ranked = sorted(
        (s for s in summaries.values() if s.twin_of is None and s.runs),
        key=lambda s: -s.pass_rate,
    )
    if not ranked:
        return ["No rows: nothing ran."]
    if floor.pass_rate is None:
        return [
            f"**No winner named.** {floor.reason}, so this run has no measurement of its own "
            "noise. Any difference below could be run-to-run variation. Add "
            "`self_comparison = true` to `[plan]` and rerun.",
        ]
    best = ranked[0]
    lines = [
        f"Noise floor, measured by running one configuration against itself "
        f"(`{floor.pair[0]}` vs `{floor.pair[1]}`): **{floor.pass_rate:.2f}** on gate pass rate. "
        f"A difference at or below that is not a finding.",
        "",
    ]
    if len(ranked) == 1:
        lines.append(
            f"Only one variant competed (`{best.name}`, gate pass rate {best.pass_rate:.2f} over "
            f"{best.runs} runs). Nothing to compare it to."
        )
        return lines
    rival = ranked[1]
    gap = best.pass_rate - rival.pass_rate
    if gap > floor.pass_rate:
        lines.append(
            f"**`{best.name}` wins on the gate:** {best.pass_rate:.2f} against "
            f"`{rival.name}`'s {rival.pass_rate:.2f}, a gap of {gap:.2f} — wider than the "
            f"{floor.pass_rate:.2f} noise floor."
        )
    else:
        lines.append(
            f"**{NO_DIFFERENCE}.** The best lane (`{best.name}`, {best.pass_rate:.2f}) leads "
            f"`{rival.name}` ({rival.pass_rate:.2f}) by {gap:.2f}, which is within the "
            f"{floor.pass_rate:.2f} noise floor of one configuration against itself. "
            f"{plan.repeats} repeat(s) cannot tell these apart; run more."
        )
    lines += [
        "",
        "Per measure, the floor pools every run of the self-comparison pair, so it also "
        "carries the variation between different turns — deliberately conservative: it "
        "refuses more differences than a repeat-only floor would, never fewer.",
        "",
    ]
    for name in MEASURES:
        rated = [s for s in ranked if s.measures.get(name) is not None]
        if len(rated) < 2 or name not in floor.measures:
            continue
        low = min(rated, key=lambda s: s.measures[name].mean)
        high = max(rated, key=lambda s: s.measures[name].mean)
        gap = high.measures[name].mean - low.measures[name].mean
        floor_m = floor.measures[name]
        if gap > floor_m:
            lines.append(
                f"- `{name}`: `{low.name}` lowest at {low.measures[name].mean:.3f} vs "
                f"`{high.name}` at {high.measures[name].mean:.3f} — gap {gap:.3f} exceeds the "
                f"{floor_m:.3f} noise floor."
            )
        else:
            lines.append(
                f"- `{name}`: {NO_DIFFERENCE} — spread across lanes is {gap:.3f}, "
                f"noise floor {floor_m:.3f}."
            )
    return lines


#: A task flips for a variant when its pass rate on it differs from the
#: baseline's (the first variant unless the variant names one) by at least this much.
FLIP_THRESHOLD = 0.5


def task_counts(rows: Iterable[Mapping]) -> dict[str, dict[str, tuple[int, int]]]:
    """turn_id -> variant -> (passed, runs). The per-task view `summarize` averages away."""
    counts: dict[str, dict[str, list[int]]] = {}
    for row in rows:
        c = counts.setdefault(str(row.get("turn_id")), {}).setdefault(str(row.get("variant")), [0, 0])
        c[0] += bool(row.get("resolved"))
        c[1] += 1
    return {t: {v: (p, n) for v, (p, n) in by.items()} for t, by in counts.items()}


def flip(base: tuple[int, int] | None, other: tuple[int, int] | None) -> str | None:
    """"up" / "down" when both ran and the pass rates differ by FLIP_THRESHOLD or more."""
    if not base or not other or not base[1] or not other[1]:
        return None
    gap = other[0] / other[1] - base[0] / base[1]
    return "up" if gap >= FLIP_THRESHOLD else "down" if gap <= -FLIP_THRESHOLD else None


def per_task_section(plan: Plan, rows: Sequence[Mapping]) -> list[str]:
    counts = task_counts(rows)
    # A start state that passes makes the task trivial: nothing to flip.
    start = {t: by.pop(START)[0] > 0 for t, by in counts.items() if START in by}
    for by in counts.values():
        by.pop(GOLDEN, None)
    names = [v.name for v in plan.variants]
    # Each counted variant's baseline: the one it names, else the first variant.
    bases = {v.name: v.baseline or names[0] for v in plan.variants if not v.twin_of}
    flips = {n: {"up": 0, "down": 0} for n, b in bases.items() if n != b}
    out = [
        "## Per task", "",
        f"Passes out of runs for each task. The last column compares each variant with its "
        f"baseline (`{names[0]}`, the first variant, unless the variant names another): a task "
        f"flips up when the variant's pass rate on it exceeds the baseline's by at least "
        f"{FLIP_THRESHOLD}, down when it falls short by as much. Self-comparison lanes are shown "
        f"but never counted. "
        f"The first column is the untouched start state graded the same way: a task whose start "
        f"already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked "
        f"counts.", "",
        "| task | start | " + " | ".join(f"`{n}`" for n in names) + " | flips |",
        "| --- | --- |" + " --- |" * (len(names) + 1),
    ]
    for turn in sorted(counts):
        by = counts[turn]
        marks = []
        for n in flips if not start.get(turn) else ():
            f = flip(by.get(bases[n]), by.get(n))
            if f:
                flips[n][f] += 1
                marks.append(f"{n}: {'fail→pass' if f == 'up' else 'pass→fail'}")
        cells = [f"{by[n][0]}/{by[n][1]}" if n in by else "—" for n in names]
        label = f"`{turn}`" + (" (trivial)" if start.get(turn) else "")
        first = "—" if turn not in start else "pass" if start[turn] else "fail"
        out.append(f"| {label} | {first} | " + " | ".join(cells) + f" | {'; '.join(marks) or '—'} |")
    out += ["", "## Unlocked", "", "| variant | flipped up | flipped down |", "| --- | --- | --- |"]
    out += [f"| `{n}` | {c['up']} | {c['down']} |" for n, c in flips.items()]
    out += ["", "## Cost per solved task", "",
            "Summed `cost_usd` of every run of the variant, divided by its passed runs.", "",
            "| variant | total cost | passed | cost per solved |", "| --- | --- | --- | --- |"]
    for n in names:
        mine = [r for r in rows if r.get("variant") == n]
        cost = sum(r["cost_usd"] for r in mine if isinstance(r.get("cost_usd"), (int, float)))
        passed = sum(1 for r in mine if r.get("resolved"))
        out.append(f"| `{n}` | {cost:.3f} | {passed} | {f'{cost / passed:.3f}' if passed else '—'} |")
    return out + [""]


def report(plan: Plan, rows: Sequence[Mapping]) -> str:
    start_rows = [r for r in rows if r.get("variant") == START]
    rows = [r for r in rows if r.get("variant") not in CHECKS]
    summaries = summarize(plan, rows)
    floor = noise_floor(plan, summaries)
    seen_turns = {r.get("turn_id") for r in rows}
    expected = plan.repeats * len(plan.variants) * len(seen_turns)
    out = [
        f"# {plan.name}",
        "",
        f"{len(rows)} rows of an expected {expected} "
        f"({len(seen_turns)} turn(s) x {len(plan.variants)} variant(s) "
        f"x {plan.repeats} repeat(s)).",
        "",
        "## Gate pass rate",
        "",
        "| variant | runs | passed | pass rate | per-repeat |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name in (v.name for v in plan.variants):
        s = summaries.get(name)
        if s is None or not s.runs:
            out.append(f"| `{name}` | 0 | 0 | — | — |")
            continue
        label = f"`{name}`" + (f" (self-comparison lane for `{s.twin_of}`)" if s.twin_of else "")
        per = ", ".join(f"{v:.2f}" for v in s.per_repeat_pass_rate) or "—"
        out.append(f"| {label} | {s.runs} | {s.passed} | {s.pass_rate:.2f} | {per} |")
    out += ["", "## Spread of every measure", "",
            "Mean alone hides the variance this harness exists to measure, so low/high "
            "and the spread between them are reported beside it.", "",
            "| variant | measure | n | mean | low | high | spread |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    for name in (v.name for v in plan.variants):
        s = summaries.get(name)
        if s is None:
            continue
        for measure in MEASURES:
            stat = s.measures.get(measure)
            if stat is None:
                out.append(f"| `{name}` | `{measure}` | 0 | — | — | — | — |")
                continue
            out.append(
                f"| `{name}` | `{measure}` | {stat.n} | {stat.mean:.3f} | {stat.low:.3f} | "
                f"{stat.high:.3f} | {stat.spread:.3f} |"
            )
    out += [""] + per_task_section(plan, rows + start_rows)
    out += ["## Verdict", ""] + verdict(plan, summaries, floor) + [""]
    return "\n".join(out)


def check_summary(rows: Iterable[Mapping]) -> str:
    """How many tasks each check leaves gradeable, per repo."""
    by: dict[str, dict[str, dict[str, bool]]] = {}
    for r in rows:
        if r.get("variant") in CHECKS:
            by.setdefault(str(r.get("repo")), {}).setdefault(str(r.get("turn_id")), {})[r["variant"]] = bool(r.get("resolved"))
    lines = ["repo: gradeable / trivial / golden fails / not checked"]
    for repo, tasks in sorted(by.items()):
        tally = [0, 0, 0, 0]
        for checks in tasks.values():
            if START not in checks or GOLDEN not in checks:
                tally[3] += 1
            elif checks[START]:
                tally[1] += 1
            elif not checks[GOLDEN]:
                tally[2] += 1
            else:
                tally[0] += 1
        lines.append(f"{Path(repo).name}: " + " / ".join(map(str, tally)))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("plan", type=Path, help="the plan TOML")
    ap.add_argument(
        "--report-only",
        action="store_true",
        help="re-render the report from results.jsonl without running any cell",
    )
    ap.add_argument(
        "--checks-only",
        action="store_true",
        help="grade each task's start state and golden patch, run no model, and say which tasks can count",
    )
    args = ap.parse_args(argv)
    try:
        plan = load_plan(args.plan)
    except PlanError as exc:
        print(f"bad plan: {exc}", file=sys.stderr)
        return 2
    # It authenticates as the owner: unmarked, its model calls are his and go ahead of a
    # guest's. As a job, context holds them while the owner or a guest is using the model
    # (`dream_ports.ask_model`, `coder.sandbox_profile`); the wait counts in `wall_clock_s`.
    os.environ.setdefault("PRONIS_RUNNER_JOB", f"bench-{plan.name}")
    if args.report_only:
        rows = plan_rows(plan, read_rows(plan.results))
    elif args.checks_only:
        rows = run_plan(plan, checks_only=True)
    else:
        if not pronis_env("PRONIS_TOKEN"):
            # Without it context answers 401 in seconds and every cell lands as a fail (2026-11-24).
            print("PRONIS_TOKEN is not set; launch the plan from a unit that reads it (README)", file=sys.stderr)
            return 2
        tasks = load_tasks(plan.taskset, limit=plan.max_tasks)
        declare_busy(plan, seconds_left(plan, tasks, read_rows(plan.results)))
        try:
            rows = run_plan(plan, tasks=tasks, hold=lambda on: hold_boxes(plan, on))
        finally:
            declare_busy(plan, None)
    if args.checks_only:
        print(check_summary(rows))
        return 0
    plan.report.parent.mkdir(parents=True, exist_ok=True)
    plan.report.write_text(report(plan, rows))
    print(f"{len(rows)} rows -> {plan.results}\nreport -> {plan.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
