"""One agent on one tier as a bench variant (bare omp): parse, and what a cell runs.

`coder.run_tier` is replaced by a fake; nothing here reaches a model or omp.
"""

from __future__ import annotations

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
