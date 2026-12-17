"""The matrix, the resume, and the one thing that makes the report worth reading:
it refuses to call noise a result.

Every candidate here is a stub. No model is called, nothing leaves the machine,
and the stubs are deterministic — which is what lets a test assert that a real
gap IS reported, that a zero gap is NOT, and that a gap smaller than a lane's own
run-to-run variation is thrown away even though it looks like a difference.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import plan as plan_mod
import run as run_mod
import taskset as taskset_mod
from candidate import CandidateResult
from plan import (
    NO_DIFFERENCE,
    PlanError,
    Plan,
    cell,
    load_plan,
    load_tasks,
    noise_floor,
    GOLDEN,
    START,
    plan_rows,
    read_rows,
    report,
    run_plan,
    summarize,
)

C1 = "2026-02-01T10:00:00+00:00"
TURN1 = "2026-02-01T11:00:00+00:00"
C2 = "2026-02-01T12:00:00+00:00"
TURN2 = "2026-02-01T13:00:00+00:00"
C3 = "2026-02-01T14:00:00+00:00"
# Two files, so both turns start from a state the gate rejects.
GATE = "#!/bin/sh\nexit 0\n"
# Each golden commit lands the test that its turn must make pass (fail-to-pass): a
# gate alone cannot grade consecutive turns, as the next turn's start is this one's golden.
TEST_A = "from pathlib import Path\n\n\ndef test_a():\n    assert Path('a.txt').read_text() == '42\\n'\n"
TEST_B = TEST_A.replace("test_a", "test_b").replace("a.txt", "b.txt")


@dataclass
class WriteStub:
    """Writes a fixed answer into both files, or nothing at all. `passes` may be
    a list, consumed one entry per run — a lane that is right on one repeat and
    wrong on the next, which is what a nondeterministic model looks like."""

    name: str
    passes: bool | list[bool] = True
    cost_usd: float = 1.0
    calls: list[str] = field(default_factory=list)

    def _next(self) -> bool:
        if isinstance(self.passes, bool):
            return self.passes
        return self.passes[len(self.calls) % len(self.passes)]

    def run(self, repo_copy: Path, prompt: str) -> CandidateResult:
        answer = self._next()
        self.calls.append(prompt)
        if answer:
            (repo_copy / "a.txt").write_text("42\n")
            (repo_copy / "b.txt").write_text("42\n")
        return CandidateResult(cost_usd=self.cost_usd, turns=1)


def _commit(repo: Path, message: str, when: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", message],
        check=True,
        capture_output=True,
        env=env,
    )


@pytest.fixture
def bench_fixture(tmp_path):
    """A repo with two gradeable turns, and the task set `taskset.py` builds
    from them — the same JSON a plan file names."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    gate = repo / ".conductor-check"
    gate.write_text(GATE)
    gate.chmod(0o755)
    (repo / "a.txt").write_text("0\n")
    (repo / "b.txt").write_text("0\n")
    _commit(repo, "start", C1)
    (repo / "a.txt").write_text("42\n")
    (repo / "test_a.py").write_text(TEST_A)
    _commit(repo, "half of it", C2)
    (repo / "b.txt").write_text("42\n")
    (repo / "test_b.py").write_text(TEST_B)
    _commit(repo, "the rest", C3)

    transcripts = tmp_path / "transcripts"
    transcripts.mkdir()
    records = [
        {
            "type": "user", "uuid": "turn-1", "timestamp": TURN1, "cwd": str(repo),
            "gitBranch": "main", "sessionId": "sess-1", "message": {"content": "fix a"},
        },
        {
            "type": "user", "uuid": "turn-2", "timestamp": TURN2, "cwd": str(repo),
            "gitBranch": "main", "sessionId": "sess-1", "message": {"content": "fix b"},
        },
    ]
    (transcripts / "sess-1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))

    built = taskset_mod.build_taskset(transcripts)
    assert len(built["kept"]) == 2, built["rejected"]
    taskset_json = tmp_path / "taskset.json"
    taskset_json.write_text(json.dumps(built))
    return {"repo": repo, "taskset": taskset_json, "tmp": tmp_path}


#: Graded for real, in the sandbox: one journey per grading path. The rest test the matrix,
#: resume and report, and grade in-process (`test_run_grading.py` covers `run.score` itself).
REAL_GRADE = {
    "test_two_variants_two_turns_two_repeats_is_the_full_matrix",
    "test_a_commit_task_set_runs_end_to_end_with_the_commit_message_as_prompt",
}


def _score_in_process(repo_copy, golden_commit=None, source=None, *, baseline=(), reference=False, gate_output=None):
    """`run.score` for this fixture without a sandboxed pytest per cell (about 0.5 s each,
    16 to 30 per test): the golden commit's test files run in this process on the copy."""
    if not golden_commit:
        return False, "gate-only", []
    repo = source or repo_copy
    names = subprocess.run(["git", "-C", str(repo), "diff-tree", "--no-commit-id", "--name-only", "-r", golden_commit],
                           check=True, capture_output=True, text=True).stdout.split()
    tests = [n for n in names if n.startswith("test_") and n.endswith(".py")]
    assert tests, f"the fixture's golden commit {golden_commit} lands a test"
    for name in tests:
        code = subprocess.run(["git", "-C", str(repo), "show", f"{golden_commit}:{name}"],
                              check=True, capture_output=True, text=True).stdout
        found: dict = {}
        exec(compile(code, name, "exec"), found)
        cwd = os.getcwd()
        os.chdir(repo_copy)
        try:
            for fn in (v for k, v in found.items() if k.startswith("test_")):
                fn()
        except (AssertionError, OSError):
            return False, "fail-to-pass", []
        finally:
            os.chdir(cwd)
    return True, "fail-to-pass", []


@pytest.fixture(autouse=True)
def _fast_grade(request, monkeypatch):
    if request.node.originalname not in REAL_GRADE:
        monkeypatch.setattr(run_mod, "score", _score_in_process)


def _runs(rows):
    """The matrix cells, without the per-task start and golden check rows."""
    return [r for r in rows if r["variant"] not in (START, GOLDEN)]


def _write_plan(tmp_path: Path, body: str, name: str = "plan.toml") -> Path:
    path = tmp_path / name
    path.write_text(body)
    return path


def _plan(bench_fixture, *, variants: str, repeats: int = 2, self_comparison: bool = False,
          name: str = "p", filename: str = "plan.toml") -> Plan:
    body = (
        f"[plan]\nname = {name!r}\ntaskset = \"taskset.json\"\nrepeats = {repeats}\n"
        f"results = \"results.jsonl\"\nreport = \"report.md\"\n"
        f"self_comparison = {'true' if self_comparison else 'false'}\n\n{variants}"
    )
    return load_plan(_write_plan(bench_fixture["tmp"], body, filename))


def _factory(stubs: dict[str, WriteStub]):
    return lambda variant: stubs[variant.name]


TWO_VARIANTS = (
    '[variants.alpha]\nmodel = "m"\n\n[variants.beta]\nmodel = "m"\n'
)


def test_the_taskset_carries_the_transcript_a_plan_replays_from(bench_fixture):
    tasks = load_tasks(bench_fixture["taskset"])
    assert {t.turn_id for t in tasks} == {"turn-1", "turn-2"}
    assert all(t.transcript.is_file() for t in tasks)


def test_two_variants_two_turns_two_repeats_is_the_full_matrix(bench_fixture, capsys):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    cells = [cell(r) for r in _runs(rows)]
    with capsys.disabled():
        print(f"\n{len(cells)} cells: {sorted(c[1:] for c in cells)}")
    assert len(cells) == 8, "2 turns x 2 variants x 2 repeats"
    assert len(set(cells)) == 8, "every cell distinct"
    assert {c[1] for c in cells} == {"turn-1", "turn-2"}
    assert {c[2] for c in cells} == {"alpha", "beta"}
    assert {c[3] for c in cells} == {0, 1}
    assert len(stubs["alpha"].calls) == 4



def test_each_model_cell_holds_the_box_and_frees_it_after(bench_fixture):
    """A friend picking another model waits for the gap between two cells (2026-11-30): the box
    is held around each model cell, never around the golden or start checks."""
    plan = _plan(bench_fixture, variants=TWO_VARIANTS)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    calls: list[tuple[bool, int]] = []
    rows = run_plan(plan, candidate_factory=_factory(stubs),
                    hold=lambda on: calls.append((on, len(stubs["alpha"].calls) + len(stubs["beta"].calls))))
    model_cells = len(_runs(rows))
    assert model_cells > 0
    assert [on for on, _ in calls] == [True, False] * model_cells
    # Each hold is taken before its cell runs and freed after it.
    assert [n for _, n in calls] == [n for i in range(model_cells) for n in (i, i + 1)]

def test_the_self_comparison_lane_is_added_by_default(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, self_comparison=True)
    names = [v.name for v in plan.variants]
    assert names == ["alpha", "beta", "alpha-selfcheck"]
    twin = plan.variants[-1]
    assert twin.twin_of == "alpha" and twin.model == plan.variants[0].model


def test_a_real_difference_between_stubs_is_reported_as_a_win(bench_fixture, capsys):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2, self_comparison=True)
    stubs = {
        "alpha": WriteStub("alpha", passes=True),
        "alpha-selfcheck": WriteStub("alpha-selfcheck", passes=True),
        "beta": WriteStub("beta", passes=False),
    }
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    text = report(plan, rows)
    with capsys.disabled():
        print("\n" + text)
    summaries = summarize(plan, rows)
    assert summaries["alpha"].pass_rate == 1.0
    assert summaries["beta"].pass_rate == 0.0
    assert noise_floor(plan, summaries).pass_rate == 0.0
    assert "`alpha` wins on the gate" in text
    assert NO_DIFFERENCE not in text.split("## Verdict")[1].splitlines()[2]


def test_two_identical_stubs_under_different_names_are_no_detectable_difference(
    bench_fixture, capsys
):
    """The noise-floor test. Same behaviour, two names: whatever separates them
    is the floor, and nothing at or below the floor may be called a finding."""
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2, self_comparison=True)
    stubs = {name: WriteStub(name, passes=True) for name in ("alpha", "beta", "alpha-selfcheck")}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    text = report(plan, rows)
    with capsys.disabled():
        print("\n" + text)
    assert NO_DIFFERENCE in text
    assert "wins on the gate" not in text


def test_a_gap_smaller_than_a_lanes_own_variation_is_not_a_finding(bench_fixture, capsys):
    """The floor is not just the zero case. Here `beta` really does pass more
    often than `alpha` — and the self-comparison lane swings wider than that gap
    all by itself, so the report must still refuse to name a winner."""
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2, self_comparison=True)
    # Run order is repeat -> turn -> variant, so each lane sees turn-1@r0,
    # turn-2@r0, turn-1@r1, turn-2@r1: a lane that passes a whole repeat and
    # fails the next one.
    stubs = {
        "alpha": WriteStub("alpha", passes=[True, True, False, False]),
        "alpha-selfcheck": WriteStub("alpha-selfcheck", passes=[True, True, False, False]),
        "beta": WriteStub("beta", passes=[True, True, True, False]),
    }
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    summaries = summarize(plan, rows)
    floor = noise_floor(plan, summaries)
    text = report(plan, rows)
    with capsys.disabled():
        print(f"\nalpha={summaries['alpha'].pass_rate} beta={summaries['beta'].pass_rate} "
              f"floor={floor.pass_rate}\n" + text)
    assert summaries["beta"].pass_rate > summaries["alpha"].pass_rate
    assert floor.pass_rate == 1.0, "a lane that swings 1.0 -> 0.0 between repeats"
    assert NO_DIFFERENCE in text
    assert "wins on the gate" not in text


def test_a_killed_run_resumes_without_duplicating_rows(bench_fixture, capsys):
    first = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1, filename="first.toml")
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    partial = run_plan(first, candidate_factory=_factory(stubs))
    assert len(_runs(partial)) == 4
    # A run killed mid-write leaves a torn last line; the resume must read past it.
    with first.results.open("a") as fh:
        fh.write('{"schema": 2, "model": "harn')

    resumed_plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2, filename="second.toml")
    rows = run_plan(resumed_plan, candidate_factory=_factory(stubs))
    cells = [cell(r) for r in _runs(rows)]
    with capsys.disabled():
        print(f"\nfirst pass ran {len(partial)} cells, resume holds {len(cells)}")
    assert len(cells) == 8 and len(set(cells)) == 8
    assert len(stubs["alpha"].calls) == 4, "the resume re-ran only the missing cells"
    assert [c for c in cells if c[3] == 0] == [cell(r) for r in _runs(partial)]


def test_max_cells_runs_one_slice_and_leaves_the_rest_for_the_next_resume(bench_fixture, capsys):
    """`slice.py`'s hook: a resumable, single-cell step rather than the whole
    matrix — reusing resume (`done`) is what makes the second call pick up
    exactly where the first left off, with no second progress store."""
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    factory = _factory(stubs)
    first = run_plan(plan, candidate_factory=factory, max_cells=1)
    with capsys.disabled():
        print(f"\nfirst slice: {len(first)} rows")
    assert len(_runs(first)) == 1
    assert len(stubs["alpha"].calls) + len(stubs["beta"].calls) == 1

    second = run_plan(plan, candidate_factory=factory, max_cells=1)
    assert len(_runs(second)) == 2
    assert len(stubs["alpha"].calls) + len(stubs["beta"].calls) == 2
    assert len({cell(r) for r in _runs(second)}) == 2, "the second slice ran a different cell, not the same one again"

    full = run_plan(plan, candidate_factory=factory)
    assert len(_runs(full)) == 8, "an unbounded run finishes the rest of the matrix"


def test_only_this_plans_rows_are_reported(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    run_plan(plan, candidate_factory=_factory({"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}))
    with plan.results.open("a") as fh:
        fh.write(json.dumps({"plan": "someone-elses", "variant": "alpha", "resolved": True}) + "\n")
        fh.write(json.dumps({"model": "one-off bench() run", "resolved": True}) + "\n")
    assert len(_runs(plan_rows(plan, read_rows(plan.results)))) == 4


def test_a_plan_without_a_self_comparison_lane_names_no_winner(bench_fixture, capsys):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1, self_comparison=False)
    stubs = {"alpha": WriteStub("alpha", passes=True), "beta": WriteStub("beta", passes=False)}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    text = report(plan, rows)
    with capsys.disabled():
        print("\n" + text.split("## Verdict")[1])
    assert "No winner named" in text
    assert "wins on the gate" not in text


def test_the_report_states_spread_not_only_the_mean(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2, self_comparison=False)
    stubs = {"alpha": WriteStub("alpha", cost_usd=2.0), "beta": WriteStub("beta", cost_usd=1.0)}
    text = report(plan, run_plan(plan, candidate_factory=_factory(stubs)))
    assert "| low | high | spread |" in text
    assert "| `alpha` | `cost_usd` | 4 | 2.000 | 2.000 | 2.000 | 0.000 |" in text
    assert "| `beta` | `cost_usd` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |" in text


def test_a_dead_cell_leaves_no_row_so_the_next_run_retries_it(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)

    class Exploding:
        name = "boom"

        def run(self, repo_copy, prompt):
            raise RuntimeError("no API key")

    seen = []
    rows = run_plan(
        plan,
        candidate_factory=lambda v: Exploding() if v.name == "beta" else WriteStub(v.name),
        on_error=lambda task, variant, repeat, exc: seen.append((variant.name, str(exc))),
    )
    assert len(_runs(rows)) == 2 and {r["variant"] for r in _runs(rows)} == {"alpha"}
    assert [name for name, _ in seen] == ["beta", "beta"]


@pytest.mark.parametrize(
    "body, message",
    [
        ('[plan]\ntaskset = "t.json"\n', "no [variants."),
        ('[plan]\n[variants.a]\nmodel = "m"\n', "needs `taskset`"),
        ('[plan]\ntaskset = "t.json"\nrepeats = 0\n[variants.a]\nmodel = "m"\n', "repeats"),
        ('[plan]\ntaskset = "t.json"\n[variants.a]\nmdoel = "m"\n', "unknown key"),
        ('[plan]\ntaskset = "t.json"\nnope = 1\n[variants.a]\nmodel = "m"\n', "unknown key"),
    ],
)
def test_a_plan_that_cannot_be_run_fails_loud(tmp_path, body, message):
    with pytest.raises(PlanError, match=message.replace("[", r"\[")):
        load_plan(_write_plan(tmp_path, body))


def test_config_dir_parses_expands_and_reaches_the_twin_and_the_harness_variant(tmp_path):
    path = _write_plan(
        tmp_path,
        """
[plan]
taskset = "t.json"
[variants.bare]
model = "m"
[variants.profile]
model = "m"
config_dir = "~/.claude-shared"
""",
    )
    plan = load_plan(path)
    by_name = {v.name: v for v in plan.variants}
    assert by_name["bare"].config_dir is None
    assert by_name["profile"].config_dir == Path("~/.claude-shared").expanduser()
    assert by_name["profile"].as_harness_variant().config_dir == by_name["profile"].config_dir

    first_profile = _write_plan(
        tmp_path,
        '[plan]\ntaskset = "t.json"\n[variants.p]\nmodel = "m"\nconfig_dir = "prof"\n',
        name="p2.toml",
    )
    lanes = {v.name: v for v in load_plan(first_profile).variants}
    assert lanes["p-selfcheck"].config_dir == lanes["p"].config_dir == (tmp_path / "prof").resolve()

    bad = _write_plan(tmp_path, '[plan]\ntaskset = "t"\n[variants.p]\nmodel = "m"\nconfig_dir = 3\n', name="p3.toml")
    with pytest.raises(PlanError, match="config_dir"):
        load_plan(bad)


def test_the_report_shows_which_tasks_flipped_against_the_baseline(bench_fixture, capsys):
    """alpha (baseline) fails turn-1 and passes turn-2; beta passes turn-1 and
    fails turn-2. One flip up, one down, and the twin is shown but not counted."""
    variants = TWO_VARIANTS
    plan = _plan(bench_fixture, variants=variants, repeats=2, self_comparison=True)
    # run order per lane: turn-1@r0, turn-2@r0, turn-1@r1, turn-2@r1
    stubs = {
        "alpha": WriteStub("alpha", passes=[False, True, False, True], cost_usd=1.0),
        "alpha-selfcheck": WriteStub("alpha-selfcheck", passes=[True, True, True, True]),
        "beta": WriteStub("beta", passes=[True, False, True, False], cost_usd=3.0),
    }
    text = report(plan, run_plan(plan, candidate_factory=_factory(stubs)))
    with capsys.disabled():
        print("\n" + text.split("## Per task")[1].split("## Verdict")[0])
    section = text.split("## Per task")[1].split("## Verdict")[0]
    rows = [l for l in section.splitlines() if l.startswith("| `turn-")]
    assert len(rows) == 2, "one row per task"
    t1 = next(l for l in rows if "`turn-1`" in l)
    t2 = next(l for l in rows if "`turn-2`" in l)
    assert t1 == "| `turn-1` | fail | 0/2 | 2/2 | 2/2 | beta: fail→pass |"
    assert t2 == "| `turn-2` | fail | 2/2 | 0/2 | 2/2 | beta: pass→fail |"
    assert "| `beta` | 1 | 1 |" in section
    assert "alpha-selfcheck" not in section.split("## Unlocked")[1].split("## Cost")[0]
    assert "| `alpha` | 4.000 | 2 | 2.000 |" in section
    assert "| `beta` | 12.000 | 2 | 6.000 |" in section


def test_cost_per_solved_is_a_dash_when_nothing_passed(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    stubs = {"alpha": WriteStub("alpha", passes=False), "beta": WriteStub("beta")}
    text = report(plan, run_plan(plan, candidate_factory=_factory(stubs)))
    assert "| `alpha` | 2.000 | 0 | — |" in text


def test_flips_compare_against_the_named_baseline_not_the_first_variant(bench_fixture):
    """alpha fails turn-1, beta passes it, gamma fails it. Against beta, gamma
    flips down on turn-1; against alpha (the default) it would not flip at all."""
    variants = TWO_VARIANTS + '\n[variants.gamma]\nmodel = "m"\nbaseline = "beta"\n'
    plan = _plan(bench_fixture, variants=variants, repeats=1)
    assert plan.variants[2].baseline == "beta" and plan.variants[0].baseline is None
    stubs = {
        "alpha": WriteStub("alpha", passes=[False, False]),
        "beta": WriteStub("beta", passes=[True, False]),
        "gamma": WriteStub("gamma", passes=[False, False]),
    }
    section = report(plan, run_plan(plan, candidate_factory=_factory(stubs))).split("## Per task")[1]
    t1 = next(l for l in section.splitlines() if l.startswith("| `turn-1`"))
    assert t1 == "| `turn-1` | fail | 0/1 | 1/1 | 0/1 | beta: fail→pass; gamma: pass→fail |"
    unlocked = section.split("## Unlocked")[1].split("## Cost")[0]
    assert "| `beta` | 1 | 0 |" in unlocked and "| `gamma` | 0 | 1 |" in unlocked


def test_each_task_gets_one_start_row_and_a_resume_does_not_repeat_it(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    starts = [r for r in rows if r["variant"] == START]
    assert sorted((r["turn_id"], r["repeat"], r["resolved"]) for r in starts) == [
        ("turn-1", 0, False), ("turn-2", 0, False)
    ], "the untouched start fails its golden test here, and is graded once per task"
    goldens = [r for r in rows if r["variant"] == GOLDEN]
    assert sorted((r["turn_id"], r["resolved"]) for r in goldens) == [("turn-1", True), ("turn-2", True)]
    assert len(stubs["alpha"].calls) == 4, "the start check ran no candidate"
    again = run_plan(plan, candidate_factory=_factory(stubs))
    assert len([r for r in again if r["variant"] == START]) == 2
    assert len([r for r in again if r["variant"] == GOLDEN]) == 2


def _every_grade(monkeypatch, passed: bool) -> None:
    """Every state grades `passed`, the start and the golden patch included."""
    monkeypatch.setattr(run_mod, "score", lambda *a, **k: (passed, "fail-to-pass", []))


def test_a_task_its_own_golden_patch_fails_runs_no_candidate(bench_fixture, monkeypatch):
    """A grader the reference solution cannot pass grades every model as failing:
    seen live, two Qwen runs (0.87 USD) on tasks whose gate could not run in a copy."""
    _every_grade(monkeypatch, False)
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    assert sorted((r["turn_id"], r["resolved"]) for r in rows if r["variant"] == GOLDEN) == [
        ("turn-1", False), ("turn-2", False)
    ]
    assert stubs["alpha"].calls == [] and stubs["beta"].calls == [] and _runs(rows) == []


def test_a_trivial_task_runs_no_candidate(bench_fixture, monkeypatch):
    """A start that already passes cannot flip, so its cells are not paid for."""
    _every_grade(monkeypatch, True)
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    assert [r["resolved"] for r in rows if r["variant"] == START] == [True, True]
    assert stubs["alpha"].calls == [] and _runs(rows) == []


def _row(turn, variant, ok, repeat=0):
    return {"plan": "p", "turn_id": turn, "variant": variant, "repeat": repeat, "resolved": ok, "cost_usd": 1.0}


def test_a_trivial_task_is_marked_and_kept_out_of_flips_and_every_summary(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    rows = [
        _row("turn-1", START, True), _row("turn-1", "alpha", False), _row("turn-1", "beta", True),
        _row("turn-2", START, False), _row("turn-2", "alpha", False), _row("turn-2", "beta", True),
    ]
    rows += [_row("turn-1", GOLDEN, True), _row("turn-2", GOLDEN, True)]
    assert START not in summarize(plan, rows) and GOLDEN not in summarize(plan, rows)
    text = report(plan, rows)
    section = text.split("## Per task")[1].split("## Verdict")[0]
    assert "| `turn-1` (trivial) | pass | 0/1 | 1/1 | — |" in section
    assert "| `turn-2` | fail | 0/1 | 1/1 | beta: fail→pass |" in section
    assert "| `beta` | 1 | 0 |" in section, "only the non-trivial flip is counted"
    assert "(start)" not in text.split("## Per task")[0] + section.split("## Unlocked")[1]
    assert "(golden)" not in text.split("## Per task")[0] + section.split("## Unlocked")[1]
    assert "4 rows of an expected" in text


def test_checks_only_grades_start_and_golden_and_runs_no_candidate(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    rows = run_plan(plan, candidate_factory=_factory(stubs), checks_only=True)
    assert stubs["alpha"].calls == [] and _runs(rows) == []
    assert len(rows) == 4
    assert plan_mod.check_summary(rows).splitlines()[1] == "repo: 2 / 0 / 0 / 0"


def test_the_golden_gate_failures_are_the_baseline_of_the_start_and_every_candidate(bench_fixture, monkeypatch):
    """A gate replayed at a past commit fails tests that read today's box; graded
    against no baseline the golden patch itself failed on 6 of 10 sampled tasks."""
    seen = []

    def score(repo_copy, golden_commit=None, source=None, *, baseline=(), reference=False, **_):
        seen.append((reference, list(baseline)))
        return (True, "fail-to-pass", ["t.py::test_box"]) if reference else (golden_commit is None, "fail-to-pass", [])

    monkeypatch.setattr(run_mod, "score", score)
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    run_plan(plan, candidate_factory=_factory(stubs))
    assert len(seen) == 8, "golden, start and two candidates on each of two tasks"
    assert seen[0] == (True, [])
    assert all(graded == (False, ["t.py::test_box"]) for graded in seen[1:4] + seen[5:])
    resumed = []
    monkeypatch.setattr(run_mod, "score", lambda *a, baseline=(), **k: resumed.append(list(baseline)) or (True, "x", []))
    run_plan(plan.__class__(**{**plan.__dict__, "repeats": 2}), candidate_factory=_factory(stubs))
    assert resumed and all(b == ["t.py::test_box"] for b in resumed), "a resume reads the baseline back from the row"


def test_a_commit_task_set_runs_end_to_end_with_the_commit_message_as_prompt(bench_fixture):
    """The shared task set: no transcript, the commit is the task. Graded for real,
    the golden patch passes, the parent fails, and only a candidate that does the
    work resolves."""
    built = taskset_mod.build_commit_taskset([bench_fixture["repo"]])
    assert [r["source"] for r in built["kept"]] == ["commit", "commit"]
    bench_fixture["taskset"].write_text(json.dumps(built))
    assert all(t.transcript is None for t in load_tasks(bench_fixture["taskset"]))
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta", passes=False)}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    by = {(r["turn_id"], r["variant"]): r["resolved"] for r in rows}
    for record in built["kept"]:
        sha = record["turn_id"]
        assert (by[sha, GOLDEN], by[sha, START], by[sha, "alpha"], by[sha, "beta"]) == (True, False, True, False)
    assert stubs["alpha"].calls == ["the rest", "half of it"], "newest first, message as prompt"


def test_a_task_records_own_prompt_replaces_the_commit_message(bench_fixture):
    """A bug told as its symptom: the record's prompt, never the commit's subject."""
    built = taskset_mod.build_commit_taskset([bench_fixture["repo"]])
    built["kept"][0]["prompt"] = "b.txt reads 0 where I expected 42. Find the cause in this repository and fix it."
    bench_fixture["taskset"].write_text(json.dumps(built))
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    assert stubs["alpha"].calls == [built["kept"][0]["prompt"], "half of it"]
    assert {r["resolved"] for r in rows if r["variant"] == "alpha"} == {True}


def test_a_bench_run_is_marked_as_a_background_job_so_its_model_calls_yield(bench_fixture, monkeypatch):
    # It authenticates as the owner, so unmarked its calls were the owner's and a guest who
    # opened the Tiiny mid-run waited about 3 minutes behind them (2026-11-13).
    # setenv first so monkeypatch records the variable and removes what main() sets: a bare
    # delenv of an absent one records nothing, and the leak gated later background tests open.
    monkeypatch.setenv("PRONIS_RUNNER_JOB", "")
    monkeypatch.delenv("PRONIS_RUNNER_JOB")
    _plan(bench_fixture, variants=TWO_VARIANTS, name="tiiny")
    assert plan_mod.main([str(bench_fixture["tmp"] / "plan.toml"), "--report-only"]) == 0
    assert os.environ["PRONIS_RUNNER_JOB"] == "bench-tiiny"


def test_a_run_without_the_token_refuses_to_start_and_writes_no_row(bench_fixture, monkeypatch, capsys):
    # Launched without PRONIS_TOKEN, every cell got a 401 from context in seconds and was
    # recorded as a failed cell (run N's rerun, 2026-11-24).
    monkeypatch.setenv("PRONIS_TOKEN", "")
    monkeypatch.setenv("PRONIS_RUNNER_JOB", "")
    plan = _plan(bench_fixture, variants=TWO_VARIANTS)
    assert plan_mod.main([str(bench_fixture["tmp"] / "plan.toml")]) == 2
    assert "PRONIS_TOKEN is not set" in capsys.readouterr().err
    assert not plan.results.exists() or plan.results.read_text() == ""


def test_a_plan_names_the_boxes_its_tiers_call_and_sizes_what_is_left(tmp_path):
    """The busy-until a run declares: only boxes a variant's tier names (`hai/box/<name>/`),
    and the missing cells times the plan's median cell, the 30-minute guess before any."""
    from candidate import Lane
    from plan import Task, Variant, box_models, boxes_used, seconds_left

    tiers = tmp_path / "tiers.toml"
    tiers.write_text('[tiers.tiiny]\nmodel = "hai/box/tiiny/Qwen/Qwen3.6-35B-A3B"\n'
                     '[tiers.opus]\nmodel = "claude-opus"\n[tiers.local]\nmodel = "local"\n')
    variants = (Variant(name="lane", lane=Lane(planner="opus", coder="tiiny", judge="opus")),
                Variant(name="bare", agent="tiiny"))
    p = Plan(name="p", taskset=tmp_path / "t.json", variants=variants, repeats=1,
             results=tmp_path / "r.jsonl", report=tmp_path / "r.md")
    assert boxes_used(p, tiers) == {"tiiny"}
    assert box_models(p, tiers) == {"tiiny": {"Qwen/Qwen3.6-35B-A3B"}}
    cloud_only = Plan(**{**p.__dict__, "variants": (Variant(name="c", agent="opus"),)})
    assert boxes_used(cloud_only, tiers) == set()

    tasks = [Task(turn_id=t, repo=tmp_path, transcript=None) for t in ("a", "b", "c")]
    assert seconds_left(p, tasks, []) == 6 * plan_mod.CELL_GUESS_S
    rows = [{"plan": "p", "turn_id": "a", "variant": "lane", "repeat": 0, "wall_clock_s": 100.0},
            {"plan": "p", "turn_id": "a", "variant": "bare", "repeat": 0, "wall_clock_s": 300.0},
            {"plan": "p", "turn_id": "a", "variant": "(golden)", "repeat": 0, "wall_clock_s": 0.1},
            {"plan": "p", "turn_id": "b", "variant": "lane", "repeat": 0, "wall_clock_s": 800.0},
            {"plan": "other", "turn_id": "b", "variant": "bare", "repeat": 0, "wall_clock_s": 9e9}]
    assert seconds_left(p, tasks, rows) == 3 * 300.0  # the median, not the mean (400)


def test_a_cell_a_restart_cut_runs_again_and_only_the_clean_row_counts(bench_fixture, monkeypatch, capsys):
    """context restarted mid-cell (the owner's forced restarts, 2026-11-23): that row goes to
    `results.cut.jsonl`, the cell runs again at once, and the results hold the clean row only."""
    plan = _plan(bench_fixture, variants='[variants.alpha]\nmodel = "m"\n', repeats=1)
    stamps = iter(["1", "2"] + ["2"] * 99)  # the first cell's before/after differ: a restart
    monkeypatch.setattr(plan_mod, "service_starts", lambda: (next(stamps),))
    stubs = {"alpha": WriteStub("alpha")}
    rows = run_plan(plan, candidate_factory=_factory(stubs))
    assert len(_runs(rows)) == 2 and len({cell(r) for r in _runs(rows)}) == 2
    assert len(stubs["alpha"].calls) == 3, "the cut cell ran twice, the other once"
    cut = [json.loads(line) for line in plan.results.with_name("results.cut.jsonl").read_text().splitlines()]
    assert len(cut) == 1 and cut[0]["cut_by_restart"] == ["pronis-context"]
    assert not plan.results.with_name("results.jsonl.cell").exists()
    assert "cell cut by a restart" in capsys.readouterr().err


def test_a_cell_cut_every_time_is_left_for_the_next_resume(bench_fixture, monkeypatch):
    plan = _plan(bench_fixture, variants='[variants.alpha]\nmodel = "m"\n', repeats=1)
    counter = iter(range(10**6))
    monkeypatch.setattr(plan_mod, "service_starts", lambda: (str(next(counter)),))
    rows = run_plan(plan, candidate_factory=_factory({"alpha": WriteStub("alpha")}))
    assert _runs(rows) == []
    assert len(plan.results.with_name("results.cut.jsonl").read_text().splitlines()) == 2 * (plan_mod.CUT_RETRIES + 1)
