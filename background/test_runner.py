"""BG3: manifest parsing and the gate-then-subprocess contract, against fakes.

No real repo, venv or senses adapter is touched — everything is a
tmp_path job pointed at a throwaway entrypoint script.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import time
import tomllib
import tempfile
import sys
import textwrap
import urllib.error
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import runner
from dream_tick import GateConfigError, TickBlocked
from runner import (
    GATED_ENV,
    GatePorts,
    Job,
    JobManifestError,
    JobRunError,
    box_room,
    build_gate_ports,
    check_job_gates,
    coding_sessions,
    load_jobs,
    main,
    parse_duration,
    read_daily_tokens_spent,
    run_all,
    run_job,
)
from trust import Dial, budget_for


def _write_manifest(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "jobs.toml"
    path.write_text(textwrap.dedent(body))
    return path


@pytest.fixture
def isolated_meeting_inbox_job(tmp_path, monkeypatch) -> Job:
    """The shipped manifest under a fresh HOME with no local overlay."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("MEETINGS_INBOX", raising=False)
    manifest = tmp_path / "jobs.toml"
    manifest.write_text(Path(__file__).with_name("jobs.toml").read_text())
    return {job.id: job for job in load_jobs(manifest)}["meeting-inbox"]


def test_the_local_overlay_wins_key_by_key_and_an_orphan_job_is_ignored(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.a]
        repo = "pronis"
        entrypoint = "a.py"
        trigger = "idle"
        gates = ["afk"]
        [jobs.b]
        repo = "pronis"
        entrypoint = "b.py"
        trigger = "idle"
        """,
    )
    (tmp_path / "jobs.local.toml").write_text(
        '[jobs.a]\nenabled = false\npriority = 3\n[jobs.gone]\nenabled = false\n')
    jobs = {j.id: j for j in load_jobs(manifest, repos_base=tmp_path)}
    assert set(jobs) == {"a", "b"}, "an overlay-only job has no repo or entrypoint to run"
    assert jobs["a"].enabled is False and jobs["a"].priority == 3
    assert jobs["a"].gates == ("afk",) and jobs["a"].entrypoint == "a.py"
    assert jobs["b"].enabled is True


def test_manifest_parses(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.dream-tick]
        repo = "pronis"
        entrypoint = "background/dream_tick.py"
        trigger = "idle"
        gates = ["afk", "change", "soft-budget"]
        """,
    )
    jobs = load_jobs(manifest, repos_base=tmp_path)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.id == "dream-tick"
    assert job.repo == tmp_path / "pronis"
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


def test_a_repo_named_through_the_root_link_is_the_checkout(tmp_path):
    """jobs.toml names `~/.local/share/pronis/root`; a job keyed by the link would be a
    second project beside the checkout it points at."""
    (tmp_path / "pronis").mkdir()
    (tmp_path / "root").symlink_to(tmp_path / "pronis")
    manifest = _write_manifest(
        tmp_path,
        f"""
        [jobs.solo]
        repo = "{tmp_path.as_posix()}/root"
        entrypoint = "run.py"
        trigger = "event"
        """,
    )
    assert load_jobs(manifest, repos_base=tmp_path)[0].repo == tmp_path / "pronis"


def test_unknown_trigger_is_rejected(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.bad]
        repo = "pronis"
        entrypoint = "run.py"
        trigger = "whenever"
        """,
    )
    with pytest.raises(JobManifestError, match="unknown trigger"):
        load_jobs(manifest, repos_base=tmp_path)


def test_cron_trigger_is_rejected_with_a_migration_hint(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.bad]
        repo = "pronis"
        entrypoint = "run.py"
        trigger = "cron"
        """,
    )
    with pytest.raises(JobManifestError, match="cron") as excinfo:
        load_jobs(manifest, repos_base=tmp_path)
    assert "idle" in str(excinfo.value)
    assert "min_interval" in str(excinfo.value)


def test_jobs_load_highest_priority_first_and_ties_keep_file_order(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.first-in-file]
        repo = "pronis"
        entrypoint = "a.py"
        trigger = "idle"

        [jobs.urgent]
        repo = "pronis"
        entrypoint = "b.py"
        trigger = "idle"
        priority = 10

        [jobs.second-in-file]
        repo = "pronis"
        entrypoint = "c.py"
        trigger = "idle"

        [jobs.last]
        repo = "pronis"
        entrypoint = "d.py"
        trigger = "idle"
        priority = -5
        """,
    )
    jobs = load_jobs(manifest, repos_base=tmp_path)
    assert [job.id for job in jobs] == ["urgent", "first-in-file", "second-in-file", "last"]
    assert [job.priority for job in jobs] == [10, 0, 0, -5]


@pytest.mark.parametrize("value", ["'high'", "true", "1.5"])
def test_a_priority_that_is_not_a_whole_number_is_rejected(tmp_path, value):
    manifest = _write_manifest(
        tmp_path,
        f"""
        [jobs.bad]
        repo = "pronis"
        entrypoint = "run.py"
        trigger = "idle"
        priority = {value}
        """.replace("'", '"'),
    )
    with pytest.raises(JobManifestError, match="priority"):
        load_jobs(manifest, repos_base=tmp_path)


def test_a_pass_runs_jobs_in_priority_order(tmp_path):
    repo = tmp_path / "pronis"
    repo.mkdir()
    log = tmp_path / "order.txt"
    for name in ("a", "b", "c"):
        (repo / f"{name}.py").write_text(
            f"from pathlib import Path\nwith Path({str(log)!r}).open('a') as f: f.write({name!r} + chr(10))\n"
        )
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.a]
        repo = "pronis"
        entrypoint = "a.py"
        trigger = "idle"

        [jobs.b]
        repo = "pronis"
        entrypoint = "b.py"
        trigger = "idle"
        priority = 7

        [jobs.c]
        repo = "pronis"
        entrypoint = "c.py"
        trigger = "idle"
        priority = -7
        """,
    )
    run_all(load_jobs(manifest, repos_base=tmp_path), GatePorts())
    assert log.read_text().split() == ["b", "a", "c"]


def test_missing_field_is_rejected(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.bad]
        repo = "pronis"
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


def test_event_trigger_is_gated_identically_to_idle(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="event", gates=("afk",))
    ports = GatePorts(afk=lambda: False)  # blocks an idle job, and now an event one too
    ran = run_job(job, ports)
    assert ran is False
    assert not marker.exists()


def test_event_trigger_with_no_gates_declared_runs_ungated(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="event", gates=())
    ran = run_job(job, GatePorts(afk=lambda: False))
    assert ran is True
    assert marker.read_text() == "ran"


def test_soft_budget_gate_blocks_once_the_daily_ceiling_is_spent(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("soft-budget",))
    ports = GatePorts(daily_tokens_spent=lambda: 10**9, dial=Dial.OBSERVER)
    ran = run_job(job, ports)
    assert ran is False
    assert not marker.exists()


def test_soft_budget_gate_blocks_once_the_dials_daily_dollars_are_spent(tmp_path):
    """The other half of the same gate (2026-09-17): a job whose tokens are
    nowhere near the line still stops once the day's cloud spend reaches the
    dial's `daily_usd`, and it stops under the gate name the manifest uses."""
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("soft-budget",))
    cap = budget_for(Dial.OBSERVER).caps.per_day_usd
    ports = GatePorts(
        daily_tokens_spent=lambda: 0.0, cloud_spent_today=lambda: cap, dial=Dial.OBSERVER
    )
    with pytest.raises(TickBlocked) as caught:
        check_job_gates(job, ports)
    assert caught.value.gate == "soft-budget"
    assert run_job(job, ports) is False
    assert not marker.exists()
    # A cent under the cap is not blocked — the number is the dial's, not a
    # gate that says no to everything.
    under = GatePorts(
        daily_tokens_spent=lambda: 0.0, cloud_spent_today=lambda: cap - 0.01, dial=Dial.OBSERVER
    )
    check_job_gates(job, under)


def test_a_job_that_asks_for_no_budget_gate_is_never_stopped_by_the_dollar_cap(tmp_path):
    """`cloud_spent_today` is not even asked: gates apply by declaration."""
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=())

    def unreadable() -> float:
        raise AssertionError("the ledger must not be read for an ungated job")

    check_job_gates(job, GatePorts(cloud_spent_today=unreadable, dial=Dial.OBSERVER))
    assert marker.exists() is False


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


def test_enabled_defaults_on_and_parses_off(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.on]
        repo = "pronis"
        entrypoint = "a.py"
        trigger = "idle"

        [jobs.off]
        repo = "pronis"
        entrypoint = "b.py"
        trigger = "idle"
        enabled = false
        """,
    )
    jobs = {job.id: job for job in load_jobs(manifest, repos_base=tmp_path)}
    assert jobs["on"].enabled is True
    assert jobs["off"].enabled is False


def test_enabled_that_is_not_a_bool_is_rejected(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.x]
        repo = "pronis"
        entrypoint = "a.py"
        trigger = "idle"
        enabled = "no"
        """,
    )
    with pytest.raises(JobManifestError, match="enabled"):
        load_jobs(manifest, repos_base=tmp_path)


def test_a_disabled_job_is_skipped_before_any_gate_is_asked(tmp_path):
    """The change gate stamps its marker on read: a disabled job asking it
    would consume the change a sibling job is waiting for."""
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("change",))
    job = Job(**{**job.__dict__, "enabled": False})
    asked = []
    reasons = []
    ran = run_job(job, GatePorts(change=lambda: asked.append(1) or True), on_blocked=reasons.append)
    assert ran is False
    assert not marker.exists()
    assert asked == []
    assert reasons == ["disabled"]


# ---------------------------------------------------------------------------
# min_interval: parsing, the cadence floor, and the last-run store


def test_parse_duration_supports_the_documented_units():
    assert parse_duration("7d") == timedelta(days=7)
    assert parse_duration("12h") == timedelta(hours=12)
    assert parse_duration("30m") == timedelta(minutes=30)
    assert parse_duration("45s") == timedelta(seconds=45)


def test_parse_duration_rejects_garbage():
    with pytest.raises(JobManifestError, match="bad duration"):
        parse_duration("weekly")


def test_manifest_min_interval_is_parsed(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.cadenced]
        repo = "pronis"
        entrypoint = "run.py"
        trigger = "idle"
        min_interval = "7d"
        """,
    )
    jobs = load_jobs(manifest, repos_base=tmp_path)
    assert jobs[0].min_interval == timedelta(days=7)


def test_manifest_bad_min_interval_is_rejected(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.cadenced]
        repo = "pronis"
        entrypoint = "run.py"
        trigger = "idle"
        min_interval = "weekly"
        """,
    )
    with pytest.raises(JobManifestError, match="cadenced"):
        load_jobs(manifest, repos_base=tmp_path)


def test_job_within_min_interval_is_skipped(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=())
    job = Job(**{**job.__dict__, "min_interval": timedelta(days=7)})
    now = datetime(2026, 9, 6, tzinfo=UTC)
    last_run = now - timedelta(days=1)
    ran = run_job(job, GatePorts(), last_run=last_run, now=now)
    assert ran is False
    assert not marker.exists()


def test_job_before_its_start_time_is_skipped_and_after_runs(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=())
    job = Job(**{**job.__dict__, "start": "17:00"})
    skipped = []
    early = datetime(2026, 10, 14, 9, 30).astimezone()
    assert run_job(job, GatePorts(), now=early, on_blocked=skipped.append) is False
    assert skipped == ["start"] and not marker.exists()
    late = datetime(2026, 10, 14, 17, 0).astimezone()
    assert run_job(job, GatePorts(), now=late) is True
    assert marker.read_text() == "ran"


@pytest.mark.parametrize(("start", "clock", "runs"), [
    ("23:00", (23, 0), True),
    ("23:00", (2, 15), True),
    ("23:00", (5, 59), True),
    ("23:00", (6, 0), False),
    ("23:00", (14, 0), False),
    ("23:00", (22, 59), False),
    # The panel moves only `start`: the window keeps its length wherever it lands.
    ("07:00", (13, 59), True),
    ("07:00", (14, 0), False),
    ("07:00", (3, 0), False),
    ("06:00", (6, 0), True),
])
def test_a_window_keeps_its_length_from_any_start_and_may_run_past_midnight(
        tmp_path, start, clock, runs):
    job, _ = _entrypoint_job(tmp_path, trigger="idle", gates=())
    job = Job(**{**job.__dict__, "start": start, "window": timedelta(hours=7)})
    skipped = []
    at = datetime(2026, 12, 25, *clock).astimezone()
    assert run_job(job, GatePorts(), now=at, on_blocked=skipped.append) is runs
    assert skipped == ([] if runs else ["start"])


@pytest.mark.parametrize(("extra", "error"), [
    ('start = "23:00"\nwindow = "7x"', "bad duration"),
    ('window = "7h"', "window needs a start"),
    ('start = "23:00"\nwindow = "24h"', "under a day"),
    ('start = "23:00"\nwindow = "0m"', "under a day"),
    ('start = "23:00"\nwindow = "30s"', "a minute to"),
])
def test_manifest_window_is_parsed_and_a_bad_one_rejected(tmp_path, extra, error):
    body = """
        [jobs.night]
        repo = "pronis"
        entrypoint = "run.py"
        trigger = "idle"
        %s
        """
    good = load_jobs(_write_manifest(tmp_path, body % 'start = "23:00"\nwindow = "7h"'), repos_base=tmp_path)
    assert good[0].window == timedelta(hours=7)
    with pytest.raises(JobManifestError, match=error):
        load_jobs(_write_manifest(tmp_path, body % extra), repos_base=tmp_path)


def test_manifest_start_is_parsed_and_a_bad_one_rejected(tmp_path):
    body = """
        [jobs.late]
        repo = "pronis"
        entrypoint = "run.py"
        trigger = "idle"
        start = "%s"
        """
    jobs = load_jobs(_write_manifest(tmp_path, body % "17:00"), repos_base=tmp_path)
    assert jobs[0].start == "17:00"
    with pytest.raises(JobManifestError, match="late"):
        load_jobs(_write_manifest(tmp_path, body % "5pm"), repos_base=tmp_path)


def test_job_past_min_interval_runs(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=())
    job = Job(**{**job.__dict__, "min_interval": timedelta(days=7)})
    now = datetime(2026, 9, 6, tzinfo=UTC)
    last_run = now - timedelta(days=8)
    ran = run_job(job, GatePorts(), last_run=last_run, now=now)
    assert ran is True
    assert marker.read_text() == "ran"


def test_job_with_min_interval_and_no_prior_run_runs(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=())
    job = Job(**{**job.__dict__, "min_interval": timedelta(days=7)})
    ran = run_job(job, GatePorts(), last_run=None)
    assert ran is True
    assert marker.read_text() == "ran"


def test_run_all_persists_last_run_and_skips_the_next_call_inside_the_floor(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=())
    job = Job(**{**job.__dict__, "min_interval": timedelta(days=7)})
    store_path = tmp_path / "jobs_last_run.json"
    clock_values = iter(
        [datetime(2026, 9, 6, tzinfo=UTC), datetime(2026, 9, 6, 1, tzinfo=UTC)]
    )

    first = run_all([job], GatePorts(), store_path=store_path, clock=lambda: next(clock_values))
    assert first == {"fake": True}
    assert marker.exists()
    assert store_path.exists()

    marker.unlink()
    second = run_all([job], GatePorts(), store_path=store_path, clock=lambda: next(clock_values))
    assert second == {"fake": False}
    assert not marker.exists()


def test_run_all_isolates_a_failing_job_and_still_runs_and_persists_the_rest(tmp_path):
    """runner.py:198-200's `subprocess.run(..., check=True)` inside `run_job`
    used to unwind straight out of `run_all` on the first `CalledProcessError`,
    so a broken job stopped every job after it AND kept `_write_last_run`
    (runner.py:253) from ever running -- losing the min_interval floor for
    jobs that DID run in the same pass. First of three jobs is broken: the
    other two must still run and their timestamps must still land in the
    store."""

    def make_job(name: str, *, exit_code: int) -> tuple[Job, Path]:
        repo = tmp_path / name
        repo.mkdir()
        marker = repo / "marker.txt"
        script = repo / "entry.py"
        script.write_text(
            "from pathlib import Path\n"
            f"Path({str(marker)!r}).write_text('ran')\n"
            f"raise SystemExit({exit_code})\n"
        )
        job = Job(
            id=name,
            repo=repo,
            entrypoint="entry.py",
            trigger="idle",
            min_interval=timedelta(days=7),
        )
        return job, marker

    broken, _broken_marker = make_job("broken", exit_code=1)
    ok_a, marker_a = make_job("ok-a", exit_code=0)
    ok_b, marker_b = make_job("ok-b", exit_code=0)
    store_path = tmp_path / "jobs_last_run.json"
    now = datetime(2026, 9, 6, tzinfo=UTC)

    with pytest.raises(JobRunError) as excinfo:
        run_all([broken, ok_a, ok_b], GatePorts(), store_path=store_path, clock=lambda: now)

    assert excinfo.value.results == {"broken": False, "ok-a": True, "ok-b": True}
    assert set(excinfo.value.failures) == {"broken"}
    assert marker_a.read_text() == "ran"
    assert marker_b.read_text() == "ran"
    assert set(json.loads(store_path.read_text())) == {"broken", "ok-a", "ok-b"}


def test_a_job_whose_repo_is_not_checked_out_fails_alone(tmp_path):
    """A box without the job's repo (whisperX, on a box that never cloned it) used to
    raise FileNotFoundError out of Popen and drop every job after it in the pass."""
    ran = tmp_path / "ran"
    repo = tmp_path / "ok"
    repo.mkdir()
    (repo / "entry.py").write_text(f"open({str(ran)!r}, 'w').close()\n")
    missing = Job(id="gone", repo=tmp_path / "nowhere", entrypoint="entry.py", trigger="idle")
    fine = Job(id="fine", repo=repo, entrypoint="entry.py", trigger="idle")
    with pytest.raises(JobRunError) as excinfo:
        run_all([missing, fine], GatePorts())
    assert set(excinfo.value.failures) == {"gone"}
    assert ran.exists()


def test_meeting_inbox_is_registered_gated_and_cadenced(isolated_meeting_inbox_job):
    job = isolated_meeting_inbox_job
    assert job.repo == Path("~/Documents/GitHub/whisperX").expanduser()
    assert job.entrypoint == "scripts/meeting_inbox.py"
    assert job.folder == "MEETINGS_INBOX"
    assert job.trigger == "idle"
    assert job.gates == ("afk", "battery")
    assert job.min_interval == timedelta(minutes=15)


@pytest.mark.parametrize(
    ("inherited", "local"),
    [(None, None), ("configured-inherited", "")],
    ids=("unset", "local-empty-overrides-inherited"),
)
def test_scheduled_meeting_inbox_without_an_effective_folder_skips_before_absent_worker(
    tmp_path, monkeypatch, isolated_meeting_inbox_job, inherited, local,
):
    """An empty setting is inert even though this synthetic HOME has no WhisperX."""
    if inherited is not None:
        monkeypatch.setenv("MEETINGS_INBOX", str(tmp_path / inherited))
    env = () if local is None else (("MEETINGS_INBOX", local),)
    job = replace(isolated_meeting_inbox_job, env=env)
    store_path = tmp_path / "jobs_last_run.json"
    skipped: dict[str, str] = {}

    assert run_all([job], GatePorts(), store_path=store_path, skip_reasons=skipped) == {"meeting-inbox": False}
    assert skipped == {"meeting-inbox": "folder"}
    assert not store_path.exists()


def test_scheduled_meeting_inbox_with_a_configured_folder_and_absent_worker_fails(
    tmp_path, isolated_meeting_inbox_job,
):
    """A configured folder retains the missing-worker failure and its timestamp."""
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    job = replace(isolated_meeting_inbox_job, env=(("MEETINGS_INBOX", str(inbox)),))
    store_path = tmp_path / "jobs_last_run.json"

    with pytest.raises(JobRunError, match="meeting-inbox") as failed:
        run_all([job], GatePorts(), store_path=store_path)
    assert set(failed.value.failures) == {"meeting-inbox"}
    assert "meeting-inbox" in json.loads(store_path.read_text())


@pytest.mark.parametrize("setting", ("inherited", "local"))
def test_scheduled_meeting_inbox_with_an_effective_folder_launches_its_worker(
    tmp_path, monkeypatch, isolated_meeting_inbox_job, setting,
):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    worker = tmp_path / "worker"
    worker.mkdir()
    marker = tmp_path / "launched"
    (worker / "entry.py").write_text(f"open({str(marker)!r}, 'w').close()\n")
    if setting == "inherited":
        monkeypatch.setenv("MEETINGS_INBOX", str(inbox))
        env = ()
    else:
        monkeypatch.setenv("MEETINGS_INBOX", str(tmp_path / "inherited-folder"))
        env = (("MEETINGS_INBOX", str(inbox)),)
    job = replace(isolated_meeting_inbox_job, repo=worker, entrypoint="entry.py", env=env)

    assert run_all([job], GatePorts(), store_path=tmp_path / "jobs_last_run.json") == {"meeting-inbox": True}
    assert marker.exists()


def test_a_machines_env_table_reaches_the_entrypoint(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    seen = tmp_path / "seen"
    (repo / "entry.py").write_text(
        f"import os\nopen({str(seen)!r}, 'w').write(os.environ.get('MEETINGS_INBOX', 'unset'))\n"
    )
    manifest = _write_manifest(
        tmp_path,
        f"""
        [jobs.a]
        repo = "{repo}"
        entrypoint = "entry.py"
        trigger = "idle"
        """,
    )
    (tmp_path / "jobs.local.toml").write_text('[jobs.a.env]\nMEETINGS_INBOX = "/some/folder"\n')
    [job] = load_jobs(manifest)
    assert job.env == (("MEETINGS_INBOX", "/some/folder"),)
    run_all([job], GatePorts(), store_path=tmp_path / "last.json")
    assert seen.read_text() == "/some/folder"

    (tmp_path / "jobs.local.toml").write_text('[jobs.a.env]\nMEETINGS_INBOX = 3\n')
    with pytest.raises(JobManifestError, match="env must be a table of strings"):
        load_jobs(manifest)


def test_a_jobs_args_follow_its_entrypoint(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    seen = tmp_path / "seen"
    (repo / "entry.py").write_text(f"import sys\nopen({str(seen)!r}, 'w').write(' '.join(sys.argv[1:]))\n")
    manifest = _write_manifest(
        tmp_path,
        f"""
        [jobs.a]
        repo = "{repo}"
        entrypoint = "entry.py"
        args = ["offer-shared", "--quiet"]
        trigger = "idle"
        """,
    )
    [job] = load_jobs(manifest)
    run_all([job], GatePorts(), store_path=tmp_path / "last.json")
    assert seen.read_text() == "offer-shared --quiet"

    (tmp_path / "jobs.toml").write_text(manifest.read_text().replace('["offer-shared", "--quiet"]', '"offer-shared"'))
    with pytest.raises(JobManifestError, match="args must be a list of strings"):
        load_jobs(manifest)


def test_run_all_recovers_from_a_torn_last_run_store(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=())
    job = Job(**{**job.__dict__, "min_interval": timedelta(days=7)})
    store_path = tmp_path / "jobs_last_run.json"
    store_path.write_text('{"fake": "2026-09-0')  # a write cut off mid-flush

    ran = run_all([job], GatePorts(), store_path=store_path, clock=lambda: datetime(2026, 9, 6, tzinfo=UTC))
    assert ran == {"fake": True}
    assert marker.exists()

    # the store now holds a clean write and gates the very next call
    marker.unlink()
    ran_again = run_all(
        [job], GatePorts(), store_path=store_path, clock=lambda: datetime(2026, 9, 6, 1, tzinfo=UTC)
    )
    assert ran_again == {"fake": False}
    assert not marker.exists()


def test_existing_jobs_toml_still_loads_and_behaves_as_before():
    """The regression that matters: the real manifest, unchanged, still parses
    to idle-triggered jobs with no cadence floor and the same gates.

    voice-transcribe is deliberately absent: its entrypoint hard-requires a
    vault (--vault or PRONIS_TEXTING_VAULT) that no manifest entry can supply
    today, and registering it anyway takes pronis-scheduler.service down with
    every other job on the same tick (measured 2026-09-07)."""
    manifest = Path(__file__).with_name("jobs.toml")
    jobs = {job.id: job for name in ("jobs.toml", "dreaming/jobs.toml") for job in load_jobs(manifest.parent / name)}
    assert jobs["dream-tick"].trigger == "idle"
    assert jobs["dream-tick"].gates == ("afk", "battery", "signed-in", "change", "soft-budget")
    assert jobs["dream-tick"].min_interval is None
    # Both dream jobs come with the Dreaming addon's jobs file, off as before.
    dreams = tomllib.loads((manifest.parent / "dreaming/jobs.toml").read_text())["jobs"]
    assert set(dreams) == {"dream-tick", "dream-wrap"} and not any(j["enabled"] for j in dreams.values())
    wrap = dreams["dream-wrap"]
    assert (wrap["entrypoint"], wrap["gates"], wrap["min_interval"], wrap["enabled"]) == (
        "background/dream_wrap.py", ["soft-budget"], "1h", False)
    assert not set(dreams) & set(tomllib.loads(manifest.read_text())["jobs"]), "in both files it is refused as a duplicate"
    # jobs.toml names the composition root by the installed link, and since the
    # 2026-09-08 relocation that link leads to the live root (this checkout's root in
    # the live checkout; a worktree differs by design) — the manifest resolving
    # anywhere else would mean pointing at a pre-relocation copy.
    installed = Path("~/.local/share/pronis/root").expanduser().resolve()
    assert jobs["dream-tick"].repo == installed
    assert "voice-transcribe" not in jobs
    assert jobs["bench-slice"].trigger == "idle"
    assert jobs["bench-slice"].gates == ("afk", "battery", "soft-budget")
    assert jobs["bench-slice"].min_interval is None
    assert jobs["bench-slice"].repo == installed
    assert jobs["bench-slice"].entrypoint == "machine/bench/bench_slice.py"


def test_work_summary_job_points_at_a_real_script_in_a_venv_repo():
    job = {j.id: j for j in load_jobs(Path(__file__).with_name("jobs.toml"))}["work-summary"]
    # The start time is the owner's to move from the cockpit, so only its shape is pinned.
    assert re.fullmatch(r"\d\d:\d\d", job.start or "")
    # Whichever local model is loaded, the inference box's first (context's `any-local`).
    assert (job.min_interval, job.model) == (timedelta(hours=1), "ctx-any-local")
    # `surface` on a fresh clone, a link to `surface` once renamed; jobs.toml names it under the installed
    # root, which a worktree (whose surface may be its own worktree) is not.
    installed = Path("~/.local/share/pronis/root").expanduser().resolve()
    assert job.script.is_file() and job.repo.resolve() == (installed / "surface").resolve()


def test_every_job_kind_in_jobs_toml_is_one_context_knows():
    from runner import JOB_KINDS

    # dream-wrap lives in the dreaming addon's manifest, beside the core one.
    here = Path(__file__).parent
    kinds = {j.id: j.kind for m in (here / "jobs.toml", here / "dreaming/jobs.toml") for j in load_jobs(m) if j.kind}
    assert kinds["myst-update"] == "research" and kinds["dream-wrap"] == "memory" and len(kinds) >= 5, kinds
    assert {job: k for job, k in kinds.items() if k not in JOB_KINDS} == {}


def test_every_job_model_is_a_tier_the_catalogue_lists():
    import coder

    picked = {j.id: j.model for j in load_jobs(Path(__file__).with_name("jobs.toml")) if j.model}
    assert len(picked) >= 5, picked
    tiers = coder.load_catalogue().tiers
    assert {job: model for job, model in picked.items() if model not in tiers} == {}


def test_bench_slice_gates_like_the_other_idle_jobs():
    """Same manifest, same gate contract: AFK/battery/soft-budget block it
    exactly as they block dream-tick — no special case for the job that
    spends real money unattended."""
    manifest = Path(__file__).with_name("jobs.toml")
    job = {j.id: j for j in load_jobs(manifest)}["bench-slice"]
    assert run_job(job, GatePorts(afk=lambda: False)) is False
    assert run_job(job, GatePorts(battery=lambda: False)) is False


def test_bench_slice_soft_budget_gate_stops_it_before_it_spends_anything(tmp_path):
    """The daily budget is exhausted -> `run_job` never subprocesses the
    entrypoint, so a slice cannot start a `claude -p` run past that ceiling."""
    manifest = Path(__file__).with_name("jobs.toml")
    job = {j.id: j for j in load_jobs(manifest)}["bench-slice"]
    ports = GatePorts(daily_tokens_spent=lambda: 10**9, dial=Dial.OBSERVER)
    assert run_job(job, ports) is False


# ---------------------------------------------------------------------------
# main(): one failing job must read as "a job failed", never as "the runner
# itself is broken" -- only the second fails pronis-scheduler.service, which
# senses reports as a service that is down.


def _write_dream_toml(tmp_path: Path, *, name: str = "dream.toml") -> Path:
    """A `dream.toml` whose `[operator.gates]` resolves to real callables --
    it never has to be *invoked* by a test that declares no gates, only
    *resolved*, so the specs don't need a real senses checkout behind
    them."""
    path = tmp_path / name
    path.write_text(
        textwrap.dedent(
            """
            [operator.gates]
            change_gate = "fakerepo:adapters/change_gate.sh"
            battery_gate = "upower"
            signed_in_gate = "loginctl"
            afk_gate = "fakerepo:adapters.dream_gate.away_for_at_least"
            afk_minutes = 10.0
            dial = "assistant"
            spec_search_every_k = 6
            wrap_timeout_s = 120.0
            """
        )
    )
    return path


def _cli_manifest(tmp_path: Path, *, ok_exit: int, bad_exit: int) -> Path:
    for name, exit_code in (("ok", ok_exit), ("bad", bad_exit)):
        repo = tmp_path / name
        repo.mkdir()
        (repo / "entry.py").write_text(f"raise SystemExit({exit_code})\n")
    _write_dream_toml(tmp_path)
    return _write_manifest(
        tmp_path,
        f"""
        [jobs.ok]
        repo = "{(tmp_path / "ok").as_posix()}"
        entrypoint = "entry.py"
        trigger = "idle"

        [jobs.bad]
        repo = "{(tmp_path / "bad").as_posix()}"
        entrypoint = "entry.py"
        trigger = "idle"
        """,
    )


def test_main_reports_a_job_failure_but_still_runs_and_reports_the_other(tmp_path, capsys):
    manifest = _cli_manifest(tmp_path, ok_exit=0, bad_exit=1)
    exit_code = main(["--manifest", str(manifest)])
    out, err = capsys.readouterr()
    assert exit_code == 0, "a failed unit reads as the scheduler being down"
    assert "ok: ran" in out
    assert "bad: FAILED" in out
    assert "job(s) failed" in err


def test_main_writes_every_jobs_status_and_keeps_when_it_last_ran(tmp_path, capsys):
    manifest = _cli_manifest(tmp_path, ok_exit=0, bad_exit=1)
    status_path = tmp_path / "jobs_status.json"
    status_path.write_text(json.dumps({"bad": {"status": "ran", "ran_at": "2026-09-01T00:00:00+00:00"}}))

    main(["--manifest", str(manifest)])

    status = json.loads(status_path.read_text())
    assert status["ok"]["status"] == "ran"
    assert status["ok"]["ran_at"] == status["ok"]["at"]
    assert status["bad"]["status"] == "FAILED"
    assert status["bad"]["ran_at"] == "2026-09-01T00:00:00+00:00", "a failure does not date a run"


def test_main_refuses_to_run_a_job_when_dream_toml_cannot_back_its_gates(tmp_path, capsys):
    """Before the fix, `main()` called `run_all(jobs, GatePorts(), ...)` --
    bare defaults where every field is an always-pass stand-in. A job
    declaring real gates (afk, change, soft-budget, same as the real
    dream-tick entry in jobs.toml) must never run gated by that stand-in: if
    `dream.toml` can't supply real ports for them, `main()` refuses the
    whole pass rather than silently falling back to `GatePorts()`."""
    manifest = _write_manifest(
        tmp_path,
        f"""
        [jobs.dream-tick]
        repo = "{(tmp_path / "repo").as_posix()}"
        entrypoint = "entry.py"
        trigger = "idle"
        gates = ["afk", "change", "soft-budget"]
        """,
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    marker = repo / "marker.txt"
    (repo / "entry.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')\n")
    # deliberately no dream.toml beside the manifest: no real port exists for
    # the gates this job declares.

    exit_code = main(["--manifest", str(manifest)])

    out, err = capsys.readouterr()
    assert exit_code == 2
    assert not marker.exists()
    assert "runner could not start" in err


def test_build_gate_ports_refuses_a_gate_spec_it_does_not_recognise(tmp_path):
    _write_dream_toml(tmp_path)
    (tmp_path / "dream.toml").write_text(
        textwrap.dedent(
            """
            [operator.gates]
            change_gate = "fakerepo:adapters/change_gate.sh"
            battery_gate = "acpi"
            signed_in_gate = "loginctl"
            afk_gate = "fakerepo:adapters.dream_gate.away_for_at_least"
            afk_minutes = 10.0
            """
        )
    )
    with pytest.raises(GateConfigError, match="battery"):
        build_gate_ports(tmp_path / "dream.toml")


def test_main_manifest_error_exits_with_a_different_code_than_a_job_failure(tmp_path, capsys):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.bad]
        repo = "pronis"
        entrypoint = "run.py"
        trigger = "whenever"
        """,
    )
    exit_code = main(["--manifest", str(manifest)])
    out, err = capsys.readouterr()
    assert exit_code == 2
    assert out == ""
    assert "runner could not start" in err


def test_main_skip_output_names_which_condition_stopped_the_job(tmp_path, capsys, monkeypatch):
    """Before the fix both a budget-blocked job and a cadence-blocked job
    printed the same bare "skipped" -- indistinguishable in the journal
    (288 identical fires/day, measured 2026-09-07). Each now names its own
    gate: the soft-budget gate for one, the min_interval floor for the
    other."""
    # No usable token -> read_daily_tokens_spent fails closed to inf without a
    # request, same as GatePorts()'s old always-inf stand-in. Without this the
    # real reader hits the live context port outside this sandbox: it
    # answers there, spend reads low, and the gate opens instead of blocking.
    monkeypatch.setattr(runner, "TOKEN_FILE", tmp_path / "no-such-token")
    monkeypatch.setattr(runner, "TOKEN_DIR", tmp_path / "no-such-store")
    _write_dream_toml(tmp_path)
    budget_repo = tmp_path / "budget-job"
    budget_repo.mkdir()
    (budget_repo / "entry.py").write_text("pass\n")
    cadenced_repo = tmp_path / "cadenced-job"
    cadenced_repo.mkdir()
    (cadenced_repo / "entry.py").write_text("pass\n")
    manifest = _write_manifest(
        tmp_path,
        f"""
        [jobs.budget-job]
        repo = "{budget_repo.as_posix()}"
        entrypoint = "entry.py"
        trigger = "idle"
        gates = ["soft-budget"]

        [jobs.cadenced-job]
        repo = "{cadenced_repo.as_posix()}"
        entrypoint = "entry.py"
        trigger = "idle"
        min_interval = "7d"
        """,
    )
    store_path = manifest.with_name("jobs_last_run.json")
    store_path.write_text(json.dumps({"cadenced-job": datetime.now(UTC).isoformat()}))

    exit_code = main(["--manifest", str(manifest)])

    out, _err = capsys.readouterr()
    assert exit_code == 0
    assert "budget-job: skipped (soft-budget)" in out
    assert "cadenced-job: skipped (min-interval)" in out


# ---------------------------------------------------------------------------
# D.10: the real token meter `daily_tokens_spent` reads, against fakes only --
# the sandbox cannot reach 127.0.0.1 anyway.


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = io.BytesIO(body)

    def read(self, size: int = -1) -> bytes:
        return self._body.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _urlopen_returning(body: bytes, *, seen: list | None = None):
    def _urlopen(request, timeout=None):
        if seen is not None:
            seen.append(request)
        return _FakeResponse(body)

    return _urlopen


def _urlopen_raising(exc: BaseException):
    def _urlopen(request, timeout=None):
        raise exc

    return _urlopen


def _patch_urlopen(monkeypatch, stub):
    """Patch both names `runner.py` may call: `DEFAULT_URLOPEN` is bound at
    import time (see commit 0ba82f9 for the doctor.py bug this mirrors), so
    patching only `urllib.request.urlopen` leaves it live."""
    monkeypatch.setattr(runner, "DEFAULT_URLOPEN", stub)
    monkeypatch.setattr(runner.urllib.request, "urlopen", stub)


def _write_token(tmp_path: Path, monkeypatch, value: str = "s3cr3t") -> Path:
    token_file = tmp_path / "token"
    token_file.write_text(value)
    token_file.chmod(0o600)
    monkeypatch.setattr(runner, "TOKEN_FILE", token_file)
    # The pre-migration shape: no per-principal store, so the one shared secret is
    # what this runner presents. Never the owner's real ~/.config/pronis/tokens.
    monkeypatch.setattr(runner, "TOKEN_DIR", tmp_path / "no-token-store")
    return token_file


def _write_token_store(tmp_path: Path, monkeypatch, **principals: str) -> Path:
    token_dir = tmp_path / "tokens"
    token_dir.mkdir()
    for name, secret in principals.items():
        path = token_dir / name
        path.write_text(secret)
        path.chmod(0o600)
    monkeypatch.setattr(runner, "TOKEN_DIR", token_dir)
    monkeypatch.setattr(runner, "TOKEN_FILE", tmp_path / "absent")
    return token_dir


def test_the_meter_is_read_with_the_schedulers_own_token(tmp_path, monkeypatch):
    """One token per caller: this runner presents `scheduler`, never the gateway's —
    the gateway's is the only one context lets drive the cloud escalation lane."""
    _write_token_store(tmp_path, monkeypatch, gateway="gateway-secret", scheduler="sched-secret")
    seen: list = []
    _patch_urlopen(
        monkeypatch,
        _urlopen_returning(b'{"day": "2026-09-07", "tokens_spent": 12}', seen=seen),
    )

    assert read_daily_tokens_spent() == 12.0
    assert [r.get_header("Authorization") for r in seen] == ["Bearer sched-secret"]


def test_a_migrated_box_with_no_scheduler_token_fails_closed(tmp_path, monkeypatch):
    _write_token_store(tmp_path, monkeypatch, gateway="gateway-secret", surface="s")
    _patch_urlopen(monkeypatch, _urlopen_returning(b'{"tokens_spent": 12}'))

    assert read_daily_tokens_spent() == float("inf")


def test_daily_tokens_spent_reads_the_real_meter(tmp_path, monkeypatch):
    _write_token(tmp_path, monkeypatch)
    _patch_urlopen(monkeypatch, _urlopen_returning(b'{"day": "2026-09-07", "tokens_spent": 2571}'))
    assert read_daily_tokens_spent() == 2571.0


def test_daily_tokens_spent_unauthorized_fails_closed(tmp_path, monkeypatch):
    _write_token(tmp_path, monkeypatch)
    _patch_urlopen(
        monkeypatch,
        _urlopen_raising(urllib.error.HTTPError(runner.TOKEN_METER_URL, 401, "unauthorized", {}, None)),
    )
    assert read_daily_tokens_spent() == float("inf")


def test_daily_tokens_spent_connection_refused_fails_closed(tmp_path, monkeypatch):
    _write_token(tmp_path, monkeypatch)
    _patch_urlopen(monkeypatch, _urlopen_raising(urllib.error.URLError("refused")))
    assert read_daily_tokens_spent() == float("inf")


def test_daily_tokens_spent_unparseable_body_fails_closed(tmp_path, monkeypatch):
    _write_token(tmp_path, monkeypatch)
    _patch_urlopen(monkeypatch, _urlopen_returning(b"not json"))
    assert read_daily_tokens_spent() == float("inf")


def test_daily_tokens_spent_missing_key_fails_closed(tmp_path, monkeypatch):
    _write_token(tmp_path, monkeypatch)
    _patch_urlopen(monkeypatch, _urlopen_returning(b'{"day": "2026-09-07"}'))
    assert read_daily_tokens_spent() == float("inf")


def test_daily_tokens_spent_missing_token_file_fails_closed_without_a_request(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "TOKEN_FILE", tmp_path / "no-such-token")
    monkeypatch.setattr(runner, "TOKEN_DIR", tmp_path / "no-such-store")
    calls: list = []
    _patch_urlopen(monkeypatch, lambda request, timeout=None: calls.append(request) or _FakeResponse(b"{}"))
    assert read_daily_tokens_spent() == float("inf")
    assert calls == []


def test_build_gate_ports_wires_the_real_meter_reader_not_the_old_stand_in(tmp_path):
    """`build_gate_ports` must hand the soft-budget gate the real reader, not
    the always-inf lambda D.10 closes out -- proven by pointing the reader's
    own token file at nothing and checking the *reader's* fail-closed reason
    reaches the gate, not a stand-in's."""
    _write_dream_toml(tmp_path)
    ports = build_gate_ports(tmp_path / "dream.toml")
    assert ports.daily_tokens_spent is read_daily_tokens_spent


def test_the_change_gate_is_asked_last_so_a_blocked_run_never_spends_it(tmp_path):
    """The change gate stamps its marker when it answers yes. Asked ahead of
    AFK, it spent the change every time the owner was at the desk, and the
    next pass with the owner away found nothing new (journal, 2026-09-15)."""
    job, _marker = _entrypoint_job(tmp_path, trigger="idle", gates=("change", "afk"))
    asked = []
    reasons = []
    ports = GatePorts(afk=lambda: False, change=lambda: asked.append(1) or True)
    ran = run_job(job, ports, on_blocked=reasons.append)
    assert ran is False
    assert asked == []
    assert reasons == ["afk"]

    ran = run_job(job, GatePorts(afk=lambda: True, change=lambda: asked.append(1) or True))
    assert ran is True
    assert asked == [1]


def test_the_entrypoint_learns_the_runner_gated_it(tmp_path):
    """dream_tick.py reads this to skip the gates the runner already asked."""
    repo = tmp_path / "repo"
    repo.mkdir()
    seen = repo / "seen.txt"
    (repo / "entry.py").write_text(
        "import os\nfrom pathlib import Path\n"
        f"Path({str(seen)!r}).write_text(os.environ.get({GATED_ENV!r}, ''))\n"
    )
    job = Job(id="dream-tick", repo=repo, entrypoint="entry.py", trigger="idle", gates=())
    assert run_job(job, GatePorts()) is True
    assert seen.read_text() == "dream-tick"


def test_the_entrypoint_learns_the_tier_its_manifest_picked(tmp_path):
    """The Background panel's model picker reaches the job only as `PRONIS_JOB_MODEL`."""
    repo = tmp_path / "repo"
    repo.mkdir()
    seen = repo / "model.txt"
    (repo / "entry.py").write_text(
        "import os\nfrom pathlib import Path\n"
        f"Path({str(seen)!r}).write_text(os.environ.get('PRONIS_JOB_MODEL', '<unset>'))\n"
    )
    manifest = _write_manifest(tmp_path, f"""
[jobs.picked]
repo = "{repo}"
entrypoint = "entry.py"
trigger = "idle"
model = "sonnet"

[jobs.plain]
repo = "{repo}"
entrypoint = "entry.py"
trigger = "idle"
""")
    picked, plain = load_jobs(manifest)
    assert (picked.model, plain.model) == ("sonnet", "")
    assert run_job(picked, GatePorts()) is True
    assert seen.read_text() == "sonnet"
    assert run_job(plain, GatePorts()) is True
    assert seen.read_text() == "<unset>"


def test_run_job_records_each_run_and_hands_its_id_to_the_child(tmp_path):
    """The cockpit's run ledger reads `JOB_RUNS`: a running line, then a finished one
    under the same id, and the child sees that id as `PRONIS_RUN_PARENT` so a coder or
    research run it starts names the job that started it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    seen = repo / "parent.txt"
    (repo / "entry.py").write_text(
        "import os\nfrom pathlib import Path\n"
        f"Path({str(seen)!r}).write_text(os.environ['PRONIS_RUN_PARENT'])\n"
        "raise SystemExit(1)\n"
    )
    job = Job(id="fake", repo=repo, entrypoint="entry.py", trigger="idle")

    with pytest.raises(Exception):
        run_job(job, GatePorts())

    rows = [json.loads(line) for line in runner.JOB_RUNS.read_text().splitlines()]
    assert [r["status"] for r in rows] == ["running", "failed"]
    assert rows[0]["id"] == rows[1]["id"] == seen.read_text()
    # What the cockpit's Stop signals, and checks against /proc first.
    assert isinstance(rows[0]["pid"], int) and rows[0]["argv"][-1].endswith("entry.py")
    assert rows[1]["job"] == "fake" and rows[1]["seconds"] >= 0


def _panes(lines: str, code: int = 0, socket: str = "cockpit"):
    """A tmux whose server runs on `socket` only; the other socket has none."""
    return lambda argv, **k: (subprocess.CompletedProcess(argv, code, stdout=lines, stderr="") if argv[2] == socket
                              else subprocess.CompletedProcess(argv, 1, stdout="", stderr="no server running"))


def test_coding_sessions_counts_agents_at_work_and_their_subagents(tmp_path):
    now = 1000.0
    (tmp_path / "%4").mkdir()
    (tmp_path / "%4" / "agent-1").write_text("")
    os.utime(tmp_path / "%4" / "agent-1", (now - 60, now - 60))
    panes = "\n".join([
        "%1\t0\t995\tworking",  # mid-turn, drew 5 s ago
        "%2\t0\t900\tworking",  # a hook that never ran: quiet 100 s
        "%3\t0\t999\tdone",     # finished, the owner scrolling it
        "%4\t0\t500\tdone",     # finished, a subagent still running
        "%5\t1\t999\tworking",  # dead pane
        "%6\t0\t999\t",         # a shell tab, no agent
    ])
    assert coding_sessions(now=now, run=_panes(panes), subagents=tmp_path) == 2
    # The server an older surface started, before setup's switch (plan F5), is counted the same.
    assert coding_sessions(now=now, run=_panes(panes, socket="hai"), subagents=tmp_path) == 2
    assert coding_sessions(now=now, run=_panes("", 1), subagents=tmp_path) == 0


def test_a_gated_job_waits_above_the_coding_session_limit(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("battery",))
    busy = GatePorts(coding_sessions=lambda: 3, max_coding_sessions=2)
    with pytest.raises(TickBlocked, match="3 coding sessions"):
        check_job_gates(job, busy)
    assert run_job(job, busy) is False and not marker.exists()
    with pytest.raises(TickBlocked, match="sessions"):
        check_job_gates(job, GatePorts(coding_sessions=lambda: None, max_coding_sessions=2))
    # At the limit it runs; an ungated job never asks.
    check_job_gates(job, GatePorts(coding_sessions=lambda: 2, max_coding_sessions=2))
    free = Job(id="free", repo=Path("."), entrypoint="e.py", trigger="idle", gates=())
    check_job_gates(free, busy)


def test_a_gated_job_waits_while_the_box_is_short_of_memory_or_loaded(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("afk",))
    short = GatePorts(room=lambda: (1.5, 0.2), min_free_gb=2.0, max_load_per_core=0.5)
    with pytest.raises(TickBlocked, match="1.5 GB of memory free, below 2.0"):
        check_job_gates(job, short)
    assert run_job(job, short) is False and not marker.exists()
    with pytest.raises(TickBlocked, match="load 0.80 per core, above 0.5"):
        check_job_gates(job, GatePorts(room=lambda: (8.0, 0.8), min_free_gb=2.0, max_load_per_core=0.5))
    with pytest.raises(TickBlocked, match="busy"):
        check_job_gates(job, GatePorts(room=lambda: None, min_free_gb=2.0))
    with pytest.raises(TickBlocked, match="busy"):
        check_job_gates(job, GatePorts(room=lambda: None, max_load_per_core=0.5))
    # At the limits it runs; a box with neither limit set never asks.
    check_job_gates(job, GatePorts(room=lambda: (2.0, 0.5), min_free_gb=2.0, max_load_per_core=0.5))
    check_job_gates(job, GatePorts(room=lambda: None))


def test_an_ungated_job_waits_for_memory_but_never_for_load(tmp_path):
    free, marker = _entrypoint_job(tmp_path, trigger="idle", gates=())
    short = GatePorts(room=lambda: (6.0, 0.2), min_free_gb=2.0, max_load_per_core=0.5,
                      job_memory=lambda job_id: 5.7)
    with pytest.raises(TickBlocked, match="6.0 GB of memory free, below 7.7"):
        check_job_gates(free, short)
    assert run_job(free, short) is False and not marker.exists()
    # The owner at work keeps the load high: a job meant to run on time still runs.
    check_job_gates(free, replace(short, room=lambda: (8.0, 3.0)))
    # A reading that failed does not hold it either, where a gated job is held.
    check_job_gates(free, replace(short, room=lambda: None))
    assert run_job(free, replace(short, room=lambda: (8.0, 3.0))) is True and marker.exists()


def test_box_room_reads_memavailable_in_gb_and_refuses_a_file_without_it(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.os, "getloadavg", lambda: (9.0, 4.0, 1.0))
    monkeypatch.setattr(runner.os, "cpu_count", lambda: 8)
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       15916508 kB\nMemAvailable:    3145728 kB\n")
    assert box_room(meminfo) == (3.0, 0.5)
    meminfo.write_text("MemTotal:       15916508 kB\n")
    assert box_room(meminfo) is None
    assert box_room(tmp_path / "absent") is None


@pytest.mark.parametrize("key", ["min_free_gb = 2.0", "max_load_per_core = 0.5", "busy_notice_days = 3"])
@pytest.mark.parametrize("bad", ["0", "-1", "true", '"2"', "nan", "inf"])
def test_a_bad_room_limit_stops_the_runner_rather_than_guessing(tmp_path, key, bad):
    dream = tmp_path / "dream.toml"
    shipped = (Path(runner.__file__).with_name("dream.toml")).read_text()
    name = key.split(" =")[0]
    dream.write_text(shipped.replace(key, f"{name} = {bad}"))
    with pytest.raises(GateConfigError, match=name):
        build_gate_ports(dream)


def test_the_shipped_room_limits_reach_the_ports(tmp_path):
    ports = build_gate_ports(Path(runner.__file__).with_name("dream.toml"))
    assert (ports.min_free_gb, ports.max_load_per_core, ports.room) == (2.0, 0.5, box_room)
    assert ports.busy_notice_days == 3


def test_a_gated_job_waits_for_its_own_peak_plus_the_margin(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("afk",))
    heavy = GatePorts(room=lambda: (6.0, 0.1), min_free_gb=2.0, job_memory=lambda job_id: 5.7)
    with pytest.raises(TickBlocked, match=r"6.0 GB of memory free, below 7.7: 5.7 this job last peaked at plus 2 to spare"):
        check_job_gates(job, heavy)
    assert run_job(job, heavy) is False and not marker.exists()
    check_job_gates(job, replace(heavy, room=lambda: (7.7, 0.1)))
    # A job never measured needs only the margin.
    check_job_gates(job, replace(heavy, job_memory=lambda job_id: 0.0))


def test_a_job_not_due_yet_is_never_reported_as_held_for_room(tmp_path):
    """`busy` must mean "due, but no room": the held notice counts on it."""
    job, _ = _entrypoint_job(tmp_path, trigger="idle", gates=("afk",))
    job = replace(job, min_interval=timedelta(days=1))
    short = GatePorts(room=lambda: (0.5, 0.1), min_free_gb=2.0)
    now = datetime(2026, 12, 23, 12, tzinfo=UTC)
    with pytest.raises(TickBlocked) as blocked:
        check_job_gates(job, short, last_run=now - timedelta(hours=1), now=now)
    assert blocked.value.gate == "min-interval"
    with pytest.raises(TickBlocked) as blocked:
        check_job_gates(job, replace(short, afk=lambda: False), last_run=now - timedelta(days=2), now=now)
    assert blocked.value.gate == "afk"


def test_group_memory_sums_every_process_of_the_job(tmp_path):
    hold = "import time; b = bytearray(150 * 1024**2); print(1, flush=True); time.sleep(30)"
    lead = subprocess.Popen(
        [sys.executable, "-c", f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {hold!r}]); {hold}"],
        stdout=subprocess.PIPE, start_new_session=True, text=True)
    try:
        lead.stdout.readline(); lead.stdout.readline()
        assert runner.group_memory_gb(lead.pid) > 0.28
        assert runner.group_memory_gb(2**22 + 7) == 0.0
    finally:
        os.killpg(lead.pid, 9)
        lead.wait()


def test_a_run_records_its_peak_and_the_need_is_the_largest_of_the_last_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "SAMPLE_EVERY_S", 0.1)
    job = Job(id="heavy", repo=tmp_path, entrypoint="", trigger="idle",
              command=f"{sys.executable} -c 'import time; b = bytearray(120 * 1024**2); time.sleep(1)'")
    peaks: list[tuple[str, float]] = []
    runner._launch(job, on_peak=lambda job_id, gb: peaks.append((job_id, gb)))
    assert peaks and peaks[0][0] == "heavy" and 0.11 < peaks[0][1] < 0.5
    store = tmp_path / "jobs_memory.json"
    day = datetime(2026, 12, 1, tzinfo=UTC)
    for gb in [3.0, *[1.0] * 9]:
        runner.record_memory(store, "heavy", gb, now=day)
    assert runner.job_memory(store, "heavy", now=day) == 3.0
    runner.record_memory(store, "heavy", 1.0, now=day)  # the 3.0 run is now older than the last ten
    assert runner.job_memory(store, "heavy", now=day) == 1.0
    assert runner.job_memory(store, "never-ran", now=day) == 0.0
    # A peak the box never has room for is forgotten after 30 days, so the job is not held for good.
    runner.record_memory(store, "huge", 30.0, now=day)
    assert runner.job_memory(store, "huge", now=day + timedelta(days=29)) == 30.0
    assert runner.job_memory(store, "huge", now=day + timedelta(days=31)) == 0.0
    # A torn store is said, read as unknown, and kept aside rather than overwritten in place.
    for torn in (b"not json", b"\xff\xfe", b'{"heavy": [["2026-12-01T00:00:00", NaN]]}',
                 b'{"heavy": [["2026-12-01T00:00:00", ' + b"9" * 400 + b"]]}", b"[" * 100000):
        store.write_bytes(torn)
        assert runner.job_memory(store, "heavy", now=day) == 0.0
        runner.record_memory(store, "heavy", 2.0, now=day)
        assert torn in [p.read_bytes() for p in tmp_path.glob("jobs_memory.json.*.bad")]
        assert runner.job_memory(store, "heavy", now=day) == 2.0
        for bad in tmp_path.glob("jobs_memory.json.*.bad"):
            bad.unlink()
    # A time stored without a zone is read as UTC, not a crash.
    store.write_text('{"heavy": [["2026-12-01T00:00:00", 4.0]]}')
    assert runner.job_memory(store, "heavy", now=day) == 4.0


def test_a_run_cut_at_its_timeout_still_records_its_peak(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "SAMPLE_EVERY_S", 0.1)
    # 3 s: on a busy box the job had only reached 38 MB of its 80 after one.
    job = Job(id="slow", repo=tmp_path, entrypoint="", trigger="idle", timeout=timedelta(seconds=3),
              command=f"{sys.executable} -c 'import time; b = bytearray(80 * 1024**2); time.sleep(30)'")
    peaks = []
    started = time.monotonic()
    with pytest.raises(subprocess.CalledProcessError) as cut:
        runner._launch(job, on_peak=lambda job_id, gb: peaks.append(gb))
    assert cut.value.returncode == 124 and time.monotonic() - started < 10
    assert peaks and peaks[0] > 0.07


def test_a_job_held_for_room_is_told_once_after_the_notice_delay(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    manifest = tmp_path / "jobs.toml"
    start = datetime(2026, 12, 23, 12, tzinfo=UTC)
    held = {"dependabot-merge": "skipped (busy)"}
    runner._notice_held(manifest, held, start, 3)
    runner._notice_held(manifest, {"dependabot-merge": "skipped (afk)"}, start + timedelta(days=2), 3)
    runner._notice_held(manifest, held, start + timedelta(days=2, hours=23), 3)
    assert sent == []
    runner._notice_held(manifest, held, start + timedelta(days=3), 3)
    runner._notice_held(manifest, held, start + timedelta(days=4), 3)
    assert len(sent) == 1 and "dependabot-merge" in sent[0][0]
    # It runs: the clock starts over.
    runner._notice_held(manifest, {"dependabot-merge": "ran"}, start + timedelta(days=5), 3)
    runner._notice_held(manifest, held, start + timedelta(days=6), 3)
    runner._notice_held(manifest, held, start + timedelta(days=8), 3)
    assert len(sent) == 1
    runner._notice_held(manifest, held, start + timedelta(days=9), 3)
    assert len(sent) == 2
    # Told only while room is what holds it now; a Run now (then `min-interval`) restarts the clock.
    runner._notice_held(manifest, {"dependabot-merge": "skipped (min-interval)"}, start + timedelta(days=10), 3)
    runner._notice_held(manifest, held, start + timedelta(days=11), 3)
    runner._notice_held(manifest, {"dependabot-merge": "skipped (afk)"}, start + timedelta(days=15), 3)
    assert len(sent) == 2
    runner._notice_held(manifest, held, start + timedelta(days=15, hours=1), 3)
    assert len(sent) == 3
    # A malformed entry or a job gone from the manifest is dropped, not left to stop the rest.
    (tmp_path / "jobs_held.json").write_text(json.dumps({"x": "bad", "gone": {"since": start.isoformat()},
                                                         "dependabot-merge": {"since": "nope"}}))
    runner._notice_held(manifest, held, start + timedelta(days=20), 3)
    assert set(json.loads((tmp_path / "jobs_held.json").read_text())) == {"dependabot-merge"}
    # A time stored without a zone is read as UTC.
    (tmp_path / "jobs_held.json").write_text(json.dumps({"dependabot-merge": {"since": "2026-12-01T00:00:00"}}))
    runner._notice_held(manifest, held, start, 3)
    assert len(sent) == 4
    # A torn store starts the clocks over rather than stopping the pass.
    (tmp_path / "jobs_held.json").write_text("[" * 100000)
    runner._notice_held(manifest, held, start, 3)
    assert set(json.loads((tmp_path / "jobs_held.json").read_text())) == {"dependabot-merge"}

    # No delay set: never told.
    runner._notice_held(tmp_path / "other.toml", held, start, None)


def test_a_failed_run_now_restarts_the_held_clock(tmp_path, capsys):
    manifest = tmp_path / "jobs.toml"
    manifest.write_text('[jobs.broken]\ntrigger = "idle"\nrepo = "."\ncommand = "exit 1"\n')
    (tmp_path / "jobs_held.json").write_text(json.dumps({"broken": {"since": "2026-01-01T00:00:00+00:00"}}))
    assert main(["--manifest", str(manifest), "--run", "broken"]) == 1
    assert json.loads((tmp_path / "jobs_held.json").read_text()) == {}


def test_run_names_one_job_and_skips_enabled_gates_and_cadence_but_records_the_run(tmp_path, capsys, monkeypatch):
    """The cockpit's Run now: a disabled job behind a gate no port can pass still
    runs when asked for by name, is recorded like a scheduled run, counts toward
    its floor, and a name the manifest lacks is refused."""
    repo = tmp_path / "held"
    repo.mkdir()
    (repo / "entry.py").write_text("")
    manifest = _write_manifest(
        tmp_path,
        f"""
        [jobs.held]
        repo = "{repo.as_posix()}"
        entrypoint = "entry.py"
        trigger = "idle"
        enabled = false
        gates = ["afk", "battery"]
        min_interval = "7d"
        """,
    )
    monkeypatch.setattr(runner, "group_memory_gb", lambda pgid: 1.0)  # the job exits before a real sample
    assert main(["--manifest", str(manifest), "--run", "held"]) == 0
    assert "held: ran" in capsys.readouterr().out
    rows = [json.loads(line) for line in runner.JOB_RUNS.read_text().splitlines()]
    assert [(r["job"], r["status"]) for r in rows] == [("held", "running"), ("held", "done")]
    assert "held" in json.loads((tmp_path / "jobs_last_run.json").read_text())
    assert "held" in json.loads((tmp_path / "jobs_memory.json").read_text())
    # A Run now restarts the job's held clock, whether or not it has a cadence floor.
    (tmp_path / "jobs_held.json").write_text(json.dumps({"held": {"since": "2026-01-01T00:00:00+00:00"}}))
    assert main(["--manifest", str(manifest), "--run", "held"]) == 0
    assert json.loads((tmp_path / "jobs_held.json").read_text()) == {}
    capsys.readouterr()
    assert not (tmp_path / "jobs_status.json").exists()
    assert main(["--manifest", str(manifest), "--run", "nope"]) == 2
    assert "no job 'nope'" in capsys.readouterr().err


def test_a_failing_job_is_retried_twice_then_waits_its_interval(tmp_path):
    """A restart under a job's model call failed it until the next day; it is asked again after
    RETRY_AFTER, twice at most, so a job that always fails still costs three runs a day."""
    repo = tmp_path / "bad"
    repo.mkdir()
    counter = repo / "count.txt"
    (repo / "entry.py").write_text(
        "from pathlib import Path\n"
        f"p = Path({str(counter)!r})\n"
        "p.write_text(p.read_text() + 'x' if p.exists() else 'x')\n"
        "raise SystemExit(1)\n"
    )
    job = Job(id="bad", repo=repo, entrypoint="entry.py", trigger="idle", min_interval=timedelta(days=1))
    store_path = tmp_path / "jobs_last_run.json"
    start = datetime(2026, 9, 6, tzinfo=UTC)
    seen = []
    for minutes in (0, 10, 31, 62, 93, 600, 24 * 60 + 94):
        with contextlib.suppress(JobRunError):
            run_all([job], GatePorts(), store_path=store_path,
                    clock=lambda m=minutes: start + timedelta(minutes=m))
        seen.append(len(counter.read_text()))
    assert seen == [1, 1, 2, 3, 3, 3, 4]


def test_a_retry_that_succeeds_clears_the_count(tmp_path):
    repo = tmp_path / "flaky"
    repo.mkdir()
    flag = repo / "flag"
    (repo / "entry.py").write_text(
        "from pathlib import Path\n"
        f"p = Path({str(flag)!r})\n"
        "ok = p.exists()\np.write_text('1')\n"
        "raise SystemExit(0 if ok else 1)\n"
    )
    job = Job(id="flaky", repo=repo, entrypoint="entry.py", trigger="idle", min_interval=timedelta(days=1))
    store_path = tmp_path / "jobs_last_run.json"
    start = datetime(2026, 9, 6, tzinfo=UTC)
    with pytest.raises(JobRunError):
        run_all([job], GatePorts(), store_path=store_path, clock=lambda: start)
    assert json.loads((tmp_path / "jobs_retries.json").read_text()) == {"flaky": 1}
    run_all([job], GatePorts(), store_path=store_path, clock=lambda: start + timedelta(minutes=31))
    assert json.loads((tmp_path / "jobs_retries.json").read_text()) == {}
    run_all([job], GatePorts(), store_path=store_path, clock=lambda: start + timedelta(hours=2))
    assert flag.read_text() == "1"


def test_a_run_that_reports_its_work_is_announced_quietly(tmp_path, monkeypatch):
    """A job writes what it did into `PRONIS_JOB_REPORT`; the runner turns that into
    one Activity row with no toast. A run that writes nothing is not announced."""
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append((a, k)))
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "busy.py").write_text(
        "import os\nfrom pathlib import Path\n"
        "Path(os.environ['PRONIS_JOB_REPORT']).write_text('drafted 10-21-26 11h30\\n')\n"
    )
    (repo / "idle.py").write_text("")
    busy = Job(id="busy", repo=repo, entrypoint="busy.py", trigger="idle")
    idle = Job(id="idle", repo=repo, entrypoint="idle.py", trigger="idle")
    assert run_job(busy, GatePorts()) is True and run_job(idle, GatePorts()) is True
    assert sent == [(("busy finished", "drafted 10-21-26 11h30", "low"), {"quiet": True})]
    assert not list(Path(tempfile.gettempdir()).glob("pronis-job-busy-*"))



def test_anneal_sync_runs_ungated():
    # Gated on afk + battery, a laptop's push never ran in 13 days.
    jobs = {j.id: j for j in load_jobs(Path(runner.__file__).with_name("jobs.toml"))}
    assert jobs["anneal-sync"].gates == ()



def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except (FileNotFoundError, ProcessLookupError):  # reaped between the signal and the read, or mid-read
        return False


def test_manifest_timeout_defaults_to_an_hour_and_is_parsed(tmp_path):
    manifest = _write_manifest(
        tmp_path,
        """
        [jobs.a]
        repo = "r"
        entrypoint = "e.py"
        trigger = "idle"
        timeout = "90s"
        [jobs.b]
        repo = "r"
        entrypoint = "e.py"
        trigger = "idle"
        """,
    )
    jobs = {j.id: j for j in load_jobs(manifest, repos_base=tmp_path)}
    assert jobs["a"].timeout == timedelta(seconds=90)
    assert jobs["b"].timeout == timedelta(hours=1)


def test_a_hung_job_is_killed_with_its_children_and_recorded_failed(tmp_path):
    repo = tmp_path / "hung"
    repo.mkdir()
    grandchild = repo / "grandchild.pid"
    (repo / "entry.py").write_text(
        "import subprocess, sys, time\n"
        "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(grandchild)!r}, 'w').write(str(g.pid))\n"
        "time.sleep(60)\n"
    )
    job = Job(
        id="hung", repo=repo, entrypoint="entry.py", trigger="idle",
        timeout=timedelta(seconds=2),
    )
    started = time.monotonic()
    with pytest.raises(subprocess.CalledProcessError):
        runner._launch(job)
    assert time.monotonic() - started < 20
    pid = int(grandchild.read_text())
    for _ in range(50):
        if not _pid_alive(pid):
            break
        time.sleep(0.1)
    assert not _pid_alive(pid)
    rows = [json.loads(line) for line in runner.JOB_RUNS.read_text().splitlines()]
    assert [r["status"] for r in rows if r["job"] == "hung"] == ["running", "failed"]



def _two_interval_jobs(tmp_path: Path) -> list[Job]:
    return [
        Job(id=name, repo=tmp_path, entrypoint="e.py", trigger="idle",
            min_interval=timedelta(days=1))
        for name in ("first", "second")
    ]


def test_a_job_is_stamped_the_moment_it_runs_so_a_killed_pass_keeps_it(tmp_path, monkeypatch):
    store = tmp_path / "jobs_last_run.json"
    now = datetime(2026, 9, 6, tzinfo=UTC)

    def fake_run_job(job, ports, **kwargs):
        if job.id == "second":
            raise KeyboardInterrupt
        return True

    monkeypatch.setattr(runner, "run_job", fake_run_job)
    with pytest.raises(KeyboardInterrupt):
        run_all(_two_interval_jobs(tmp_path), GatePorts(), store_path=store, clock=lambda: now)
    assert json.loads(store.read_text()) == {"first": now.isoformat()}


def test_a_stamp_written_between_jobs_survives_the_pass(tmp_path, monkeypatch):
    store = tmp_path / "jobs_last_run.json"
    now = datetime(2026, 9, 6, tzinfo=UTC)
    other = datetime(2026, 9, 5, tzinfo=UTC)

    def fake_run_job(job, ports, **kwargs):
        if job.id == "second":
            runner._stamp_last_run(store, "run-now-job", other)
        return True

    monkeypatch.setattr(runner, "run_job", fake_run_job)
    run_all(_two_interval_jobs(tmp_path), GatePorts(), store_path=store, clock=lambda: now)
    assert json.loads(store.read_text()) == {
        "first": now.isoformat(), "second": now.isoformat(), "run-now-job": other.isoformat(),
    }


def test_every_shipped_timer_is_a_job_in_the_manifest(monkeypatch):
    """A systemd timer pronis installs runs a job; the Background panel lists only what
    jobs.toml names, so a timer missing here runs where nobody sees it (git sync, 2026-11-15)."""
    units = Path(runner.__file__).resolve().parent.parent / "machine" / "boot" / "units"
    shipped = {p.name for p in units.glob("pronis*.timer")} - {"pronis-scheduler.timer"}
    assert "pronis-git-sync.timer" in shipped, "no shipped timers found: wrong units folder?"
    monkeypatch.setattr(runner.observe_timer, "owns", lambda: True)
    manifest = runner.load_jobs_table(Path(runner.__file__).with_name("jobs.toml"))
    assert manifest["observe"]["timer"] == manifest["observe"]["independent_timer"]
    named = {spec.get("timer") for spec in manifest.values()}
    assert shipped <= named, f"timers with no jobs.toml entry: {sorted(shipped - named)}"


def test_a_timer_job_is_never_started_by_the_runner(tmp_path):
    manifest = _write_manifest(tmp_path, """
        [jobs.sync]
        timer = "pronis-git-sync.timer"
        trigger = "timer"
        """)
    (tmp_path / "jobs.local.toml").write_text('[jobs.site]\ntimer = "site.timer"\n')
    assert load_jobs(manifest, repos_base=tmp_path) == []


def test_a_command_job_added_on_this_box_runs_in_its_folder(tmp_path):
    """Only jobs.local.toml names it: `command` is what it runs, `workdir` where."""
    manifest = _write_manifest(tmp_path, """
        [jobs.a]
        repo = "pronis"
        entrypoint = "a.py"
        trigger = "idle"
        """)
    work = tmp_path / "site"
    work.mkdir()
    (tmp_path / "jobs.local.toml").write_text(
        f'[jobs.deploy]\ncommand = "pwd > out.txt; echo $PRONIS_RUNNER_JOB >> out.txt"\n'
        f'workdir = "{work.as_posix()}"\nmin_interval = "1d"\n')
    jobs = {j.id: j for j in load_jobs(manifest, repos_base=tmp_path)}
    deploy = jobs["deploy"]
    assert deploy.trigger == "idle" and deploy.min_interval == timedelta(days=1)
    assert deploy.argv[:2] == ["/bin/sh", "-c"]
    assert run_job(deploy, GatePorts()) is True
    assert (work / "out.txt").read_text().split() == [str(work.resolve()), "deploy"]


def test_a_command_job_without_a_folder_runs_in_home(tmp_path):
    manifest = _write_manifest(tmp_path, "")
    (tmp_path / "jobs.local.toml").write_text('[jobs.x]\ncommand = "true"\n')
    assert load_jobs(manifest, repos_base=tmp_path)[0].repo == Path.home().resolve()


def test_a_prompt_job_runs_prompt_job_with_its_prompt_in_the_environment(tmp_path):
    manifest = _write_manifest(tmp_path, "")
    (tmp_path / "jobs.local.toml").write_text(
        '[jobs.ask]\nprompt = "What changed?"\nmodel = "haiku"\nedits = true\n'
        f'workdir = "{tmp_path.as_posix()}"\n')
    (job,) = load_jobs(manifest, repos_base=tmp_path)
    env = dict(job.env)
    assert job.entrypoint == "background/prompt_job.py" and job.repo == tmp_path.resolve()
    assert env["PRONIS_JOB_PROMPT"] == "What changed?" and env["PRONIS_JOB_EDITS"] == "1"
    assert env["PRONIS_JOB_WORKDIR"] == str(tmp_path) and job.model == "haiku"


@pytest.mark.parametrize("body, words", [
    ('command = "x"\nprompt = "y"\nmodel = "haiku"', "not both"),
    ('prompt = "y"', "model tier"),
    ('command = "  "', "non-empty"),
])
def test_a_bad_job_added_on_this_box_is_refused(tmp_path, body, words):
    manifest = _write_manifest(tmp_path, "")
    (tmp_path / "jobs.local.toml").write_text(f"[jobs.bad]\n{body}\n")
    with pytest.raises(JobManifestError, match=words):
        load_jobs(manifest, repos_base=tmp_path)


def test_a_job_with_its_own_change_check_runs_on_it_once_its_cadence_floor_has_passed(tmp_path):
    """bridges-update polls for a release every pass when `change` is ticked (2026-11-25):
    its check, not the shared senses mark, is the gate. The floor still holds: the check used
    to replace it, and myst-update recreated the node twice on 2026-12-19."""
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("change",))
    job = replace(job, min_interval=timedelta(days=1), change_check=("--check",))
    an_hour_ago = datetime(2026, 11, 25, 9, tzinfo=UTC)
    early, blocked = [], []
    soon = GatePorts(job_change=lambda j: early.append(1) or True)
    assert run_job(job, soon, last_run=an_hour_ago, now=an_hour_ago + timedelta(hours=1),
                   on_blocked=blocked.append) is False
    assert blocked == ["min-interval"] and early == [] and not marker.exists()

    now = an_hour_ago + timedelta(days=1, minutes=1)
    shared, asked, reasons = [], [], []
    ports = GatePorts(change=lambda: shared.append(1) or True, job_change=lambda j: asked.append(j.id) or False)
    assert run_job(job, ports, last_run=an_hour_ago, now=now, on_blocked=reasons.append) is False
    assert reasons == ["change"] and asked == ["fake"] and shared == [] and not marker.exists()

    ports.job_change = lambda j: None  # a check that could not answer is not a yes
    assert run_job(job, ports, last_run=an_hour_ago, now=now, on_blocked=reasons.append) is False
    assert reasons == ["change", "change"]

    ports.job_change = lambda j: True
    assert run_job(job, ports, last_run=an_hour_ago, now=now) is True
    assert marker.read_text() == "ran" and shared == []


def test_an_unticked_change_never_runs_the_check_and_the_floor_holds(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("afk",))
    job = replace(job, min_interval=timedelta(days=7), change_check=("--check",))
    last = datetime(2026, 11, 25, 9, tzinfo=UTC)
    asked, reasons = [], []
    ports = GatePorts(job_change=lambda j: asked.append(1) or True)
    assert run_job(job, ports, last_run=last, now=last + timedelta(hours=1), on_blocked=reasons.append) is False
    assert reasons == ["min-interval"] and asked == [] and not marker.exists()


def test_the_change_check_runs_the_entrypoint_with_its_arguments_and_reads_the_exit_code(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "entry.py").write_text(
        "import os, sys\nassert sys.argv[1:] == ['--check'], sys.argv\n"
        "sys.exit(int(os.environ['ANSWER']))\n"
    )
    for answer, expected in (("0", True), ("3", False), ("1", None), ("2", None)):
        job = Job(id="j", repo=repo, entrypoint="entry.py", trigger="idle",
                  change_check=("--check",), env=(("ANSWER", answer),))
        assert runner.run_change_check(job) is expected, answer
    missing = Job(id="j", repo=tmp_path / "gone", entrypoint="entry.py", trigger="idle", change_check=("--check",))
    assert runner.run_change_check(missing) is None


def test_the_manifest_carries_change_check_and_refuses_a_bad_one(tmp_path):
    manifest = _write_manifest(tmp_path, """
        [jobs.polled]
        repo = "pronis"
        entrypoint = "a.py"
        trigger = "idle"
        change_check = ["--check"]
        """)
    (job,) = load_jobs(manifest)
    assert job.change_check == ("--check",)
    assert job.check_argv[1:] == [str(job.script), "--check"]
    bad = _write_manifest(tmp_path, """
        [jobs.polled]
        repo = "pronis"
        entrypoint = "a.py"
        trigger = "idle"
        change_check = "--check"
        """)
    with pytest.raises(JobManifestError, match="change_check"):
        load_jobs(bad)


def test_a_job_that_starts_failing_is_told_once_until_it_works_again(tmp_path, monkeypatch, capsys):
    """pod-meetings, a timer job, failed every two minutes for 22 hours and nobody was told (2026-12-12):
    the panel's row was the only place it showed. A failing job, run by the runner or by its own timer,
    is one notice when it starts failing, none while it keeps failing, and again only after it worked."""
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    results = {"pod-meetings.service": "exit-code"}
    monkeypatch.setattr(runner, "UNIT_RESULT", lambda service: results.get(service))
    manifest = _cli_manifest(tmp_path, ok_exit=0, bad_exit=1)
    manifest.write_text(manifest.read_text() + '\n[jobs.pod-meetings]\ntrigger = "timer"\ntimer = "pod-meetings.timer"\n')

    main(["--manifest", str(manifest)])
    assert sorted(title for title, *_ in sent) == ["bad is failing", "pod-meetings is failing"]
    assert all(urgency == "normal" for *_, urgency in sent), "a failure pops, unlike a quiet finished row"

    sent.clear()
    main(["--manifest", str(manifest)])
    assert sent == [], "still failing: already told"

    results["pod-meetings.service"] = None  # running now: systemd's verdict is pending, nothing changes
    main(["--manifest", str(manifest)])
    results["pod-meetings.service"] = "exit-code"
    main(["--manifest", str(manifest)])
    assert sent == [], "a run in between that failed again is the same streak"

    results["pod-meetings.service"] = "success"
    main(["--manifest", str(manifest)])
    results["pod-meetings.service"] = "exit-code"
    main(["--manifest", str(manifest)])
    assert [title for title, *_ in sent] == ["pod-meetings is failing"], "it worked in between: told again"


def test_a_skipped_turn_between_two_failed_runs_is_the_same_streak(tmp_path, monkeypatch):
    """prospect-news timed out, waited out its retry gap and timed out again three times a night
    (2026-12-13): each skip in between cleared it from the failing list, so every retry sent a new
    notice. Only a run that worked ends a streak; a skip says nothing about whether the job works."""
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    manifest = tmp_path / "jobs.toml"
    manifest.write_text('[jobs.news]\ntrigger = "idle"\nargv = ["true"]\n')
    now = runner._utcnow()

    runner._notice_failing(manifest, {"news": "FAILED"}, now)
    runner._notice_failing(manifest, {"news": "skipped (retry wait)"}, now)
    runner._notice_failing(manifest, {"news": "FAILED"}, now)
    assert [title for title, *_ in sent] == ["news is failing"], "a skip in between is the same streak"

    runner._notice_failing(manifest, {"news": "ran"}, now)
    runner._notice_failing(manifest, {"news": "FAILED"}, now)
    assert [title for title, *_ in sent] == ["news is failing"] * 2, "it worked in between: told again"


def test_every_store_the_runner_writes_beside_its_manifest_is_ignored_by_git():
    """The runner writes its stores next to `jobs.toml`, inside the checkout: one missing from
    `.gitignore` leaves the live checkout dirty and fails the root gate run there."""
    names = {value for key, value in vars(runner).items() if key.endswith("_STORE")} | {"jobs_last_run.json"}
    assert len(names) >= 4
    repo = Path(runner.__file__).resolve().parent.parent
    for name in sorted(names):
        path = f"background/{name}"
        ignored = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", "--no-index", path])
        assert ignored.returncode == 0, f"{path} is not in .gitignore"


# The owner's own work on the model box (2026-12-14: a two-hour Red Team scan held the Tiiny,
# prospect-event and morning-brief waited for it to their kill and read FAILED).

def test_the_owner_hold_is_read_from_context_as_the_scheduler(tmp_path, monkeypatch):
    _write_token_store(tmp_path, monkeypatch, scheduler="sched-secret")
    seen: list = []
    held = b'{"card": {"owner_holds": false}, "boxes": {"tiiny": {"owner_holds": true}}}'
    assert runner.owner_holds_model(urlopen=_urlopen_returning(held, seen=seen)) is True
    assert seen[0].full_url.endswith("/v1/guests/queue")
    assert seen[0].get_header("Authorization") == "Bearer sched-secret"
    free = b'{"card": {"owner_holds": true}, "boxes": {"tiiny": {"owner_holds": false}}}'
    # A job goes to the box when one is listed: his chat on the laptop's card does not hold it.
    assert runner.owner_holds_model(urlopen=_urlopen_returning(free)) is False
    no_box = b'{"card": {"owner_holds": true}, "boxes": {}}'
    assert runner.owner_holds_model(urlopen=_urlopen_returning(no_box)) is True
    # A context from before the flag (403 to the scheduler), or one down: unknown.
    refused = urllib.error.HTTPError("u", 403, "forbidden", {}, None)
    assert runner.owner_holds_model(urlopen=_urlopen_raising(refused)) is None
    assert runner.owner_holds_model(urlopen=_urlopen_returning(b'{"card": {}}')) is None


def test_a_model_job_waits_while_the_owner_holds_the_model(tmp_path):
    job, marker = _entrypoint_job(tmp_path, trigger="idle", gates=("battery",))
    job = replace(job, model="ctx-any-local")
    held = GatePorts(owner_holds_model=lambda: True)
    with pytest.raises(TickBlocked, match="model-box"):
        check_job_gates(job, held)
    assert run_job(job, held) is False and not marker.exists()
    # A job that calls no model never asks; unknown (an older context) runs as before.
    check_job_gates(replace(job, model=""), held)
    assert run_job(job, GatePorts(owner_holds_model=lambda: None)) is True and marker.exists()


def test_a_model_job_cut_while_the_owner_holds_the_model_waits_and_is_not_failed(tmp_path):
    repo = tmp_path / "slow"
    repo.mkdir()
    (repo / "entry.py").write_text("import time\ntime.sleep(60)\n")
    job = Job(id="slow", repo=repo, entrypoint="entry.py", trigger="idle", gates=("battery",),
              model="ctx-any-local", timeout=timedelta(seconds=1), min_interval=timedelta(minutes=30))
    asks = iter([False, True])  # free when it starts, held by the time it is cut
    reasons: dict[str, str] = {}
    store = tmp_path / "jobs_last_run.json"
    results = run_all([job], GatePorts(owner_holds_model=lambda: next(asks)),
                      store_path=store, skip_reasons=reasons)
    assert results == {"slow": False} and reasons == {"slow": "model-box"}
    rows = [json.loads(line) for line in runner.JOB_RUNS.read_text().splitlines()]
    assert [r["status"] for r in rows if r["job"] == "slow"] == ["running", "waited"]
    assert "slow" not in json.loads(store.read_text() if store.exists() else "{}")  # next pass asks again


def _no_cleared_model_job(tmp_path, exit_code="75"):
    repo = tmp_path / "briefing"
    repo.mkdir()
    marker = tmp_path / "answered"
    # Exits 75 until the marker's absence ends: the model box away, then back.
    (repo / "entry.py").write_text(
        "import os, sys\nfrom pathlib import Path\n"
        f"m = Path({str(marker)!r})\n"
        f"sys.exit(0 if m.exists() and os.environ['PRONIS_RUNNER_KIND'] == 'human' else {exit_code})\n")
    job = Job(id="briefing", repo=repo, entrypoint="entry.py", trigger="idle", kind="human",
              min_interval=timedelta(hours=6), timeout=timedelta(seconds=30))
    return job, marker


def test_a_job_no_cleared_model_can_serve_waits_then_runs_when_one_is_back(tmp_path):
    job, back = _no_cleared_model_job(tmp_path)
    reasons: dict[str, str] = {}
    store = tmp_path / "jobs_last_run.json"
    away = run_all([job], GatePorts(), store_path=store, skip_reasons=reasons)
    # Not failed (no JobRunError), not stamped as run, and said in words the panel shows.
    assert away == {"briefing": False}
    assert reasons == {"briefing": "waiting for a model cleared for human work"}
    rows = [json.loads(line) for line in runner.JOB_RUNS.read_text().splitlines()]
    assert [r["status"] for r in rows if r["job"] == "briefing"] == ["running", "waited"]
    assert "briefing" not in json.loads(store.read_text() if store.exists() else "{}")
    retries = tmp_path / runner.RETRIES_STORE  # no failure was counted
    assert "briefing" not in (json.loads(retries.read_text()) if retries.exists() else {})
    back.write_text("up")  # the inference box returns: the next pass runs it
    assert run_all([job], GatePorts(), store_path=store) == {"briefing": True}
    assert "briefing" in json.loads(store.read_text())


def test_exit_75_from_a_job_with_no_kind_is_still_a_failure(tmp_path):
    job, _ = _no_cleared_model_job(tmp_path)
    with pytest.raises(JobRunError):
        run_all([replace(job, kind="")], GatePorts())


def test_a_job_waiting_for_a_model_is_told_once_and_the_status_is_not_a_failure(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    manifest = tmp_path / "jobs.toml"
    start = datetime(2026, 12, 26, 20, tzinfo=UTC)
    waiting = {"week-review": "skipped (waiting for a model cleared for human work)"}
    runner._notice_held(manifest, waiting, start, 3)
    runner._notice_held(manifest, waiting, start + timedelta(days=2), 3)
    assert sent == []
    runner._notice_held(manifest, waiting, start + timedelta(days=3), 3)
    runner._notice_held(manifest, waiting, start + timedelta(days=4), 3)
    assert len(sent) == 1 and "waiting for a model" in sent[0][0] and "human work" in sent[0][1]
    runner._notice_held(manifest, {"week-review": "ran"}, start + timedelta(days=5), 3)
    runner._notice_held(manifest, waiting, start + timedelta(days=6), 3)
    assert len(sent) == 1  # the clock restarted
    # Waiting is a skip, so it never raises the "is failing" notice.
    assert not any(s.startswith("FAILED") for s in waiting.values())


def _real_work_summary(tmp_path, monkeypatch, exit_code="75"):
    """The shipped `work-summary` entry (its real gates, kind and cadence), its script swapped
    for one that exits 75 until the marker exists."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    manifest = tmp_path / "jobs.toml"
    manifest.write_text(Path(__file__).with_name("jobs.toml").read_text())
    shipped = {j.id: j for j in load_jobs(manifest)}["work-summary"]
    stub, marker = _no_cleared_model_job(tmp_path, exit_code)
    job = replace(shipped, repo=stub.repo, entrypoint=stub.entrypoint)
    assert job.kind == "human" and {"afk", "change", "battery"} <= set(job.gates)
    return manifest, job, marker


def _evening():
    return datetime.now().astimezone().replace(hour=18, minute=0, second=0, microsecond=0)


def test_a_briefing_that_waited_for_a_model_still_runs_when_the_change_marker_was_spent(tmp_path, monkeypatch):
    # The change gate stamps its marker on its yes, so the pass that waited spent the only
    # change there was: the next pass reads "nothing changed" and, without the owed retry, the
    # briefing would not run until something else changed.
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    manifest, job, back = _real_work_summary(tmp_path, monkeypatch)
    changes = iter([True])  # the marker: yes once, then nothing new
    ports = GatePorts(change=lambda: next(changes, False))  # the shipped cap: a wait is never a failure
    store = tmp_path / "jobs_last_run.json"
    start = _evening()

    def one_pass(at):
        reasons: dict[str, str] = {}
        results = run_all([job], ports, store_path=store, skip_reasons=reasons, clock=lambda: at)
        statuses = {j: "ran" if ran else f"skipped ({reasons[j]})" for j, ran in results.items()}
        runner._notice_held(manifest, statuses, at, 1)
        return statuses["work-summary"]

    waiting = "skipped (waiting for a model cleared for human work)"
    assert one_pass(start) == waiting
    assert one_pass(start + timedelta(minutes=5)) == waiting  # change says no now; still owed
    held = json.loads((tmp_path / runner.HELD_STORE).read_text())
    assert "work-summary" in held  # the clock was not stopped by a change skip
    # Two days of waiting, past the one-day cap: each wait restarts the cap's count.
    assert one_pass(start + timedelta(days=1, minutes=5)) == waiting
    assert one_pass(start + timedelta(days=2)) == waiting
    assert [n[0] for n in sent] == ["work-summary is waiting for a model"]
    back.write_text("up")
    assert one_pass(start + timedelta(days=2, minutes=10)) == "ran"
    assert "work-summary" not in json.loads((tmp_path / runner.WAITING_STORE).read_text())
    # Ran: the debt is paid, so a pass with nothing changed is the plain skip again.
    assert one_pass(start + timedelta(days=2, hours=2)) == "skipped (change)"


def test_an_owed_briefing_is_still_held_by_the_other_gates(tmp_path, monkeypatch):
    _, job, back = _real_work_summary(tmp_path, monkeypatch)
    changes = iter([True])
    away = {"on": True}
    ports = GatePorts(change=lambda: next(changes, False), afk=lambda: away["on"])
    store = tmp_path / "jobs_last_run.json"
    at = _evening()
    reasons: dict[str, str] = {}
    run_all([job], ports, store_path=store, skip_reasons=reasons, clock=lambda: at)
    assert reasons["work-summary"].startswith("waiting for a model")
    back.write_text("up")
    away["on"] = False  # he is back at the desk: afk says no, owed or not
    run_all([job], ports, store_path=store, skip_reasons=reasons, clock=lambda: at + timedelta(minutes=5))
    assert reasons["work-summary"] == "afk"


def test_run_now_waiting_branch(tmp_path, monkeypatch, capsys):
    manifest, job, back = _real_work_summary(tmp_path, monkeypatch)
    monkeypatch.setattr(runner, "load_jobs", lambda path: [job])
    runner._notice_held(manifest, {"work-summary": "skipped (waiting for a model cleared for human work)"},
                        _evening(), 1)
    assert runner.run_now(manifest, "work-summary") == 1
    assert "waiting for a model cleared for human work" in capsys.readouterr().err
    held = json.loads((tmp_path / runner.HELD_STORE).read_text())
    assert "work-summary" in held  # it did nothing, so the clock runs on
    assert "work-summary" not in json.loads((tmp_path / "jobs_last_run.json").read_text()
                                            if (tmp_path / "jobs_last_run.json").exists() else "{}")
    back.write_text("up")
    assert runner.run_now(manifest, "work-summary") == 0
    assert "work-summary" not in json.loads((tmp_path / runner.HELD_STORE).read_text())


def test_main_writes_the_waiting_status_for_a_briefing(tmp_path, monkeypatch):
    manifest, job, _ = _real_work_summary(tmp_path, monkeypatch)
    monkeypatch.setattr(runner, "build_gate_ports", lambda dream_toml: GatePorts(change=lambda: True))
    monkeypatch.setattr(runner, "load_jobs", lambda path: [replace(job, start=None)])  # main reads the real clock
    assert runner.main(["--manifest", str(manifest)]) == 0
    status = json.loads((tmp_path / runner.STATUS_STORE).read_text())
    assert status["work-summary"]["status"] == "skipped (waiting for a model cleared for human work)"


def test_a_briefing_whose_named_model_is_not_cleared_fails_loudly_and_never_waits(tmp_path, monkeypatch):
    # Exit 76: surface's `llm.NOT_CLEARED_NAMED_EXIT`, a model the panel names outright was refused.
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    manifest, job, _ = _real_work_summary(tmp_path, monkeypatch, exit_code="76")
    job = replace(job, model="gemma-3-4b", start=None)
    monkeypatch.setattr(runner, "build_gate_ports", lambda dream_toml: GatePorts(change=lambda: True))
    monkeypatch.setattr(runner, "load_jobs", lambda path: [job])
    (tmp_path / "elsewhere").mkdir()
    with pytest.raises(JobRunError):  # a failure, not a wait
        run_all([job], GatePorts(), store_path=tmp_path / "elsewhere" / "jobs_last_run.json")
    assert not (tmp_path / "elsewhere" / runner.WAITING_STORE).exists()
    assert runner.main(["--manifest", str(manifest)]) == 0
    status = json.loads((tmp_path / runner.STATUS_STORE).read_text())
    assert status["work-summary"]["status"] == "FAILED"
    assert len(sent) == 1 and sent[0][0] == "work-summary is failing"
    assert "gemma-3-4b is not cleared for human work" in sent[0][1]
    assert "Background panel" in sent[0][1] and "clearance panel" in sent[0][1]


def _owed(tmp_path):
    path = tmp_path / runner.WAITING_STORE
    return set(json.loads(path.read_text())) if path.exists() else set()


def _scripted_job(tmp_path):
    """A briefing whose exit status is whatever the `code` file says."""
    job, _ = _no_cleared_model_job(tmp_path)
    (job.repo / "entry.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        f"sys.exit(int(Path({str(tmp_path / 'code')!r}).read_text()))\n")
    return job


def test_run_now_that_ran_a_waiting_briefing_settles_what_it_owed(tmp_path, monkeypatch):
    job, back = _no_cleared_model_job(tmp_path)
    manifest = tmp_path / "jobs.toml"
    monkeypatch.setattr(runner, "load_jobs", lambda path: [job])
    run_all([job], GatePorts(), store_path=tmp_path / "jobs_last_run.json")
    assert _owed(tmp_path) == {"briefing"}
    back.write_text("up")
    assert runner.run_now(manifest, "briefing") == 0
    # Left owed, the next pass after min_interval would skip the change gate and run it again unchanged.
    assert _owed(tmp_path) == set()


def test_a_plain_failure_keeps_a_waiting_briefing_owed_and_exit_76_settles_it(tmp_path, monkeypatch):
    job = _scripted_job(tmp_path)
    store = tmp_path / "jobs_last_run.json"
    manifest = tmp_path / "jobs.toml"
    monkeypatch.setattr(runner, "load_jobs", lambda path: [job])
    code = tmp_path / "code"
    code.write_text("75")
    run_all([job], GatePorts(), store_path=store)
    assert _owed(tmp_path) == {"briefing"}
    code.write_text("1")  # up again, but the script itself breaks: its change is still spent
    with pytest.raises(JobRunError):
        run_all([job], GatePorts(), store_path=store, clock=lambda: _evening() + timedelta(hours=7))
    assert _owed(tmp_path) == {"briefing"}
    assert runner.run_now(manifest, "briefing") == 1
    assert _owed(tmp_path) == {"briefing"}
    code.write_text("76")
    assert runner.run_now(manifest, "briefing") == 1
    assert _owed(tmp_path) == set()
    code.write_text("75")
    run_all([job], GatePorts(), store_path=store)
    code.write_text("76")
    with pytest.raises(JobRunError):
        run_all([job], GatePorts(), store_path=store, clock=lambda: _evening() + timedelta(days=1))
    assert _owed(tmp_path) == set()


def test_an_unreadable_waiting_store_is_announced_once_and_never_overwritten(tmp_path, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    store = tmp_path / "jobs_last_run.json"
    waiting = tmp_path / runner.WAITING_STORE
    marker = tmp_path / (runner.WAITING_STORE + ".noticed")
    # Not JSON, not an object, and bytes that are not UTF-8 at all.
    for bad in (b"{not json", b"[1, 2]", b"\xff\xfe\x00bad"):
        waiting.write_bytes(bad)
        sent.clear()
        assert runner._load_owed(store) == set()
        assert runner._load_owed(store) == set()
        runner._set_owed(store, "briefing", True)
        assert waiting.read_bytes() == bad
        assert len(sent) == 1 and "unreadable" in sent[0][0]
        assert capsys.readouterr().err.count("unreadable") == 1  # once per pass, not per touch
        assert marker.exists()
        waiting.write_text("{}")  # repaired: the marker goes, so a later break is announced afresh
        assert runner._load_owed(store) == set()
        assert not marker.exists()
    runner._set_owed(store, "briefing", True)
    assert runner._load_owed(store) == {"briefing"}


def test_a_waiting_store_that_is_not_utf8_does_not_kill_the_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: None)
    job, _ = _no_cleared_model_job(tmp_path)
    store = tmp_path / "jobs_last_run.json"
    (tmp_path / runner.WAITING_STORE).write_bytes(b"\xff\xfe\x00bad")
    statuses = run_all([job], GatePorts(), store_path=store)
    assert statuses and (tmp_path / runner.WAITING_STORE).read_bytes() == b"\xff\xfe\x00bad"


def test_concurrent_owed_writes_lose_no_update(tmp_path):
    import threading
    store = tmp_path / "jobs_last_run.json"
    ids = [f"job-{n}" for n in range(24)]
    threads = [threading.Thread(target=runner._set_owed, args=(store, job_id, True)) for job_id in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert _owed(tmp_path) == set(ids)


def test_a_pass_forgets_owed_jobs_that_left_the_manifest_or_were_switched_off(tmp_path):
    job, _ = _no_cleared_model_job(tmp_path)
    store = tmp_path / "jobs_last_run.json"
    for job_id in ("briefing", "gone", "off"):
        runner._set_owed(store, job_id, True)
    run_all([job, replace(job, id="off", enabled=False)], GatePorts(), store_path=store)
    assert _owed(tmp_path) == {"briefing"}


def test_the_named_model_notice_does_not_invent_a_model_and_reaches_a_job_already_failing(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    manifest = tmp_path / "jobs.toml"
    manifest.write_text("")
    failed = {"briefing": "FAILED"}
    now = _evening()
    runner._notice_failing(manifest, failed, now)  # a plain failure, told once
    runner._notice_failing(manifest, failed, now, {})
    assert len(sent) == 1
    reason = "x is not cleared for human work"
    runner._notice_failing(manifest, failed, now, {"briefing": reason})  # now a refusal he must act on
    runner._notice_failing(manifest, failed, now, {"briefing": reason})  # still, but already told
    assert [a[1] for a in sent[1:]] == [reason]
    runner._notice_failing(manifest, {"briefing": "ran"}, now)
    assert not (tmp_path / runner.FAILING_STORE).read_text().strip("{} \n")


def test_a_refusal_mark_survives_a_skipped_pass_so_a_retry_is_not_told_again(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    manifest = tmp_path / "jobs.toml"
    manifest.write_text("")
    now = _evening()
    reason = {"briefing": "x is not cleared for human work"}
    runner._notice_failing(manifest, {"briefing": "FAILED"}, now, reason)
    runner._notice_failing(manifest, {"briefing": "skipped (min-interval)"}, now)  # between retries
    runner._notice_failing(manifest, {"briefing": "FAILED"}, now, reason)
    assert len(sent) == 1
    runner._notice_failing(manifest, {"briefing": "ran"}, now)  # judged and fine: forgotten
    runner._notice_failing(manifest, {"briefing": "FAILED"}, now, reason)
    assert len(sent) == 2


def _owed_since(tmp_path, ago):
    (tmp_path / runner.WAITING_STORE).write_text(  # on the pass's own clock, never real time
        json.dumps({"briefing": {"since": (_evening() - ago).isoformat(),
                                 "failing_since": (_evening() - ago).isoformat()}}))


def test_a_job_that_keeps_failing_while_owed_stops_skipping_the_change_gate_after_the_cap(tmp_path):
    job, _ = _no_cleared_model_job(tmp_path)  # a run within the cap waits (exits 75); past it, none starts
    job = replace(job, gates=("change",))
    store = tmp_path / "jobs_last_run.json"
    ports = GatePorts(change=lambda: False)

    def one_pass(owed_for, cap=None):
        _owed_since(tmp_path, owed_for)
        reasons: dict[str, str] = {}
        extra = {} if cap is None else {"owed_retry_days": cap}
        run_all([job], GatePorts(change=lambda: False, **extra), store_path=store,
                skip_reasons=reasons, clock=_evening)
        return reasons["briefing"]

    assert ports.owed_retry_days == 1.0  # the shipped default
    assert one_pass(timedelta(hours=3)) == "waiting for a model cleared for human work"
    assert one_pass(timedelta(days=2)) == "change"  # past the cap: the gate applies again
    assert "briefing" not in _owed(tmp_path)
    assert one_pass(timedelta(days=2), cap=3) == "waiting for a model cleared for human work"
    assert one_pass(timedelta(hours=3), cap=0.1) == "change"


def test_the_owed_cap_runs_on_the_injected_clock_and_reads_it_once_per_job(tmp_path):
    job, _ = _no_cleared_model_job(tmp_path)
    job = replace(job, gates=("change",))
    fake = datetime(2031, 5, 1, 18, tzinfo=UTC)  # years from real time: only the injected clock can judge
    calls = []

    def clock():
        calls.append(1)
        return fake

    def one_pass(since):
        (tmp_path / runner.WAITING_STORE).write_text(json.dumps(
            {"briefing": {"since": since.isoformat(), "failing_since": since.isoformat()}}))
        reasons: dict[str, str] = {}
        calls.clear()
        run_all([job], GatePorts(change=lambda: False), store_path=tmp_path / "jobs_last_run.json",
                skip_reasons=reasons, clock=clock)
        return reasons["briefing"], len(calls)

    assert one_pass(fake - timedelta(hours=3)) == ("waiting for a model cleared for human work", 1)
    assert one_pass(fake - timedelta(days=2)) == ("change", 1)


def _fake_pass(tmp_path, entry, gates=("change",)):
    job, _ = _no_cleared_model_job(tmp_path)
    job = replace(job, gates=gates)
    fake = datetime(2031, 5, 1, 18, tzinfo=UTC)
    if entry is not None:
        (tmp_path / runner.WAITING_STORE).write_text(json.dumps({"briefing": entry}))
    run_all([job], GatePorts(change=lambda: False), store_path=tmp_path / "jobs_last_run.json", clock=lambda: fake)
    return fake, json.loads((tmp_path / runner.WAITING_STORE).read_text())


def test_another_waiting_pass_restamps_an_owed_jobs_since(tmp_path):
    # The cap is for plain failures, which pay a model call; waiting pays none, so it never ages a debt.
    old = datetime(2031, 5, 1, 12, tzinfo=UTC).isoformat()
    fake, after = _fake_pass(tmp_path, {"since": old})
    assert after == {"briefing": {"since": fake.isoformat()}}


def test_a_debt_held_by_other_gates_past_the_cap_is_kept(tmp_path):
    # Waited, then held by busy, sessions or away for a weekend: no run failed, so nothing ages it.
    fake = datetime(2031, 5, 1, 18, tzinfo=UTC)
    _, after = _fake_pass(tmp_path, {"since": (fake - timedelta(days=3)).isoformat()})
    assert after == {"briefing": {"since": fake.isoformat()}}  # still owed: it ran, waited, restamped


def test_a_plain_failure_while_owed_starts_the_cap_once_and_a_wait_clears_it(tmp_path):
    job, _ = _no_cleared_model_job(tmp_path, exit_code="1")
    job = replace(job, gates=("change",))
    store = tmp_path / "jobs_last_run.json"
    first = datetime(2031, 5, 1, 18, tzinfo=UTC)
    runner._set_owed(store, "briefing", True, first - timedelta(hours=1))

    def one_pass(at):
        with pytest.raises(runner.JobRunError):
            run_all([job], GatePorts(change=lambda: False), store_path=store, clock=lambda: at)
        store.unlink(missing_ok=True)  # forget the stamp: the next pass is due again
        return json.loads((tmp_path / runner.WAITING_STORE).read_text())["briefing"]

    assert one_pass(first)["failing_since"] == first.isoformat()
    assert one_pass(first + timedelta(hours=7))["failing_since"] == first.isoformat()  # not restarted
    (tmp_path / runner.WAITING_STORE).write_text(json.dumps(  # hand-edited null: stamped, not uncapped
        {"briefing": {"since": first.isoformat(), "failing_since": None}}))
    assert one_pass(first + timedelta(hours=8))["failing_since"] == (first + timedelta(hours=8)).isoformat()
    runner._set_owed(store, "briefing", True, first + timedelta(hours=9))  # the model went away again
    assert "failing_since" not in runner._read_owed(tmp_path / runner.WAITING_STORE)["briefing"]


def test_a_new_debt_is_stamped_on_the_pass_clock(tmp_path):
    fake, after = _fake_pass(tmp_path, None, gates=())  # nothing to gate on: it runs, finds no model, waits
    assert after == {"briefing": {"since": fake.isoformat()}}


@pytest.mark.parametrize("entry", [{}, {"since": "yesterday-ish"}, "x"])
def test_an_entry_with_no_usable_since_is_dropped_and_named_on_stderr(tmp_path, capsys, entry):
    _, after = _fake_pass(tmp_path, entry)
    assert "briefing: its waiting entry has no usable `since` or `failing_since`" in capsys.readouterr().err
    assert after == {}  # dropped: the change gate applies again


def test_the_owed_cap_is_bounded_so_a_huge_value_cannot_overflow_timedelta(tmp_path):
    from dream_tick import MAX_OWED_RETRY_DAYS, load_gate_adapters
    toml = (Path(__file__).parent / "dream.toml").read_text()
    path = tmp_path / "dream.toml"
    for bad in (MAX_OWED_RETRY_DAYS + 1, 1e10):
        path.write_text(toml.replace("owed_retry_days = 1", f"owed_retry_days = {bad}"))
        with pytest.raises(GateConfigError, match="owed_retry_days"):
            load_gate_adapters(path, repos_base=tmp_path)
    path.write_text(toml.replace("owed_retry_days = 1", f"owed_retry_days = {MAX_OWED_RETRY_DAYS}"))
    assert load_gate_adapters(path, repos_base=tmp_path).owed_retry_days == MAX_OWED_RETRY_DAYS
    timedelta(days=MAX_OWED_RETRY_DAYS)  # the largest accepted value is a valid timedelta


def test_dream_toml_states_the_default_owed_cap(tmp_path):
    from dream_tick import OWED_RETRY_DAYS
    toml = (Path(__file__).parent / "dream.toml").read_text()
    assert f"owed_retry_days = {OWED_RETRY_DAYS:g}\n" in toml
    assert GatePorts().owed_retry_days == OWED_RETRY_DAYS


def test_the_owed_cap_is_a_setting_read_from_dream_toml(tmp_path):
    from dream_tick import load_gate_adapters
    toml = (Path(__file__).parent / "dream.toml").read_text()
    assert "owed_retry_days" in toml
    path = tmp_path / "dream.toml"
    path.write_text(toml.replace("owed_retry_days = 1", "owed_retry_days = 2.5"))
    assert load_gate_adapters(path, repos_base=tmp_path).owed_retry_days == 2.5
    path.write_text(toml.replace("owed_retry_days = 1\n", ""))
    assert load_gate_adapters(path, repos_base=tmp_path).owed_retry_days == 1.0


def test_exit_76_on_a_job_with_no_model_set_names_none(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(runner, "NOTIFY", lambda *a, **k: sent.append(a))
    manifest, job, _ = _real_work_summary(tmp_path, monkeypatch, exit_code="76")
    job = replace(job, model="", start=None)
    monkeypatch.setattr(runner, "build_gate_ports", lambda dream_toml: GatePorts(change=lambda: True))
    monkeypatch.setattr(runner, "load_jobs", lambda path: [job])
    assert runner.main(["--manifest", str(manifest)]) == 0
    assert sent[0][1].startswith("The model this job names is not cleared for human work")
