"""BG3: the job manifest and its runner — the general piece BG1/BG2 lacked.

BG1 (dream-tick, registered inline in `dream.toml`) is one hardcoded job;
BG2 (`dream_tick.check_gates`, `trust.daily_budget_mode`) is the gate
substrate it calls. Nothing let a second job — one whose entrypoint needs
real dependencies (voice V2's onnx-asr) that `background/`'s
stdlib-only environment can never hold even in principle — reuse that
substrate without copying its gate-calls inline.

`jobs.toml` names jobs: id, owning repo, entrypoint (relative to that
repo), trigger, which BG2 gates it needs, an optional `min_interval`
cadence floor and an optional `priority` (higher goes first when several
jobs come due on the same pass). `run_job` here checks those gates — regardless of trigger,
since the trigger only decides when a job is offered — and, on a pass,
subprocess-invokes the entrypoint inside the job's own repo and venv — it
never imports the job's code, so the job's real dependencies never touch
this environment.

stdlib only (RULES.md keeps this repo's python on stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import math
import os
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dream_tick import (
    OWED_RETRY_DAYS,
    CostCeilingReached,
    CostLedger,
    GateConfigError,
    TickBlocked,
    check_gates,
    load_gate_adapters,
)

# The siblings above import by bare name because this runs with `background/` as
# the working directory; `machine.` needs the repo root as well, and nothing put
# it there. pronis-scheduler.service has failed on that import every time it fired
# -- `ModuleNotFoundError: No module named 'machine'` -- which is why
# `jobs_last_run.json` has never existed and the background lane has never run.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from background import job_files, job_renames, observe_timer  # noqa: E402
from machine import notify  # noqa: E402
from machine.doctor.doctor import (  # noqa: E402
    DEFAULT_TOKEN_DIR,
    DEFAULT_TOKEN_FILE,
    read_tokens,
    token_for,
)
from machine.policy import tabs_at_work  # noqa: E402
from trust import (  # noqa: E402
    Dial,
    JobManifestError,
    budget_for,
    caps_for,
    daily_budget_mode,
    load_jobs_table,
    read_overrides,
)

#: A manifest entry naming anything else fails to load, loud, rather than
#: silently never firing. Supported shape is "idle" (gated, offered whenever
#: the gates pass) plus "event"; cadence lives in a job's own `min_interval`,
#: not in a third trigger.
KNOWN_TRIGGERS = frozenset({"idle", "event"})

# The sidecars are peers of background/ inside the composition root since the
# 2026-09-08 relocation, and dream.toml's gates name them by directory
# ("senses:adapters/dream_gate.sh"). Derived from this file rather than
# written as a home path, so it cannot point at the pre-relocation copies still
# on disk as a rollback (DECISIONS.md B.15).
DEFAULT_REPOS_BASE = Path(__file__).resolve().parent.parent

_DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_DURATION_RE = re.compile(r"^(\d+)([smhd])$")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def parse_duration(value: str) -> timedelta:
    """Parse a duration like `"7d"` or `"12h"` — one integer, one unit, no
    stdlib dependency pulled in for it."""
    match = _DURATION_RE.match(value.strip())
    if not match:
        raise JobManifestError(
            f"bad duration {value!r}, expected e.g. '7d', '12h', '30m', '45s'"
        )
    amount, unit = match.groups()
    return timedelta(seconds=int(amount) * _DURATION_UNITS[unit])


@dataclass(frozen=True)
class Job:
    id: str
    repo: Path
    entrypoint: str
    trigger: str
    gates: tuple[str, ...] = ()
    min_interval: timedelta | None = None
    #: A run still going after this is killed (whole process group) and counts as
    #: failed: the scheduler is a oneshot, so one hung job would stop every job.
    timeout: timedelta = timedelta(hours=1)
    #: Local "HH:MM" before which the job is skipped each day (`start` in the manifest).
    start: str | None = None
    #: How long after `start` it may still begin (`window`, e.g. "7h"); a window may run past
    #: midnight. It moves with `start`, which the panel edits, so any start keeps its length.
    window: timedelta | None = None
    enabled: bool = True
    #: Which job goes first when several pass their gates on the same pass.
    #: Higher runs earlier; equal priorities keep manifest order. The cockpit
    #: lists jobs in this same order, so what the panel shows top to bottom is
    #: the order they are offered a turn.
    priority: int = 0
    #: The tier (`tiers.toml`) the job's model calls run on, picked in the
    #: Background panel and handed to the entrypoint as `PRONIS_JOB_MODEL`. Empty
    #: for a job that calls no model, or one that has not been taught to read it.
    model: str = ""
    #: The kind of work the job's model calls carry (`JOB_KINDS`), sent as `x-pronis-kind` so
    #: context serves them only from a model cleared for it. Empty sends none.
    kind: str = ""
    #: An environment variable naming the per-machine folder this job needs.
    #: An empty or unset value skips a scheduled pass before it launches.
    folder: str = ""
    #: Variables added to the entrypoint's environment, set in this machine's
    #: `jobs.local.toml` (`[jobs.<id>.env]`) for a setting that differs per box,
    #: such as the folder `meeting-inbox` reads. The cockpit panel sets only the
    #: variable a job's `folder` key names, to an existing directory, and the one
    #: its `count` key names, to a whole number: the rest
    #: of an environment can choose what the child loads, like `entrypoint`.
    env: tuple[tuple[str, str], ...] = ()
    #: Arguments after the entrypoint, for a job that is one verb of a command
    #: (`offer-shared-skills` runs `machine/proposals.py offer-shared`).
    args: tuple[str, ...] = ()
    #: A job added on this box (`jobs.local.toml`) that runs a shell command in
    #: `repo` instead of a Python entrypoint: `/bin/sh -c command`.
    command: str = ""
    #: Arguments after the entrypoint that make it a cheap check, no model, of whether it has
    #: work: exit 0 yes, 3 no. Not 1, which is also what a crash exits with. With `change` ticked, this check is the job's change gate,
    #: asked once `min_interval` has passed: the job runs on the first such pass after its work appears.
    change_check: tuple[str, ...] = ()

    @property
    def argv(self) -> list[str]:
        if self.command:
            return ["/bin/sh", "-c", self.command]
        python = self.venv_python if self.venv_python.exists() else Path(sys.executable)
        return [str(python), str(self.script), *self.args]

    @property
    def check_argv(self) -> list[str]:
        return [*self.argv[:2], *self.change_check]

    @property
    def script(self) -> Path:
        return self.repo / self.entrypoint

    @property
    def venv_python(self) -> Path:
        return self.repo / ".venv" / "bin" / "python"


def load_jobs(path: Path, *, repos_base: Path = DEFAULT_REPOS_BASE) -> list[Job]:
    """Parse `jobs.toml`, with this machine's `jobs.local.toml` merged over it
    (D.95), into `Job`s, highest `priority` first. A bad trigger is rejected at
    load time."""
    jobs = []
    for job_id, entry in load_jobs_table(path).items():
        if "timer" in entry:
            continue  # systemd drives it; the panel shows it, the runner never starts it
        entry = _own_job(job_id, entry, repos_base)
        try:
            trigger = entry["trigger"]
            if trigger not in KNOWN_TRIGGERS:
                if trigger == "cron":
                    raise JobManifestError(
                        f"{job_id}: trigger \"cron\" was removed — the supported "
                        f"shape is \"idle\" plus a `min_interval` for cadence"
                    )
                raise JobManifestError(
                    f"{job_id}: unknown trigger {trigger!r}, "
                    f"expected one of {sorted(KNOWN_TRIGGERS)}"
                )
            repo_field = entry["repo"]
            # Resolved: the manifest names the root link; a job keyed by the link
            # would be a second project beside the checkout it points at.
            repo = Path(repo_field).expanduser()
            if not repo.is_absolute():
                repo = repos_base / repo_field
            repo = repo.resolve()
            min_interval_raw = entry.get("min_interval")
            min_interval = None
            if min_interval_raw is not None:
                try:
                    min_interval = parse_duration(min_interval_raw)
                except JobManifestError as bad_duration:
                    raise JobManifestError(f"{job_id}: {bad_duration}") from bad_duration
            timeout = timedelta(hours=1)
            if entry.get("timeout") is not None:
                try:
                    timeout = parse_duration(entry["timeout"])
                except JobManifestError as bad_duration:
                    raise JobManifestError(f"{job_id}: {bad_duration}") from bad_duration
            start = entry.get("start")
            if start is not None and not (
                isinstance(start, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", start)
            ):
                raise JobManifestError(f"{job_id}: bad start {start!r}, expected 'HH:MM' (24h)")
            window = None
            if entry.get("window") is not None:
                try:
                    window = parse_duration(entry["window"])
                except JobManifestError as bad_duration:
                    raise JobManifestError(f"{job_id}: {bad_duration}") from bad_duration
                if start is None or not timedelta(minutes=1) <= window < timedelta(days=1):
                    raise JobManifestError(
                        f"{job_id}: window needs a start and lasts a minute to under a day, got {entry['window']!r}"
                    )
            enabled = entry.get("enabled", True)
            if not isinstance(enabled, bool):
                raise JobManifestError(f"{job_id}: enabled must be true or false, got {enabled!r}")
            priority = entry.get("priority", 0)
            # bool is an int to Python, and `priority = true` is a typo, not a rank.
            if isinstance(priority, bool) or not isinstance(priority, int):
                raise JobManifestError(
                    f"{job_id}: priority must be a whole number, got {priority!r}"
                )
            kind = entry.get("kind") or ""
            if kind and kind not in JOB_KINDS:
                raise JobManifestError(f"{job_id}: unknown kind {kind!r}, expected one of {list(JOB_KINDS)}")
            env = entry.get("env", {})
            if not isinstance(env, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in env.items()
            ):
                raise JobManifestError(f"{job_id}: env must be a table of strings, got {env!r}")
            args = entry.get("args", [])
            if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
                raise JobManifestError(f"{job_id}: args must be a list of strings, got {args!r}")
            change_check = entry.get("change_check", [])
            if not isinstance(change_check, list) or not all(isinstance(a, str) for a in change_check):
                raise JobManifestError(f"{job_id}: change_check must be a list of strings, got {change_check!r}")
            if change_check and entry.get("command"):
                raise JobManifestError(f"{job_id}: change_check needs a Python entrypoint, not a command")
            jobs.append(
                Job(
                    id=job_id,
                    repo=repo,
                    entrypoint=entry["entrypoint"],
                    trigger=trigger,
                    gates=tuple(entry.get("gates", ())),
                    min_interval=min_interval,
                    timeout=timeout,
                    start=start,
                    window=window,
                    enabled=enabled,
                    priority=priority,
                    model=str(entry.get("model") or ""),
                    kind=kind,
                    folder=str(entry.get("folder") or ""),
                    env=tuple(sorted(env.items())),
                    args=tuple(args),
                    command=str(entry.get("command") or ""),
                    change_check=tuple(change_check),
                )
            )
        except KeyError as missing:
            raise JobManifestError(f"{job_id}: missing {missing.args[0]!r}") from missing
    # Stable, so jobs sharing a priority stay in the order the file lists them.
    jobs.sort(key=lambda job: -job.priority)
    return jobs


#: The entrypoint every prompt job runs, relative to the composition root.
PROMPT_ENTRYPOINT = "background/prompt_job.py"
PROMPT_ENV = "PRONIS_JOB_PROMPT"
WORKDIR_ENV = "PRONIS_JOB_WORKDIR"
EDITS_ENV = "PRONIS_JOB_EDITS"


def _own_job(job_id: str, entry: dict, repos_base: Path) -> dict:
    """A job added on this box (`command` or `prompt`, no `repo`) as the manifest
    shape the rest of `load_jobs` reads: a command runs in `workdir` (the home
    folder by default), a prompt is `prompt_job.py` with the prompt, folder and
    edit switch in its environment."""
    command, prompt = entry.get("command"), entry.get("prompt")
    if command is None and prompt is None:
        return entry
    if command is not None and prompt is not None:
        raise JobManifestError(f"{job_id}: a job runs a command or a prompt, not both")
    workdir = entry.get("workdir") or "~"
    if not isinstance(workdir, str):
        raise JobManifestError(f"{job_id}: workdir must be a path, got {workdir!r}")
    out = {"trigger": "idle", **entry}
    if command is not None:
        if not isinstance(command, str) or not command.strip():
            raise JobManifestError(f"{job_id}: command must be a non-empty string")
        return {**out, "repo": workdir, "entrypoint": ""}
    if not isinstance(prompt, str) or not prompt.strip():
        raise JobManifestError(f"{job_id}: prompt must be a non-empty string")
    if not isinstance(entry.get("model"), str) or not entry["model"]:
        raise JobManifestError(f"{job_id}: a prompt job names the model tier it runs on")
    env = dict(entry.get("env") or {})
    env.update({PROMPT_ENV: prompt, WORKDIR_ENV: str(Path(workdir).expanduser())})
    if entry.get("edits") is True:
        env[EDITS_ENV] = "1"
    return {**out, "repo": str(repos_base), "entrypoint": PROMPT_ENTRYPOINT, "env": env}


_ALWAYS_TRUE: Callable[[], bool] = lambda: True  # noqa: E731


def coding_sessions(
    *,
    now: float | None = None,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    subagents: Path | None = None,
) -> int | None:
    """How many cockpit coding sessions are at work (`tabs_at_work.at_work`); None when tmux did not
    answer, which the caller reads as "cannot tell"."""
    panes = tabs_at_work.at_work(now=now, run=run, subagents=subagents)
    return None if panes is None else len(panes)


#: context's own token meter (README: "The token meter"), env-overridable
#: the way `machine/doctor` overrides its own endpoints and token file.
DEFAULT_TOKEN_METER_URL = "http://127.0.0.1:18701/v1/tokens/spent"
TOKEN_METER_URL = pronis_env("PRONIS_CONTEXT_URL", DEFAULT_TOKEN_METER_URL)
#: The cloud ledger beside it: dollars spent today, which the dial's `daily_usd`
#: cap is checked against. Derived from the meter URL so one env var moves both.
CLOUD_LEDGER_URL = TOKEN_METER_URL.removesuffix("/v1/tokens/spent") + "/v1/cloud/ledger"
TOKEN_FILE = Path(pronis_env("PRONIS_TOKEN_FILE") or DEFAULT_TOKEN_FILE)
TOKEN_DIR = Path(pronis_env("PRONIS_TOKEN_DIR") or DEFAULT_TOKEN_DIR)
#: Set in a job's environment to its id, so an entrypoint that can also run by
#: hand (dream_tick.py) knows the gates jobs.toml names were asked already.
GATED_ENV = "PRONIS_RUNNER_JOB"
#: One line per job run for the cockpit's run ledger: `running` when the
#: entrypoint starts, then `done` or `failed` under the same id (the reader keeps
#: the last line per id). surface's `runs.py` names this path.
JOB_RUNS = pronis_home("state") / "jobs" / "runs.jsonl"
#: The run id handed to the entrypoint, so a coder or research run it starts
#: records the job as its parent (`coder.record_run`, research's `cmd_ask`).
PARENT_ENV = "PRONIS_RUN_PARENT"
#: The job's picked tier name (`Job.model`), set only when the manifest names one.
MODEL_ENV = "PRONIS_JOB_MODEL"
#: The job's `kind`, which `dream_ports.ask_model` sends as `x-pronis-kind`.
KIND_ENV = "PRONIS_RUNNER_KIND"
#: context's kind vocabulary (`identity.KINDS`, D.84): a job may name one of these.
JOB_KINDS = ("code", "research", "reasoning", "human", "memory")
#: A file the child may write what it did into. A run that leaves text there is
#: announced as finished on Activity, quietly; one that leaves it empty did
#: nothing worth a row (observe every five minutes, an empty meeting inbox).
REPORT_ENV = "PRONIS_JOB_REPORT"
#: Read off the module per call, so the suite's conftest can replace it.
NOTIFY = notify.send
#: This job runner's own principal. It reads context's meters, and the `trim-model-log` job has
#: it empty old chat text, so it never needs — and never gets — the gateway's cloud escalation authority.
SCHEDULER = "scheduler"

# Resolved per call, never bound at import: a test injects its own (mirrors
# machine/doctor/doctor.py's DEFAULT_URLOPEN -- patching only
# urllib.request.urlopen leaves this alias holding the real function).
DEFAULT_URLOPEN: Callable = urllib.request.urlopen


def _read_meter(
    url: str, key: str, label: str, *, urlopen: Callable | None, timeout: float
) -> float:
    """GET one of context's meters and pull `key` out of the body.

    Both budget readers fail closed the same way -- unknown spend must read as
    "spent everything", never as "spent nothing" -- so any failure (no token,
    refused connection, non-2xx, unparseable body, missing key) is logged once
    under `label` and answered with `inf` rather than raised.
    """
    token = token_for(read_tokens(TOKEN_DIR, TOKEN_FILE), SCHEDULER)
    if token is None:
        print(f"{label}: no usable token in {TOKEN_DIR}, failing closed", file=sys.stderr)
        return float("inf")
    urlopen = urlopen or DEFAULT_URLOPEN
    request = urllib.request.Request(url, method="GET")
    request.add_header("Authorization", f"Bearer {token}")
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read()
    except Exception as exc:  # HTTPError (incl. 401), URLError, socket.timeout
        print(
            f"{label}: {url} failed ({type(exc).__name__}: {exc}), failing closed",
            file=sys.stderr,
        )
        return float("inf")
    try:
        return float(json.loads(body)[key])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(
            f"{label}: {url} sent an unusable body "
            f"({type(exc).__name__}: {exc}), failing closed",
            file=sys.stderr,
        )
        return float("inf")


def read_daily_tokens_spent(*, urlopen: Callable | None = None, timeout: float = 2.0) -> float:
    """Today's real token spend, for the soft-budget gate (`daily_budget_mode`)."""
    return _read_meter(
        TOKEN_METER_URL, "tokens_spent", "daily_tokens_spent", urlopen=urlopen, timeout=timeout
    )


def read_cloud_spent_today(*, urlopen: Callable | None = None, timeout: float = 2.0) -> float:
    """Today's real cloud spend in dollars, for the dial's `daily_usd` hard cap.

    The same ledger `dream_ports.CloudSpend` reads, so a job the runner gates
    and the dream tick it starts are held to one figure and one cap.
    """
    return _read_meter(
        CLOUD_LEDGER_URL, "spent_today_usd", "cloud_spent_today", urlopen=urlopen, timeout=timeout
    )


#: Whether the owner holds each model (`owner_holds`, counts only), beside the meters.
QUEUE_URL = TOKEN_METER_URL.removesuffix("/v1/tokens/spent") + "/v1/guests/queue"


def owner_holds_model(*, urlopen: Callable | None = None, timeout: float = 2.0) -> bool | None:
    """Whether a model job's calls would wait behind the owner's own: context's flag for the
    model box (`any-local` goes to a box first), or for this card when no box is listed.
    None when context cannot say (down, or from before the flag): the job runs as it always did,
    since holding every model job on an unanswered read would stop them all on such a box."""
    token = token_for(read_tokens(TOKEN_DIR, TOKEN_FILE), SCHEDULER)
    if token is None:
        return None
    request = urllib.request.Request(QUEUE_URL, method="GET")
    request.add_header("Authorization", f"Bearer {token}")
    try:
        with (urlopen or DEFAULT_URLOPEN)(request, timeout=timeout) as response:
            body = json.loads(response.read())
        gates = list(body["boxes"].values()) or [body["card"]]
        return any(bool(g["owner_holds"]) for g in gates)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:  # HTTPError is an OSError
        print(f"model box: {QUEUE_URL} did not say ({type(exc).__name__}), not holding jobs", file=sys.stderr)
        return None


def box_room(meminfo: Path = Path("/proc/meminfo")) -> tuple[float, float] | None:
    """Memory the kernel could hand out now (`MemAvailable`, GB) and the 5-minute load
    average per core; None when either cannot be read."""
    try:
        kib = next(int(line.split()[1]) for line in meminfo.read_text().splitlines()
                   if line.startswith("MemAvailable:"))
        return kib / 1024**2, os.getloadavg()[1] / (os.cpu_count() or 1)
    except (OSError, StopIteration, ValueError, IndexError):
        return None


class Starved(subprocess.CalledProcessError):
    """A model job cut at its timeout while the owner held the model: it waited, it did not fail."""


#: A job's exit status for "context refused every model here for this kind of work"
#: (`model_not_cleared`, D.150): sysexits' EX_TEMPFAIL. surface's `llm.NOT_CLEARED_EXIT` is the same
#: number, since the job is a script in another repo that imports nothing from here.
NOT_CLEARED_EXIT = 75


#: A job's exit status for "context refused the model this job's own setting names, for this kind
#: of work": it cannot clear by waiting, so it is a failure with its own notice. surface's
#: `llm.NOT_CLEARED_NAMED_EXIT`.
NOT_CLEARED_NAMED_EXIT = 76


class NoClearedModel(Starved):
    """A job whose kind no reachable model is cleared for: it waits for one (the inference box
    coming back), it did not fail, and it never falls back to a model the owner ruled out."""


def waiting_for_model(kind: str) -> str:
    """The status line a job shows while it waits: `skipped (<this>)`."""
    return f"waiting for a model cleared for {kind} work"


@dataclass
class GatePorts:
    """BG2's gates as callables — the same `bool | None` contract `DreamPorts`
    uses: a gate that cannot answer is not a gate that said yes. Every field
    defaults to an always-pass stand-in so a job that names none of a given
    gate never needs that port supplied.
    """

    change: Callable[[], bool] = _ALWAYS_TRUE
    #: A job's own change check (`Job.change_check`): True, False, or None when it could not answer.
    job_change: Callable[[Job], bool | None] = lambda job: True
    afk: Callable[[], bool | None] = _ALWAYS_TRUE
    battery: Callable[[], bool | None] = _ALWAYS_TRUE
    signed_in: Callable[[], bool | None] = _ALWAYS_TRUE
    daily_tokens_spent: Callable[[], float] = float
    #: Dollars spent today. Defaults to zero-spend for tests that gate on
    #: nothing; `build_gate_ports` wires the real ledger reader.
    cloud_spent_today: Callable[[], float] = float
    dial: Dial = Dial.ASSISTANT
    #: The owner's own daily cap for that dial, when `dream.toml` names one.
    #: None means his level's preset applies.
    daily_usd: float | None = None
    #: Coding sessions at work right now (`coding_sessions`), and how many a gated
    #: job tolerates beside it; None is no limit.
    coding_sessions: Callable[[], int | None] = lambda: 0
    max_coding_sessions: int | None = None
    #: Free memory in GB and the 5-minute load per core (`box_room`), None when unreadable,
    #: and the limits a gated job starts within; None is no limit.
    room: Callable[[], tuple[float, float] | None] = lambda: None
    #: The margin kept free on top of what the job itself last peaked at (`job_memory`).
    min_free_gb: float | None = None
    max_load_per_core: float | None = None
    #: The most memory (GB) a job used in its last runs, 0 for one never measured, and
    #: where a run's peak is recorded.
    job_memory: Callable[[str], float] = lambda job_id: 0.0
    record_memory: Callable[[str, float], None] = lambda job_id, gb: None
    #: Days a due job may be held for room before one notice says so; None, never.
    busy_notice_days: float | None = None
    #: Days a briefing that waited for a model keeps skipping its `change` gate on retries.
    owed_retry_days: float = OWED_RETRY_DAYS
    #: Whether the owner's own calls hold the model a job would use (`owner_holds_model`).
    owner_holds_model: Callable[[], bool | None] = lambda: False


def build_gate_ports(dream_toml_path: Path, *, repos_base: Path = DEFAULT_REPOS_BASE) -> GatePorts:
    """The real `GatePorts` production uses, built from `dream.toml`'s own
    `[operator.gates]` config -- the same config the Dream Operator itself is
    wired to, via `load_gate_adapters` (shared with `dream_tick.py`'s own
    entrypoint so the two callers can never resolve a gate name two ways).

    `GatePorts()`'s bare defaults (every gate `_ALWAYS_TRUE`) are for tests
    that don't care about gating at all -- `main()` must never hand a real
    job manifest to that stand-in, which is what let `dream-tick: ran` print
    while the owner sat at the keyboard.
    """
    adapters = load_gate_adapters(dream_toml_path, repos_base=repos_base)
    # The dial comes off the same file, so a job is gated at the level the box
    # is actually set to. Until 2026-09-17 this was left at `GatePorts`'s
    # default, and every job was budget-gated as Assistant whatever the owner
    # had the dial on.
    return GatePorts(
        change=adapters.change,
        job_change=run_change_check,
        afk=adapters.afk,
        battery=adapters.battery,
        signed_in=adapters.signed_in,
        daily_tokens_spent=read_daily_tokens_spent,
        cloud_spent_today=read_cloud_spent_today,
        dial=adapters.dial,
        daily_usd=caps_for(adapters.dial, read_overrides(dream_toml_path)).per_day_usd,
        coding_sessions=coding_sessions,
        max_coding_sessions=adapters.max_coding_sessions,
        room=box_room,
        min_free_gb=adapters.min_free_gb,
        max_load_per_core=adapters.max_load_per_core,
        busy_notice_days=adapters.busy_notice_days,
        owed_retry_days=adapters.owed_retry_days,
        owner_holds_model=owner_holds_model,
    )


def check_job_gates(
    job: Job,
    ports: GatePorts,
    *,
    last_run: datetime | None = None,
    now: datetime | None = None,
    owed: bool = False,
) -> None:
    """Run the gates `job.gates` names plus the `min_interval` cadence floor,
    reusing `check_gates` and `daily_budget_mode` (BG2) rather than
    reimplementing their contract per job. Raises `TickBlocked` on the first
    gate that says no. Gates apply the same way regardless of `job.trigger` —
    the trigger decides when a job is offered, the gates decide whether it
    runs; a job that declares none runs ungated, by its author's own choice.

    `owed` is a run the job already earned: its last pass spent the change gate's marker
    and then waited for a model (`NoClearedModel`), so the change gate is not asked again.
    """
    wanted = set(job.gates)
    own_change = "change" in wanted and bool(job.change_check)
    # The dial's daily dollar cap, but only for a job that asked to be budget
    # gated: a job declaring no gates runs ungated by its author's choice, and
    # `check_gates` always checks whatever ledger it is handed.
    ledger = (
        CostLedger(ports.daily_usd or budget_for(ports.dial).caps.per_day_usd, ports.cloud_spent_today)
        if wanted & {"soft-budget", "soft_budget"}
        else CostLedger(cap_usd=math.inf, spent=lambda: 0.0)
    )
    # Every gated job, without naming it in the manifest: each coding agent at work
    # holds gigabytes, and a job beside several of them starved the box of RAM.
    # A job that declares no gates runs ungated, by its author's choice.
    if wanted and ports.max_coding_sessions is not None:
        at_work = ports.coding_sessions()
        if at_work is None:
            raise TickBlocked("sessions", "tmux did not answer: not assuming no coding session")
        if at_work > ports.max_coding_sessions:
            raise TickBlocked(
                "sessions", f"{at_work} coding sessions at work, above {ports.max_coding_sessions}"
            )
    try:
        check_gates(
            change_gate=_ALWAYS_TRUE,
            afk_gate=ports.afk if "afk" in wanted else _ALWAYS_TRUE,
            ledger=ledger,
            battery_gate=ports.battery if "battery" in wanted else _ALWAYS_TRUE,
            signed_in_gate=ports.signed_in if wanted & {"signed-in", "signed_in"} else _ALWAYS_TRUE,
        )
    except CostCeilingReached as over:
        # The dollar cap is the same gate the manifest calls `soft-budget`, so
        # it is reported under that name: a caller reads one blocked gate,
        # whichever of the day's two allowances ran out.
        raise TickBlocked("soft-budget", str(over)) from over
    if wanted & {"soft-budget", "soft_budget"}:
        budget = budget_for(ports.dial)
        if daily_budget_mode(ports.daily_tokens_spent(), budget) == "blocked":
            raise TickBlocked("soft-budget", "daily token budget exhausted")
    if job.start is not None:
        local = (now if now is not None else _utcnow()).astimezone()
        if job.window is None:
            if local.strftime("%H:%M") < job.start:
                raise TickBlocked("start", f"before {job.start} local time")
        else:
            hour, minute = map(int, job.start.split(":"))
            # Minutes since the start's last passing, so a window past midnight needs no branch.
            since = (local.hour * 60 + local.minute - hour * 60 - minute) % 1440
            if since >= job.window.total_seconds() // 60:
                raise TickBlocked("start", f"outside {job.start} plus {job.window} local time")
    if job.min_interval is not None and last_run is not None:
        current = now if now is not None else _utcnow()
        elapsed = current - last_run
        if elapsed < job.min_interval:
            raise TickBlocked(
                "min-interval", f"last ran {elapsed} ago, floor is {job.min_interval}"
            )
    # The same for the box as a whole: a job started on a loaded or memory-short box
    # pushes the owner's own work into swap (a Dependabot gate peaked at 5.7 GB, 2026-12-23).
    # It needs room for what it last used plus the margin. Asked after the cadence floor,
    # so `busy` always means a due job held for room, which `_notice_held` counts on.
    # The memory half holds every job, ungated ones too: one that does not fit has no
    # business starting. The load half holds gated jobs only: this box sits near the
    # limit while its owner works, so it would keep a job meant to run on time from running.
    load_limit = ports.max_load_per_core if wanted else None
    if ports.min_free_gb is not None or load_limit is not None:
        room = ports.room()
        if room is None:
            if wanted:
                raise TickBlocked("busy", "memory and load could not be read: not assuming a quiet box")
            room = (math.inf, 0.0)  # an ungated job is not held on a reading that failed
        free_gb, load = room
        need = ports.job_memory(job.id)
        if ports.min_free_gb is not None and free_gb < need + ports.min_free_gb:
            raise TickBlocked("busy", f"{free_gb:.1f} GB of memory free, below {need + ports.min_free_gb:.1f}:"
                              f" {need:.1f} this job last peaked at plus {ports.min_free_gb:g} to spare")
        if load_limit is not None and load > load_limit:
            raise TickBlocked("busy", f"load {load:.2f} per core, above {load_limit:g}")
    # A model job started behind the owner's own calls waits for all of them under his
    # `background_wait` `absolute`: a two-hour scan held two jobs to their kill (2026-12-14).
    if wanted and job.model and ports.owner_holds_model() is True:
        raise TickBlocked("model-box", "your own work holds the model; asked again next pass")
    # Last, not first: the change gate stamps its marker when it answers yes, so
    # asking it ahead of a gate that then says no spends the change on a run that
    # never happens, and the next pass, with the owner finally away, finds
    # nothing new.
    if owed:
        return
    if own_change:
        found = ports.job_change(job)
        if found is None:
            raise TickBlocked("change", "its change check did not answer: not assuming work")
        if not found:
            raise TickBlocked("change", "its change check found nothing to do")
    elif "change" in wanted and not ports.change():
        raise TickBlocked("change", "nothing changed since the last run")


#: A change check is a lookup, not the job: one that takes longer is treated as no answer.
CHANGE_CHECK_TIMEOUT_S = 120


def run_change_check(job: Job) -> bool | None:
    """Run the job's own change check in its repo with its environment: exit 0 is work to
    do, 3 is none, anything else (a crash exits 1, or no answer in time) is None, which the
    gate refuses and the journal shows."""
    try:
        done = subprocess.run(job.check_argv, cwd=job.repo, env={**os.environ, **dict(job.env)}, check=False,
                              capture_output=True, text=True, timeout=CHANGE_CHECK_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as failed:
        print(f"{job.id}: change check did not answer: {failed}", file=sys.stderr)
        return None
    if done.returncode in (0, 3):
        return done.returncode == 0
    print(f"{job.id}: change check exited {done.returncode}: {done.stderr.strip()[-300:]}", file=sys.stderr)
    return None


def run_job(
    job: Job,
    ports: GatePorts,
    *,
    last_run: datetime | None = None,
    now: datetime | None = None,
    on_blocked: Callable[[str], None] | None = None,
    owed: bool = False,
) -> bool:
    """Gate the job, then subprocess its entrypoint. Never imports the job's
    code. Returns whether the entrypoint ran.

    `on_blocked`, if given, is called with the `TickBlocked.gate` name (a
    real gate, or "min-interval" for the cadence floor) on a skip -- the
    caller's way to learn *why* without changing this function's bool
    contract, which a dozen call sites already assert `is True`/`is False`.

    A job the owner switched off (`enabled = false`) is skipped as "disabled"
    before any gate is asked: the change gate stamps its marker when it is
    read, so a disabled job that still ran its gates would eat the change a
    sibling job is waiting for.
    """
    if not job.enabled:
        if on_blocked is not None:
            on_blocked("disabled")
        return False
    if job.folder and not dict(job.env).get(job.folder, os.environ.get(job.folder)):
        if on_blocked is not None:
            on_blocked("folder")
        return False
    try:
        check_job_gates(job, ports, last_run=last_run, now=now, owed=owed)
    except TickBlocked as blocked:
        if on_blocked is not None:
            on_blocked(blocked.gate)
        return False
    _launch(job, ports.owner_holds_model if job.gates else None, on_peak=ports.record_memory)
    return True


def _launch(
    job: Job,
    owner_holds: Callable[[], bool | None] | None = None,
    on_peak: Callable[[str, float], None] | None = None,
) -> None:
    """Subprocess the job's entrypoint and record the run, as `run_job` does once
    its gates say yes and as `--run` does without asking them. A model job cut at its
    timeout while `owner_holds` says the owner holds the model is recorded `waited` and
    raised as `Starved`."""
    started = datetime.now(UTC)
    run_id = f"{job.id}-{started.strftime('%Y%m%dT%H%M%S%f')}"
    row = {"id": run_id, "job": job.id, "at": started.isoformat(), "status": "running"}
    fd, report_name = tempfile.mkstemp(prefix=f"pronis-job-{job.id}-", suffix=".txt")
    os.close(fd)
    report = Path(report_name)
    env = {**os.environ, **dict(job.env), GATED_ENV: job.id, PARENT_ENV: run_id, REPORT_ENV: str(report)}
    if job.model:
        env[MODEL_ENV] = job.model
    if job.kind:
        env[KIND_ENV] = job.kind
    status = "failed"
    argv = job.argv
    peak = [0.0]
    try:
        try:
            child = subprocess.Popen(argv, cwd=job.repo, env=env,  # noqa: S603
                start_new_session=True)
        except OSError as unlaunchable:
            # A job whose repo is not checked out on this box (whisperX on a box that
            # never cloned it) is that job failing: letting the OSError out would drop
            # every job still queued in the pass.
            print(f"{job.id}: cannot launch: {unlaunchable}", file=sys.stderr)
            raise subprocess.CalledProcessError(127, argv) from unlaunchable
        # The pid and argv are what the cockpit's Stop signals, and checks against
        # /proc before it does: a pid alone could have been reused.
        row = {**row, "pid": child.pid, "argv": argv}
        _record_job_run(row)
        try:
            code = _wait_measuring(child, job.timeout.total_seconds(), peak)
        except subprocess.TimeoutExpired:
            _kill_group(child)
            if job.model and owner_holds is not None and owner_holds() is True:
                status = "waited"
                print(f"{job.id}: cut after {job.timeout}, waiting behind your own work on the model",
                      file=sys.stderr)
                raise Starved(124, argv) from None
            print(f"{job.id}: killed after {job.timeout}", file=sys.stderr)
            raise subprocess.CalledProcessError(124, argv) from None
        except BaseException:
            _kill_group(child)
            raise
        if code == NOT_CLEARED_EXIT and job.kind:
            status = "waited"
            print(f"{job.id}: no model cleared for {job.kind} work is reachable; asked again next pass",
                  file=sys.stderr)
            raise NoClearedModel(code, argv)
        if code:
            raise subprocess.CalledProcessError(code, argv)
        status = "done"
        _announce_done(job, report)
    finally:
        seconds = round((datetime.now(UTC) - started).total_seconds(), 1)
        _record_job_run({**row, "status": status, "seconds": seconds})
        if on_peak is not None and peak[0] > 0:
            try:
                on_peak(job.id, peak[0])
            except OSError as err:
                print(f"{job.id}: could not record its memory peak: {err}", file=sys.stderr)
        report.unlink(missing_ok=True)


#: Seconds between two looks at a running job's memory: a run shorter than this is never
#: measured, and needs only the margin.
SAMPLE_EVERY_S = 5.0


def _wait_measuring(child: subprocess.Popen, timeout_s: float, peak: list[float]) -> int:
    """`child.wait(timeout_s)`, keeping in `peak[0]` the most memory its process group held."""
    deadline = time.monotonic() + timeout_s
    while True:
        peak[0] = max(peak[0], group_memory_gb(child.pid))
        left = deadline - time.monotonic()
        step = min(SAMPLE_EVERY_S, max(left, 0.0))
        try:
            return child.wait(timeout=step)
        except subprocess.TimeoutExpired:
            if step >= left:
                raise


def group_memory_gb(pgid: int) -> float:
    """Memory (GB) the processes of group `pgid` hold that the kernel cannot drop: their own and
    shared-memory pages, in RAM or swapped (`Pss_Anon` + `Pss_Shmem` + `SwapPss`, so a page shared
    between them counts once). Mapped files are left out: `MemAvailable` already counts them as
    free to reclaim. A process that started its own session, or work handed to another service
    (systemd-run, docker), is not counted."""
    kib = 0
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            # The group id is the 3rd field after the parenthesised name, which may hold spaces.
            if int((proc / "stat").read_text().rsplit(")", 1)[1].split()[2]) != pgid:
                continue
            for line in (proc / "smaps_rollup").read_text().splitlines():
                if line.startswith(("Pss_Anon:", "Pss_Shmem:", "SwapPss:")):
                    kib += int(line.split()[1])
        except (OSError, IndexError, ValueError):
            continue  # gone between the listing and the read, or not ours to read
    return kib / 1024**2


#: Each job's peak memory over its last runs: `{job: [[iso, gb], ...]}`.
MEMORY_STORE = "jobs_memory.json"
#: A job's need is its largest peak over this many runs, ignoring any older than `MEMORY_KEPT_FOR`:
#: a peak the box never has room for would otherwise hold the job for good, since only a run
#: replaces it.
MEMORY_RUNS_KEPT = 10
MEMORY_KEPT_FOR = timedelta(days=30)


class _Unreadable(ValueError):
    """The memory store exists but is not what `record_memory` writes."""


def _aware(at: datetime) -> datetime:
    """A stored time without a zone is read as UTC, the zone every writer here uses."""
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _memory_runs(store: Path) -> dict[str, list[tuple[datetime, float]]]:
    try:
        text = store.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except ValueError as bad:  # not UTF-8
        raise _Unreadable(f"{store} is unreadable: {bad}") from bad
    try:
        runs = {j: [(_aware(datetime.fromisoformat(at)), float(gb)) for at, gb in r]
                for j, r in json.loads(text).items()}
    except (ValueError, TypeError, AttributeError, ArithmeticError, RecursionError) as bad:
        raise _Unreadable(f"{store} is unreadable: {bad}") from bad
    if not all(math.isfinite(gb) and gb >= 0 for r in runs.values() for _, gb in r):
        raise _Unreadable(f"{store} holds a peak that is not a size")
    return runs


def job_memory(store: Path, job_id: str, now: datetime | None = None) -> float:
    """The most memory (GB) the job used over its last runs; 0 when unknown. An unreadable store
    is said on stderr and read as unknown: the job then waits only for the margin."""
    try:
        runs = _memory_runs(store).get(job_id, [])
    except (OSError, _Unreadable) as err:
        print(f"{job_id}: its memory need is unknown: {err}", file=sys.stderr)
        return 0.0
    oldest = (now or _utcnow()) - MEMORY_KEPT_FOR
    return max((gb for at, gb in runs if at >= oldest), default=0.0)


def record_memory(store: Path, job_id: str, gb: float, now: datetime | None = None) -> None:
    """Add one run's peak. An unreadable store is moved aside to `.bad`, said, and started anew."""
    with open(store.with_name(store.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            runs = _memory_runs(store)
        except _Unreadable as err:
            print(f"{err}; kept aside as {store.name}.<time>.bad, starting anew", file=sys.stderr)
            os.replace(store, store.with_name(f"{store.name}.{_utcnow():%Y%m%dT%H%M%S%f}.bad"))
            runs = {}
        at = (now or _utcnow()).isoformat()
        kept = [[t.isoformat(), g] for t, g in runs.get(job_id, [])]
        payload = {j: [[t.isoformat(), g] for t, g in r] for j, r in runs.items()}
        payload[job_id] = [*kept, [at, round(gb, 3)]][-MEMORY_RUNS_KEPT:]
        _atomic_write(store, payload)


def _kill_group(child: subprocess.Popen) -> None:
    """The child leads its own session, so its group is the job and whatever it
    spawned; killing only the pid would leave grandchildren holding the unit."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGKILL)
    child.wait()


def _announce_done(job: Job, report: Path) -> None:
    """A quiet Activity row for a run that reported work: no toast on the
    avatar, nothing on the desktop when the surface is down. Best effort,
    like the ledger: a notice that cannot land never fails the job."""
    try:
        text = report.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return
    if not text:
        return
    try:
        NOTIFY(f"{job.id} finished", text[:500], "low", quiet=True)
    except Exception as err:  # noqa: BLE001 - any send failure is only a lost row
        print(f"{job.id}: could not announce the finished run: {err}", file=sys.stderr)


def _record_job_run(row: dict) -> None:
    """Best effort, like `coder.record_run`: the ledger is a display, and a state
    directory that cannot be written must never fail the job it describes.
    `JOB_RUNS` is read off the module at call time so the suite's conftest can
    aim it at a temporary file."""
    try:
        JOB_RUNS.parent.mkdir(parents=True, exist_ok=True)
        with JOB_RUNS.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
    except OSError as err:
        print(f"could not record the job run in {JOB_RUNS}: {err}", file=sys.stderr)


def _load_last_run(store_path: Path) -> dict[str, datetime]:
    """A store that cannot be parsed (missing, empty, torn by a write that
    landed mid-way) is read as "no history" rather than raising — the next
    successful write replaces it whole.
    """
    if not store_path.exists():
        return {}
    try:
        raw = json.loads(store_path.read_text())
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return {}
    last_run: dict[str, datetime] = {}
    for job_id, iso in raw.items():
        try:
            last_run[job_id] = datetime.fromisoformat(iso)
        except (TypeError, ValueError):
            continue
    return last_run


def _stamp_last_run(store_path: Path, job_id: str, when: datetime) -> None:
    """Record one job's run now, not at the end of the pass: a kill mid-pass keeps
    the stamps already earned. Read-modify-write under a lock, so a `--run` from
    the cockpit between two jobs of a pass is merged, never overwritten."""
    with open(store_path.with_name(store_path.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        stamped = _load_last_run(store_path)
        stamped[job_id] = when
        _atomic_write(store_path, {j: w.isoformat() for j, w in stamped.items()})


#: A job that failed is asked again after `RETRY_AFTER`, at most `MAX_RETRIES` times before its
#: full `min_interval` applies: a restart or a slow box under one model call left the morning brief
#: failed until the next day (2026-12-12). A success clears the count.
RETRY_AFTER = timedelta(minutes=30)
MAX_RETRIES = 2
RETRIES_STORE = "jobs_retries.json"


def _retries(store_path: Path) -> dict[str, int]:
    try:
        raw = json.loads(store_path.with_name(RETRIES_STORE).read_text())
        return {j: int(n) for j, n in raw.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _count_retry(store_path: Path, job_id: str, failed: bool) -> bool:
    """Record one run's outcome; true while the failed job still has a retry left."""
    with open(store_path.with_name(store_path.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        counts = _retries(store_path)
        used = counts.get(job_id, 0)
        retry = failed and used < MAX_RETRIES
        if retry:
            counts[job_id] = used + 1
        else:
            counts.pop(job_id, None)
        _atomic_write(store_path.with_name(RETRIES_STORE), counts)
        return retry


WAITING_STORE = "jobs_waiting.json"


class _OwedStoreUnreadable(ValueError):
    """`jobs_waiting.json` is there but is not a JSON object: never read as empty, never overwritten."""


def _read_owed(store: Path) -> dict:
    try:
        owed = json.loads(store.read_bytes().decode("utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as err:  # UnicodeDecodeError is a ValueError
        raise _OwedStoreUnreadable(str(err)) from err
    if not isinstance(owed, dict):
        raise _OwedStoreUnreadable("not a JSON object")
    return owed


#: Stores already reported in this process: a pass says an unreadable file once, not at every touch.
_OWED_REPORTED: set[Path] = set()


def _say_unreadable(store: Path, err: Exception) -> None:
    if store not in _OWED_REPORTED:
        _OWED_REPORTED.add(store)
        print(f"{store.name} is unreadable and left as it is ({err}): waiting briefings cannot be "
              "retried until it is fixed or removed", file=sys.stderr)


def _load_owed(store_path: Path) -> set[str]:
    """Jobs whose last run waited for a model: `{job: {"since": iso}}` beside the last-run store.
    An unreadable file is logged and announced once (a marker beside it), left untouched, and reads as
    nothing owed: the briefings then wait for the next change instead of retrying."""
    store = store_path.with_name(WAITING_STORE)
    noticed = store.with_name(WAITING_STORE + ".noticed")
    try:
        owed = _read_owed(store)
    except _OwedStoreUnreadable as err:
        _say_unreadable(store, err)
        if not noticed.exists():
            try:
                NOTIFY(f"{store.name} is unreadable",
                       "Briefings that wait for a model cannot be retried until you fix or remove it. "
                       "It was left untouched.", "normal")
                noticed.touch()
            except Exception as failed:  # noqa: BLE001 - a lost notice must not stop the tick
                print(f"could not announce {store.name}: {failed}", file=sys.stderr)
        return set()
    noticed.unlink(missing_ok=True)
    _OWED_REPORTED.discard(store)
    return set(owed)


def _update_owed(store_path: Path, change: Callable[[dict], bool]) -> None:
    """Read-modify-write under a lock (Run now and a timer pass both write). `change` edits the dict
    and says whether it did. An unreadable file is never overwritten. Best effort otherwise: a lost
    record costs the briefing one wait for the next change."""
    store = store_path.with_name(WAITING_STORE)
    try:
        with open(store.with_name(store.name + ".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            current = _read_owed(store)
            if change(current):
                _atomic_write(store, current)
    except _OwedStoreUnreadable as err:
        _say_unreadable(store, err)
    except OSError as err:
        print(f"could not record which jobs wait for a model: {err}", file=sys.stderr)


def _set_owed(store_path: Path, job_id: str, owed: bool, since: datetime | None = None) -> None:
    """Record that a job waited for a model (its change was spent on that pass) or that it no longer
    does. Each wait restamps the entry, which also clears a `failing_since` (`_owed_failed`): the cap
    in `_prune_owed` counts only plain failures since the last wait, as waiting costs no model call."""
    def change(current: dict) -> bool:
        if owed:
            entry = {"since": (since or _utcnow()).isoformat()}
            if current.get(job_id) == entry:
                return False
            current[job_id] = entry
            return True
        if job_id not in current:
            return False
        current.pop(job_id)
        return True
    _update_owed(store_path, change)


def _owed_failed(store_path: Path, job_id: str, now: datetime) -> None:
    """A plain failure of an owed job: the first one since its last wait starts the cap's clock."""
    def change(current: dict) -> bool:
        entry = current.get(job_id)
        if not isinstance(entry, dict) or entry.get("failing_since") is not None:
            return False
        entry["failing_since"] = now.isoformat()
        return True
    _update_owed(store_path, change)


def _prune_owed(store_path: Path, keep: set[str], now: datetime, max_days: float) -> None:
    """Drop jobs that left the manifest or were switched off, and debts whose plain failures began more than
    `max_days` ago (`failing_since`; a job only waiting or held by other gates never ages): a job
    that keeps failing would otherwise rerun every `min_interval` for ever, paying a model call each
    time, with its change gate skipped. Past the cap the change gate applies again."""
    def stale(job_id: str, entry: object) -> bool:
        try:
            datetime.fromisoformat(entry["since"])  # type: ignore[index]
            failing = entry.get("failing_since")  # type: ignore[union-attr]
            return failing is not None and now - datetime.fromisoformat(failing) > timedelta(days=max_days)
        except (TypeError, KeyError, ValueError):
            print(f"{job_id}: its waiting entry has no usable `since` or `failing_since`; dropped", file=sys.stderr)
            return True

    def change(current: dict) -> bool:
        gone = [job_id for job_id, entry in current.items() if job_id not in keep or stale(job_id, entry)]
        for job_id in gone:
            del current[job_id]
        return bool(gone)
    _update_owed(store_path, change)


def _atomic_write(path: Path, payload: dict) -> None:
    """Unique temp file in the same directory, then rename: a write torn by a
    kill never leaves the store half-written, and two writers never share a temp."""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as tmp:
            tmp.write(json.dumps(payload, indent=2, sort_keys=True))
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


#: What the last pass did with every job. Unlike
#: `jobs_last_run.json` (written only for jobs with a `min_interval`), this is
#: written every pass, so the cockpit can say why a job did not run.
STATUS_STORE = "jobs_status.json"


def _write_status(store_path: Path, statuses: dict[str, str], now: datetime) -> None:
    """`{job: {"status", "at", "ran_at"}}`; `ran_at` carries over from the
    previous file until the job runs again, so a job skipped for a week still
    says when it last actually ran."""
    try:
        previous = json.loads(store_path.read_text())
    except (OSError, ValueError):
        previous = {}
    if not isinstance(previous, dict):
        previous = {}
    stamp = now.isoformat()
    payload = {}
    for job_id, status in statuses.items():
        before = previous.get(job_id)
        ran_at = before.get("ran_at") if isinstance(before, dict) else None
        payload[job_id] = {
            "status": status,
            "at": stamp,
            "ran_at": stamp if status == "ran" else ran_at,
        }
    _atomic_write(store_path, payload)


FAILING_STORE = "jobs_failing.json"


def _unit_result(service: str) -> str | None:
    """systemd's verdict on a timer job's last finished run (`success`, `exit-code`, ...); None while
    it runs, when its verdict is not in yet, or when systemd cannot be asked."""
    try:
        shown = subprocess.run(["systemctl", "--user", "show", "-p", "ActiveState", "-p", "Result", service],
                               capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    props = dict(line.split("=", 1) for line in shown.splitlines() if "=" in line)
    if props.get("ActiveState") in (None, "activating", "deactivating"):
        return None
    return props.get("Result") or None


UNIT_RESULT = _unit_result


def _notice_failing(manifest: Path, statuses: dict[str, str], now: datetime,
                    reasons: dict[str, str] | None = None) -> None:
    """One notice when a job starts failing, none while it keeps failing, and the next only after a run
    that worked (a failure that turns into a refusal named in `reasons` is a second notice, once):
    pod-meetings failed every two minutes for 22 hours with nobody told (2026-12-12), its panel
    row the only place it showed. Covers the runner's jobs and the jobs on their own timers,
    whose last run systemd judges. Best effort, like the ledger: it never fails the tick."""
    failing = {job_id for job_id, status in statuses.items() if status == "FAILED"}
    # A skipped turn ran nothing, so it says nothing about whether the job works.
    judged = {job_id for job_id, status in statuses.items() if not status.startswith("skipped")}
    store = job_files.state(manifest) / FAILING_STORE
    try:
        for job_id, entry in load_jobs_table(manifest).items():
            timer = entry.get("timer")
            if not (isinstance(timer, str) and timer.endswith(".timer")):
                continue
            if job_id == "observe" and entry.get("observer_status") == observe_timer.DISABLED:
                # Neither a stale runner row nor the unit's previous failure is a new failure.
                failing.discard(job_id)
                judged.add(job_id)
                continue
            result = UNIT_RESULT(timer.removesuffix(".timer") + ".service")
            if result is None:
                continue  # running or unknown: what was known stands
            judged.add(job_id)
            if result != "success":
                failing.add(job_id)
        try:
            before = json.loads(store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            before = {}
        if not isinstance(before, dict):
            before = {}
        # "<job>#reason" says a failing job's cause was announced: a plain failure that turns into a
        # refusal the owner must act on is news, so it is told again.
        refused = {job_id for job_id in (reasons or {}) if job_id in failing}
        after = {}
        for key, since in before.items():
            job_id, _, reason = key.partition("#")
            # The reason mark follows the job: a skipped turn keeps it, only a judged run that is no
            # longer refused drops it, so a retry between two refusals is not told again.
            if (job_id in refused or job_id not in judged) if reason else (job_id in failing or job_id not in judged):
                after[key] = since
        for job_id in refused:
            after[f"{job_id}#reason"] = before.get(f"{job_id}#reason", now.isoformat())
        told = (failing - set(before)) | {job_id for job_id in refused if f"{job_id}#reason" not in before}
        for job_id in sorted(told):
            after.setdefault(job_id, now.isoformat())
            try:
                NOTIFY(f"{job_id} is failing", (reasons or {}).get(job_id) or "Its last run failed; the Background"
                       " panel shows its row. You are told once, and again only if it fails after a run that worked.",
                       "normal")
            except Exception as err:  # noqa: BLE001 - a lost notice must not stop the tick
                print(f"{job_id}: could not announce the failure: {err}", file=sys.stderr)
        if after != before:
            _atomic_write(store, after)
    except (OSError, ValueError) as err:
        print(f"could not check for failing jobs: {err}", file=sys.stderr)


HELD_STORE = "jobs_held.json"
#: Holds that end a held job's clock: it is not due, or not meant to run.
CLOCK_STOPS = ("min-interval", "disabled", "folder", "change")


def _waits_for_model(status: str) -> bool:
    return status.startswith("skipped (waiting for a model cleared for ")


def _notice_held(manifest: Path, statuses: dict[str, str], now: datetime, after_days: float | None) -> None:
    """One notice once a job has been due `after_days` without running and is held for room now, so a
    job the box never has room for does not stop unseen. The clock starts at its first `busy` hold,
    keeps going through other holds while it stays due (away, sessions), and restarts once it runs,
    fails, is not due (`min-interval`, which also follows a Run now) or is switched off. Best effort."""
    store = job_files.state(manifest) / HELD_STORE
    try:
        try:
            before = json.loads(store.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            before = {}
        held: dict[str, dict] = {}
        for job_id, entry in (before.items() if isinstance(before, dict) else ()):
            try:
                if job_id in statuses:  # a job gone from the manifest is dropped
                    held[job_id] = {"since": _aware(datetime.fromisoformat(entry["since"])).isoformat(),
                                    "told": bool(entry.get("told"))}
            except (KeyError, TypeError, ValueError):
                continue  # a malformed entry is dropped, never left to stop the others
        for job_id, status in statuses.items():
            if status in ("ran", "FAILED") or status in {f"skipped ({g})" for g in CLOCK_STOPS}:
                held.pop(job_id, None)
            elif (status == "skipped (busy)" or _waits_for_model(status)) and job_id not in held:
                held[job_id] = {"since": now.isoformat(), "told": False}
        for job_id, entry in held.items():
            status = statuses.get(job_id, "")
            if after_days is None or entry["told"] or not (status == "skipped (busy)" or _waits_for_model(status)):
                continue
            since = _aware(datetime.fromisoformat(entry["since"]))
            if now - since >= timedelta(days=after_days):
                entry["told"] = True
                try:
                    if _waits_for_model(status):
                        NOTIFY(f"{job_id} is waiting for a model",
                               f"It has been due since {since.astimezone():%a %d %b %H:%M} without running: "
                               f"{status.removeprefix('skipped (').removesuffix(')')}, and none is reachable now "
                               "(an inference box that is away or asleep). It runs on its own once one is back; "
                               "it never falls back to a smaller model.", "normal")
                        continue
                    NOTIFY(f"{job_id} is waiting for room",
                           f"It has been due since {since.astimezone():%a %d %b %H:%M} without running, and right now"
                           " the machine has too little free memory for it (or, for a job that names a gate, too"
                           " much load). Closing big apps for a while lets it run; the Background panel shows its"
                           " row.", "normal")
                except Exception as err:  # noqa: BLE001 - a lost notice must not stop the tick
                    print(f"{job_id}: could not announce the hold: {err}", file=sys.stderr)
        if held != before:
            _atomic_write(store, held)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        print(f"could not check for held jobs: {err}", file=sys.stderr)


def _clear_held(manifest: Path, job_id: str) -> None:
    """A Run now is a run: the job's held clock restarts. Best effort, like the notice."""
    store = job_files.state(manifest) / HELD_STORE
    try:
        held = json.loads(store.read_text(encoding="utf-8"))
        if isinstance(held, dict) and held.pop(job_id, None) is not None:
            _atomic_write(store, held)
    except (OSError, ValueError, RecursionError):
        pass  # no clock, or one _notice_held drops itself


class JobRunError(Exception):
    """One or more jobs exited non-zero. Raised only after every job has been
    offered a turn and the last-run store is written, so a broken job neither
    starves its siblings nor loses their cadence floor -- and still reaches
    `main` as a failure so systemd sees a non-zero exit."""

    def __init__(
        self,
        results: dict[str, bool],
        failures: dict[str, subprocess.CalledProcessError],
    ) -> None:
        self.results = results
        self.failures = failures
        super().__init__("job(s) failed: " + ", ".join(sorted(failures)))


def run_all(
    jobs: list[Job],
    ports: GatePorts,
    *,
    store_path: Path | None = None,
    clock: Callable[[], datetime] = _utcnow,
    skip_reasons: dict[str, str] | None = None,
) -> dict[str, bool]:
    """Run every job, enforcing each one's `min_interval` against a last-run
    store persisted at `store_path` (skipped entirely when not given, e.g. in
    tests that don't exercise cadence). A job whose entrypoint exits non-zero
    is recorded and skipped over -- it must not stop the jobs after it from
    running or keep their timestamps out of the store -- and is raised as a
    `JobRunError` once the whole pass is done and persisted.

    `skip_reasons`, if given, is filled in place with `job.id -> gate name`
    for every job that did not run because a gate refused it -- the caller's
    way to report why, without changing this function's `dict[str, bool]`
    return, which existing callers compare with `==` against plain bools.
    """
    last_run = _load_last_run(store_path) if store_path is not None else {}
    owed: set[str] = set()
    # The pass's first reading of the clock is the first job's `now` too: no extra call.
    first_now = clock() if store_path is not None and jobs else None
    if store_path is not None:
        _prune_owed(store_path, {job.id for job in jobs if job.enabled}, first_now or clock(), ports.owed_retry_days)
        owed = _load_owed(store_path)
    results: dict[str, bool] = {}
    failures: dict[str, subprocess.CalledProcessError] = {}
    for job in jobs:
        now, first_now = first_now or clock(), None
        on_blocked = (
            (lambda gate, job_id=job.id: skip_reasons.__setitem__(job_id, gate))
            if skip_reasons is not None
            else None
        )
        try:
            ran = run_job(job, ports, last_run=last_run.get(job.id), now=now, on_blocked=on_blocked,
                          owed=job.id in owed)
        except Starved as waited:
            # Unstamped: the next pass asks again, and its gate holds it while he still works.
            results[job.id] = False
            if skip_reasons is not None:
                skip_reasons[job.id] = (
                    waiting_for_model(job.kind) if isinstance(waited, NoClearedModel) else "model-box")
            if isinstance(waited, NoClearedModel) and store_path is not None:
                _set_owed(store_path, job.id, True, now)  # stamped on the pass's clock, as the cap reads it
            continue
        except subprocess.CalledProcessError as failed:
            # A plain failure keeps the debt: the change it waited on is spent, so the retry would meet
            # "nothing changed". Only a refusal that waiting cannot cure settles it.
            if store_path is not None and failed.returncode == NOT_CLEARED_NAMED_EXIT:
                _set_owed(store_path, job.id, False)
            elif store_path is not None and job.id in owed:
                _owed_failed(store_path, job.id, now)
            results[job.id] = False
            failures[job.id] = failed
            # A failed run is a run: unstamped, a broken paid job would pay every tick.
            if job.min_interval is not None and store_path is not None:
                # Stamped back so the retry falls RETRY_AFTER from now, not a whole interval.
                retry = _count_retry(store_path, job.id, True) and job.min_interval > RETRY_AFTER
                _stamp_last_run(
                    store_path, job.id, now - (job.min_interval - RETRY_AFTER) if retry else now)
            continue
        results[job.id] = ran
        if ran and store_path is not None:
            _set_owed(store_path, job.id, False)
        if ran and job.min_interval is not None and store_path is not None:
            _count_retry(store_path, job.id, False)
            _stamp_last_run(store_path, job.id, now)
    if failures:
        raise JobRunError(results, failures)
    return results


def run_now(manifest: Path, job_id: str) -> int:
    """The owner asked for this job by name: no gates, and the run counts toward
    its `min_interval` floor so the next scheduled pass does not repeat it at once.
    The pass's status store is left alone: it describes the runner's own looks."""
    if job_id == "observe" and observe_timer.owns():
        # Surface dispatches runner.py --run. Join systemd's start job, never spawn a second writer.
        try:
            if not observe_timer.stock(manifest):
                print("observe: disabled or customized; not starting the service", file=sys.stderr)
                return 2
            return subprocess.run(["systemctl", "--user", "start", observe_timer.SERVICE]).returncode
        except (OSError, ValueError, JobManifestError) as exc:
            print(f"observe: {exc}", file=sys.stderr)
            return 1
    try:
        job = next((j for j in load_jobs(manifest) if j.id == job_id), None)
    except JobManifestError as bad_manifest:
        print(f"runner could not start: {bad_manifest}", file=sys.stderr)
        return 2
    if job is None:
        print(f"no job {job_id!r} in {manifest.name}", file=sys.stderr)
        return 2
    store_path = job_files.state(manifest) / "jobs_last_run.json"
    memory = store_path.with_name(MEMORY_STORE)
    waiting = False
    try:
        _launch(job, on_peak=lambda job_id, gb: record_memory(memory, job_id, gb))
    except NoClearedModel:
        waiting = True  # it did nothing: the scheduled pass still owes its run
        print(f"{job_id}: {waiting_for_model(job.kind)}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as failed:
        if failed.returncode == NOT_CLEARED_NAMED_EXIT:
            _set_owed(store_path, job.id, False)
        print(f"{job_id}: FAILED", file=sys.stderr)
        return 1
    else:
        _set_owed(store_path, job.id, False)  # it ran: the scheduled pass owes nothing more
    finally:
        if not waiting:
            if job.min_interval is not None:
                _stamp_last_run(store_path, job.id, _utcnow())
            _clear_held(manifest, job.id)  # failed or not, it ran
    print(f"{job_id}: ran")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BG3 job runner")
    parser.add_argument(
        "--manifest", type=Path, default=Path(__file__).with_name("jobs.toml")
    )
    parser.add_argument(
        "--dream-toml", type=Path, default=None,
        help="defaults to dream.toml beside --manifest",
    )
    parser.add_argument(
        "--run", metavar="JOB", default=None,
        help="run this one job now, skipping its gates, `enabled` and cadence floor "
        "(the cockpit's Run now); the run is recorded like a scheduled one",
    )
    args = parser.parse_args(argv)
    if args.run is None:
        for line in job_files.move(args.manifest):
            print(line)
            if line.startswith(job_files.CHECK):
                with contextlib.suppress(Exception):  # a lost notice must not stop the pass
                    NOTIFY("Background job settings", line, "normal")
    with job_files.in_use(args.manifest, required=False):
        return _run(args)


def _run(args: argparse.Namespace) -> int:
    try:
        for line in job_renames.carry_over(job_files.settings(args.manifest)):
            print(line)
    except (OSError, ValueError) as not_moved:  # ValueError: also a file that is not TOML or UTF-8
        print(f"runner could not start: {not_moved}", file=sys.stderr)
        return 2
    if args.run is not None:
        return run_now(args.manifest, args.run)
    dream_toml = args.dream_toml or args.manifest.with_name("dream.toml")
    try:
        jobs = load_jobs(args.manifest)
        ports = build_gate_ports(dream_toml)
    except JobManifestError as bad_manifest:
        print(f"runner could not start: {bad_manifest}", file=sys.stderr)
        return 2
    except GateConfigError as bad_gates:
        print(f"runner could not start: {bad_gates}", file=sys.stderr)
        return 2
    store_path = job_files.state(args.manifest) / "jobs_last_run.json"
    memory = store_path.with_name(MEMORY_STORE)
    ports.job_memory = lambda job_id: job_memory(memory, job_id)
    ports.record_memory = lambda job_id, gb: record_memory(memory, job_id, gb)
    skip_reasons: dict[str, str] = {}
    failures: dict[str, subprocess.CalledProcessError] = {}
    try:
        results = run_all(jobs, ports, store_path=store_path, skip_reasons=skip_reasons)
    except JobRunError as failed_run:
        results, failures = failed_run.results, failed_run.failures
    statuses = {
        job_id: "FAILED" if job_id in failures
        else "ran" if ran
        else f"skipped ({skip_reasons.get(job_id, '?')})"
        for job_id, ran in results.items()
    }
    _write_status(store_path.with_name(STATUS_STORE), statuses, _utcnow())
    refused = {job.id: f"{job.model or 'The model this job names'} is not cleared for {job.kind} work: pick "
                       "another model in the Background panel for this job, or clear it in the clearance "
                       "panel. It cannot run until then."
               for job in jobs if job.id in failures and failures[job.id].returncode == NOT_CLEARED_NAMED_EXIT
               and job.kind}
    _notice_failing(args.manifest, statuses, _utcnow(), refused)
    _notice_held(args.manifest, statuses, _utcnow(), ports.busy_notice_days)
    for job_id, status in statuses.items():
        print(f"{job_id}: {status}")
    if failures:
        # Still 0: the runner did its work and `_notice_failing` told of the job. A failed unit
        # would say "pronis-scheduler is down" about the same fault.
        print(f"{len(failures)} of {len(results)} job(s) failed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DEFAULT_REPOS_BASE",
    "KNOWN_TRIGGERS",
    "NOT_CLEARED_EXIT",
    "NOT_CLEARED_NAMED_EXIT",
    "GatePorts",
    "Job",
    "JobManifestError",
    "JobRunError",
    "NoClearedModel",
    "check_job_gates",
    "load_jobs",
    "main",
    "parse_duration",
    "read_cloud_spent_today",
    "read_daily_tokens_spent",
    "run_all",
    "run_job",
]
