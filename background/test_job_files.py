"""The Background jobs' settings and state leave the checkout once setup asked, whole or not at all (D.218)."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import runner
import trust
from background import job_files

STATE = {"jobs_last_run.json": '{"news": "2026-12-28T19:37:02+00:00"}', "jobs_status.json": '{"news": {"status": "ran"}}',
         "jobs_memory.json": '{"news": [["2026-12-28T19:37:02+00:00", 0.2]]}', "jobs_retries.json": "{}",
         "jobs_held.json": "{}", "jobs_waiting.json": "{}", "jobs_waiting.json.noticed": "", "jobs_failing.json": "{}"}
SWITCHES = '# mine\n[jobs.news]\nenabled = false\n'


@pytest.fixture
def box(tmp_path, monkeypatch):
    """An installed box: the root link, a manifest, and the files the last release left beside it."""
    monkeypatch.setenv("HOME", str(tmp_path))
    background = tmp_path / "checkout/background"
    background.mkdir(parents=True)
    link = tmp_path / ".local/share/pronis/root"
    link.parent.mkdir(parents=True)
    link.symlink_to(background.parent)
    manifest = background / "jobs.toml"
    manifest.write_text(f'[jobs.news]\nrepo = "{background}"\nentrypoint = "x.py"\ntrigger = "idle"\n'
                        'gates = []\nmin_interval = "1d"\n')
    manifest.with_name("dream.toml").write_text("[operator.gates]\n")
    manifest.with_name("jobs.local.toml").write_text(SWITCHES)
    manifest.with_name("jobs.local.toml").chmod(0o600)
    for name, text in STATE.items():
        manifest.with_name(name).write_text(text)
    manifest.with_name("jobs.local.toml.lock").touch()
    manifest.with_name("jobs_orphan.json.lock").touch()
    monkeypatch.setattr(job_files, "OLD_CODE", lambda root: "")
    return manifest


def places(tmp_path):
    return tmp_path / ".config/pronis/jobs.local.toml", tmp_path / ".local/state/pronis/jobs"


def older_release_saves(path, text):
    """As it does, by renaming over the path: a link there becomes its own file, what it named is untouched."""
    new = path.with_name(path.name + ".tmp")
    new.write_text(text)
    os.replace(new, path)


def test_an_update_alone_moves_nothing(box):
    assert job_files.move(box) == []
    assert job_files.settings(box) == box.with_name("jobs.local.toml")
    assert job_files.state(box) == box.parent


def test_setup_asks_and_the_next_pass_moves_everything(box, tmp_path, monkeypatch):
    said = subprocess.run([sys.executable, job_files.__file__, "ask"], capture_output=True, text=True,
                          env={**os.environ, "HOME": str(tmp_path)}, check=True).stdout
    assert "~/.config/pronis/jobs.local.toml" in said and "~/.local/state/pronis/jobs" in said
    assert job_files.state(box) == box.parent, "asking alone moves nothing"

    monkeypatch.setattr(runner, "build_gate_ports", lambda dream: runner.GatePorts())
    monkeypatch.setattr(runner, "_launch", lambda *a, **k: pytest.fail("a switched-off job ran"))
    assert runner.main(["--manifest", str(box)]) == 0

    overlay, state = places(tmp_path)
    assert overlay.read_text() == SWITCHES and overlay.stat().st_mode & 0o777 == 0o600
    assert (state / "jobs_last_run.json").read_text() == STATE["jobs_last_run.json"]
    assert json.loads((state / "jobs_status.json").read_text())["news"]["status"] == "skipped (disabled)"
    assert trust.configured_jobs_table(box)["news"]["enabled"] is False

    # The pass after it leaves only links, so nothing of the box's is left in the checkout.
    assert runner.main(["--manifest", str(box)]) == 0
    assert all(p.suffix in (".toml", ".json") for p in box.parent.iterdir()), "git ignores no other name"
    assert sorted(p.name for p in box.parent.iterdir() if not p.is_symlink()) == ["dream.toml", "jobs.toml"]


@pytest.mark.parametrize("switched_before", [True, False])
def test_a_box_put_back_on_the_release_before_keeps_its_switches_and_history(box, tmp_path, switched_before):
    """The merge reverted on main: that release knows only the files beside the manifest."""
    old_place = box.with_name("jobs.local.toml")
    if not switched_before:
        old_place.unlink()
    job_files.ask(box)
    job_files.move(box)
    assert job_files.move(box) == []
    overlay, state = places(tmp_path)
    if not switched_before:
        assert not old_place.exists()
        overlay.write_text(SWITCHES)
    assert old_place.read_text() == SWITCHES
    (state / "jobs_last_run.json").write_text("newer")
    assert box.with_name("jobs_last_run.json").read_text() == "newer"
    assert job_files.move(box) == [], "a link is not a leftover"

    older_release_saves(old_place, "[jobs.news]\nenabled = true\n")
    assert overlay.read_text() == SWITCHES
    assert str(old_place) in job_files.move(box)[0]


def test_links_lost_or_not_made_yet_are_there_after_the_next_pass(box, tmp_path):
    job_files.ask(box)
    job_files.move(box)
    job_files.move(box)
    for link in [p for p in box.parent.iterdir() if p.is_symlink()]:
        link.unlink()  # git clean -fdX
    state = places(tmp_path)[1]
    (state / "jobs_new.json").write_text("first written after the move")
    assert job_files.move(box) == []
    assert box.with_name("jobs.local.toml").read_text() == SWITCHES
    assert {p.name for p in box.parent.glob("jobs_*.json")} == {p.name for p in state.glob("jobs_*.json")}
    assert box.with_name("jobs_new.json").read_text() == "first written after the move"


def test_a_checkout_that_refuses_links_is_still_tidied(box, monkeypatch):
    job_files.ask(box)
    job_files.move(box)
    monkeypatch.setattr(Path, "symlink_to", lambda *a, **k: (_ for _ in ()).throw(PermissionError("no links here")))
    assert job_files.move(box) == [] and job_files.move(box) == []
    assert not job_files._marker().stat().st_size
    assert sorted(p.name for p in box.parent.iterdir()) == ["dream.toml", "jobs.toml"]


def test_the_old_place_always_holds_the_switches_while_it_is_tidied(box, monkeypatch):
    job_files.ask(box)
    job_files.move(box)
    seen, real = [], os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (
        seen.append(box.with_name("jobs.local.toml").read_text()), real(a, b),
        seen.append(box.with_name("jobs.local.toml").read_text())))
    job_files.move(box)
    assert seen and set(seen) == {SWITCHES}


def test_settings_that_were_a_link_of_the_owners_become_ours(box, tmp_path):
    dotfiles = tmp_path / "dotfiles.toml"
    box.with_name("jobs.local.toml").rename(dotfiles)
    box.with_name("jobs.local.toml").symlink_to(dotfiles)
    job_files.ask(box)
    job_files.move(box)
    assert job_files.move(box) == []
    places(tmp_path)[0].write_text("[jobs.news]\nenabled = true\n")
    assert job_files.move(box) == [], "a switch in the panel is no leftover"
    assert box.with_name("jobs.local.toml").read_text() == "[jobs.news]\nenabled = true\n"
    assert dotfiles.read_text() == SWITCHES


def test_a_leftover_is_said_once_however_the_panel_changes(box, tmp_path):
    job_files.ask(box)
    job_files.move(box)
    job_files.move(box)
    older_release_saves(box.with_name("jobs.local.toml"), "[jobs.news]\nenabled = true\n")
    said = []
    for text in ("a = 1", "[jobs.news]\nenabled = true\n", "a = 1"):
        places(tmp_path)[0].write_text(text)
        said += job_files.move(box)
    assert len(said) == 1


def test_a_tidy_cut_off_after_its_links_raises_no_false_alarm(box, tmp_path, monkeypatch):
    job_files.ask(box)
    job_files.move(box)
    with monkeypatch.context() as cut:
        cut.setattr(job_files, "_write", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        assert "disk full" in job_files.move(box)[-1]
    places(tmp_path)[1].joinpath("jobs_last_run.json").write_text("newer")
    assert job_files.move(box) == []


def test_a_job_inside_its_cadence_floor_does_not_run_again_after_the_move(box, tmp_path, monkeypatch):
    box.with_name("jobs.local.toml").unlink()
    box.with_name("jobs_last_run.json").write_text(json.dumps({"news": runner._utcnow().isoformat()}))
    monkeypatch.setattr(runner, "build_gate_ports", lambda dream: runner.GatePorts())
    monkeypatch.setattr(runner, "_launch", lambda *a, **k: pytest.fail("it ran an hour early"))
    job_files.ask(box)
    assert runner.main(["--manifest", str(box)]) == 0
    assert job_files.state(box) == places(tmp_path)[1]


def test_a_move_cut_off_halfway_is_not_read_and_is_done_again(box, tmp_path, monkeypatch):
    job_files.ask(box)
    copied = []

    def dies(source, target):
        if copied:
            raise OSError("disk full")
        copied.append(target)
        real(source, target)

    real = job_files._copy
    monkeypatch.setattr(job_files, "_copy", dies)
    assert "disk full" in job_files.move(box)[-1]
    assert copied and job_files.settings(box) == box.with_name("jobs.local.toml")
    monkeypatch.setattr(job_files, "_copy", real)
    box.with_name("jobs.local.toml").write_text("[jobs.news]\nenabled = true\n")
    job_files.move(box)
    assert places(tmp_path)[0].read_text() == "[jobs.news]\nenabled = true\n"


def test_it_waits_for_a_cockpit_still_on_the_old_code_and_for_a_run_now(box, monkeypatch):
    job_files.ask(box)
    monkeypatch.setattr(job_files, "OLD_CODE", lambda root: "the cockpit is old")
    assert "cockpit" in job_files.move(box)[0]
    monkeypatch.setattr(job_files, "OLD_CODE", lambda root: "")
    with job_files.in_use(box):
        assert "in use" in job_files.move(box)[0]
        assert job_files.state(box) == box.parent
    job_files.move(box)
    assert job_files.state(box) != box.parent


def test_an_original_changed_after_the_move_is_kept_and_named(box):
    job_files.ask(box)
    job_files.move(box)
    box.with_name("jobs.local.toml").write_text("[jobs.news]\nenabled = true\n")
    said = job_files.move(box)
    assert box.with_name("jobs.local.toml").exists() and "jobs.local.toml" in said[0]
    assert box.with_name("jobs_status.json").is_symlink()
    assert job_files.move(box) == [], "said once, not on every pass"


def test_settings_already_in_the_new_place_are_kept_aside_never_overwritten(box, tmp_path):
    overlay, _ = places(tmp_path)
    overlay.parent.mkdir(parents=True)
    overlay.write_text("[jobs.other]\nenabled = true\n")
    job_files.ask(box)
    job_files.move(box)
    assert overlay.read_text() == SWITCHES
    (aside,) = overlay.parent.glob("jobs.local.toml.before-*")
    assert aside.read_text() == "[jobs.other]\nenabled = true\n"


def test_a_new_checkout_finds_the_switches_again(box, tmp_path):
    job_files.ask(box)
    job_files.move(box)
    job_files.move(box)
    fresh = tmp_path / "again/background"
    fresh.mkdir(parents=True)
    (fresh / "jobs.toml").write_text(box.read_text())
    link = tmp_path / ".local/share/pronis/root"
    link.unlink()
    link.symlink_to(fresh.parent)
    assert trust.configured_jobs_table(fresh / "jobs.toml")["news"]["enabled"] is False


def test_another_manifest_keeps_its_files_beside_it(box, tmp_path):
    job_files.ask(box)
    job_files.move(box)
    other = tmp_path / "worktree/background/jobs.toml"
    assert job_files.settings(other) == other.with_name("jobs.local.toml")
    assert job_files.state(other) == other.parent
    assert job_files.move(other) == []


def test_every_store_the_runner_names_is_moved(box, tmp_path):
    names = {v for k, v in vars(runner).items() if k.endswith("_STORE")}
    assert len(names) >= 6 and names <= set(STATE)
    job_files.ask(box)
    job_files.move(box)
    assert {p.name for p in places(tmp_path)[1].glob("jobs_*")} == set(STATE)


def test_losing_the_state_folder_never_switches_a_job_back_on(box, tmp_path):
    job_files.ask(box)
    job_files.move(box)
    job_files.move(box)
    shutil.rmtree(tmp_path / ".local/state/pronis")
    assert trust.configured_jobs_table(box)["news"]["enabled"] is False
    job_files.ask(box)
    assert job_files.move(box) == []
    assert places(tmp_path)[0].read_text() == SWITCHES


@pytest.mark.parametrize("broken", ["{half", "[]"])
def test_a_marker_that_cannot_be_read_stops_no_job(box, broken):
    job_files.ask(box)
    job_files.move(box)
    job_files._marker().write_text(broken)
    assert "job files:" in job_files.move(box)[0]
    assert trust.configured_jobs_table(box)["news"]["enabled"] is False


def test_a_state_folder_that_cannot_be_made_stops_no_job(box, tmp_path, monkeypatch):
    (tmp_path / ".local/state").mkdir(parents=True)
    (tmp_path / ".local/state/pronis").write_text("a file in the way")
    monkeypatch.setattr(runner, "build_gate_ports", lambda dream: runner.GatePorts())
    monkeypatch.setattr(runner, "_launch", lambda *a, **k: None)
    assert runner.main(["--manifest", str(box)]) == 0


def test_what_needs_the_owner_reaches_the_activity_panel(box, monkeypatch):
    told = []
    monkeypatch.setattr(runner, "NOTIFY", lambda title, text, *a, **k: told.append(text))
    monkeypatch.setattr(runner, "build_gate_ports", lambda dream: runner.GatePorts())
    monkeypatch.setattr(runner, "_launch", lambda *a, **k: None)
    job_files.ask(box)
    runner.main(["--manifest", str(box)])
    assert told == []
    box.with_name("jobs.local.toml").write_text("[jobs.news]\nenabled = true\n")
    runner.main(["--manifest", str(box)])
    assert len(told) == 1 and "no longer read" in told[0]


def test_settings_changed_under_an_older_release_come_back_as_the_decision_says(box, tmp_path):
    job_files.ask(box)
    job_files.move(box)
    job_files.move(box)
    off_there = "[jobs.news]\nenabled = false\n[jobs.other]\nenabled = false\n"
    older_release_saves(box.with_name("jobs.local.toml"), off_there)
    (said,) = job_files.move(box)
    assert said.startswith(job_files.CHECK) and str(places(tmp_path)[0]) in said
    assert job_files.move(box) == [], "said once"
    # Its advice, followed; then a switch in the panel, and the same old file left a second time.
    os.replace(box.with_name("jobs.local.toml"), places(tmp_path)[0])
    assert job_files.move(box) == [] and trust.configured_jobs_table(box)["news"]["enabled"] is False
    places(tmp_path)[0].write_text("[jobs.news]\nenabled = true\n")
    older_release_saves(box.with_name("jobs.local.toml"), off_there)
    assert len(job_files.move(box)) == 1, "the same content left again is said again"
    # What the decision says to do when going back: the marker goes too, and the next setup moves it.
    job_files._marker().unlink()
    job_files.ask(box)
    job_files.move(box)
    assert places(tmp_path)[0].read_text() == off_there


def test_settings_left_behind_unchanged_ask_nothing(box):
    job_files.ask(box)
    job_files.move(box)
    job_files.move(box)
    box.with_name("jobs.local.toml").write_text(SWITCHES)
    assert job_files.move(box) == []


def test_a_tidy_that_keeps_failing_does_not_repeat_its_notice(box):
    job_files.ask(box)
    job_files.move(box)
    box.with_name("jobs_failing.json").write_text('{"news": 1}')
    broken = box.with_name("jobs_status.json")
    broken.chmod(0)
    for _ in range(2):
        assert not [line for line in job_files.move(box) if line.startswith(job_files.CHECK)]
    broken.chmod(0o600)
    assert len([line for line in job_files.move(box) if line.startswith(job_files.CHECK)]) == 1


def test_a_changed_history_file_is_named_even_when_leftover_settings_cannot_be_read(box):
    box.with_name("jobs.local.toml").unlink()
    job_files.ask(box)
    job_files.move(box)
    box.with_name("jobs_failing.json").write_text('{"news": 1}')
    box.with_name("jobs.local.toml").write_text("x = 1\n")
    box.with_name("jobs.local.toml").chmod(0)
    said = job_files.move(box)
    assert "jobs_failing.json" in said[0] and "Permission denied" in said[-1]


def test_leftover_settings_that_cannot_be_read_are_shown_after_a_day(box):
    job_files.ask(box)
    job_files.move(box)
    job_files.move(box)
    older_release_saves(box.with_name("jobs.local.toml"), "x = 1\n")
    box.with_name("jobs.local.toml").chmod(0)
    assert "Permission denied" in job_files.move(box)[0]
    since = job_files._stuck_since()
    os.utime(since, (since.stat().st_mtime - 90000,) * 2)
    assert job_files.move(box)[0].startswith(job_files.CHECK)


def test_what_was_put_aside_is_said_even_when_the_move_then_fails(box, tmp_path, monkeypatch):
    overlay, _ = places(tmp_path)
    overlay.parent.mkdir(parents=True)
    overlay.write_text("[jobs.other]\nenabled = true\n")
    job_files.ask(box)
    real = job_files._write
    monkeypatch.setattr(job_files, "_write", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    said = job_files.move(box)
    assert any(line.startswith(job_files.CHECK) and "kept as" in line for line in said)
    assert "disk full" in said[-1]
    monkeypatch.setattr(job_files, "_write", real)
    job_files.move(box)
    assert overlay.read_text() == SWITCHES


def test_a_switch_saved_between_two_tries_is_no_false_alarm(box, tmp_path):
    job_files.ask(box)
    broken = box.with_name("jobs_last_run.json")
    broken.chmod(0)
    assert "Permission denied" in job_files.move(box)[-1]
    broken.chmod(0o600)
    box.with_name("jobs.local.toml").write_text("[jobs.news]\nenabled = true\n")
    assert not [line for line in job_files.move(box) if line.startswith(job_files.CHECK)]
    assert not list((tmp_path / ".config/pronis").glob("*.before-*"))


def test_a_home_without_locks_still_runs_its_jobs(box, monkeypatch):
    def none(*args):
        raise OSError(37, "No locks available")

    monkeypatch.setattr(job_files.fcntl, "flock", none)
    with job_files.in_use(box, required=False):
        assert job_files.state(box) == box.parent
    with pytest.raises(OSError), job_files.in_use(box):
        pytest.fail("a save went on without the lock")


def test_a_save_that_cannot_hold_the_move_off_is_refused(box, tmp_path):
    (tmp_path / ".local/state").mkdir(parents=True)
    (tmp_path / ".local/state/pronis").write_text("a file in the way")
    with pytest.raises(OSError), job_files.in_use(box):
        pytest.fail("it went on without the lock")


def test_a_move_held_up_for_a_day_is_shown_once_a_day(box, monkeypatch):
    job_files.ask(box)
    monkeypatch.setattr(job_files, "OLD_CODE", lambda root: "the cockpit is old")
    since = job_files._stuck_since()
    shown = lambda: job_files.move(box)[0].startswith(job_files.CHECK)  # noqa: E731
    assert not shown() and not shown()
    os.utime(since, (since.stat().st_mtime - 90000,) * 2)
    assert shown() and not shown()
    monkeypatch.setattr(job_files, "OLD_CODE", lambda root: "")
    job_files.move(box)
    assert not since.exists()


def test_it_moves_only_once_nothing_on_the_old_code_can_write(tmp_path, monkeypatch):
    from machine.sync import git_sync

    said = {"list-units": (0, ""), "is-active": (3, "inactive\n")}
    monkeypatch.setattr(git_sync, "systemctl", lambda verb, *a: subprocess.CompletedProcess(a, *said[verb], ""))
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    assert job_files._old_code(tmp_path) == "", "a box without the cockpit has nothing to wait for"
    code = tmp_path / "surface/src/surface/dreamfile.py"
    code.parent.mkdir(parents=True)
    code.write_text("old\n")
    assert "cockpit" in job_files._old_code(tmp_path)
    code.write_text("job_files\n")
    os.utime(code, (1000, 1000))
    assert job_files._old_code(tmp_path) == ""
    said["is-active"] = (1, "")  # systemd did not answer
    assert "cockpit" in job_files._old_code(tmp_path)
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: 999)
    assert "cockpit" in job_files._old_code(tmp_path)
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: 1001)
    assert job_files._old_code(tmp_path) == ""
    said["list-units"] = (0, "pronis-job-news.service loaded active running x\n")
    assert "by hand" in job_files._old_code(tmp_path)


def test_a_pass_holds_the_files_until_it_ends(box, monkeypatch):
    def looks(dream):
        with open(job_files._jobs_dir() / "in-use.lock", "w") as lock, pytest.raises(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return runner.GatePorts()

    monkeypatch.setattr(runner, "build_gate_ports", looks)
    assert runner.main(["--manifest", str(box)]) == 0
