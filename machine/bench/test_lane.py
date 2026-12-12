"""The coding lane as a bench variant: parse, isolation, setup = false, cell hygiene.

`coder.orchestrate` is replaced by a fake that records what the lane would see
during the call; nothing here reaches a model, omp or the owner's state.
"""

from __future__ import annotations

import dataclasses
import json
import subprocess
from pathlib import Path

import pytest

import candidate as cand
from candidate import Lane, LaneCandidate, lane_environment, pinned_catalogue
from plan import PlanError, harness_candidate, load_plan

coder = cand._coder()


def _plan_file(tmp_path: Path, variants: str) -> Path:
    path = tmp_path / "plan.toml"
    path.write_text(f'[plan]\ntaskset = "t.json"\nself_comparison = false\n{variants}')
    return path


def test_lane_variants_parse_with_tiers_setup_and_baseline(tmp_path):
    plan = load_plan(_plan_file(tmp_path, """
[variants.bare]
lane = { planner = "openrouter-selfhost", coder = "openrouter-selfhost", setup = false }
[variants.setup]
lane = { coder = "openrouter-selfhost" }
baseline = "bare"
"""))
    bare, setup = plan.variants
    assert bare.lane == Lane("openrouter-selfhost", "openrouter-selfhost", False)
    assert setup.lane == Lane("", "openrouter-selfhost", True)
    assert setup.baseline == "bare" and bare.baseline is None
    assert isinstance(harness_candidate(bare), LaneCandidate)


@pytest.mark.parametrize(
    "variant, message",
    [
        ('lane = { coder = "openrouter-selfhost" }\nmodel = "m"', r"\['model'\]"),
        ('lane = { coder = "openrouter-selfhost" }\nconfig_dir = "x"', r"\['config_dir'\]"),
        ('lane = { coder = "no-such-tier" }', "no-such-tier"),
        ('lane = { planner = "no-such-tier" }', "no-such-tier"),
        ('lane = { coder = "openrouter-selfhost", setup = "no" }', "setup is true or false"),
        ('lane = { coder = "openrouter-selfhost", nope = 1 }', "planner, coder, judge, setup, plans and write_plans only"),
        ('lane = { judge = "no-such-tier" }', "no-such-tier"),
        ('lane = { coder = "openrouter-selfhost", plans = "/no/such.json" }', "no/such.json"),
        ('model = "m"\nbaseline = "ghost"', "ghost"),
        ('model = "m"\nbaseline = "v"', "another variant"),
    ],
)
def test_a_bad_lane_or_baseline_is_refused_at_load(tmp_path, variant, message):
    with pytest.raises(PlanError, match=message):
        load_plan(_plan_file(tmp_path, f"[variants.v]\n{variant}\n"))


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "cell" / "repo"
    root.mkdir(parents=True)
    coder.git(root, "init", "-q")
    (root / "a.txt").write_text("start\n")
    coder.commit(root, "start")
    (root / "overlay.txt").write_text("recovered working state\n")  # uncommitted, like a turn's overlay
    return root


def _fake(seen: dict, *, boom: bool = False):
    def orchestrate(goal, *, cwd, session_dir, catalogue, check, max_time_s=None, runner=None):
        seen.update(
            goal=goal, catalogue=catalogue, check=check, session_dir=session_dir, runner=runner,
            usage=coder.USAGE, goal_runs=coder.GOAL_RUNS, pages=coder.PAGES, research=coder.PRONIS_RESEARCH,
            runs=coder.RUNS, skills=coder.skill_catalogue(), hits=coder.memory_hits("g"),
            rules=coder.engineering("Build"),
        )
        (cwd / "work.txt").write_text("done\n")
        coder.commit(cwd, "task 1")
        if boom:
            raise RuntimeError("lane died")
        return coder.OrchestraResult(cost_usd=1.5, planning=[{}], tasks=[coder.TaskRecord("t", "x", "i")])
    return orchestrate


def test_a_lane_cell_pins_the_tiers_isolates_the_ledgers_and_keeps_runs_real(repo, monkeypatch):
    seen: dict = {}
    monkeypatch.setattr(coder, "orchestrate", _fake(seen))
    real_runs = coder.RUNS
    sentinel = object()
    result = LaneCandidate(
        Lane("opus", "openrouter-selfhost", True), "v", runner=sentinel, spent=lambda: None
    ).run(repo, "the goal")

    cat = seen["catalogue"]
    assert (cat.planner, cat.pinned, cat.skills.control_every) == ("opus", "openrouter-selfhost", 0)
    assert seen["goal"] == "the goal" and seen["check"] is None and seen["runner"] is sentinel
    cell = repo.parent / "lane"
    for key in ("usage", "goal_runs", "pages", "research"):
        assert seen[key].is_relative_to(cell), key
    assert seen["runs"] == real_runs == coder.RUNS
    assert result.cost_usd == 1.5 and result.turns == 1
    assert (cell / "result.json").is_file()


def test_a_lane_judge_pins_the_judge_role_and_leaves_it_alone_when_unset(tmp_path):
    (variant,) = load_plan(_plan_file(tmp_path, '[variants.v]\nlane = { coder = "openrouter-selfhost", judge = "opus" }\n')).variants
    assert variant.lane.judge == "opus"
    assert pinned_catalogue(variant.lane).judge == "opus"
    assert pinned_catalogue(Lane(coder="openrouter-selfhost")).judge == coder.load_catalogue().judge


def test_write_plans_plans_each_goal_once_runs_no_task_and_keeps_a_replayable_plan(repo, tmp_path, monkeypatch):
    seen: dict = {}

    def orchestrate(goal, *, session_dir, catalogue, plan=None, **_):
        seen.update(plan=plan, run_task=coder._run_task)
        tasks = [coder.TaskRecord("Fix it", "opus", "Edit a.txt.", klass="bug-fix", kind="build")]
        session_dir.mkdir(parents=True, exist_ok=True)
        (session_dir / "plan.json").write_text(json.dumps([dataclasses.asdict(t) for t in tasks]))
        return coder.OrchestraResult(planning=[{}], tasks=tasks)

    monkeypatch.setattr(coder, "orchestrate", orchestrate)
    real_run_task = coder._run_task
    out = tmp_path / "opus-plans.json"
    lane = Lane(planner="opus", coder="openrouter-selfhost", write_plans=str(out))
    LaneCandidate(lane, "v", spent=lambda: None).run(repo, "the goal")
    assert seen["plan"] is None and seen["run_task"] is not real_run_task and coder._run_task is real_run_task
    written = json.loads(out.read_text())
    assert list(written) == ["the goal"]
    (task,) = coder.parse_plan(written["the goal"], pinned_catalogue(lane))
    assert (task.title, task.instruction, task.klass, task.kind) == ("Fix it", "Edit a.txt.", "bug-fix", "build")
    with pytest.raises(coder.CoderError, match="already planned"):
        LaneCandidate(lane, "v", spent=lambda: None).run(repo, "the goal")
    with pytest.raises(PlanError, match="plans or write_plans"):
        load_plan(_plan_file(tmp_path, f'[variants.v]\nlane = {{ plans = "{out}", write_plans = "x.json" }}\n'))


def test_a_lane_with_plans_replays_the_goals_plan_and_refuses_a_goal_it_lacks(repo, tmp_path, monkeypatch):
    seen: dict = {}

    def orchestrate(goal, *, plan=None, **_):
        seen.update(goal=goal, plan=plan)
        return coder.OrchestraResult(planning=[], tasks=[coder.TaskRecord("t", "x", "i")])

    monkeypatch.setattr(coder, "orchestrate", orchestrate)
    plans = tmp_path / "plans.json"
    plans.write_text('{"the goal": "{\\"tasks\\": []}"}')
    lane = Lane(coder="openrouter-selfhost", plans=str(plans))
    LaneCandidate(lane, "v", spent=lambda: None).run(repo, "the goal")
    assert seen == {"goal": "the goal", "plan": '{"tasks": []}'}
    with pytest.raises(coder.CoderError, match="no plan for this goal"):
        LaneCandidate(lane, "v", spent=lambda: None).run(repo, "another goal")
    # The variant parses with it, and a file that is not a goal-to-plan object is refused.
    (variant,) = load_plan(_plan_file(tmp_path, f'[variants.v]\nlane = {{ coder = "openrouter-selfhost", plans = "{plans}" }}\n')).variants
    assert variant.lane.plans == str(plans)
    plans.write_text("[]")
    with pytest.raises(PlanError, match="goal to plan text"):
        load_plan(_plan_file(tmp_path, f'[variants.v]\nlane = {{ coder = "openrouter-selfhost", plans = "{plans}" }}\n'))


def test_the_lane_commits_are_folded_back_so_bench_sees_the_whole_change(repo, monkeypatch):
    monkeypatch.setattr(coder, "orchestrate", _fake({}))
    start = coder.git(repo, "rev-parse", "HEAD").strip()
    LaneCandidate(Lane(coder="sonnet")).run(repo, "g")
    assert coder.git(repo, "rev-parse", "HEAD").strip() == start
    staged = coder.git(repo, "diff", "--cached", "--name-only").split()
    assert sorted(staged) == ["overlay.txt", "work.txt"]


def test_setup_false_removes_skills_memory_and_rules_for_that_run_only(repo, monkeypatch):
    off: dict = {}
    monkeypatch.setattr(coder, "orchestrate", _fake(off))
    LaneCandidate(Lane(coder="sonnet", setup=False)).run(repo, "g")
    assert off["skills"] == {} and off["hits"] == coder.MemoryHits(False) and off["rules"] == ""

    real = (coder.skill_catalogue, coder.memory_hits, coder.engineering, coder.USAGE, coder.PAGES)
    with lane_environment(repo.parent / "x", setup=True):
        assert coder.skill_catalogue is real[0] and coder.engineering is real[2]
    assert (coder.skill_catalogue, coder.memory_hits, coder.engineering, coder.USAGE, coder.PAGES) == real
    assert coder.engineering("Build").startswith("## Build")


def test_the_patches_are_undone_when_the_lane_dies(repo, monkeypatch):
    real = (coder.skill_catalogue, coder.memory_hits, coder.engineering, coder.USAGE, coder.PAGES,
            coder.PRONIS_RESEARCH, coder.GOAL_RUNS, coder._memory_search)
    monkeypatch.setattr(coder, "orchestrate", _fake({}, boom=True))
    start = coder.git(repo, "rev-parse", "HEAD").strip()
    with pytest.raises(RuntimeError, match="lane died"):
        LaneCandidate(Lane(coder="sonnet", setup=False)).run(repo, "g")
    assert real == (coder.skill_catalogue, coder.memory_hits, coder.engineering, coder.USAGE, coder.PAGES,
                    coder.PRONIS_RESEARCH, coder.GOAL_RUNS, coder._memory_search)
    assert coder.git(repo, "rev-parse", "HEAD").strip() == start


def test_the_memory_search_still_reads_the_real_field(repo, monkeypatch):
    real_pages = coder.PAGES
    roots = []
    monkeypatch.setattr(coder, "_memory_search", lambda q, k: roots.append(coder.PAGES) or [])
    with lane_environment(repo.parent / "x", setup=True):
        assert coder.PAGES != real_pages
        coder._memory_search("q", 1)
        assert coder.PAGES != real_pages
    assert roots == [real_pages]


def test_the_self_comparison_twin_of_a_lane_variant_runs_the_lane_too(tmp_path):
    path = _plan_file(tmp_path, '[variants.v]\nlane = { coder = "sonnet" }\n').read_text()
    (tmp_path / "twin.toml").write_text(path.replace("self_comparison = false", "self_comparison = true"))
    first, twin = load_plan(tmp_path / "twin.toml").variants
    assert twin.twin_of == "v" and twin.lane == first.lane == Lane("", "sonnet", True)
    assert isinstance(harness_candidate(twin), LaneCandidate)


def test_a_lane_cell_costs_what_the_ledger_grew_by_not_the_lanes_estimate(repo, monkeypatch):
    monkeypatch.setattr(coder, "orchestrate", _fake({}))
    readings = iter([10.25, 11.0])
    result = LaneCandidate(Lane(coder="sonnet"), spent=lambda: next(readings)).run(repo, "g")
    assert result.cost_usd == 0.75


def test_the_claude_tiers_the_ledger_never_sees_are_added_to_it(repo, monkeypatch):
    def orchestrate(goal, **_):
        return coder.OrchestraResult(cost_usd=2.0, unfenced_cost_usd=0.5, planning=[{}])

    monkeypatch.setattr(coder, "orchestrate", orchestrate)
    readings = iter([1.0, 1.25])
    assert LaneCandidate(Lane(coder="sonnet"), spent=lambda: next(readings)).run(repo, "g").cost_usd == 0.75


def test_with_no_ledger_answer_a_lane_cell_falls_back_to_its_estimate(repo, monkeypatch, capsys):
    monkeypatch.setattr(coder, "orchestrate", _fake({}))
    monkeypatch.delenv("PRONIS_TOKEN", raising=False)
    assert LaneCandidate(Lane(coder="sonnet")).run(repo, "g").cost_usd == 1.5
    assert "no ledger figure" in capsys.readouterr().err


def test_a_lane_cell_keeps_every_attempts_verdict_and_a_failed_clean_up(repo, monkeypatch):
    # The cell's sessions and result.json are deleted with it; split7's rejections and
    # its 6-second clean-up failure could not be read back afterwards.
    def orchestrate(goal, **_):
        task = coder.TaskRecord("Verify tests", "any-local", "i", status="failed", attempts=[
            coder.Attempt("any-local", False, True, "fail", "the agent did not finish (124): timed out", 0, 1800, ""),
            coder.Attempt("any-local", True, True, "fail", "no change at all", 0, 940, ""),
        ])
        return coder.OrchestraResult(
            tasks=[task], reason="task 1 (Verify tests) was rejected on every tier it tried",
            cleanup={"step": {"tier": "sonnet", "ok": False, "exit_code": 1, "seconds": 6.1,
                              "error": "API Error: overloaded"}, "kept": False, "check_ok": True},
        )

    monkeypatch.setattr(coder, "orchestrate", orchestrate)
    out = LaneCandidate(Lane(coder="any-local"), spent=lambda: None).run(repo, "g").stdout
    assert "task 1 attempt 1 [any-local] fail, 1800 s: the agent did not finish (124): timed out" in out
    assert "task 1 attempt 2 [any-local] fail, 940 s: no change at all" in out
    assert "clean-up [sonnet] failed (exit 1), 6 s: API Error: overloaded" in out
    assert out.endswith("task 1 (Verify tests) was rejected on every tier it tried")


def test_a_lane_cell_hands_the_bench_its_last_rejected_attempt(repo, monkeypatch):
    # Run N (2026-11-24): the bench must grade the work the judge threw away, not only the start.
    def orchestrate(goal, **_):
        task = coder.TaskRecord("Fix it", "any-local", "i", status="failed", attempts=[
            coder.Attempt("any-local", True, True, "fail", "docs missing", 0, 600, "", kept="aaa"),
            coder.Attempt("any-local", True, True, "fail", "still missing", 0, 500, "", kept="bbb"),
        ])
        return coder.OrchestraResult(tasks=[task], reason="rejected on every tier it tried")

    monkeypatch.setattr(coder, "orchestrate", orchestrate)
    assert LaneCandidate(Lane(coder="any-local"), spent=lambda: None).run(repo, "g").rejected == "bbb"
