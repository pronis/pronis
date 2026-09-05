"""What gets handed the start state and the prompt — one interface, two candidates.

`AiderCandidate` is the default the note picks: aider is model-agnostic, speaks
one OpenAI-compatible base URL for every candidate through OpenRouter, and runs
inside `bwrap_run`. **It is wired and deliberately unexercised** — it needs a real
key and live egress, and that first live run is the owner's, not a task's. No
test touches it and nothing here ever reads a secret: the key is looked up from
the environment inside `run`, by name, at call time.

`StubCandidate` applies a fixed diff to the repo copy. It is what the tests use,
and it is what proves the loop scores both ways: hand it the golden patch and the
gate passes, hand it nothing and the gate fails.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from sandbox import bwrap_run

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_KEY_ENV = "OPENROUTER_API_KEY"
# The model endpoint plus what a coding agent installs mid-run; nothing else.
DEFAULT_EGRESS = ("openrouter.ai", "pypi.org", "files.pythonhosted.org", "registry.npmjs.org")
UNEXERCISED = "AiderCandidate has never been run: it needs a live key and egress (owner's first run)"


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
