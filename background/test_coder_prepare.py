"""The coding lane's preparation of a task: what the planner asks to be looked up is read before the
task's first attempt and goes into it (docs/coding-lane.md, "Preparing a task").

No model and no memory is reached: the run and the skill search are fakes."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402
from test_coder import catalogue  # noqa: E402

NOTES = "vkCreateGraphicsPipelines wants a render pass (src/sky.cpp:40)"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    coder.git(root, "init", "-q")
    (root / "a.txt").write_text("a\n")
    coder.commit(root, "start")
    return root


@pytest.fixture(autouse=True)
def skills(tmp_path: Path, monkeypatch) -> None:
    md = tmp_path / "skills" / "debug-vulkan" / "SKILL.md"
    md.parent.mkdir(parents=True)
    md.write_text("---\nname: debug-vulkan\ndescription: find a wrong Vulkan call\n---\nRun the validation layer.\n")
    ref = coder.SkillRef("debug-vulkan", "curated", md, "find a wrong Vulkan call")
    monkeypatch.setattr(coder, "skill_catalogue", lambda: {ref.name: ref})
    monkeypatch.setattr(coder, "memory_hits", lambda goal, kinds=None: coder.MemoryHits(True, [ref.name]))
    monkeypatch.setattr(coder, "USAGE", tmp_path / "usage.jsonl")
    # These scripts count every model call; the skill choice a task without one gets is tested in test_coder.
    monkeypatch.setattr(coder, "choose_skill", lambda task, ask: None)


def omp_lane(**tier) -> coder.Catalogue:
    local = coder.Tier("q", "omp", "hai/box/b/Q/m", "x", **tier)
    base = catalogue()
    return dataclasses.replace(base, tiers={**base.tiers, "q": local}, pinned_retries=1,
                               skills=dataclasses.replace(base.skills, control_every=0)).pin(coder="q")


#: The real skill choice, before the autouse fixture stubs it.
CHOOSE_SKILL = coder.choose_skill


def run_task(root: Path, cat: coder.Catalogue, reply: str, *, raw: dict | None = None, write=None, web=True,
             verdicts: tuple[str, ...] = ("pass",)) -> tuple[coder.TaskRecord, list[tuple[str, dict]]]:
    """One planned task through `_run_task`; returns it and every call made, as (prompt, options)."""
    task = {"title": "draw a sphere", "tier": "q", "files": ["b.txt"], "instruction": "write b.txt",
            "prepare": "how a pipeline is made", "done_when": "`cat b.txt` prints b", **(raw or {})}
    plan = coder.parse_plan(json.dumps({"tasks": [task]}), cat)
    calls: list[tuple[str, dict]] = []
    left = list(verdicts)

    def run(tier: str, prompt: str, **options) -> coder.StepResult:
        calls.append((prompt, options))
        text = "done"
        if prompt.startswith("You prepare one task"):
            text = reply
        elif options.get("read_only"):
            verdict = left.pop(0)
            text = f"VERDICT: {verdict}\nBLOCKING: {'none' if verdict == 'pass' else 'b is wrong'}\nFOLLOW-UP: none"
        else:
            (root / "b.txt").write_text(f"b{len(calls)}\n")
        return coder.StepResult(instruction=prompt, ok=True, session_id="s", session_path=None, text=text, exit_code=0)

    result = coder.OrchestraResult(base=coder.git(root, "rev-parse", "HEAD").strip(), tasks=plan)
    coder._run_task(plan[0], 1, result, goal="g", cwd=root, catalogue=cat, check=None, run=run, write=write, web=web)
    return plan[0], calls


def test_what_the_planner_asked_for_is_looked_up_once_and_reaches_every_attempt(root: Path) -> None:
    task, calls = run_task(root, omp_lane(), json.dumps({"skill": "debug-vulkan", "notes": NOTES}),
                           verdicts=("fail", "pass"))
    prompts = [p for p, _ in calls]
    assert [p.startswith("You prepare one task") for p in prompts].count(True) == 1 and calls[0][1]["read_only"]
    assert "how a pipeline is made" in prompts[0] and "find a wrong Vulkan call" in prompts[0]
    assert calls[0][1]["web"] and calls[0][1]["tools"] == coder.OMP_LOOK_TOOLS
    attempts = [p for p, o in calls[1:] if not o.get("read_only")]
    assert len(attempts) == 2 and "b is wrong" in attempts[1]
    assert all(NOTES in p and "Run the validation layer." in p for p in attempts)
    assert task.status == "done" and task.skill == "debug-vulkan" and task.prepared["notes"] == NOTES


def test_the_finish_line_reaches_the_agent_and_the_judge(root: Path) -> None:
    _, calls = run_task(root, omp_lane(), json.dumps({"skill": None, "notes": NOTES}))
    assert len(calls) == 3 and all("This task is done when: `cat b.txt` prints b" in p for p, _ in calls)


@pytest.mark.parametrize("reply", ["I looked around.", json.dumps({"skill": "made-up", "notes": ""})])
def test_a_look_up_that_finds_nothing_or_names_no_listed_skill_never_stops_the_task(root: Path, reply: str) -> None:
    task, calls = run_task(root, omp_lane(), reply)
    assert task.status == "done" and task.skill is None
    assert "Looked up for this task" not in calls[1][0]


def test_a_look_up_stopped_at_its_budget_is_written_from_what_it_read(root: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "planner_notes", lambda path, **_: "read src/sky.cpp: …")
    cat = omp_lane()
    plan = coder.parse_plan(json.dumps({"tasks": [{"title": "t", "tier": "q", "files": ["b"], "instruction": "x",
                                                   "prepare": "y"}]}), cat)
    stopped = coder.StepResult(instruction="", ok=False, session_id="s", session_path=root / "s.jsonl",
                               text="stopped: 30 tool calls", exit_code=1)
    asked: list[str] = []

    def write(tier: coder.Tier, prompt: str) -> coder.StepResult:
        asked.append(prompt)
        return dataclasses.replace(stopped, ok=True, text=json.dumps({"skill": None, "notes": ["one", "two"]}))

    coder.prepare_task(plan[0], catalogue=cat, run=lambda *a, **k: stopped, write=write, max_time_s=900, web=True)
    assert "read src/sky.cpp" in asked[0] and plan[0].prepared["notes"] == "one\ntwo"


def test_the_look_up_has_a_share_of_the_attempts_time(root: Path) -> None:
    # Lane run 41 (2026-12-16): a look-up on the local model, with thinking on, used the run's whole two hours
    # and wrote no notes, before the task's first attempt had started.
    task = coder.parse_plan(json.dumps({"tasks": [{"title": "t", "tier": "q", "files": ["b"], "instruction": "x",
                                                   "prepare": "y"}]}), omp_lane())[0]
    seen: list[dict] = []

    def run(tier: str, prompt: str, **options) -> coder.StepResult:
        seen.append(options)
        return coder.StepResult(instruction=prompt, ok=True, session_id="s", session_path=None,
                                text=json.dumps({"skill": None, "notes": NOTES}), exit_code=0)

    coder.prepare_task(task, catalogue=omp_lane(), run=run, write=None, max_time_s=7200, web=True)
    assert seen[0]["max_time"] == 7200 // coder.PREPARE_SHARE


def test_notes_are_cut_to_their_length(root: Path) -> None:
    task, _ = run_task(root, omp_lane(), json.dumps({"skill": None, "notes": "x" * 9000}))
    assert len(task.prepared["notes"]) == coder.PREPARE_MAX_CHARS


def test_without_the_internet_the_look_up_reads_the_repository_only(root: Path) -> None:
    _, calls = run_task(root, omp_lane(), json.dumps({"skill": None, "notes": NOTES}), web=False)
    assert not calls[0][1]["web"] and calls[0][1]["tools"] is None
    assert "none of your tools reaches the network" in calls[0][0]


def test_a_task_that_asks_for_nothing_is_not_prepared(root: Path) -> None:
    task, calls = run_task(root, omp_lane(), "", raw={"prepare": None, "done_when": None})
    assert len(calls) == 2 and not task.prepared and "done when" not in calls[0][0]


def test_a_run_on_one_tier_is_told_to_divide_the_goal_into_parts_that_stand_alone() -> None:
    lane = catalogue()
    assert "stand alone" in coder.plan_size_lines(lane.pin(coder="haiku"), 900)["after_rule"]
    assert "When in doubt, leave it out" in coder.plan_size_lines(lane, 900)["after_rule"]


def test_a_task_with_no_skill_is_given_the_one_its_judge_picks_from_the_memorys_list(root: Path, monkeypatch) -> None:
    # The autouse stub turns the choice off; this test is the choice, so it wraps the real one.
    seen: list[str] = []

    def recording(task: str, ask):
        return CHOOSE_SKILL(task, lambda prompt: (seen.append(prompt), "1")[1])

    monkeypatch.setattr(coder, "choose_skill", recording)
    task, calls = run_task(root, omp_lane(), "", raw={"prepare": None, "done_when": None})
    assert seen and "1. debug-vulkan: find a wrong Vulkan call" in seen[0]
    assert task.skill == "debug-vulkan" and task.skill_state == "trial"
    agent = [p for p, o in calls if not o.get("read_only")]
    assert agent and "Run the validation layer." in agent[0]
