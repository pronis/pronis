"""What gets handed the start state and the prompt — one interface, three candidates.

`AiderCandidate` varies WHICH MODEL solves the turn, holding the harness (aider)
fixed: model-agnostic, one OpenAI-compatible base URL per candidate through
OpenRouter, runs inside `bwrap_run`. **It is wired and deliberately
unexercised** — it needs a real key and live egress, and that first live run is
the owner's, not a task's. No test touches it and nothing here ever reads a
secret: the key is looked up from the environment inside `run`, by name, at
call time.

`HarnessCandidate` is the other axis: it holds the model fixed and varies THE
HARNESS. See its own docstring for what it runs and what it never does.

`StubCandidate` applies a fixed diff to the repo copy. It is what the tests use,
and it is what proves the loop scores both ways: hand it the golden patch and the
gate passes, hand it nothing and the gate fails.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Protocol

from sandbox import bwrap_run

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_KEY_ENV = "OPENROUTER_API_KEY"
# The model endpoint plus what a coding agent installs mid-run; nothing else.
DEFAULT_EGRESS = ("openrouter.ai", "pypi.org", "files.pythonhosted.org", "registry.npmjs.org")
UNEXERCISED = "AiderCandidate has never been run: it needs a live key and egress (owner's first run)"
# api.anthropic.com for the model call, the registries for whatever a skill or
# CLAUDE.md pulls in mid-run — never reached by a test, see HarnessCandidate.
CLAUDE_EGRESS = ("api.anthropic.com", "pypi.org", "files.pythonhosted.org", "registry.npmjs.org")


@dataclass(frozen=True)
class CandidateResult:
    cost_usd: float
    turns: int
    stdout: str = ""


class Candidate(Protocol):
    name: str

    def run(self, repo_copy: Path, prompt: str) -> CandidateResult: ...


@dataclass(frozen=True)
class AiderCandidate:
    """aider against `openrouter/<model_id>`, inside the shared sandbox."""

    model_id: str
    timeout: int = 900

    @property
    def name(self) -> str:
        return f"openrouter/{self.model_id}"

    def argv(self, prompt: str) -> list[str]:
        return [
            "aider",
            "--model",
            self.name,
            "--yes",
            "--no-auto-commits",
            "--no-analytics",
            "--message",
            prompt,
        ]

    def run(self, repo_copy: Path, prompt: str) -> CandidateResult:
        key = os.environ.get(OPENROUTER_KEY_ENV)
        if not key:
            raise RuntimeError(f"{OPENROUTER_KEY_ENV} is unset — {UNEXERCISED}")
        done = bwrap_run(
            self.argv(prompt),
            repo_copy,
            DEFAULT_EGRESS,
            env={OPENROUTER_KEY_ENV: key, "OPENAI_API_BASE": OPENROUTER_BASE_URL},
            timeout=self.timeout,
        )
        # aider prints its own running total; parsing it is the next task's job.
        return CandidateResult(cost_usd=0.0, turns=1, stdout=done.stdout)


@dataclass(frozen=True)
class HarnessVariant:
    """A named, declarative bundle: everything it changes lands inside the repo
    copy `write_into` is given, or on the argv `HarnessCandidate.argv` builds —
    never in `~/.claude`. `skills` maps a skill name to the source directory it
    is copied from, read only when `write_into` runs — so a test points it at
    a fixture dir, never the owner's real skills library. `claude_md=None` and
    `settings=None` leave the copy's own file, and the `--settings` flag,
    alone; the model is a plain field so a comparison can hold it fixed while
    varying everything else, or vary it too if the plan calls for that.
    """

    name: str
    model: str
    claude_md: str | None = None
    skills: Mapping[str, Path] = field(default_factory=dict)
    settings: Mapping[str, object] | None = None

    def write_into(self, repo_copy: Path) -> None:
        if self.claude_md is not None:
            (repo_copy / "CLAUDE.md").write_text(self.claude_md)
        for skill_name, source in self.skills.items():
            dest = repo_copy / ".claude" / "skills" / skill_name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, dest, dirs_exist_ok=True)


def parse_claude_result(stdout: str) -> CandidateResult:
    """`claude -p --output-format json`'s own shape, read the way conductor's
    `execute()` reads it (`total_cost_usd`, `num_turns`). A killed or
    budget-exhausted child can print nothing, or a truncated object with
    neither key — this returns a zeroed result for either rather than raising,
    the same shape conductor falls back to (`json.JSONDecodeError -> {}`)."""
    try:
        result = json.loads(stdout)
    except json.JSONDecodeError:
        result = {}
    return CandidateResult(
        cost_usd=result.get("total_cost_usd") or 0.0,
        turns=result.get("num_turns") or 0,
        stdout=stdout,
    )


@dataclass(frozen=True)
class HarnessCandidate:
    """Holds the model fixed and varies THE HARNESS: `claude -p` against the
    reconstructed repo copy, configured entirely by the `HarnessVariant`
    written into that copy — the other axis from `AiderCandidate`, which holds
    the harness fixed and varies the model.

    Invocation mirrors conductor's own child (`conductor.py` `run_task`):
    `--permission-mode auto`, `--output-format json`, `--max-budget-usd`, and
    a variant's `settings` passed the same way conductor passes `SANDBOX`
    (`--settings <json>`). DISPLAY/WAYLAND_DISPLAY never reach the child here:
    `bwrap_run`'s `--clearenv` drops them along with the rest of the parent's
    environment, so — unlike conductor's plain `subprocess.Popen`, which has
    to filter them out by hand — nothing here needs to.

    NOT IN SCOPE: bwrap cannot nest, so this runs under bench's own sandbox
    (`bwrap_run`), called from an UNSANDBOXED parent only — a conductor task,
    itself sandboxed, cannot execute it. No test may attempt a live `claude -p`
    run; the argv and the written-out variant bundle are asserted against a
    fake, exactly as `AiderCandidate` is left unexercised and argv-asserted.
    """

    variant: HarnessVariant
    timeout: int = 900
    max_budget_usd: float = 2.0

    @property
    def name(self) -> str:
        return f"harness/{self.variant.name}@{self.variant.model}"

    def argv(self, prompt: str) -> list[str]:
        cmd = [
            "claude",
            "-p",
            prompt,
            "--permission-mode",
            "auto",
            "--model",
            self.variant.model,
            "--output-format",
            "json",
            "--max-budget-usd",
            str(self.max_budget_usd),
        ]
        if self.variant.settings is not None:
            cmd += ["--settings", json.dumps(self.variant.settings)]
        return cmd

    def run(self, repo_copy: Path, prompt: str) -> CandidateResult:
        self.variant.write_into(repo_copy)
        done = bwrap_run(self.argv(prompt), repo_copy, CLAUDE_EGRESS, timeout=self.timeout)
        return parse_claude_result(done.stdout)


@dataclass(frozen=True)
class StubCandidate:
    """Applies `patch` to the repo copy. An empty patch changes nothing."""

    patch: str = ""
    name: str = "stub"

    def run(self, repo_copy: Path, prompt: str) -> CandidateResult:
        if not self.patch.strip():
            return CandidateResult(cost_usd=0.0, turns=0)
        subprocess.run(
            ["git", "-C", str(repo_copy), "apply", "-"],
            input=self.patch,
            text=True,
            capture_output=True,
            check=True,
        )
        return CandidateResult(cost_usd=0.0, turns=1)
