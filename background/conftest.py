"""Keep the suite out of the box's own state.

`coder.run_tier` records every run it launches to `coder.RUNS`, which the trust
panel reads as real spend. A test that drives it with a fake runner writes a row
there too unless it is pointed somewhere else — 44 of them landed in the owner's
record on 2026-09-18, $5.00 of money nobody spent, and the panel showed it.
This is `PRONIS_BOXES` in `background/CLAUDE.md` again: a job that publishes has to
be aimed at a temporary path for the whole suite, not per test that remembers.

Nothing here loads those modules: every test in this folder would then depend on all of
`coder.py`, and an edit there would run them all (`affected.py`). A module already loaded is
redirected before each test, one a test loads later as it loads.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from machine.patch_on_load import patch_on_load  # noqa: E402

#: What `redirect` points away from this box. A test that imports `background.coder` (as plugin.py
#: does) holds a second module object beside `coder`; one patched alone leaves the other live.
REDIRECTED = [f"{package}{name}" for name in ("coder", "runner", "trust", "talk_lookup") for package in ("", "background.")]


@pytest.fixture(autouse=True)
def talk_limit_file(tmp_path, monkeypatch):
    """The Talk limit is read from the owner's home on every call: a test sees none unless it writes one."""
    monkeypatch.setenv("PRONIS_TALK_CEILING_FILE", str(tmp_path / "no-talk-ceiling.json"))


def redirect(module, tmp_path, monkeypatch):
    def patch(name, value):
        monkeypatch.setattr(module, name, value)

    match module.__name__.removeprefix("background."):
        case "coder":
            patch("RUNS", tmp_path / "runs.jsonl")
            patch("GOALS", tmp_path / "goals.jsonl")
            patch("GOAL_RUNS", tmp_path / "goal-runs")
            # The ledger is synced to the other box, and the skill roots and the memory search
            # are the owner's own: a test sees none of them unless it puts them there.
            patch("USAGE", tmp_path / "usage")
            patch("SKILL_ROOTS", ())
            patch("INSTALLED_PLUGINS", tmp_path / "no-plugins.json")
            # A claude run asks the installed binary for its plugins: seconds a test, and this box's answer.
            ask, installed = module.builtin_plugins, module.CLAUDE
            patch("builtin_plugins", lambda binary: () if Path(binary) == installed else ask(binary))
            patch("PRONIS_MEMORY", tmp_path / "no-pronis-memory")
            patch("PRONIS_RESEARCH", tmp_path / "no-pronis-research")
            patch("PAGES", tmp_path / "pages")

            def no_context(path, *args, **kwargs):
                raise RuntimeError(f"the suite reaches no live context ({path})")

            patch("context_call", no_context)
        case "runner":
            patch("JOB_RUNS", tmp_path / "job-runs.jsonl")
            # A job that reports its work would otherwise put a row on the owner's Activity.
            patch("NOTIFY", lambda *a, **k: None)
            # A manifest with a job on its own timer would otherwise ask this box's systemd about it.
            patch("UNIT_RESULT", lambda service: None)
        case "trust":
            # The jobs table merges the owner's enabled addons (~/.config/pronis/addons); the suite runs
            # on jobs.toml alone, and machine/addons/test_seams.py covers the merge.
            patch("_with_addon_jobs", dict)
        case "talk_lookup":
            # The answers an `ask` run gave are the owner's own and carry his questions' text.
            patch("ANSWERS", tmp_path / "ask-answers.json")


@pytest.fixture(autouse=True)
def runs_elsewhere(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_PROPOSALS_DIR", str(tmp_path / "proposals"))
    # proposals.approve reseeds the memoryfield through pronis-memory after an approved skill.
    monkeypatch.setenv("PRONIS_MEMORY_CLI", str(tmp_path / "no-pronis-memory"))
    monkeypatch.delenv("PRONIS_CLAUDE_CONFIG_DIR", raising=False)
    # A job that writes notes writes into the owner's vault unless pointed away.
    # Beside tmp_path, not in it: a repo under tmp_path may not contain a denied vault.
    vault = tmp_path.parent / f"{tmp_path.name}-vault"
    monkeypatch.setenv("PRONIS_VAULT", str(vault))
    monkeypatch.setenv("PRONIS_VAULTS_FILE", str(tmp_path / "no-vaults.toml"))
    monkeypatch.setenv("PRONIS_OBSIDIAN_JSON", str(tmp_path / "no-obsidian.json"))
    monkeypatch.delenv("PRONIS_JOB_MODEL", raising=False)
    with patch_on_load(dict.fromkeys(REDIRECTED, lambda module: redirect(module, tmp_path, monkeypatch))):
        yield
