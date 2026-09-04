"""BG3: manifest parsing and the gate-then-subprocess contract, against fakes.

No real repo, venv or hai-senses adapter is touched — everything is a
tmp_path job pointed at a throwaway entrypoint script.
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pytest

from runner import (
    GatePorts,
    Job,
    JobManifestError,
    check_job_gates,
    load_jobs,
    run_job,
)
from trust import Dial


def _write_manifest(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "jobs.toml"
    path.write_text(textwrap.dedent(body))
    return path


def test_manifest_parses(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.dream-tick]
        repo = "hai-os"
        entrypoint = "background/dream_tick.py"
        trigger = "idle"
        gates = ["afk", "change", "soft-budget"]
        """,
    )
    jobs = load_jobs(manifest, repos_base=tmp_path)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.id == "dream-tick"
    assert job.repo == tmp_path / "hai-os"
    assert job.entrypoint == "background/dream_tick.py"
    assert job.trigger == "idle"
    assert job.gates == ("afk", "change", "soft-budget")


def test_manifest_resolves_absolute_repo_paths_as_is(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        f"""
        [jobs.solo]
        repo = "{tmp_path.as_posix()}/elsewhere"
        entrypoint = "run.py"
        trigger = "event"
        """,
    )
    jobs = load_jobs(manifest, repos_base=tmp_path / "unused-base")
    assert jobs[0].repo == tmp_path / "elsewhere"
    assert jobs[0].gates == ()


def test_unknown_trigger_is_rejected(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.bad]
        repo = "hai-os"
        entrypoint = "run.py"
        trigger = "whenever"
        """,
    )
    with pytest.raises(JobManifestError, match="unknown trigger"):
        load_jobs(manifest, repos_base=tmp_path)


def test_missing_field_is_rejected(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.bad]
        repo = "hai-os"
        trigger = "idle"
        """,
    )
    with pytest.raises(JobManifestError, match="missing"):
        load_jobs(manifest, repos_base=tmp_path)


def _entrypoint_job(tmp_path: Path, *, trigger: str, gates: tuple[str, ...]) -> tuple[Job, Path]:
    repo = tmp_path / "repo"
    repo.mkdir()
    marker = repo / "marker.txt"
    script = repo / "entry.py"
    script.write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')\n"
    )
    job = Job(id="fake", repo=repo, entrypoint="entry.py", trigger=trigger, gates=gates)
    return job, marker


def test_gate_fail_skips_the_subprocess_call(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("afk",))
    ports = GatePorts(afk=lambda: False)
    ran = run_job(job, ports)
    assert ran is False
    assert not marker.exists()


def test_unknown_afk_state_blocks_rather_than_guesses_yes(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("afk",))
    ports = GatePorts(afk=lambda: None)
    ran = run_job(job, ports)
    assert ran is False
    assert not marker.exists()


def test_gate_pass_invokes_the_entrypoint(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("afk", "change"))
    ports = GatePorts(afk=lambda: True, change=lambda: True)
    ran = run_job(job, ports)
    assert ran is True
    assert marker.read_text() == "ran"


def test_non_idle_trigger_runs_without_gating(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="event", gates=("afk",))
    ports = GatePorts(afk=lambda: False)  # would block an idle job
    ran = run_job(job, ports)
    assert ran is True
    assert marker.read_text() == "ran"


def test_soft_budget_gate_blocks_once_the_daily_ceiling_is_spent(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("soft-budget",))
    ports = GatePorts(daily_tokens_spent=lambda: 10**9, dial=Dial.OBSERVER)
    ran = run_job(job, ports)
    assert ran is False
    assert not marker.exists()


def test_check_job_gates_only_evaluates_requested_gates():
    job = Job(id="x", repo=Path("."), entrypoint="e.py", trigger="idle", gates=("change",))
    ports = GatePorts(afk=lambda: False, battery=lambda: False, signed_in=lambda: False)
    # None of the un-requested gates fire, so this must not raise.
    check_job_gates(job, ports)


def test_falls_back_to_the_running_interpreter_when_no_venv_exists(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="event", gates=())
    assert not job.venv_python.exists()
    ran = run_job(job, GatePorts())
    assert ran is True
    assert sys.executable  # sanity: interpreter used to run this test exists
    assert marker.exists()
