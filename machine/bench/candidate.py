"""What gets handed the start state and the prompt — one interface, four candidates.

`AiderCandidate` varies WHICH MODEL solves the turn, holding the harness (aider)
fixed: model-agnostic, one OpenAI-compatible base URL per candidate through
OpenRouter, runs inside `bwrap_run`. **It is wired and deliberately
unexercised** — it needs a real key and live egress, and that first live run is
the owner's, not a task's. No test touches it and nothing here ever reads a
secret: the key is looked up from the environment inside `run`, by name, at
call time.

`HarnessCandidate` is the other axis: it holds the model fixed and varies THE
HARNESS. See its own docstring for what it runs and what it never does.

`LaneCandidate` runs the box's own coding lane (`background/coder.py` `orchestrate`)
on the repo copy, with or without the setup around it. See its docstring.

`StubCandidate` applies a fixed diff to the repo copy. It is what the tests use,
and it is what proves the loop scores both ways: hand it the golden patch and the
gate passes, hand it nothing and the gate fails.
"""

from __future__ import annotations

import dataclasses
import json
import os
from openjarvis.core.pronis import env as pronis_env
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Protocol
from unittest import mock

from reconstruct import is_golden_test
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
    #: A commit in the copy holding work the candidate undid (the lane's last rejected
    #: attempt); `run.bench` grades it too, beside the end state.
    rejected: str = ""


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
        tmp = Path(tempfile.mkdtemp(prefix="pronis-bench-cfg-"))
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
                ro_binds=[(claude, CLAUDE_BIN_TARGET)], timeout=self.timeout,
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


BACKGROUND = Path(__file__).resolve().parents[2] / "background"


def _coder():
    """`background/coder.py`, imported the way its own tests reach it (pronis python
    is scripts, not a package) and only when a lane cell needs it, so a plan of
    claude variants never loads the lane."""
    if str(BACKGROUND) not in sys.path:
        sys.path.insert(0, str(BACKGROUND))
    import coder

    return coder


@dataclass(frozen=True)
class Lane:
    """Which tiers (names in `background/tiers.toml`) plan and execute, and whether
    the setup is offered. An empty tier name is the catalogue's own default."""

    planner: str = ""
    coder: str = ""
    setup: bool = True
    #: A JSON file of {goal: planner reply} written by an earlier run: each goal's plan is
    #: replayed and no planner is asked, so another coder can be tried on the same plan.
    plans: str = ""
    #: The tier that judges each attempt (and picks the memory kinds); empty keeps `[roles] judge`.
    judge: str = ""
    #: A JSON file this cell adds {goal: plan} to: the lane plans, runs no task, and refuses a
    #: goal already in the file, so each goal is planned once and every later cell replays it.
    write_plans: str = ""


def pinned_catalogue(lane: Lane):
    """The catalogue a lane cell plans against: the lane's tiers pinned, and the
    skills' no-skill control switched off. The bench's own `setup = false` variant is
    the control, so a cell must not draw a skill-less twin of its own. Raises
    `CoderError` for an unknown or blocked tier."""
    coder = _coder()
    catalogue = coder.load_catalogue().pin(planner=lane.planner, coder=lane.coder)
    if lane.judge:
        catalogue = dataclasses.replace(catalogue, judge=catalogue.tier(lane.judge).name)
    return dataclasses.replace(catalogue, skills=dataclasses.replace(catalogue.skills, control_every=0))


@contextmanager
def lane_environment(cell: Path, *, setup: bool):
    """BENCH-ONLY: patches `background/coder.py`'s module attributes for one lane run
    and restores them in a `finally`, whatever the run does. Never use it outside a
    bench cell: it rewrites what the lane reads and writes for the whole process.

    The track-record state (usage ledger, pages, goal runs) and the skill-drafting
    tool are pointed into `cell`, so a bench run leaves the owner's track records
    alone; `coder.RUNS`, the real-money ledger, is deliberately left real. The
    memory search still reads the real field: `_memory_search` builds its root from
    `PAGES`, so it sees the real `PAGES` for the duration of that one call.

    `setup=False` removes the setup: no skills, no memory hits (`MemoryHits(False)`,
    what the code returns for "memory unavailable"), and no ENGINEERING rules."""
    coder = _coder()
    real_pages, real_search = coder.PAGES, coder._memory_search

    def search(query, top_k, **options):
        with mock.patch.object(coder, "PAGES", real_pages):
            return real_search(query, top_k, **options)

    patches = {
        "USAGE": cell / "usage",
        "GOAL_RUNS": cell / "goal-runs",
        "PAGES": cell / "memoryfield" / "pages",
        "PRONIS_RESEARCH": cell / "no-research",
        "_memory_search": search,
    }
    if not setup:
        patches |= {
            "skill_catalogue": lambda: {},
            "memory_hits": lambda goal, kinds=None: coder.MemoryHits(False),
            "engineering": lambda section: "",
        }
    with mock.patch.multiple(coder, **patches):
        yield


def lane_story(result) -> str:
    """Each attempt's verdict and why, a failed clean-up's error, then the lane's reason
    last: the row keeps only the tail, and the cell's sessions are deleted with it."""
    lines = [
        f"task {n} attempt {k} [{a.tier}] {a.verdict}, {a.seconds:.0f} s: {' '.join(a.why.split())[:300]}"
        for n, task in enumerate(result.tasks, 1) for k, a in enumerate(task.attempts, 1)
    ]
    step = result.cleanup.get("step") or {}
    if step and not step.get("ok"):
        lines.append(f"clean-up [{step.get('tier')}] failed (exit {step.get('exit_code')}), "
                     f"{step.get('seconds', 0):.0f} s: {' '.join(str(step.get('error', '')).split())[:300]}")
    return "\n".join([*lines, result.reason])


def _add_plan(path: Path, goal: str, tasks) -> None:
    """The plan as a planner's reply `parse_plan` reads back, added to `path` atomically."""
    keys = {"title": "title", "tier": "tier", "instruction": "instruction", "klass": "class", "kind": "kind",
            "skill": "skill", "needs_skill": "needs_skill"}
    plan = {"tasks": [{out: getattr(t, attr) for attr, out in keys.items() if getattr(t, attr)} for t in tasks]}
    plans = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    plans[goal] = json.dumps(plan, indent=2)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(plans, indent=2), encoding="utf-8")
    tmp.replace(path)


@dataclass(frozen=True)
class LaneCandidate:
    """The coding lane as a candidate: `coder.orchestrate` on the repo copy.

    Not sandboxed by the bench: omp runs in its own bwrap and a claude tier in its
    own sandbox, so wrapping the cell again would nest them, and no claude login is
    copied. Needs `PRONIS_TOKEN` in the environment for omp tiers (README).

    `check=None`: a claude variant is handed only the turn's prompt, never the gate,
    so the lane is not told it either. The repo's own `.conductor-check` still scores
    the end state in `run.score`, identically for every candidate.

    `turns` counts the lane's agent steps (planning, attempts, clean-up), not model
    turns. `cost_usd` is what context's ledger says this month's spend grew by
    during the cell, plus the `claude` tiers' own figure (the ledger never sees
    them): an omp tier's own estimate overstated the ledger by about half in a live
    run (2026-10-22). With no ledger answer it falls back to the lane's estimate."""

    lane: Lane
    label: str = "lane"
    max_time_s: int | None = None
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run
    spent: Callable[[], float | None] = field(default=lambda: ledger_spent())

    @property
    def name(self) -> str:
        return f"lane/{self.label}@{self.lane.planner or 'default'}+{self.lane.coder or 'default'}"

    def run(self, repo_copy: Path, prompt: str) -> CandidateResult:
        coder = _coder()
        cell = repo_copy.parent / "lane"
        start = coder.git(repo_copy, "rev-parse", "HEAD").strip()
        # orchestrate refuses a dirty tree, and a turn's recovered working state is one.
        if coder.git(repo_copy, "status", "--porcelain").strip():
            coder.commit(repo_copy, "bench: start state")
        cell.mkdir(parents=True, exist_ok=True)
        kwargs = {} if self.max_time_s is None else {"max_time_s": self.max_time_s}
        if self.lane.plans:
            plans = json.loads(Path(self.lane.plans).expanduser().read_text(encoding="utf-8"))
            if prompt not in plans:
                raise coder.CoderError(f"{self.lane.plans} holds no plan for this goal")
            kwargs["plan"] = plans[prompt]
        written = Path(self.lane.write_plans).expanduser() if self.lane.write_plans else None
        planned = json.loads(written.read_text(encoding="utf-8")) if written and written.exists() else {}
        if prompt in planned:
            raise coder.CoderError(f"{written} already planned this goal; a goal is planned once")
        before = self.spent()
        try:
            with lane_environment(cell, setup=self.lane.setup), (
                mock.patch.object(coder, "_run_task", lambda *a, **k: None) if written else nullcontext()
            ):
                result = coder.orchestrate(
                    prompt, cwd=repo_copy, session_dir=cell / "sessions",
                    catalogue=pinned_catalogue(self.lane), check=None, runner=self.runner, **kwargs,
                )
        finally:
            # The lane commits per task; bench diffs the copy against HEAD, so fold them back.
            coder.git(repo_copy, "reset", "-q", "--soft", start)
        (cell / "result.json").write_text(json.dumps(result.as_dict(), indent=2))
        if written and result.tasks:
            _add_plan(written, prompt, result.tasks)
        steps = len(result.planning) + sum(len(t.attempts) for t in result.tasks) + bool(result.cleanup)
        after = self.spent()
        # shortcut: anything else spending through context during the cell (a dream
        # tick) is counted too; a per-cell session key would separate it if that matters.
        if before is None or after is None or after < before:
            print(f"bench: {self.name}: no ledger figure, using the lane's own estimate", file=sys.stderr)
            cost = result.cost_usd
        else:
            cost = after - before + result.unfenced_cost_usd
        # The task the lane stopped on: its last attempt is the lane's last word on it.
        failed = next((t for t in result.tasks if t.status == "failed" and t.attempts), None)
        return CandidateResult(cost_usd=cost, turns=steps, stdout=lane_story(result),
                               rejected=failed.attempts[-1].kept if failed else "")


@dataclass(frozen=True)
class AgentCandidate:
    """One agent run on one tier of `background/tiers.toml`, with no lane around it: no
    planner, judge, clean-up, skills, memory hits or ENGINEERING rules. On an omp tier
    (`any-local`) this is bare omp on the model context answers with, the control
    that says what the lane adds over the plain agent on the same model.

    It goes through `coder.run_tier`, so the run is fenced, monitored and recorded in
    `coder.RUNS` like any lane step. Cost is the ledger's growth, as for `LaneCandidate`."""

    tier: str
    label: str = "agent"
    max_time_s: int | None = None
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run
    spent: Callable[[], float | None] = field(default=lambda: ledger_spent())
    #: A tier that first writes a failing test for the goal (`write_failing_test`); empty runs the goal alone.
    test_by: str = ""
    #: Follow the goal with what the lane tells its agents (`coder.agent_context`): the sandbox, the
    #: installed `.venv`, the test command, the time and the run monitor's stops.
    context: bool = False
    #: Reference pages bound read-only beside the repo, as of the task's start (`mounts.KINDS`).
    mounts: tuple[str, ...] = ()
    #: A skill from `coder.skill_catalogue`, inlined after the goal as the lane inlines one (`coder.inline_skill`).
    skill: str = ""
    #: The skill follows the sandbox text instead of preceding it (run W: does its place cost passes?).
    skill_after: bool = False
    #: Maps of the tests, `<start commit>.sqlite` each: the agent gets its task's, and what the lane does with one.
    test_maps: Path | None = None
    #: The internet for the agent (`coder.run_tier`'s `web`), context still bridged.
    web: bool = False

    @property
    def name(self) -> str:
        return (f"agent/{self.label}@{self.tier}" + (f"+test-by-{self.test_by}" if self.test_by else "")
                + ("+context" if self.context else "") + "".join(f"+{kind}" for kind in self.mounts)
                + (f"+skill-{self.skill}" if self.skill else "") + ("-after" if self.skill_after else "")
                + ("+tests-after-edit" if self.test_maps else ""))

    def run(self, repo_copy: Path, prompt: str) -> CandidateResult:
        from mounts import time_cut

        with time_cut(self.mounts, repo_copy) as cut:
            return self._run(repo_copy, prompt, cut)

    def _run(self, repo_copy: Path, prompt: str, cut: list[tuple[Path, str, str]]) -> CandidateResult:
        coder = _coder()
        catalogue = coder.load_catalogue()
        kwargs = {} if self.max_time_s is None else {"max_time_s": self.max_time_s}
        # The lane installs the repo's locked dependencies before its agents run; without
        # the same `.venv` the control cannot import the code it tests (2026-11-16 night).
        prepared = coder.prepare_repo(repo_copy)
        skill = "\n\n" + coder.inline_skill(coder.skill_catalogue()[self.skill]).rstrip() if self.skill else ""
        if not self.skill_after:
            prompt += skill
        tested = {}
        if self.test_maps:
            # Where the lane looks for it. A task without its map would quietly be the other variant.
            to = repo_copy / ".git/pronis-gate/tests.sqlite"
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.test_maps / f"{coder.git(repo_copy, 'rev-parse', 'HEAD').strip()}.sqlite", to)
            tested = {"tested": coder.tests_told(repo_copy, catalogue)}
            if not (tested["tested"]["mapped"] and tested["tested"]["after_edit_s"]):
                raise ValueError(f"{self.name}: the map holds no record, or [roles] tests_after_edit_s is 0")
            kwargs["tests_after_edit_s"] = catalogue.edit_tests_s()
        if self.context:
            tier = catalogue.tier(self.tier)
            budget = coder.agent_budget(tier, catalogue.monitor, self.max_time_s or coder.DEFAULT_MAX_TIME_S)
            prompt += "\n\n" + coder.agent_context(tier.runner, catalogue.tests, None, prepared, budget=budget,
                                                    mounts=[(target, holds) for _, target, holds in cut], **tested)
        if self.skill_after:
            prompt += skill
        before = self.spent()
        steps, story, written = [], "", ""
        if self.test_by:
            prompt, story, written, step = write_failing_test(coder, catalogue, self.test_by, repo_copy, prompt,
                                                              runner=self.runner, **kwargs)
            steps.append(step)
        steps.append(coder.run_tier(
            catalogue.tier(self.tier), prompt, cwd=repo_copy, session_dir=repo_copy.parent / "agent-sessions",
            runner=self.runner, monitor=catalogue.monitor, mounts=[(folder, target) for folder, target, _ in cut],
            web=self.web, **kwargs,
        ))
        if written:
            story += keep_written_tests(coder, repo_copy, written)
        after = self.spent()
        if catalogue.tier(self.tier).runner == "claude":
            # Claude Code's own list-price figure: its calls never pass context, so the ledger holds none of them.
            cost = sum(step.cost_usd for step in steps)
        elif before is None or after is None or after < before:
            print(f"bench: {self.name}: no ledger figure, using the agent's own estimate", file=sys.stderr)
            cost = sum(step.cost_usd for step in steps)
        else:
            cost = after - before
        return CandidateResult(cost_usd=cost, turns=len(steps), stdout=story + steps[-1].text)


TEST_FIRST_PROMPT = """{goal}

Do not fix this. Write one failing test that reproduces it, in the repository's own test layout and style,
in a file named test_*.py, and run it to see it fail for the reason above. Change no other file: anything
but a test file is thrown away when you stop. Stop once the test fails for that reason, and name the
file and the test."""

MAKE_IT_PASS_PROMPT = """{goal}

A failing test that reproduces this was written for you in {files}. Make it pass by fixing the code, then
run the repository's tests and lint. Do not change {files}: it is put back as written when you stop."""


def write_failing_test(coder, catalogue, tier: str, repo: Path, goal: str, **run) -> tuple[str, str, str, object]:
    """Run `tier` on `goal` told to write a failing test only, keep its test files and nothing else,
    and commit them so the next agent's edits to them can be undone.

    Returns the prompt for the agent that makes the test pass (the bare goal when no test was
    written), a line for the cell's story, the commit holding the tests ("" for none), and the
    writer's step."""
    start = coder.git(repo, "rev-parse", "HEAD").strip()
    step = coder.run_tier(catalogue.tier(tier), TEST_FIRST_PROMPT.format(goal=goal), cwd=repo,
                          session_dir=repo.parent / "test-writer-sessions", monitor=catalogue.monitor, **run)
    paths = [entry[3:] for entry in coder.git(repo, "status", "--porcelain", "-z", "-uall", "--no-renames")
             .split("\0") if entry]
    tests = sorted(p for p in paths if is_golden_test(p))
    # Enforced here, not by the prompt: the writer's own fix would hand the local agent a solved task.
    for path in set(paths) - set(tests):
        if coder.git(repo, "ls-files", "--", path).strip():
            coder.git(repo, "checkout", "-q", start, "--", path)
        else:
            (repo / path).unlink(missing_ok=True)
    if not tests:
        return goal, f"test-first: {tier} wrote no test file; the goal ran alone\n", "", step
    coder.git(repo, "add", "--", *tests)
    written = coder.commit(repo, "bench: the failing test written first")
    # The cell's diff is taken against HEAD: the start commit again, with the test staged.
    coder.git(repo, "reset", "-q", "--soft", start)
    listed = ", ".join(tests)
    return (MAKE_IT_PASS_PROMPT.format(goal=goal, files=listed),
            f"test-first: {tier} wrote {listed} ({step.seconds:.0f} s)\n", written, step)


def keep_written_tests(coder, repo: Path, written: str) -> str:
    """Put the written tests back as the writer left them, should the agent have changed them."""
    tests = coder.git(repo, "show", "--name-only", "--format=", written).split()
    touched = coder.put_back(repo, written, *tests)
    return f"test-first: the agent changed {', '.join(touched)}; restored as written\n" if touched else ""


LEDGER_URL = "http://127.0.0.1:18701/v1/cloud/ledger"


def ledger_spent() -> float | None:
    """This month's spend in context's ledger, or None when it does not answer."""
    token = pronis_env("PRONIS_TOKEN")
    if not token:
        return None
    request = urllib.request.Request(LEDGER_URL, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return float(json.load(answer)["spent_this_month_usd"])
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError):
        return None
