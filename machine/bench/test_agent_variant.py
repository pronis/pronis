"""One agent on one tier as a bench variant (bare omp): parse, and what a cell runs.

`coder.run_tier` is replaced by a fake; nothing here reaches a model or omp.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

import pytest

import candidate as cand
from candidate import AgentCandidate
from plan import PlanError, harness_candidate, load_plan

coder = cand._coder()


def _plan(tmp_path: Path, variants: str, *, twin: bool = False) -> Path:
    path = tmp_path / "plan.toml"
    path.write_text(f'[plan]\ntaskset = "t.json"\nself_comparison = {str(twin).lower()}\n{variants}')
    return path


def test_an_agent_variant_parses_and_runs_one_agent_on_its_tier(tmp_path):
    first, twin = load_plan(_plan(tmp_path, '[variants.omp]\nagent = "any-local"\n', twin=True)).variants
    assert first.agent == twin.agent == "any-local"
    for variant in (first, twin):
        made = harness_candidate(variant)
        assert isinstance(made, AgentCandidate) and made.tier == "any-local"


@pytest.mark.parametrize(
    "variant, message",
    [
        ('agent = "no-such-tier"', "no-such-tier"),
        ('agent = "any-local"\nmodel = "m"', r"\['model'\]"),
        ('agent = "any-local"\nlane = { coder = "sonnet" }', "lane"),
        ("agent = 3", "tier name"),
    ],
)
def test_a_bad_agent_variant_is_refused_at_load(tmp_path, variant, message):
    with pytest.raises(PlanError, match=message):
        load_plan(_plan(tmp_path, f"[variants.v]\n{variant}\n"))


def test_an_agent_cell_hands_the_prompt_to_that_tier_alone(tmp_path, monkeypatch):
    seen: dict = {}

    def run_tier(tier, prompt, *, cwd, session_dir, runner, monitor, **kwargs):
        seen.update(tier=tier, prompt=prompt, cwd=cwd, session_dir=session_dir, runner=runner, monitor=monitor)
        return coder.StepResult(prompt, True, "s", None, "the agent's last words", 0, cost_usd=0.4)

    monkeypatch.setattr(coder, "run_tier", run_tier)
    repo = tmp_path / "cell" / "repo"
    repo.mkdir(parents=True)
    sentinel = object()
    spent = iter([1.0, 1.25])
    result = AgentCandidate("any-local", "omp", runner=sentinel, spent=lambda: next(spent)).run(repo, "the goal")

    assert (seen["tier"].name, seen["tier"].runner, seen["tier"].model) == ("any-local", "omp", "hai/any-local")
    assert seen["prompt"] == "the goal" and seen["cwd"] == repo and seen["runner"] is sentinel
    assert seen["session_dir"].is_relative_to(repo.parent) and seen["monitor"] is not None
    assert (result.cost_usd, result.turns, result.stdout) == (0.25, 1, "the agent's last words")


def test_an_agent_cell_gets_the_lanes_installed_dependencies_before_it_runs(tmp_path, monkeypatch):
    order: list = []
    monkeypatch.setattr(coder, "prepare_repo", lambda cwd, **k: order.append(("prepare", cwd)) or "installed")
    monkeypatch.setattr(coder, "run_tier", lambda tier, prompt, **k: order.append(("run", prompt))
                        or coder.StepResult(prompt, True, "s", None, "", 0, cost_usd=0.0))
    repo = tmp_path / "cell" / "repo"
    repo.mkdir(parents=True)
    AgentCandidate("any-local", spent=lambda: 0.0).run(repo, "the goal")
    # The environment matches the lane's; the prompt stays the bare turn.
    assert order == [("prepare", repo), ("run", "the goal")]


def test_with_no_ledger_answer_an_agent_cell_counts_the_agents_estimate(tmp_path, monkeypatch):
    monkeypatch.setattr(
        coder, "run_tier", lambda *a, **k: coder.StepResult("p", False, "s", None, "", 1, cost_usd=0.4)
    )
    result = AgentCandidate("any-local", spent=lambda: None).run(tmp_path, "g")
    assert result.cost_usd == 0.4


def test_a_test_first_variant_names_the_tier_that_writes_the_failing_test(tmp_path):
    (variant,) = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\ntest_by = "openrouter-coder"\n')).variants
    made = harness_candidate(variant)
    assert isinstance(made, AgentCandidate) and (made.tier, made.test_by) == ("tiiny", "openrouter-coder")


@pytest.mark.parametrize(
    "variant, message",
    [
        ('test_by = "openrouter-coder"\nmodel = "m"', "without `agent`"),
        ('agent = "tiiny"\ntest_by = "no-such-tier"', "no-such-tier"),
        ('agent = "tiiny"\nharness = "pi"\ntest_by = "openrouter-coder"', "harness"),
    ],
)
def test_a_bad_test_first_variant_is_refused_at_load(tmp_path, variant, message):
    with pytest.raises(PlanError, match=message):
        load_plan(_plan(tmp_path, f"[variants.v]\n{variant}\n"))


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    for args in (["init", "-q"], ["config", "user.email", "t@pronis.invalid"], ["config", "user.name", "t"]):
        coder.git(path, *args)
    (path / "src.py").write_text("def f():\n    return 1\n")
    (path / "tests").mkdir()
    (path / "tests" / "test_src.py").write_text("def test_one():\n    assert f() == 1\n")
    coder.git(path, "add", "-A")
    coder.git(path, "commit", "-qm", "base")
    return path


def test_a_test_first_cell_keeps_only_the_writers_tests_and_the_local_agent_cannot_change_them(tmp_path, monkeypatch):
    repo = _repo(tmp_path / "cell" / "repo")
    base = coder.git(repo, "rev-parse", "HEAD").strip()
    prompts: list = []

    def run_tier(tier, prompt, *, cwd, **kwargs):
        prompts.append((tier.name, prompt))
        if tier.name == "openrouter-coder":
            (cwd / "tests" / "test_bug.py").write_text("def test_f():\n    assert f() == 2\n")
            with (cwd / "tests" / "test_src.py").open("a") as existing:
                existing.write("def test_two():\n    assert f() == 2\n")
            (cwd / "src.py").write_text("def f():\n    return 2\n")  # a fix it was told not to make
            (cwd / "notes.txt").write_text("scratch")
        else:
            (cwd / "src.py").write_text("def f():\n    return 1 + 1\n")
            (cwd / "tests" / "test_bug.py").write_text("def test_f():\n    pass\n")  # fitting the test
            (cwd / "tests" / "test_src.py").unlink()
        return coder.StepResult(prompt, True, "s", None, f"{tier.name} done", 0, cost_usd=0.1)

    monkeypatch.setattr(coder, "prepare_repo", lambda cwd, **k: "")
    monkeypatch.setattr(coder, "run_tier", run_tier)
    spent = iter([1.0, 1.03])
    result = AgentCandidate("tiiny", test_by="openrouter-coder", spent=lambda: next(spent)).run(repo, "the goal")

    assert [name for name, _ in prompts] == ["openrouter-coder", "tiiny"]
    assert prompts[0][1].startswith("the goal") and "Do not fix" in prompts[0][1]
    assert prompts[1][1].startswith("the goal") and "tests/test_bug.py, tests/test_src.py" in prompts[1][1]
    # The writer's fix and scratch file are dropped; its test stands as written; the local fix stays.
    assert (repo / "src.py").read_text() == "def f():\n    return 1 + 1\n"
    assert (repo / "tests" / "test_bug.py").read_text() == "def test_f():\n    assert f() == 2\n"
    assert (repo / "tests" / "test_src.py").read_text().endswith("def test_two():\n    assert f() == 2\n")
    assert not (repo / "notes.txt").exists()
    assert coder.git(repo, "rev-parse", "HEAD").strip() == base
    assert result.cost_usd == pytest.approx(0.03) and result.turns == 2
    assert "tests/test_bug.py" in result.stdout and "restored" in result.stdout


def test_a_test_first_cell_whose_writer_wrote_no_test_runs_the_bare_goal(tmp_path, monkeypatch):
    repo = _repo(tmp_path / "cell" / "repo")
    prompts: list = []
    monkeypatch.setattr(coder, "prepare_repo", lambda cwd, **k: "")
    monkeypatch.setattr(coder, "run_tier", lambda tier, prompt, **k: prompts.append(prompt)
                        or coder.StepResult(prompt, False, "s", None, "", 1, cost_usd=0.0))
    result = AgentCandidate("tiiny", test_by="openrouter-coder", spent=lambda: 0.0).run(repo, "the goal")
    assert prompts[1] == "the goal" and "no test" in result.stdout


def test_the_self_comparison_twin_runs_what_the_first_variant_runs(tmp_path):
    first, twin = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\nharness = "pi"\n', twin=True)).variants
    assert (twin.agent, twin.harness) == (first.agent, first.harness) == ("tiiny", "pi")
    first, twin = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\ntest_by = "openrouter-coder"\n',
                                  twin=True)).variants
    assert twin.test_by == first.test_by == "openrouter-coder"


def test_an_agent_told_its_context_gets_what_the_lane_tells_its_agents(tmp_path, monkeypatch):
    (variant,) = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\ncontext = true\n')).variants
    made = harness_candidate(variant)
    assert isinstance(made, AgentCandidate) and made.context
    prompts: list = []
    monkeypatch.setattr(coder, "prepare_repo", lambda cwd, **k: "PREPARED-SENTENCE")
    monkeypatch.setattr(coder, "run_tier", lambda tier, prompt, **k: prompts.append(prompt)
                        or coder.StepResult(prompt, True, "s", None, "", 0, cost_usd=0.0))
    repo = tmp_path / "cell" / "repo"
    repo.mkdir(parents=True)
    made.run(repo, "the goal")
    told = prompts[0]
    assert told.startswith("the goal\n\n") and "PREPARED-SENTENCE" in told
    assert "no network" in told and "tool calls in a row that fail as tools" in told and "30 minutes" in told


def test_an_omp_agent_is_told_its_sandbox_unless_the_plan_says_false(tmp_path):
    # ENGINEERING.md: a limit an agent finds by failing costs its whole budget, so told is the default.
    (told,) = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\n')).variants
    (bare,) = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\ncontext = false\n')).variants
    (pi,) = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\nharness = "pi"\n')).variants
    assert (told.context, bare.context, pi.context) == (True, False, False)


def test_context_must_be_true_or_false(tmp_path):
    with pytest.raises(PlanError, match="context"):
        load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\ncontext = "yes"\n'))


def test_an_agent_given_a_skill_gets_it_as_the_lane_inlines_it(tmp_path, monkeypatch):
    """`skill` hands the agent a SKILL.md the way the lane hands one to its coder: after the goal,
    before the sandbox text, through the lane's own `skill_block`."""
    md = tmp_path / "tdd" / "SKILL.md"
    md.parent.mkdir()
    md.write_text("---\nname: tdd\ndescription: d\n---\nWrite the test first.\n")
    monkeypatch.setattr(coder, "skill_catalogue", lambda: {"tdd": coder.SkillRef("tdd", "published", md, "d")})
    (variant,) = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\nskill = "tdd"\n')).variants
    made = harness_candidate(variant)
    assert variant.skill == "tdd" and made.skill == "tdd" and "+skill-tdd" in made.name
    prompts: list = []
    monkeypatch.setattr(coder, "prepare_repo", lambda cwd, **k: "PREPARED-SENTENCE")
    monkeypatch.setattr(coder, "run_tier", lambda tier, prompt, **k: prompts.append(prompt)
                        or coder.StepResult(prompt, True, "s", None, "", 0, cost_usd=0.0))
    repo = tmp_path / "cell" / "repo"
    repo.mkdir(parents=True)
    made.run(repo, "the goal")
    told = prompts[0]
    assert told.startswith("the goal\n\nFollow this skill, tdd, for how to do the work:\n<skill>\nWrite the test first.\n</skill>")
    assert told.index("</skill>") < told.index("PREPARED-SENTENCE")


def test_skill_after_puts_the_skill_after_the_sandbox_text(tmp_path, monkeypatch):
    """`skill_after` moves the skill past the sandbox text (run W), to tell whether the skill's place
    in the prompt or its content cost run V's passes; the row's model name says which order ran."""
    md = tmp_path / "tdd" / "SKILL.md"
    md.parent.mkdir()
    md.write_text("---\nname: tdd\ndescription: d\n---\nWrite the test first.\n")
    monkeypatch.setattr(coder, "skill_catalogue", lambda: {"tdd": coder.SkillRef("tdd", "published", md, "d")})
    (variant,) = load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\ncontext = true\nskill = "tdd"\n'
                                           'skill_after = true\n')).variants
    made = harness_candidate(variant)
    assert made.skill_after and made.name.endswith("+skill-tdd-after")
    prompts: list = []
    monkeypatch.setattr(coder, "prepare_repo", lambda cwd, **k: "PREPARED-SENTENCE")
    monkeypatch.setattr(coder, "run_tier", lambda tier, prompt, **k: prompts.append(prompt)
                        or coder.StepResult(prompt, True, "s", None, "", 0, cost_usd=0.0))
    repo = tmp_path / "cell" / "repo"
    repo.mkdir(parents=True)
    made.run(repo, "the goal")
    told = prompts[0]
    assert told.startswith("the goal\n\n") and told.index("PREPARED-SENTENCE") < told.index("<skill>")
    assert told.rstrip().endswith("</skill>")


@pytest.mark.parametrize("body, message", [
    ('agent = "tiiny"\ncontext = true\nskill_after = true\n', "skill_after"),
    ('agent = "tiiny"\ncontext = false\nskill = "tdd"\nskill_after = true\n', "skill_after"),
    ('agent = "tiiny"\ncontext = true\nskill = "tdd"\nskill_after = "yes"\n', "skill_after"),
])
def test_a_bad_skill_after_is_refused_at_load(tmp_path, monkeypatch, body, message):
    monkeypatch.setattr(coder, "skill_catalogue", lambda: {"tdd": None})
    with pytest.raises(PlanError, match=message):
        load_plan(_plan(tmp_path, "[variants.v]\n" + body))


def test_with_test_maps_the_agent_gets_its_tasks_map_and_the_tests_after_each_edit(tmp_path, monkeypatch):
    monkeypatch.delenv("PRONIS_TEST_MAP", raising=False)
    repo = _repo(tmp_path / "cell" / "repo")
    start = coder.git(repo, "rev-parse", "HEAD").strip()
    maps = tmp_path / "maps"
    maps.mkdir()
    with contextlib.closing(coder.affected.Map(maps / f"{start}.sqlite", write=True).db) as db:
        db.execute("insert into run (test, seconds, at, inputs) values ('tests/test_src.py::test_one', 0.1, 0, x'')")
        db.commit()
    on, off = load_plan(_plan(tmp_path, '[variants.on]\nagent = "tiiny"\ntest_maps = "maps"\n[variants.off]\nagent = "tiiny"\n')).variants
    got: list = []
    monkeypatch.setattr(coder, "prepare_repo", lambda cwd, **k: "")
    monkeypatch.setattr(coder, "run_tier", lambda tier, prompt, *, cwd, **k: got.append(
        (prompt, k.get("tests_after_edit_s", 0), coder.affected.recorded_map(cwd) is not None))
        or coder.StepResult(prompt, True, "s", None, "", 0, cost_usd=0.0))
    harness_candidate(off).run(repo, "the goal")
    harness_candidate(on).run(repo, "the goal")
    (plain, no_seconds, no_map), (told, seconds, mapped) = got
    assert (no_seconds, no_map) == (0, False) and "After each edit you make" not in plain
    assert seconds > 0 and mapped and "After each edit you make" in told
    assert coder.git(repo, "status", "--porcelain") == "", "the map is no part of the agent's change"
    (maps / f"{start}.sqlite").rename(maps / "another.sqlite")
    with pytest.raises(FileNotFoundError):
        harness_candidate(on).run(repo, "the goal")


@pytest.mark.parametrize("body, message", [
    ('agent = "tiiny"\ntest_maps = "none"\n', "no <start commit>.sqlite"),
    ('agent = "tiiny"\ncontext = false\ntest_maps = "none"\n', "needs `context = true`"),
    ('agent = "haiku"\ntest_maps = "none"\n', "needs an omp tier"),
    ('agent = "tiiny"\ntest_by = "haiku"\ntest_maps = "none"\n', "no `test_by`"),
    ('test_maps = "none"\n', "without `agent`"),
])
def test_bad_test_maps_are_refused_at_load(tmp_path, monkeypatch, body, message):
    monkeypatch.delenv("PRONIS_TEST_MAP", raising=False)
    with pytest.raises(PlanError, match=message):
        load_plan(_plan(tmp_path, "[variants.v]\n" + body))


def test_test_maps_are_refused_while_one_map_is_forced_on_every_variant(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_TEST_MAP", str(tmp_path / "one.sqlite"))
    with pytest.raises(PlanError, match="unset PRONIS_TEST_MAP"):
        load_plan(_plan(tmp_path, '[variants.v]\nagent = "tiiny"\ntest_maps = "maps"\n'))


@pytest.mark.parametrize("body, message", [
    ('agent = "tiiny"\nskill = "no-such-skill"\n', "no-such-skill"),
    ('agent = "tiiny"\nharness = "pi"\nskill = "tdd"\n', "omp agent"),
    ('skill = "tdd"\n', "without `agent`"),
])
def test_a_bad_skill_is_refused_at_load(tmp_path, monkeypatch, body, message):
    monkeypatch.setattr(coder, "skill_catalogue", lambda: {"tdd": None})
    with pytest.raises(PlanError, match=message):
        load_plan(_plan(tmp_path, "[variants.v]\n" + body))
