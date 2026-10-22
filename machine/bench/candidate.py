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
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Protocol

from sandbox import SandboxRefused, bwrap_run, denied_root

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
    # A whole Claude Code profile (a CLAUDE_CONFIG_DIR). Read only when the cell
    # runs; `HarnessCandidate` copies it per cell and points the child at the copy.
    config_dir: Path | None = None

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


CREDENTIALS = ".credentials.json"
#: Where a profile's `claude` finds its login inside the sandbox when the variant
#: names no profile of its own: an empty directory holding only the credentials.
BARE_CONFIG_TARGET = "/cfg"
#: `claude` lives under the owner's home (a native binary), not `/usr`, so the
#: sandbox has none unless this one file is mounted read-only.
CLAUDE_BIN_TARGET = "/opt/claude/claude"


def credentials_source(profile: Path | None = None) -> Path | None:
    """The login file a cell authenticates with: the profile's own, else the
    parent's `$CLAUDE_CONFIG_DIR`, else `~/.claude`. Read when called, never at import."""
    homes = [Path(os.environ["CLAUDE_CONFIG_DIR"])] if os.environ.get("CLAUDE_CONFIG_DIR") else []
    homes.append(Path.home() / ".claude")
    if profile is not None:
        homes.insert(0, profile)
    return next((h / CREDENTIALS for h in homes if (h / CREDENTIALS).is_file()), None)


def _resolver_binds() -> list[tuple[str, str]]:
    """`/etc/resolv.conf` is a link into `/run/systemd/resolve` on systemd-resolved
    hosts; without it the sandbox's open network cannot resolve a name (EAI_AGAIN)."""
    return [(d, d) for d in ("/run/systemd/resolve",) if Path(d).is_dir()]


def prepare_config(variant: HarnessVariant, dest: Path) -> tuple[Path, str]:
    """Build the cell's private CLAUDE_CONFIG_DIR at `dest`; return it and the
    path it is mounted at inside the sandbox.

    The copy DEREFERENCES symlinks: `install-profile.sh` links rules/hooks into
    its checkout, and a link's target is outside the mount set, so a copy that
    kept links would dangle inside bwrap. Copying also means a run's sessions and
    state never land in the real profile. A bare variant gets an empty dir. Either
    way the only login in it is the one file `credentials_source` names (0600) —
    the owner's own `~/.claude` (CLAUDE.md, plugins, hooks) is never mounted.
    The profile is mounted at its own real path so absolute paths its plugin
    manifests recorded still resolve."""
    target = BARE_CONFIG_TARGET
    if variant.config_dir is not None:
        source = Path(variant.config_dir).expanduser().resolve()
        if not source.is_dir():
            raise FileNotFoundError(f"variant {variant.name!r}: config_dir {source} is not a directory")
        exposed = denied_root(source)
        if exposed:
            raise SandboxRefused(f"{source} is inside or over {exposed}, which is never mounted")
        shutil.copytree(source, dest, symlinks=False, dirs_exist_ok=True)
        target = str(source)
    else:
        dest.mkdir(parents=True, exist_ok=True)
    login = credentials_source(variant.config_dir and Path(variant.config_dir).expanduser())
    if login is not None:
        shutil.copyfile(login, dest / CREDENTIALS)
        (dest / CREDENTIALS).chmod(0o600)
    return dest, target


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

    NOT IN SCOPE: no test may attempt a live `claude -p` run — not because it
    could not (bwrap nests fine, `README.md`) but because it would spend real
    money and a real usage window on every gate. The argv and the written-out
    variant bundle are asserted against a fake, exactly as `AiderCandidate` is
    left unexercised and argv-asserted.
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
        done = self.run_in_sandbox(self.argv(prompt), repo_copy)
        return parse_claude_result(done.stdout)

    def run_in_sandbox(self, argv: list[str], repo_copy: Path) -> subprocess.CompletedProcess:
        """`argv` under bwrap with the cell's own config dir; the copy (which holds
        a login) is deleted whatever happens. Without a login file an
        `ANTHROPIC_API_KEY` in the parent env is passed by name, else it refuses."""
        claude = shutil.which(argv[0])
        if claude is None:
            raise RuntimeError(f"{argv[0]!r} is not on PATH: nothing to mount into the sandbox")
        argv = [CLAUDE_BIN_TARGET, *argv[1:]]
        tmp = Path(tempfile.mkdtemp(prefix="hai-bench-cfg-"))
        try:
            cfg, target = prepare_config(self.variant, tmp / "cfg")
            env = {"CLAUDE_CONFIG_DIR": target}
            if not (cfg / CREDENTIALS).is_file():
                key = os.environ.get("ANTHROPIC_API_KEY")
                if not key:
                    raise RuntimeError(
                        f"no {CREDENTIALS} to copy and ANTHROPIC_API_KEY is unset: claude -p could not log in"
                    )
                env["ANTHROPIC_API_KEY"] = key
            return bwrap_run(
                argv, repo_copy, CLAUDE_EGRESS, env=env, rw_binds=[(cfg, target)],
                ro_binds=[(claude, CLAUDE_BIN_TARGET), *_resolver_binds()], timeout=self.timeout,
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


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
