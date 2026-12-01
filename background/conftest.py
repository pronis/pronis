"""Keep the suite out of the box's own state.

`coder.run_tier` records every run it launches to `coder.RUNS`, which the trust
panel reads as real spend. A test that drives it with a fake runner writes a row
there too unless it is pointed somewhere else — 44 of them landed in the owner's
record on 2026-09-18, $5.00 of money nobody spent, and the panel showed it.
This is `HAI_BOXES` in `background/CLAUDE.md` again: a job that publishes has to
be aimed at a temporary path for the whole suite, not per test that remembers.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402
import runner  # noqa: E402
import trust  # noqa: E402


@pytest.fixture(autouse=True)
def runs_elsewhere(tmp_path, monkeypatch):
    monkeypatch.setattr(coder, "RUNS", tmp_path / "runs.jsonl")
    monkeypatch.setattr(coder, "GOALS", tmp_path / "goals.jsonl")
    monkeypatch.setattr(coder, "GOAL_RUNS", tmp_path / "goal-runs")
    monkeypatch.setattr(runner, "JOB_RUNS", tmp_path / "job-runs.jsonl")
    # A job that reports its work would otherwise put a row on the owner's Activity.
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: None)
    # The ledger is synced to the other box, and the skill roots and the memory search
    # are the owner's own: a test sees none of them unless it puts them there.
    monkeypatch.setattr(coder, "USAGE", tmp_path / "usage")
    monkeypatch.setenv("HAI_PROPOSALS_DIR", str(tmp_path / "proposals"))
    # proposals.approve reseeds the memoryfield through hai-memory after an approved skill.
    monkeypatch.setenv("HAI_MEMORY_CLI", str(tmp_path / "no-hai-memory"))
    monkeypatch.delenv("HAI_CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(coder, "SKILL_ROOTS", ())
    monkeypatch.setattr(coder, "INSTALLED_PLUGINS", tmp_path / "no-plugins.json")
    monkeypatch.setattr(coder, "HAI_MEMORY", tmp_path / "no-hai-memory")
    monkeypatch.setattr(coder, "HAI_RESEARCH", tmp_path / "no-hai-research")
    monkeypatch.setattr(coder, "PAGES", tmp_path / "pages")

    def no_hai_context(path, *args, **kwargs):
        raise RuntimeError(f"the suite reaches no live hai-context ({path})")

    monkeypatch.setattr(coder, "context_call", no_hai_context)
    # A job that writes notes writes into the owner's vault unless pointed away.
    # Beside tmp_path, not in it: a repo under tmp_path may not contain a denied vault.
    vault = tmp_path.parent / f"{tmp_path.name}-vault"
    monkeypatch.setenv("HAI_VAULT", str(vault))
    monkeypatch.setenv("HAI_VAULTS_FILE", str(tmp_path / "no-vaults.toml"))
    monkeypatch.setenv("HAI_OBSIDIAN_JSON", str(tmp_path / "no-obsidian.json"))
    monkeypatch.delenv("HAI_JOB_MODEL", raising=False)
    # The jobs table merges the owner's enabled addons (~/.config/hai/addons); the suite runs
    # on jobs.toml alone, and machine/addons/test_seams.py covers the merge.
    monkeypatch.setattr(trust, "_with_addon_jobs", dict)
