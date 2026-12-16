"""The observer has one owner. No real user manager, home, stores or synced files."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import runner
from background import observe_timer
from machine.install.migrate_pronis import LEGACY_NAME, SERVICE_FOLDERS

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "background/jobs.toml"
UNITS = ROOT / "machine/boot/units"
TIMER = "pronis-observe.timer"
SERVICE = "pronis-observe.service"
FEDORA_TIMEOUT = "/usr/lib/systemd/user/service.d/10-timeout-abort.conf"


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "engine-home"))
    manifest = tmp_path / "jobs.toml"
    manifest.write_text(MANIFEST.read_text())
    return manifest


def test_run_now_and_scheduled_pass_share_one_owner_even_if_systemd_fails(box, monkeypatch):
    assert "observe" in {job.id for job in runner.load_jobs(box)}
    state = box.parent / ".local/state/pronis/observe-timer"
    state.parent.mkdir(parents=True)
    state.write_text("verified")
    calls = []
    monkeypatch.setattr(runner, "_launch", lambda *_: pytest.fail("second writer"))

    def systemctl(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 1)

    monkeypatch.setattr(subprocess, "run", systemctl)
    assert "observe" not in {job.id for job in runner.load_jobs(box)}
    assert runner.main(["--manifest", str(box), "--run", "observe"]) != 0
    assert calls == [["systemctl", "--user", "start", SERVICE]]


def test_only_a_timer_publication_of_both_outputs_finishes_the_handoff(box, monkeypatch):
    import observe

    state = observe_timer.state()
    state.parent.mkdir(parents=True)
    state.write_text("trial")
    assert observe_timer.owns()
    out = box.with_name("snapshot.json")
    shared = box.parent / "boxes"
    monkeypatch.setenv("PRONIS_SNAPSHOT", str(out))
    monkeypatch.setattr(observe, "BOXES", shared)
    monkeypatch.setattr(observe, "SECTIONS", {})  # real publisher, no host probes
    monkeypatch.delenv("TRIGGER_UNIT", raising=False)
    assert observe_timer.publish(box) == 0  # Run now is not proof of a working timer
    assert state.read_text() == "trial"
    old = out.read_bytes()
    monkeypatch.setenv("TRIGGER_UNIT", TIMER)
    with monkeypatch.context() as m:
        m.setattr(observe, "main", lambda argv: 0)  # a stale pair, even if valid JSON
        assert observe_timer.publish(box) != 0
        assert state.read_text() == "trial" and out.read_bytes() == old
        assert "observe" not in {job.id for job in runner.load_jobs(box)}
    assert observe_timer.publish(box) == 0
    assert state.read_text().strip() == "verified"
    local = json.loads(out.read_text())
    assert local.pop("boxes")["hosts"][0]["host"] == os.uname().nodename
    assert local == json.loads((shared / f"{os.uname().nodename}.json").read_text())


@pytest.mark.parametrize("setting", ["enabled = false", 'min_interval = "15m"',
                                     'entrypoint = "private.py"', 'timer = "own.timer"',
                                     'gates = ["idle"]', 'env = {PRIVATE = "owner"}'])
def test_timer_cannot_override_a_custom_or_disabled_job(box, monkeypatch, setting, capsys):
    import observe

    monkeypatch.setattr(observe, "main", lambda argv: pytest.fail("overrode job"))
    assert observe_timer.stock(box)
    box.with_name("jobs.local.toml").write_text(f"[jobs.observe]\n{setting}\n")
    assert not observe_timer.stock(box)
    observe_timer._record("trial")
    result = observe_timer.publish(box)
    if setting == "enabled = false":
        assert result == 0  # an explicit owner choice, not a failed timer run
    else:
        assert result != 0
        assert "off: incompatible observer job" in capsys.readouterr().err
    monkeypatch.setenv("PRONIS_JOBS_TOML", str(box))
    row = next(r for r in observe.operator()["jobs"] if r["job"] == "observe")
    assert row["trigger"] == "timer" and not row["enabled"] and "off" in row["status"]
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("started a non-stock job"))
    assert runner.run_now(box, "observe") != 0
    assert observe_timer.state().read_text().strip() == "trial"
    assert "observe" not in {job.id for job in runner.load_jobs(box)}


def test_one_oneshot_has_the_shared_environment_and_stops_with_the_target():
    import tomllib

    assert tomllib.loads(MANIFEST.read_text())["jobs"]["observe"]["independent_timer"] == TIMER
    assert (UNITS / TIMER).is_file() and (UNITS / SERVICE).is_file()
    timer = (UNITS / TIMER).read_text().splitlines()
    service = (UNITS / SERVICE).read_text().splitlines()
    assert "PartOf=pronis.target" in timer and "PartOf=pronis.target" in service
    assert "OnUnitActiveSec=300" in timer and "OnActiveSec=60" in timer
    assert f"Unit={SERVICE}" in timer and "WantedBy=pronis.target" in timer
    assert "Type=oneshot" in service
    assert "ExecStart=%h/.local/share/pronis/root/engine/.venv/bin/python " \
           "%h/.local/share/pronis/root/background/observe_timer.py --publish" in service
    scheduler = (UNITS / "pronis-scheduler.service").read_text().splitlines()
    assert [s for s in service if s.startswith("Environment")] == [
        s for s in scheduler if s.startswith("Environment")]
    assert TIMER not in (UNITS / "pronis.target").read_text()  # no unconditional Wants


def test_observer_stop_accepts_only_sigterm_as_an_extra_success_status():
    # A oneshot stopped by the panel dies by signal, not by normal exit code 15.
    service = (UNITS / SERVICE).read_text().split("[Service]\n")[1].splitlines()
    assert [s for s in service if s.startswith("SuccessExitStatus=")] == ["SuccessExitStatus=SIGTERM"]
    assert not any(s.startswith("ExecStart=-") for s in service)


def test_disabled_timer_ignores_stale_service_and_runner_failures(box, monkeypatch):
    observe_timer._record("verified")
    box.with_name("jobs.local.toml").write_text("[jobs.observe]\nenabled = false\n")
    calls = []
    monkeypatch.setattr(runner, "UNIT_RESULT", lambda unit: "exit-code" if unit == SERVICE else None)
    monkeypatch.setattr(runner, "NOTIFY", lambda title, *args, **kwargs: calls.append(title))
    runner._notice_failing(box, {"observe": "FAILED"}, runner._utcnow())
    assert calls == []
    store = box.with_name(runner.FAILING_STORE)
    store.write_text(json.dumps({"observe": "prior failure"}))
    runner._notice_failing(box, {}, runner._utcnow())
    assert "observe" not in json.loads(store.read_text())


def test_only_the_adopted_timer_contributes_a_unit_result(box, monkeypatch):
    seen = []
    monkeypatch.setattr(runner, "UNIT_RESULT", seen.append)
    runner._notice_failing(box, {}, runner._utcnow())
    assert SERVICE not in seen
    observe_timer._record("trial")
    runner._notice_failing(box, {}, runner._utcnow())
    assert SERVICE in seen


def test_adoption_waits_for_a_real_reboot_not_a_reinstall_or_target_restart(box, monkeypatch):
    import observe

    boot = box.with_name("boot_id")
    boot.write_text("11111111-2222-3333-4444-555555555555")
    monkeypatch.setattr(observe_timer, "BOOT", boot)
    monkeypatch.setattr(observe, "main", lambda argv: pytest.fail("premature publication"))
    observe_timer._record(boot.read_text())
    assert "observe" in {job.id for job in runner.load_jobs(box)}
    observe_timer.publish(box)
    boot.write_text("22222222-2222-3333-4444-555555555555")
    assert "observe" not in {job.id for job in runner.load_jobs(box)}
    assert observe_timer.owns()
    for damaged in (boot, observe_timer.state()):
        damaged.write_text("")
        assert "observe" not in {job.id for job in runner.load_jobs(box)}
        observe_timer.publish(box)


@pytest.fixture
def installed(box, monkeypatch):
    units = box.parent / "config/systemd/user"
    units.mkdir(parents=True)
    props = {}
    for unit in (SERVICE, TIMER, "pronis-scheduler.service", "pronis-scheduler.timer", "pronis.target"):
        (units / unit).symlink_to(UNITS / unit)
        props[unit] = {"LoadState": "loaded", "DropInPaths": "", "FragmentPath": str(UNITS / unit),
                       "UnitFileState": "linked", "ActiveState": "active" if unit == "pronis-scheduler.timer" else "inactive"}

    props["pronis.target"].update(ActiveState="active", UnitFileState="enabled",
                                  Wants="pronis-scheduler.timer pronis-cockpit.service")
    (units / "default.target.wants").mkdir()
    (units / "default.target.wants/pronis.target").symlink_to("../pronis.target")

    def systemctl(argv, **kwargs):
        assert argv[:3] == ["systemctl", "--user", "show"]  # no stop, restart, enable --now or reboot
        values = props[argv[-1]]
        return subprocess.CompletedProcess(argv, 0, "\n".join(f"{k}={v}" for k, v in values.items()))

    monkeypatch.setattr(subprocess, "run", systemctl)
    boot = box.with_name("boot_id")
    boot.write_text("11111111-2222-3333-4444-555555555555")
    monkeypatch.setattr(observe_timer, "BOOT", boot)
    return units / "pronis.target.wants" / TIMER, props


def test_fedora_global_service_policy_allows_opt_in_but_still_waits_for_reboot(box, installed):
    wanted, props = installed
    for service in ("pronis-scheduler.service", SERVICE):
        props[service]["DropInPaths"] = FEDORA_TIMEOUT
    assert observe_timer.adopt(box) == 0
    assert wanted.resolve(strict=True) == UNITS / TIMER
    assert observe_timer.phase() == "waiting" and not observe_timer.owns()
    observe_timer.BOOT.write_text("22222222-2222-3333-4444-555555555555")
    assert observe_timer.phase() == "trial" and observe_timer.owns()


@pytest.mark.parametrize("unit,paths", [
    ("pronis-scheduler.timer", FEDORA_TIMEOUT), (TIMER, FEDORA_TIMEOUT),
    (SERVICE, "/etc/systemd/user/service.d/10-timeout-abort.conf"),
    (SERVICE, "/usr/lib/systemd/user/service.d/other.conf"),
    (SERVICE, f"{FEDORA_TIMEOUT} /etc/systemd/user/pronis-observe.service.d/override.conf"),
    ("pronis-scheduler.service", f"/etc/systemd/user/service.d/override.conf {FEDORA_TIMEOUT}"),
])
def test_vendor_exception_never_accepts_timer_custom_or_mixed_dropins(box, installed, unit, paths):
    wanted, props = installed
    props[unit]["DropInPaths"] = paths
    assert observe_timer.adopt(box) != 0
    assert not wanted.is_symlink() and not observe_timer.state().exists()


def test_opt_in_is_durable_and_an_interrupted_preparation_has_no_writer_gap(box, installed, monkeypatch):
    wanted, _ = installed
    assert not wanted.exists() and not observe_timer.owns()
    with monkeypatch.context() as m:
        def crash(value):
            raise InterruptedError
        m.setattr(observe_timer, "_record", crash)
        with pytest.raises(InterruptedError):
            observe_timer.adopt(box)
        assert wanted.resolve() == UNITS / TIMER
        assert not observe_timer.owns() and not observe_timer.state().exists()
    assert observe_timer.adopt(box) == 0
    assert observe_timer.phase() == "waiting" and not observe_timer.owns()
    observe_timer.BOOT.write_text("22222222-2222-3333-4444-555555555555")
    assert observe_timer.phase() == "trial" and observe_timer.owns()
    wanted.unlink()  # owner disabled it; no setup or repeated command should undo that
    assert observe_timer.adopt(box) == 0
    assert not wanted.exists() and observe_timer.owns()


@pytest.mark.parametrize("unit,field,value", [
    ("pronis-scheduler.timer", "ActiveState", "inactive"),
    ("pronis-scheduler.timer", "UnitFileState", "disabled"),
    ("pronis-scheduler.service", "DropInPaths", "/etc/local.conf"),
    ("pronis-scheduler.service", "LoadState", "masked"),
    (SERVICE, "UnitFileState", "masked-runtime"), (SERVICE, "FragmentPath", "/custom"),
    (TIMER, "DropInPaths", "/my/timer.conf"), (TIMER, "ActiveState", "active"),
    (TIMER, "UnitFileState", "disabled"), (TIMER, "LoadState", "not-found"),
])
def test_ambiguous_or_nonstandard_unit_state_stays_on_runner(box, installed, unit, field, value):
    wanted, props = installed
    props[unit][field] = value
    assert observe_timer.adopt(box) != 0
    assert not wanted.exists() and not observe_timer.state().exists()


def test_initial_opt_in_preserves_saved_job_priority(box, installed):
    wanted, _ = installed
    overlay = box.with_name("jobs.local.toml")
    saved = b"[jobs.observe]\npriority = 20\n"
    overlay.write_bytes(saved)
    assert observe_timer.adopt(box) == 0
    assert observe_timer.phase() == "waiting"
    assert wanted.resolve(strict=True) == UNITS / TIMER
    assert overlay.read_bytes() == saved


def test_opt_in_refuses_a_job_the_owner_changed(box, installed):
    wanted, _ = installed
    overlay = box.with_name("jobs.local.toml")
    overlay.write_text("[jobs.observe]\nenabled = false\n")
    assert observe_timer.adopt(box) != 0
    assert not wanted.exists() and not observe_timer.state().exists()
    assert not next(j for j in runner.load_jobs(box) if j.id == "observe").enabled


@pytest.mark.parametrize("existing", [".local/state/pronis/setup-head", f".local/share/{LEGACY_NAME}/root",
                                      ".local/share/pronis/root", f".config/{LEGACY_NAME}/token", ".openjarvis/config.toml",
                                      "config/systemd/user/pronis-scheduler.timer", f"run/systemd/user/{LEGACY_NAME}.target",
                                      ".config/systemd/user/pronis-observe.timer.d/off.conf",
                                      "jobs_status.json", "jobs.local.toml", "engine-home/config.toml",
                                      "cache/pronis/addon-about.json",
                                      "data/openjarvis/config.toml", ".local/share/openjarvis/config.toml"])
def test_setup_checks_for_existing_install_before_creating_config(box, existing):
    assert observe_timer.new_box(box)
    evidence = box.parent / existing
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.touch()
    assert not observe_timer.new_box(box)


def test_fresh_setup_connects_the_timer_without_starting_or_reenabling_it(box, installed):
    wanted, props = installed
    props["pronis-scheduler.timer"]["ActiveState"] = "inactive"  # nothing started yet
    assert observe_timer.adopt(box, fresh=True) == 0
    assert wanted.resolve() == UNITS / TIMER
    assert observe_timer.phase() == "trial" and observe_timer.owns()
    wanted.unlink()
    assert observe_timer.adopt(box, fresh=True) == 0
    assert not wanted.exists()


def test_service_entrypoint_publishes_to_overridden_paths_only_after_handoff(box, monkeypatch):
    out = box.with_name("mine.json")
    shared = box.parent / "shared"
    monkeypatch.setenv("PRONIS_SNAPSHOT", str(out))
    monkeypatch.setenv("PRONIS_BOXES", str(shared))
    monkeypatch.setenv("PRONIS_HOME_OVERRIDE", str(box.parent))
    monkeypatch.setenv("OPENJARVIS_HOME", str(box.parent / ".openjarvis"))
    monkeypatch.setenv("PRONIS_AW_BASE", "http://127.0.0.1:1")
    monkeypatch.setenv("PRONIS_JOBS_TOML", str(box))
    for key in ("DOCTOR_JSON", "VAULT", "SURFACE_SESSION_LOG", "CONTEXT_DB", "SENSES_QUEUE",
                "LLAMA_UNIT", "MEMORYFIELD_ROOT", "MEMORYFIELD_SHARED_ROOT", "ANNEAL_DB"):
        monkeypatch.setenv(f"PRONIS_{key}", str(box.parent / key))
    monkeypatch.setenv("TRIGGER_UNIT", TIMER)
    service = [sys.executable, observe_timer.__file__, "--publish"]
    out.write_text("previous")
    subprocess.run(service, check=True, timeout=30)
    assert out.read_text() == "previous" and not shared.exists()
    observe_timer._record("trial")
    subprocess.run(service, check=True, timeout=30)
    assert observe_timer.phase() == "verified"
    local = json.loads(out.read_text())
    assert local.pop("boxes")["hosts"][0]["host"] == os.uname().nodename
    assert local == json.loads((shared / f"{os.uname().nodename}.json").read_text())


@pytest.mark.parametrize("problem", ["inactive", "linked", "disabled", "enabled-runtime", "missing-link",
                                    "wrong-link", "not-wanted", "standalone"])
def test_opt_in_requires_the_login_target_not_just_an_active_scheduler(box, installed, problem):
    wanted, props = installed
    target = props["pronis.target"]
    link = wanted.parents[1] / "default.target.wants/pronis.target"
    if problem == "inactive":
        target["ActiveState"] = "inactive"
    elif problem in ("missing-link", "wrong-link"):
        link.unlink()
        if problem == "wrong-link":
            link.symlink_to("../pronis-scheduler.timer")
    elif problem == "not-wanted":
        target["Wants"] = "pronis-cockpit.service"
    elif problem == "standalone":
        (link.parent / "pronis-scheduler.timer").symlink_to("../pronis-scheduler.timer")
        props["pronis-scheduler.timer"]["UnitFileState"] = "enabled"
    else:
        target["UnitFileState"] = problem
    assert observe_timer.adopt(box) != 0
    assert not wanted.exists() and not observe_timer.state().exists()


@pytest.mark.parametrize("directory", ["config/systemd/user/default.target.wants",
                                       "run/systemd/user/timers.target.requires"])
def test_dangling_nested_enablement_is_evidence_even_without_unit_files(box, directory):
    links = box.parent / directory
    links.mkdir(parents=True)
    (links / "pronis-scheduler.timer").symlink_to("../pronis-scheduler.timer")
    assert not observe_timer.new_box(box)


def test_snapshot_and_runner_read_the_same_effective_job_not_old_runner_status(box, monkeypatch):
    import observe
    import trust

    monkeypatch.setenv("PRONIS_JOBS_TOML", str(box))
    box.with_name("jobs_status.json").write_text(json.dumps({"observe": {"status": "ran", "ran_at": "old"}}))

    def row():
        return next(r for r in observe.operator()["jobs"] if r["job"] == "observe")

    assert row()["trigger"] == "idle" and row()["last"] == "old"
    observe_timer._record("trial")
    assert trust.load_jobs_table(box)["observe"]["timer"] == TIMER
    assert row() == {"job": "observe", "trigger": "timer", "gates": "none", "enabled": True,
                     "status": TIMER, "last": None}
    assert "observe" not in {j.id for j in runner.load_jobs(box)}


def test_reordering_runner_jobs_cannot_freeze_an_adopted_timer(box, monkeypatch):
    import observe
    import trust

    observe_timer._record("verified")
    box.with_name("jobs.local.toml").write_text("[jobs.observe]\npriority = 17\n")
    published = []
    monkeypatch.setattr(observe, "main", lambda args: published.append(args) or 0)
    assert observe_timer.publish(box) == 0 and published == [[]]
    assert trust.load_jobs_table(box)["observe"]["enabled"]
    assert "observe" not in {j.id for j in runner.load_jobs(box)}


def test_all_legacy_per_service_folders_rule_out_a_new_box(box):
    assert observe_timer.new_box(box)
    for parent, old, _ in SERVICE_FOLDERS:
        folder = box.parent / parent / old
        folder.mkdir(parents=True, exist_ok=True)
        assert not observe_timer.new_box(box), folder
        folder.rmdir()
    assert observe_timer.new_box(box)
