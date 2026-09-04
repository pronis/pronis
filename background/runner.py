"""BG3: the job manifest and its runner — the general piece BG1/BG2 lacked.

BG1 (dream-tick, registered inline in `dream.toml`) is one hardcoded job;
BG2 (`dream_tick.check_gates`, `trust.daily_budget_mode`) is the gate
substrate it calls. Nothing let a second job — one whose entrypoint needs
real dependencies (hai-voice V2's onnx-asr) that `background/`'s
stdlib-only environment can never hold even in principle — reuse that
substrate without copying its gate-calls inline.

`jobs.toml` names jobs: id, owning repo, entrypoint (relative to that
repo), trigger, and which BG2 gates it needs. `run_job` here checks those
gates once per idle job and, on a pass, subprocess-invokes the entrypoint
inside the job's own repo and venv — it never imports the job's code, so
the job's real dependencies never touch this environment.

stdlib only (RULES.md keeps hai-os python on stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dream_tick import CostLedger, TickBlocked, check_gates
from trust import Dial, budget_for, daily_budget_mode

#: A manifest entry naming anything else fails to load, loud, rather than
#: silently never firing.
KNOWN_TRIGGERS = frozenset({"idle", "cron", "event"})

DEFAULT_REPOS_BASE = Path("~/Documents/GitHub").expanduser()


class JobManifestError(Exception):
    """`jobs.toml` named something `runner.py` does not know how to run."""


@dataclass(frozen=True)
class Job:
    id: str
    repo: Path
    entrypoint: str
    trigger: str
    gates: tuple[str, ...] = ()

    @property
    def script(self) -> Path:
        return self.repo / self.entrypoint

    @property
    def venv_python(self) -> Path:
        return self.repo / ".venv" / "bin" / "python"


def load_jobs(path: Path, *, repos_base: Path = DEFAULT_REPOS_BASE) -> list[Job]:
    """Parse `jobs.toml` into `Job`s. A bad trigger is rejected at load time."""
    raw = tomllib.loads(path.read_text())
    jobs = []
    for job_id, entry in raw.get("jobs", {}).items():
        try:
            trigger = entry["trigger"]
            if trigger not in KNOWN_TRIGGERS:
                raise JobManifestError(
                    f"{job_id}: unknown trigger {trigger!r}, "
                    f"expected one of {sorted(KNOWN_TRIGGERS)}"
                )
            repo_field = entry["repo"]
            repo = Path(repo_field).expanduser()
            if not repo.is_absolute():
                repo = repos_base / repo_field
            jobs.append(
                Job(
                    id=job_id,
                    repo=repo,
                    entrypoint=entry["entrypoint"],
                    trigger=trigger,
                    gates=tuple(entry.get("gates", ())),
                )
            )
        except KeyError as missing:
            raise JobManifestError(f"{job_id}: missing {missing.args[0]!r}") from missing
    return jobs


_ALWAYS_TRUE: Callable[[], bool] = lambda: True  # noqa: E731


@dataclass
class GatePorts:
    """BG2's gates as callables — the same `bool | None` contract `DreamPorts`
    uses: a gate that cannot answer is not a gate that said yes. Every field
    defaults to an always-pass stand-in so a job that names none of a given
    gate never needs that port supplied.
    """

    change: Callable[[], bool] = _ALWAYS_TRUE
    afk: Callable[[], bool | None] = _ALWAYS_TRUE
    battery: Callable[[], bool | None] = _ALWAYS_TRUE
    signed_in: Callable[[], bool | None] = _ALWAYS_TRUE
    daily_tokens_spent: Callable[[], float] = float
    dial: Dial = Dial.ASSISTANT


def check_job_gates(job: Job, ports: GatePorts) -> None:
    """Run only the gates `job.gates` names, reusing `check_gates` and
    `daily_budget_mode` (BG2) rather than reimplementing their contract
    per job. Raises `TickBlocked` on the first gate that says no.
    """
    wanted = set(job.gates)
    ledger = CostLedger(ceiling_usd=1.0, spent=lambda: 0.0)
    check_gates(
        change_gate=ports.change if "change" in wanted else _ALWAYS_TRUE,
        afk_gate=ports.afk if "afk" in wanted else _ALWAYS_TRUE,
        ledger=ledger,
        battery_gate=ports.battery if "battery" in wanted else _ALWAYS_TRUE,
        signed_in_gate=ports.signed_in if wanted & {"signed-in", "signed_in"} else _ALWAYS_TRUE,
    )
    if wanted & {"soft-budget", "soft_budget"}:
        budget = budget_for(ports.dial)
        if daily_budget_mode(ports.daily_tokens_spent(), budget) == "blocked":
            raise TickBlocked("soft-budget", "daily token budget exhausted")


def run_job(job: Job, ports: GatePorts) -> bool:
    """Gate an idle job, then subprocess its entrypoint. Never imports the
    job's code. Returns whether the entrypoint ran.
    """
    if job.trigger == "idle":
        try:
            check_job_gates(job, ports)
        except TickBlocked:
            return False
    python = job.venv_python if job.venv_python.exists() else Path(sys.executable)
    subprocess.run([str(python), str(job.script)], check=True, cwd=job.repo)  # noqa: S603
    return True


def run_all(jobs: list[Job], ports: GatePorts) -> dict[str, bool]:
    return {job.id: run_job(job, ports) for job in jobs}


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="BG3 job runner")
    parser.add_argument(
        "--manifest", type=Path, default=Path(__file__).with_name("jobs.toml")
    )
    args = parser.parse_args(argv)
    jobs = load_jobs(args.manifest)
    for job_id, ran in run_all(jobs, GatePorts()).items():
        print(f"{job_id}: {'ran' if ran else 'skipped'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DEFAULT_REPOS_BASE",
    "KNOWN_TRIGGERS",
    "GatePorts",
    "Job",
    "JobManifestError",
    "check_job_gates",
    "load_jobs",
    "main",
    "run_all",
    "run_job",
]
