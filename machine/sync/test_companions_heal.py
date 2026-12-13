"""git_sync's companion heal: what it decides, what it reports, and that it never fights another install."""

from __future__ import annotations

import fcntl
import json
import os
import stat
from pathlib import Path

import pytest

import git_sync

NOW = 1_800_000_000.0


def row(app, *, installed=False, chosen=True, outdated=False, sudo=False):
    return {"id": app, "label": app, "why": "w", "version": "1", "installed": installed, "chosen": chosen,
            "needs_sudo": sudo, "image": "", "docs": "", "outdated": outdated}


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A root with a companions.py to exist, state and lock in tmp, and the box 'up' (pronis.target started)."""
    root = tmp_path / "pronis"
    (root / "machine/install").mkdir(parents=True)
    (root / "machine/install/companions.py").write_text("")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("PRONIS_COMPANIONS_LOCK", raising=False)
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: 1 if unit == "pronis.target" else None)
    rows: list[dict] = []
    monkeypatch.setattr(git_sync, "_companion_rows", lambda root: list(rows))
    return root, rows


def heal(root, spawned, now=NOW):
    return git_sync.companions_heal(root, now=now, spawn=lambda r, ids: spawned.append(ids))


def test_a_missing_ticked_app_and_an_outdated_one_are_started_together(box):
    root, rows = box
    rows += [row("obsidian"), row("activitywatch", installed=True, outdated=True), row("anneal", installed=True)]
    spawned = []
    reports = heal(root, spawned)
    assert spawned == [["obsidian", "activitywatch"]]
    assert reports == ["companions: healing obsidian, activitywatch in the background"]


def test_nothing_is_started_for_untick_current_or_sudo_apps(box):
    root, rows = box
    rows += [row("a", chosen=False), row("b", installed=True), row("c", sudo=True), row("d", installed=True, outdated=True, sudo=True)]
    spawned = []
    assert heal(root, spawned) == [] and spawned == []


def test_an_unticked_but_outdated_app_is_updated(box):
    root, rows = box
    rows.append(row("a", installed=True, chosen=False, outdated=True))
    spawned = []
    heal(root, spawned)
    assert spawned == [["a"]]


def test_a_held_lock_defers_the_heal_and_says_so(box):
    root, rows = box
    rows.append(row("obsidian"))
    lock = git_sync._try_lock()
    try:
        spawned = []
        assert heal(root, spawned) == ["companions: heal deferred, an install is running"]
        assert spawned == []
    finally:
        lock.close()
    assert heal(root, spawned) == ["companions: healing obsidian in the background"]


def test_a_held_lock_with_nothing_to_heal_is_silent(box):
    root, rows = box
    rows.append(row("a", installed=True))
    lock = git_sync._try_lock()
    try:
        assert heal(root, []) == []
    finally:
        lock.close()


def test_a_dry_run_and_a_box_not_up_start_nothing(box, monkeypatch):
    root, rows = box
    rows.append(row("obsidian"))
    spawned = []
    assert git_sync.companions_heal(root, dry_run=True, spawn=lambda r, i: spawned.append(i)) == []
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    assert heal(root, spawned) == [] and spawned == []


def test_a_failed_app_waits_an_hour_and_is_reported_once(box):
    root, rows = box
    rows.append(row("obsidian"))
    git_sync._heal_write({"obsidian": {"at": NOW, "ok": False, "what": "installed", "reason": "checksum mismatch", "reported": False}})
    spawned = []
    reports = heal(root, spawned, now=NOW + 600)
    assert spawned == []
    assert reports == ["companions: obsidian installed failed, checksum mismatch; next try in an hour"]
    assert heal(root, spawned, now=NOW + 1200) == [] and spawned == []
    assert heal(root, spawned, now=NOW + 3600) == ["companions: healing obsidian in the background"]
    assert spawned == [["obsidian"]]


def test_a_success_is_reported_once(box):
    root, rows = box
    git_sync._heal_write({"obsidian": {"at": NOW, "ok": True, "what": "updated", "reason": None, "reported": False}})
    assert heal(root, []) == ["companions: updated obsidian"]
    assert heal(root, []) == []


def test_a_corrupt_state_file_is_loud_and_starts_nothing(box):
    root, rows = box
    rows.append(row("obsidian"))
    git_sync.heal_state_path().parent.mkdir(parents=True)
    git_sync.heal_state_path().write_text("{not json")
    spawned = []
    out = heal(root, spawned)
    assert len(out) == 1 and out[0].startswith("companions: heal stopped") and "unreadable" in out[0]
    assert spawned == [] and git_sync.heal_state_path().read_text() == "{not json"


def test_an_unreadable_catalogue_is_reported_not_raised(box, monkeypatch):
    root, _ = box
    def boom(root):
        raise ValueError("bad json")
    monkeypatch.setattr(git_sync, "_companion_rows", boom)
    out = heal(root, [])
    assert out and out[0].startswith("companions: heal skipped")


def test_a_spawn_failure_is_reported(box):
    root, rows = box
    rows.append(row("obsidian"))
    def bad(root, ids):
        raise OSError("no systemd")
    out = git_sync.companions_heal(root, now=NOW, spawn=bad)
    assert out == ["companions: could not start the heal (no systemd)"]


def test_the_worker_stamps_each_app_before_running_and_records_the_outcome(box, monkeypatch):
    root, rows = box
    rows += [row("a"), row("b", installed=True, outdated=True)]
    seen = {}

    def one(root, app, env):
        seen[app] = (json.loads(git_sync.heal_state_path().read_text())[app]["reason"], env["PRONIS_COMPANIONS_LOCK_HELD"])
        return None if app == "a" else "download failed"
    monkeypatch.setattr(git_sync, "_heal_one", one)
    assert git_sync.heal_worker(root, ["a", "b"], now=lambda: NOW) == 0
    assert seen == {"a": ("interrupted", "1"), "b": ("interrupted", "1")}
    state = json.loads(git_sync.heal_state_path().read_text())
    assert state["a"] == {"at": NOW, "ok": True, "what": "installed", "reason": None, "reported": False}
    assert state["b"] == {"at": NOW, "ok": False, "what": "updated", "reason": "download failed", "reported": False}
    handle = git_sync._try_lock()
    assert handle is not None, "the worker released the lock"
    handle.close()


def test_the_worker_does_nothing_while_another_install_holds_the_lock(box, monkeypatch):
    root, rows = box
    monkeypatch.setattr(git_sync, "_heal_one", lambda *a: pytest.fail("ran under a held lock"))
    lock = git_sync._try_lock()
    try:
        assert git_sync.heal_worker(root, ["a"]) == 0
    finally:
        lock.close()
    assert not git_sync.heal_state_path().exists()


def test_a_crashed_worker_leaves_an_interrupted_stamp_that_waits_the_hour(box, monkeypatch):
    root, rows = box
    rows.append(row("a"))
    def crash(*a):
        raise KeyboardInterrupt
    monkeypatch.setattr(git_sync, "_heal_one", crash)
    with pytest.raises(KeyboardInterrupt):
        git_sync.heal_worker(root, ["a"], now=lambda: NOW)
    spawned = []
    out = heal(root, spawned, now=NOW + 60)
    assert spawned == [] and "interrupted" in out[0]


def _script(root: Path, body: str) -> None:
    path = root / "machine/install/companions.sh"
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def test_heal_one_reports_the_scripts_own_failure_line(box):
    root, rows = box
    rows.append(row("obsidian"))
    _script(root, 'echo "hai-companions: FAIL — obsidian: checksum mismatch" >&2; exit 1\n')
    assert git_sync._heal_one(root, "obsidian", dict(os.environ)) == "checksum mismatch"


def test_heal_one_calls_the_script_for_that_app_only_and_checks_the_result(box):
    root, rows = box
    rows.append(row("obsidian"))
    _script(root, 'echo "$@" > "$HERE_OUT"\n')
    out = root.parent / "args"
    env = {**os.environ, "HERE_OUT": str(out)}
    # exit 0 but the app is still missing (no pinned build for this arch): that is a failure, not a success
    assert "still not current" in git_sync._heal_one(root, "obsidian", env)
    assert out.read_text().strip() == "--update --only obsidian"
    rows[:] = [row("obsidian", installed=True)]
    assert git_sync._heal_one(root, "obsidian", env) is None


def test_restart_stale_runs_the_heal_after_addons_stale_and_before_the_restarts(box, monkeypatch):
    root, rows = box
    order = []
    monkeypatch.setattr(git_sync, "addons_stale", lambda r, d: order.append("addons") or [])
    monkeypatch.setattr(git_sync, "companions_heal", lambda r, d: order.append("heal") or [])
    monkeypatch.setattr(git_sync, "_restart_units", lambda *a: order.append("units") or [])
    monkeypatch.setattr(git_sync, "addon_sync", lambda r, d: order.append("sync") or [])
    monkeypatch.setattr(git_sync, "shared_stale", lambda r, d: [])
    monkeypatch.setattr(git_sync, "browser_stale", lambda r, d: [])
    git_sync.restart_stale(root)
    assert order == ["addons", "heal", "units", "sync"]


def test_the_default_lock_is_the_one_companions_sh_takes(box):
    sh = (Path(git_sync.__file__).parents[1] / "install/companions.sh").read_text()
    assert 'pronis/companions.lock' in sh
    assert git_sync.companions_lock_path().name == "companions.lock"
    assert git_sync.companions_lock_path().parent.name == "pronis"
