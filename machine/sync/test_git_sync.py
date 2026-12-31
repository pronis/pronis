"""git_sync against real git repositories, not a fake.

Every assertion here is about what an unattended process must *refuse* to do.
A sync that only ever fast-forwards a clean checkout is easy; the value is in
the cases where it stops — a dirty worktree, a divergence, an operation in
progress — because those are the ones that lose work when they go wrong.
"""

from __future__ import annotations

import fcntl
import http.server
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import git_sync
from machine.name import NAME


def run(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture(autouse=True)
def settings(tmp_path: Path, monkeypatch) -> Path:
    """This box's sync settings, never the real `~/.config/pronis/sync.toml`. Updates are taken
    automatically here, so the tests below see the pull itself; the waiting ones say otherwise."""
    path = tmp_path / "sync.toml"
    path.write_text("auto_update = true\n")
    monkeypatch.setattr(git_sync, "SETTINGS", path)
    # Nor the real stamp install.sh writes: absent here, as on a box set up before it (`stamp` below).
    monkeypatch.setattr(git_sync, "SETUP_HEAD", tmp_path / "setup-head")
    monkeypatch.setattr(git_sync, "SETUP_ATTEMPT", tmp_path / "setup-attempt")
    monkeypatch.setattr(git_sync, "SETUP_ATTEMPT_KEYED", tmp_path / "setup-attempt-keyed")
    # Nor the checkout this box runs: absent, as on a box install.sh never linked, so any root may start setup.
    monkeypatch.setattr(git_sync, "BOX_ROOT", tmp_path / "no-root-link")
    # Nor a real install.sh run in the background: a test that wants it stands in its own.
    monkeypatch.setattr(git_sync, "_spawn_setup", lambda root, line: pytest.fail("install.sh started"))
    # Nor this box's run records and coding runs, whose leftover packages a pass removes.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "no-state"))
    # Nor the cockpit's tmux: a server of this name never runs.
    monkeypatch.setattr(git_sync, "TAB_SOCKETS", {f"pronis-test-absent-{os.getpid()}": "install"})
    return path

#: The real spawn, which `settings` replaces for every other test.
SPAWN = git_sync._spawn_setup


@pytest.fixture
def pair(tmp_path: Path) -> tuple[Path, Path]:
    """A bare 'server' with one commit, and a clone of it whose remote is named
    `origin` — the shape the real boxes are in. A code repository: pulled, never pushed."""
    return _pair(tmp_path, "clone")


@pytest.fixture(autouse=True)
def shared_memory_on(monkeypatch):
    """The owner's own Shared memory switch never decides a test."""
    monkeypatch.setattr(git_sync, "switched_off", lambda aid: False)


@pytest.fixture
def shared(tmp_path: Path) -> tuple[Path, Path]:
    """The same, as the memoryfield: the one repository a box still pushes."""
    return _pair(tmp_path, "memoryfield")


def _pair(tmp_path: Path, name: str) -> tuple[Path, Path]:
    server = tmp_path / "server.git"
    seed = tmp_path / "seed"
    seed.mkdir()
    run(seed, "init", "--quiet", "--initial-branch=main")
    run(seed, "config", "user.email", "t@example.invalid")
    run(seed, "config", "user.name", "Test")
    (seed / "file.txt").write_text("one\n")
    run(seed, "add", "file.txt")
    run(seed, "commit", "--quiet", "-m", "one")
    run(seed, "clone", "--bare", "--quiet", str(seed), str(server))

    clone = tmp_path / name
    run(tmp_path, "clone", "--quiet", "--origin", "origin", str(server), str(clone))
    run(clone, "config", "user.email", "t@example.invalid")
    run(clone, "config", "user.name", "Test")
    return server, clone


def commit(repo: Path, text: str, message: str, name: str = "file.txt") -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)
    run(repo, "add", name)
    run(repo, "commit", "--quiet", "-m", message)


def test_nothing_to_do_is_said_plainly(pair):
    _, clone = pair
    assert "level at" in git_sync.sync(clone)


def test_a_memoryfield_commit_is_pushed(shared):
    server, clone = shared
    commit(clone, "two\n", "two", "pages/two.md")
    assert "pushed 1 commit" in git_sync.sync(clone)
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")


def test_with_shared_memory_off_its_pages_stay_and_the_remotes_still_arrive(shared, monkeypatch):
    server, clone = shared
    monkeypatch.setattr(git_sync, "switched_off", lambda aid: aid == "memory")
    commit(clone, "mine\n", "mine", "pages/mine.md")
    push_from_other(shared, "theirs.txt", "theirs\n", "theirs")

    report = git_sync.sync(clone)

    assert "1 local commit(s) kept here (Shared memory is off)" in report and "merged 1 commit" in report
    assert git_sync.notice_reason(report) is None
    assert (clone / "theirs.txt").read_text() == "theirs\n"
    assert "mine" not in run(server, "log", "--format=%s", "main").split()

    # A rule beside the pages still asks for its pull request, and the page still stays.
    commit(clone, "rule\n", "rule", "claude/rules/r.md")
    report = git_sync.sync(clone)
    assert "its pages stay here (Shared memory is off)" in report and "open a pull request" in report
    assert "mine" not in run(server, "log", "--format=%s", "main").split()

    monkeypatch.setattr(git_sync, "switched_off", lambda aid: False)
    assert "pushed" in git_sync.sync(clone)


def test_a_checkout_that_opted_out_keeps_its_commits_and_still_takes_the_remotes(shared):
    """A branch this box's account may not push (memoryfield on a friend's box): its
    own commits stay here, routinely, and what others pushed still arrives."""
    server, clone = shared
    run(clone, "config", "hai.push", "false")
    (clone / "mine.txt").write_text("mine\n")
    run(clone, "add", "mine.txt")
    run(clone, "commit", "--quiet", "-m", "mine")
    push_from_other(shared, "theirs.txt", "theirs\n", "theirs")

    report = git_sync.sync(clone)

    assert "1 local commit(s) kept here" in report and "merged 1 commit" in report
    assert git_sync.notice_reason(report) is None
    assert (clone / "theirs.txt").read_text() == "theirs\n"
    assert "mine" not in run(server, "log", "--format=%s", "main")


def test_a_memoryfield_rule_waits_for_a_pull_request_and_its_pages_go_up_alone(shared):
    """One commit holding a page and a rule: the page reaches the server, the rule does not,
    and the box keeps its commit, asking for a pull request, until the server holds the rule."""
    server, clone = shared
    (clone / "pages").mkdir()
    (clone / "pages/seam.md").write_text("a fact\n")
    (clone / "claude").mkdir()
    (clone / "claude/rule.md").write_text("an instruction\n")
    run(clone, "add", "pages/seam.md", "claude/rule.md")
    run(clone, "commit", "--quiet", "-m", "both")
    mine = run(clone, "rev-parse", "HEAD")

    assert "would push 1 page change(s) alone" in git_sync.sync(clone, dry_run=True)
    report = git_sync.sync(clone)
    assert "pushed 1 page change(s) alone" in report and "claude/rule.md" in report, report
    assert git_sync.notice_reason(report) == "pull-request"
    assert run(server, "show", "main:pages/seam.md") == "a fact"
    assert "claude/rule.md" not in run(server, "ls-tree", "-r", "--name-only", "main")
    assert run(clone, "rev-parse", "HEAD") == mine

    push_from_other(shared, "pages/theirs.md", "theirs\n", "theirs")
    report = git_sync.sync(clone)
    assert "pushed nothing" in report and "open a pull request" in report, report
    assert (clone / "pages/theirs.md").read_text() == "theirs\n"
    assert "claude/rule.md" not in run(server, "ls-tree", "-r", "--name-only", "main")

    push_from_other(shared, "claude/rule.md", "an instruction\n", "the pull request, merged")
    report = git_sync.sync(clone)
    assert "moved onto origin/main" in report and git_sync.notice_reason(report) is None, report
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")


def test_a_code_update_waits_for_update_unless_this_box_takes_them(pair, settings):
    """By default a box only fetches code: the update waits for the setup card's Update
    (`pronis update`), or for the person ticking "Update automatically"."""
    server, clone = pair
    before = run(clone, "rev-parse", "HEAD")
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    settings.unlink()

    report = git_sync.sync(clone)
    assert report == "clone: 1 update(s) waiting for Update" and git_sync.notice_reason(report) is None
    assert run(clone, "rev-parse", "HEAD") == before
    assert run(clone, "rev-parse", "origin/main") == run(server, "rev-parse", "main")

    settings.write_text("auto_update = false\n")
    assert "waiting" in git_sync.sync(clone)
    settings.write_text("not toml [\n")
    assert "waiting" in git_sync.sync(clone)
    settings.write_text("auto_update = true\n")
    assert "fast-forwarded 1" in git_sync.sync(clone)


def test_update_takes_a_waiting_code_update_with_automatic_updates_off(pair, settings, monkeypatch):
    """The setup card's Update (`pronis update`, `git_sync.py --update`) pulls what waits, with no
    install.sh run, and says when it is done."""
    server, clone = pair
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    settings.unlink()
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **kw: None)

    assert git_sync.main(["--root", str(clone)]) == 0
    assert run(clone, "rev-parse", "HEAD") != run(server, "rev-parse", "main")
    assert git_sync.main(["--root", str(clone), "--update"]) == 0
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")


@pytest.fixture
def stamp(settings: Path) -> Path:
    """Where install.sh writes the root commit it last finished on (the `settings` fixture's)."""
    return git_sync.SETUP_HEAD


def test_an_update_from_a_terminal_tells_the_setup_card_without_moving_the_stamp(pair, stamp, monkeypatch):
    """The card polls the stamp's mtime (surface setup.finished_runs) and heard only of an Update in its own
    tab: `pronis update` in a terminal left it stale (2026-12-08). The commit inside stays install.sh's."""
    server, clone = pair
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **kw: None)
    stamp.write_text(run(clone, "rev-parse", "HEAD") + "\n")
    os.utime(stamp, ns=(0, 0))
    before = stamp.read_text()

    assert git_sync.main(["--root", str(clone), "--update", "--dry-run"]) == 0
    assert stamp.stat().st_mtime_ns == 0
    assert git_sync.main(["--root", str(clone), "--update"]) == 0
    assert stamp.stat().st_mtime_ns > 0
    assert stamp.read_text() == before


def test_setup_changed_names_the_setup_commits_since_install_last_finished(pair, stamp):
    """Only a change to what install.sh runs counts; its tests and notes do not. No stamp (a box
    set up before install.sh wrote one) or a stamp this checkout lacks counts as up to date."""
    _, clone = pair
    assert git_sync.setup_changed(clone) == []
    stamp.write_text(run(clone, "rev-parse", "HEAD") + "\n")
    assert git_sync.setup_changed(clone) == []

    for name, title in (("machine/install/test_install.py", "a test"), ("machine/install/README.md", "a note"),
                        ("docs/x.md", "a page"),
                        # read live by the setup card and the model panel; install.sh never runs them
                        ("machine/install/setup_state.py", "the card"), ("machine/install/capabilities.py", "a tool")):
        (clone / name).parent.mkdir(parents=True, exist_ok=True)
        commit(clone, "x\n", title, name)
    assert git_sync.setup_changed(clone) == []
    commit(clone, "x\n", "a new step", "machine/install/install.sh")
    commit(clone, "x\n", "the units' installer", "machine/boot/install.sh")
    assert git_sync.setup_changed(clone) == ["the units' installer", "a new step"]

    stamp.write_text(run(clone, "rev-parse", "HEAD"))
    assert git_sync.setup_changed(clone) == []
    stamp.write_text("0" * 40)
    assert git_sync.setup_changed(clone) == []


def _setup_commit_on_server(pair) -> None:
    server, clone = pair
    other = clone.parent / "other"
    run(clone.parent, "clone", "--quiet", str(server), str(other))
    run(other, "config", "user.email", "t@example.invalid")
    run(other, "config", "user.name", "Test")
    (other / "machine/install").mkdir(parents=True)
    commit(other, "x\n", "a new step", "machine/install/install.sh")
    run(other, "push", "--quiet", "origin", "main")


def test_an_update_that_changes_setup_runs_setup_by_itself_and_leaves_it_the_restarts(
        pair, stamp, monkeypatch, capsys):
    """Units restarted onto code whose setup has not run crash-looped (2026-12-07). A box that takes
    updates (ticked, or Update pressed) runs install.sh by itself in the background, once per root
    commit; its last step (`--restart-only`) restarts only the units with nothing running in them."""
    server, clone = pair
    stamp.write_text(run(clone, "rev-parse", "HEAD"))
    _setup_commit_on_server(pair)
    # Then a commit that leaves setup alone: the started notice names it too, as part of the update.
    other = clone.parent / "other"
    commit(other, "y\n", "a cockpit fix", "surface.txt")
    run(other, "push", "--quiet", "origin", "main")
    restarts: list[bool] = []
    spawned: list[tuple[Path, str]] = []
    monkeypatch.setattr(git_sync, "restart_stale", lambda *a, **kw: restarts.append(True) or [])
    monkeypatch.setattr(git_sync, "_spawn_setup", lambda root, line: spawned.append((root, line)))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **kw: None)

    assert git_sync.main(["--root", str(clone), "--update"]) == 0
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")
    assert restarts == [] and spawned == [(clone, "Updating: a cockpit fix; a new step. ")]
    out = capsys.readouterr().out
    assert "this update changed setup (a new step): setup runs by itself (in an install.sh tab" in out
    assert out.rstrip().endswith("pronis update: done")

    # The next tick, same commit: install.sh still running or failed, never a second start.
    assert git_sync.main(["--root", str(clone)]) == 0
    assert restarts == [] and spawned == [(clone, "Updating: a cockpit fix; a new step. ")]
    assert "setup for this update already started by itself" in capsys.readouterr().out

    assert git_sync.main(["--root", str(clone), "--restart-only"]) == 0
    assert restarts == [True]
    stamp.write_text(run(clone, "rev-parse", "HEAD"))
    assert git_sync.main(["--root", str(clone)]) == 0
    assert restarts == [True, True] and spawned == [(clone, "Updating: a cockpit fix; a new step. ")]


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")
@pytest.mark.parametrize("old", [False, True], ids=["cockpit", "hai"])
def test_setup_by_itself_opens_an_install_tab_in_the_running_cockpit(tmp_path, monkeypatch, old):
    """With the cockpit's tmux running, the run is one more `install` tab (install-<n>, the lowest
    free n), so it shows in the tab row without the cockpit switching to it; while its pane lives,
    setup counts as running. On the server an older surface started (socket `hai`, before setup's
    switch, D.196) the tab takes the old spelling that surface lists, hai-install-<n>."""
    sock, absent = f"pronis-test-{os.getpid()}", f"pronis-test-absent-{os.getpid()}"
    pre = "hai-" if old else ""
    # The new socket first, as on a box: with `old`, nothing answers there and the old one is used.
    monkeypatch.setattr(git_sync, "TAB_SOCKETS", {absent: "install", sock: "hai-install"} if old else {sock: "install"})
    # A spawn that missed the tab must fail here, never start a real unit on this box.
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/systemd-run").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "bin/systemd-run").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    tmux = ["tmux", "-L", sock, "-f", "/dev/null"]
    root = tmp_path / "root"
    (root / "machine/sync").mkdir(parents=True)
    # Stands in for the real runner: stays up until told, so the tab is seen running.
    release = tmp_path / "release"
    (root / "machine/sync/setup_run.py").write_text(
        f"import pathlib, time\nwhile not pathlib.Path({str(release)!r}).exists(): time.sleep(0.05)\n")
    subprocess.run([*tmux, "new-session", "-d", "-s", f"{pre}claude-1", "sleep 60"], check=True)
    try:
        assert not git_sync.setup_running()  # another launcher's tab is not a setup run
        # The cockpit keeps a finished launcher's pane (remain-on-exit): an earlier run's tab, done.
        subprocess.run([*tmux, "set-option", "-g", "remain-on-exit", "on"], check=True)
        subprocess.run([*tmux, "new-session", "-d", "-s", f"{pre}install-1", "true"], check=True)
        deadline = time.monotonic() + 10
        while git_sync._tab_sessions() != [(f"{pre}claude-1", True), (f"{pre}install-1", False)]:
            assert time.monotonic() < deadline, git_sync._tab_sessions()
            time.sleep(0.05)
        assert not git_sync.setup_running()
        SPAWN(root, "")
        panes = subprocess.run([*tmux, "list-panes", "-a", "-F", "#{session_name} #{session_path}"],
                               capture_output=True, text=True, check=True).stdout.split("\n")
        assert f"{pre}install-2 {root}" in panes
        assert git_sync.setup_running()
        release.touch()
        deadline = time.monotonic() + 10
        while git_sync.setup_running() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not git_sync.setup_running()
    finally:
        subprocess.run([*tmux, "kill-server"], check=False)
        (Path(os.environ.get("TMUX_TMPDIR") or "/tmp") / f"tmux-{os.getuid()}" / sock).unlink(missing_ok=True)


def test_setup_by_itself_runs_in_a_unit_when_the_cockpit_is_down(tmp_path, monkeypatch):
    """No cockpit tmux (a headless box, the cockpit stopped): the run goes to the transient unit."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    called = tmp_path / "called"
    (bin_dir / "systemd-run").write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {called}\n')
    (bin_dir / "systemd-run").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    SPAWN(tmp_path, "Updating: a new step. ")
    argv = called.read_text().split("\n")
    assert f"--unit={git_sync.SETUP_UNIT}" in argv
    assert argv[-4:-1] == [sys.executable, str(tmp_path / "machine/sync/setup_run.py"), "Updating: a new step. "]


def test_a_setup_run_still_going_is_never_joined_by_a_second(pair, stamp, monkeypatch):
    """install.sh takes minutes and stamps only at its end; a tick that pulled another commit meanwhile
    (HEAD moved, so the once-per-commit record no longer matches) must not start a second run beside it."""
    _, clone = pair
    stamp.write_text(run(clone, "rev-parse", "HEAD"))
    (clone / "machine/install").mkdir(parents=True)
    commit(clone, "x\n", "a new step", "machine/install/install.sh")
    monkeypatch.setattr(git_sync, "setup_running", lambda: True)
    out = git_sync.setup_by_itself(clone, git_sync.setup_changed(clone))
    assert "setup is already running" in out
    assert not git_sync.SETUP_ATTEMPT.exists()


def test_setup_starts_by_itself_only_for_the_checkout_this_box_runs(pair, stamp, tmp_path, monkeypatch):
    """A worktree's test or doctor read its own setup state and opened a real install.sh tab with the
    worktree as root, which install.sh refused (2026-12-09): only the box's root link starts setup."""
    _, clone = pair
    stamp.write_text(run(clone, "rev-parse", "HEAD"))
    (clone / "machine/install").mkdir(parents=True)
    commit(clone, "x\n", "a new step", "machine/install/install.sh")
    monkeypatch.setattr(git_sync, "setup_running", lambda: False)
    (tmp_path / "live").mkdir()
    link = tmp_path / "root-link"
    link.symlink_to(tmp_path / "live")
    monkeypatch.setattr(git_sync, "BOX_ROOT", link)
    out = git_sync.setup_by_itself(clone, git_sync.setup_changed(clone))
    assert f"this box runs {tmp_path / 'live'}" in out
    assert not git_sync.SETUP_ATTEMPT.exists()
    started = []
    monkeypatch.setattr(git_sync, "_spawn_setup", lambda root, line: started.append(root))
    link.unlink()
    link.symlink_to(clone)
    assert "setup runs by itself" in git_sync.setup_by_itself(clone, git_sync.setup_changed(clone))
    assert started == [clone]


def test_a_setup_run_that_could_not_start_is_tried_again(pair, stamp, monkeypatch):
    _, clone = pair
    stamp.write_text(run(clone, "rev-parse", "HEAD"))
    (clone / "machine/install").mkdir(parents=True)
    commit(clone, "x\n", "a new step", "machine/install/install.sh")
    monkeypatch.setattr(git_sync, "setup_running", lambda: False)

    def refused(root, line):
        assert git_sync.setup_started_for(root)  # recorded before the start, never after
        raise OSError("tmux refused the session")
    monkeypatch.setattr(git_sync, "_spawn_setup", refused)
    assert "could not start by itself (tmux refused the session)" in git_sync.setup_by_itself(
        clone, git_sync.setup_changed(clone))
    assert not git_sync.setup_started_for(clone)


def test_the_started_notice_names_the_first_titles_and_counts_the_rest():
    titles = [f"change {n}" for n in range(1, 8)]
    assert git_sync.updating(titles) == "Updating: change 1; change 2; change 3; change 4; change 5; and 2 more. "
    assert git_sync.updating([]) == ""
    assert len(git_sync.updating(["x" * 5000] * 900)) < 600  # one argv entry however old the stamp


def test_a_box_that_waits_for_update_leaves_a_setup_change_to_run_setup(pair, stamp, settings,
                                                                        monkeypatch, capsys):
    """Unticked, nothing runs by itself: a setup change already on disk (a commit made here) holds
    the restarts and the card asks for Run setup."""
    _, clone = pair
    stamp.write_text(run(clone, "rev-parse", "HEAD"))
    settings.write_text("auto_update = false\n")
    (clone / "machine/install").mkdir(parents=True)
    commit(clone, "x\n", "a step made here", "machine/install/install.sh")
    restarts: list[bool] = []
    monkeypatch.setattr(git_sync, "restart_stale", lambda *a, **kw: restarts.append(True) or [])
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **kw: None)
    monkeypatch.setattr(git_sync.notify, "notice", lambda *a, **kw: None)
    assert git_sync.main(["--root", str(clone)]) == 0
    assert restarts == []
    assert "changed setup (a step made here): Run setup to finish it" in capsys.readouterr().out


def test_the_memoryfield_is_pulled_without_being_asked(shared, settings):
    _, clone = shared
    settings.unlink()
    push_from_other(shared, "pages/theirs.md", "theirs\n", "theirs")
    assert "fast-forwarded 1" in git_sync.sync(clone)


def test_a_code_commit_is_never_pushed_and_asks_for_a_pull_request(pair):
    server, clone = pair
    commit(clone, "two\n", "two")
    report = git_sync.sync(clone)
    assert "open a pull request" in report and git_sync.notice_reason(report) == "pull-request"
    assert "two" not in run(server, "log", "--format=%s", "main")


def test_a_code_checkout_with_its_own_commits_takes_no_merge(pair):
    server, clone = pair
    commit(clone, "mine\n", "mine")
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    mine = run(clone, "rev-parse", "HEAD")
    assert "1 incoming commit(s) wait" in git_sync.sync(clone)
    assert run(clone, "rev-parse", "HEAD") == mine and not (clone / "theirs.txt").exists()


def test_once_the_pull_request_is_merged_the_checkout_moves_onto_main(pair):
    """Merged under another hash (a squash or a rebase), the server holds every change."""
    server, clone = pair
    commit(clone, "mine\n", "mine")
    other = clone.parent / "other"
    run(clone.parent, "clone", "--quiet", str(server), str(other))
    run(other, "-c", "user.email=t@example.invalid", "-c", "user.name=T", "fetch", "--quiet", str(clone), "main")
    run(other, "-c", "user.email=t@example.invalid", "-c", "user.name=T", "cherry-pick", "FETCH_HEAD")
    run(other, "push", "--quiet", "origin", "main")
    assert git_sync.sync(clone, dry_run=True).startswith("clone: would move onto")
    report = git_sync.sync(clone)
    assert "are on origin now" in report and git_sync.notice_reason(report) is None
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")


def test_a_remote_commit_is_fast_forwarded(pair):
    server, clone = pair
    other = clone.parent / "other"
    run(clone.parent, "clone", "--quiet", str(server), str(other))
    run(other, "config", "user.email", "t@example.invalid")
    run(other, "config", "user.name", "Test")
    commit(other, "three\n", "three")
    run(other, "push", "--quiet", "origin", "main")

    assert "fast-forwarded 1 commit" in git_sync.sync(clone)
    assert (clone / "file.txt").read_text() == "three\n"


def push_from_other(pair, name: str, text: str, message: str) -> None:
    """Commit `name` in a second clone and push it, as the other box would."""
    server, clone = pair
    other = clone.parent / "other"
    if not other.exists():
        run(clone.parent, "clone", "--quiet", str(server), str(other))
        run(other, "config", "user.email", "t@example.invalid")
        run(other, "config", "user.name", "Test")
    run(other, "pull", "--quiet", "--ff-only")
    (other / name).parent.mkdir(parents=True, exist_ok=True)
    (other / name).write_text(text)
    run(other, "add", name)
    run(other, "commit", "--quiet", "-m", message)
    run(other, "push", "--quiet", "origin", "main")


def test_a_dirty_worktree_is_never_fast_forwarded_over(pair):
    """The case that would destroy work: uncommitted edits here, new commits
    there to the same file. The edit must survive and a person must be asked."""
    _, clone = pair
    push_from_other(pair, "file.txt", "theirs\n", "theirs")

    (clone / "file.txt").write_text("mine, not committed\n")
    report = git_sync.sync(clone)
    assert "needs a person" in report and "file.txt" in report
    assert (clone / "file.txt").read_text() == "mine, not committed\n"
    assert git_sync.notice_reason(report) == "edits"
    assert re.search(r"file\.txt \(last edited \d{1,2} \w+ \d\d:\d\d\)", report), report


@pytest.mark.parametrize("incoming", ["changed", "untracked"])
def test_a_build_rewriting_a_tracked_ignored_file_does_not_block_a_fast_forward(pair, incoming):
    """The 2026-12-14 engine case: frontend/tsconfig.tsbuildinfo is tracked though .gitignore
    names it, every `tsc -b` rewrites it, and an incoming commit touching it left the box
    "needs a person". Build output is restored from HEAD and the pull goes through."""
    server, clone = pair
    push_from_other(pair, ".gitignore", "*.tsbuildinfo\n", "ignore build info")
    other = clone.parent / "other"
    (other / "app.tsbuildinfo").write_text("build one\n")
    run(other, "add", "--force", "app.tsbuildinfo")
    run(other, "commit", "--quiet", "-m", "tracked by mistake")
    run(other, "push", "--quiet", "origin", "main")
    assert "fast-forwarded" in git_sync.sync(clone)

    if incoming == "changed":
        (other / "app.tsbuildinfo").write_text("build two\n")
        run(other, "commit", "--quiet", "-am", "rebuilt")
    else:
        run(other, "rm", "--quiet", "--cached", "app.tsbuildinfo")
        run(other, "commit", "--quiet", "-m", "untrack")
    run(other, "push", "--quiet", "origin", "main")

    (clone / "app.tsbuildinfo").write_text("build here\n")
    report = git_sync.sync(clone)
    assert "fast-forwarded 1 commit" in report, report
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")
    assert run(clone, "status", "--porcelain") == ""


def test_an_edit_to_another_file_does_not_block_a_fast_forward(pair):
    """The 2026-10-14 case: surface sat 7 commits behind over a CSS edit
    none of them touched. The pull goes through and the edit rides along."""
    server, clone = pair
    push_from_other(pair, "other.txt", "new\n", "other file")

    (clone / "file.txt").write_text("mine, not committed\n")
    assert "fast-forwarded 1 commit" in git_sync.sync(clone)
    assert (clone / "file.txt").read_text() == "mine, not committed\n"
    assert (clone / "other.txt").read_text() == "new\n"
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")


def test_untracked_files_do_not_block_a_fast_forward(pair):
    """These checkouts are full of untracked and ignored files by design; a
    fast-forward does not touch them, so they must not stop one."""
    server, clone = pair
    other = clone.parent / "other"
    run(clone.parent, "clone", "--quiet", str(server), str(other))
    run(other, "config", "user.email", "t@example.invalid")
    run(other, "config", "user.name", "Test")
    commit(other, "four\n", "four")
    run(other, "push", "--quiet", "origin", "main")

    (clone / "local.env").write_text("SECRET=1\n")
    assert "fast-forwarded" in git_sync.sync(clone)
    assert (clone / "local.env").exists()


def test_a_conflicting_divergence_is_handed_back_untouched(shared):
    """Both sides changed the same lines: the one decision an unattended
    process must not make. Nothing moves — not HEAD, not the worktree, not
    the index — and a person is asked."""
    server, clone = shared
    push_from_other(shared, "file.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine")

    before = run(clone, "rev-parse", "HEAD")
    report = git_sync.sync(clone)
    assert "diverged" in report and "needs a person" in report and "file.txt" in report
    assert git_sync.notice_reason(report) == "conflict"
    assert run(clone, "rev-parse", "HEAD") == before
    assert run(clone, "status", "--porcelain", "--untracked-files=no") == ""
    assert run(server, "rev-parse", "main") != before


def test_a_clean_divergence_is_merged_and_pushed(shared):
    """The 2026-10-12 case: each box committed to different files. The merge
    keeps the local commit's hash, and the server ends up with both sides."""
    server, clone = shared
    push_from_other(shared, "pages/other.md", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine", "pages/file.md")
    mine = run(clone, "rev-parse", "HEAD")

    report = git_sync.sync(clone)
    assert "merged 1 commit(s)" in report and "pushed" in report, report
    assert git_sync.notice_reason(report) is None
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")
    run(clone, "merge-base", "--is-ancestor", mine, "HEAD")
    assert (clone / "pages/file.md").read_text() == "mine\n"
    assert (clone / "pages/other.md").read_text() == "theirs\n"


def test_a_clean_divergence_merges_past_an_unrelated_edit(shared):
    """Diverged and dirty at once: the edit is in a file neither side's
    commits touch, so the merge goes through and leaves it as it was."""
    server, clone = shared
    push_from_other(shared, "pages/other.md", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine", "pages/file.md")
    commit(clone, "tracked\n", "third", "pages/third.md")
    (clone / "pages/third.md").write_text("edited, not committed\n")

    assert "merged" in git_sync.sync(clone)
    assert (clone / "pages/third.md").read_text() == "edited, not committed\n"
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")


def test_a_merge_stopped_by_a_hook_leaves_no_half_merge(shared):
    """merge-tree said clean but the real merge failed: the repository goes
    back to where it was, never to a MERGE_HEAD the next tick trips on."""
    _, clone = shared
    push_from_other(shared, "other.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine")
    hook = clone / ".git" / "hooks" / "pre-merge-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    before = run(clone, "rev-parse", "HEAD")
    report = git_sync.sync(clone)
    assert "merge stopped" in report and git_sync.notice_reason(report) == "conflict"
    assert run(clone, "rev-parse", "HEAD") == before
    assert not (clone / ".git" / "MERGE_HEAD").exists()
    assert run(clone, "status", "--porcelain", "--untracked-files=no") == ""


def test_dry_run_never_merges(shared):
    _, clone = shared
    push_from_other(shared, "other.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine", "pages/file.md")
    before = run(clone, "rev-parse", "HEAD")
    assert "would merge 1 commit(s) and push 1" in git_sync.sync(clone, dry_run=True)
    assert run(clone, "rev-parse", "HEAD") == before


def test_an_index_lock_stops_it(pair):
    """Another git process — or an agent mid-commit — owns the repository."""
    server, clone = pair
    other = clone.parent / "other"
    run(clone.parent, "clone", "--quiet", str(server), str(other))
    run(other, "config", "user.email", "t@example.invalid")
    run(other, "config", "user.name", "Test")
    commit(other, "five\n", "five")
    run(other, "push", "--quiet", "origin", "main")

    (clone / ".git" / "index.lock").write_text("")
    report = git_sync.sync(clone)
    assert "holds the index" in report and "skipped" in report


def test_a_repository_without_the_remote_is_left_alone(tmp_path):
    repo = tmp_path / "stranger"
    repo.mkdir()
    run(repo, "init", "--quiet", "--initial-branch=main")
    assert "no sync remote" in git_sync.sync(repo)


def test_dry_run_changes_nothing(shared):
    server, clone = shared
    commit(clone, "two\n", "two", "pages/two.md")
    before = run(server, "rev-parse", "main")
    assert "would push 1 commit" in git_sync.sync(clone, dry_run=True)
    assert run(server, "rev-parse", "main") == before


def test_notice_reason_classifies_report_lines():
    """Routine lines (level, fast-forwarded, merged, pushed, no remote, a
    dry-run 'would ...') never match; the rest name a stuck condition: a
    conflict, busy (rebase/merge/cherry-pick/index lock), a failed fetch or
    push, and a detached HEAD."""
    cases = {
        "x: 5 behind and uncommitted edits to a.py conflict with them — needs a person, skipped": "edits",
        "x: 5 behind but a rebase is in progress, skipped": "busy",
        "x: 5 behind but a merge is in progress, skipped": "busy",
        "x: 5 behind but a cherry-pick is in progress, skipped": "busy",
        "x: 5 behind but another git process holds the index, skipped": "busy",
        "x: diverged, 1 here and 2 there, and the merge conflicts in a.py — needs a person, skipped": "conflict",
        "x: merged 2 commit(s) from origin under 1 local, then pushed 1 commit(s)": None,
        "x: merged 2 commit(s) from origin under 1 local, then push failed (boom), skipped": "push-failed",
        "x: git merge --ff-only: error: The following untracked working tree files would be overwritten by merge": "conflict",
        "x: fetch failed (boom), skipped": "fetch-failed",
        "x: push failed (boom), skipped": "push-failed",
        "x: detached HEAD, skipped": "detached",
        "x: level at abc1234": None,
        "x: fast-forwarded 1 commit(s) to abc1234": None,
        "x: pushed 1 commit(s)": None,
        "x: no sync remote, skipped": None,
        "x: would push 1 commit(s)": None,
        "x: would fast-forward 1 commit(s)": None,
    }
    assert cases  # non-empty: the assertions below would vacuously pass otherwise
    for report, expected in cases.items():
        assert git_sync.notice_reason(report) == expected, report


def _dirty_and_behind(pair, run_, commit_) -> None:
    """Push a commit from a second clone, then leave `clone`'s worktree dirty
    on the same file: behind, and unable to fast-forward over the edit."""
    server, clone = pair
    other = clone.parent / "other"
    run_(clone.parent, "clone", "--quiet", str(server), str(other))
    run_(other, "config", "user.email", "t@example.invalid")
    run_(other, "config", "user.name", "Test")
    commit_(other, "theirs\n", "theirs")
    run_(other, "push", "--quiet", "origin", "main")
    (clone / "file.txt").write_text("mine, not committed\n")


def test_main_notifies_once_for_a_notice_worthy_repo(pair, monkeypatch):
    _, clone = pair
    _dirty_and_behind(pair, run, commit)

    notified: list[str] = []
    cleared: list[set[str]] = []
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, *a, **kw: notified.append(key))
    monkeypatch.setattr(
        git_sync.notify, "clear_resolved", lambda active, **kw: cleared.append(set(active))
    )

    assert git_sync.main(["--root", str(clone)]) == 0
    assert notified == [f"git_sync:{clone.name}:edits"]
    # The still-active key is passed through to housekeeping so a later,
    # genuinely resolved tick is what prunes it — not this one.
    assert cleared == [{f"git_sync:{clone.name}:edits"}]


def test_a_pass_leaves_a_checkout_under_its_old_name(pair, monkeypatch):
    """The daily pass never renames a folder: the setup card names the rename and the person's run does it (D.180)."""
    _, clone = pair
    (clone / "old-voice").mkdir()
    run(clone / "old-voice", "init", "--quiet", "--initial-branch=main")
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda active, **kw: None)

    assert git_sync.main(["--root", str(clone)]) == 0
    assert (clone / "old-voice" / ".git").is_dir() and not (clone / "old-voice").is_symlink()
    assert not (clone / "voice").exists()


def test_main_tells_the_owner_once_about_a_merge_it_handled(shared, monkeypatch):
    """A clean merge is no condition to escalate, but the owner hears that his
    boxes diverged: one low-urgency notice, and nothing kept in notice state."""
    _, clone = shared
    push_from_other(shared, "pages/other.md", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine", "pages/file.md")

    sent: list[tuple] = []
    notified: list[str] = []
    monkeypatch.setattr(git_sync.notify, "send", lambda *a: sent.append(a))
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, *a, **kw: notified.append(key))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda active, **kw: None)

    assert git_sync.main(["--root", str(clone)]) == 0
    assert len(sent) == 1 and sent[0][2] == "low" and "merged" in sent[0][1]
    assert notified == []


def test_main_gives_a_transient_condition_and_an_edit_in_progress_their_grace(pair, monkeypatch):
    """An index lock is someone mid-commit and clears by itself. An uncommitted edit usually does too,
    once an agent at work commits it: "surface needs you" came two minutes after the edit (2026-12-15)."""
    _, clone = pair
    push_from_other(pair, "file.txt", "theirs\n", "theirs")
    (clone / ".git" / "index.lock").write_text("")

    calls: list[tuple[str, dict]] = []
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, *a, **kw: calls.append((key, kw)))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda active, **kw: None)
    assert git_sync.main(["--root", str(clone)]) == 0
    assert calls == [(f"git_sync:{clone.name}:busy", {"grace_s": git_sync.GRACE_S})]

    (clone / ".git" / "index.lock").unlink()
    (clone / "file.txt").write_text("mine, not committed\n")
    calls.clear()
    assert git_sync.main(["--root", str(clone)]) == 0
    assert calls == [(f"git_sync:{clone.name}:edits",
                      {"urgency": "critical", "grace_s": git_sync.EDITS_GRACE_S})]


def test_the_cockpit_s_row_covers_every_addon_that_lives_in_a_core_checkout():
    """addons.py unit_inputs leaves these addons to the `pronis-surface` row, so one it does not name
    would never restart the cockpit onto its new handlers."""
    from machine.addons import addons

    root = git_sync.ROOT
    hosts = {root.resolve(): ".", (root / "surface").resolve(): "surface"}
    seen = []
    for name, row in addons.load_catalogue(root / "machine/addons/catalogue.toml").items():
        host = hosts.get(addons.checkout(row, root).resolve())
        manifest = addons.checkout(row, root) / row.get("path", "") / "addon.toml"
        if host is None or not manifest.is_file():
            continue
        for module in tomllib.loads(manifest.read_text()).get("surface", {}).get("handlers", []):
            code = f"{row['path']}/{module.replace('.', '/')}.py"
            assert any(h == host and code.startswith(p) for h, p in git_sync.RUNS["pronis-surface"]), (name, code)
            seen.append(name)
    assert "backup" in seen


def test_a_commit_not_pushed_yet_gets_its_grace(pair, monkeypatch):
    """A session that commits, tests, then pushes leaves its commit here for some minutes: "pronis needs
    a look" came one minute after the commit (2026-12-28). One that is still here after the grace is heard."""
    _, clone = pair
    commit(clone, "mine\n", "mine")

    calls: list[tuple[str, dict]] = []
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, *a, **kw: calls.append((key, kw)))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda active, **kw: None)
    assert git_sync.main(["--root", str(clone)]) == 0
    assert calls == [(f"git_sync:{clone.name}:pull-request", {"grace_s": git_sync.GRACE_S})]


def test_main_does_not_notify_for_a_routine_sync(pair, monkeypatch):
    _, clone = pair
    notified: list[str] = []
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, *a, **kw: notified.append(key))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda active, **kw: None)

    assert git_sync.main(["--root", str(clone)]) == 0
    assert notified == []


def test_dry_run_never_calls_notify_even_when_dirty_and_behind(pair, monkeypatch):
    """sync() still reports a conflict under --dry-run (the conflict check
    runs before the dry-run branch) — main() must not let that reach notify
    regardless, so checking on it by hand never fires a notice."""
    _, clone = pair
    _dirty_and_behind(pair, run, commit)

    calls: list[str] = []
    monkeypatch.setattr(git_sync.notify, "notice", lambda *a, **kw: calls.append("notice"))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **kw: calls.append("clear"))

    assert git_sync.main(["--root", str(clone), "--dry-run"]) == 0
    assert calls == []


def test_a_pass_waits_out_an_install_holding_the_checkouts(pair, monkeypatch):
    """install.sh fetches the same checkouts; two fetches at once fail with
    `cannot lock ref`, so whoever holds the lock goes alone and the timer
    simply catches up on its next tick."""
    server, clone = pair
    other = server.parent / "other"
    run(server.parent, "clone", "--quiet", str(server), str(other))
    run(other, "config", "user.email", "t@example.invalid")
    run(other, "config", "user.name", "Test")
    commit(other, "two\n", "two")
    run(other, "push", "--quiet", "origin", "main")
    before = run(clone, "rev-parse", "HEAD")
    monkeypatch.setattr(git_sync.notify, "notice", lambda *a, **kw: None)
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **kw: None)

    holder = subprocess.Popen(["flock", "-o", str(clone / ".git" / git_sync.LOCK), "sleep", "30"])
    try:
        for _ in range(50):  # flock(1) creates the file only once it runs
            if (clone / ".git" / git_sync.LOCK).exists():
                break
            time.sleep(0.1)
        time.sleep(0.2)
        assert git_sync.main(["--root", str(clone)]) == 0
        assert run(clone, "rev-parse", "HEAD") == before
    finally:
        holder.kill()
        holder.wait()
    assert git_sync.main(["--root", str(clone)]) == 0
    assert run(clone, "rev-parse", "HEAD") != before


def test_the_real_composition_is_discovered(tmp_path):
    """Repositories are found, not listed, so a new sidecar is carried the day
    it is cloned rather than the day someone remembers this file."""
    root = tmp_path / "root"
    (root / ".git").mkdir(parents=True)
    for name in ("alpha", "beta"):
        (root / name / ".git").mkdir(parents=True)
    (root / "not-a-repo").mkdir()
    assert [p.name for p in git_sync.repos(root)] == ["root", "alpha", "beta"]


@pytest.fixture
def forge(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    """A 'server' directory holding pronis.git and memoryfield.git side by
    side, and a composition root cloned from the first — the shape a box is in
    before anything has cloned the shared memoryfield (D.52). One entry in
    `CLONED` stands for all of them."""
    monkeypatch.setattr(git_sync, "CLONED", ("memoryfield",))
    server = tmp_path / "server"
    for name in ("pronis", "memoryfield"):
        seed = tmp_path / f"seed-{name}"
        seed.mkdir()
        run(seed, "init", "--quiet", "--initial-branch=main")
        run(seed, "-c", "user.name=T", "-c", "user.email=t", "commit", "--quiet",
            "--allow-empty", "-m", name)
        run(tmp_path, "clone", "--bare", "--quiet", str(seed), str(server / f"{name}.git"))
    root = tmp_path / "pronis"
    run(tmp_path, "clone", "--quiet", "--origin", "origin", str(server / "pronis.git"), str(root))
    return server, root


def test_a_missing_shared_checkout_is_cloned_beside_the_root(forge):
    _, root = forge
    [report] = git_sync.clone_missing(root)
    assert "cloned" in report
    assert run(root / "memoryfield", "remote") == "origin"
    assert git_sync.notice_reason(report) is None
    assert git_sync.clone_missing(root) == []


def test_an_existing_directory_is_never_cloned_over(forge):
    _, root = forge
    (root / "memoryfield").mkdir()
    (root / "memoryfield" / "note.md").write_text("mine\n")
    assert git_sync.clone_missing(root) == []
    assert (root / "memoryfield" / "note.md").read_text() == "mine\n"


def test_a_checkout_under_its_old_name_is_not_cloned_again(forge):
    _, root = forge
    (root / "hai-memoryfield").mkdir()
    assert git_sync.clone_missing(root) == []
    assert not (root / "memoryfield").exists()


def test_a_renamed_symlinked_sidecar_lists_one_repository(tmp_path):
    root = tmp_path / "pronis"
    for repo in (root, root / "surface", root / "context"):
        repo.mkdir(parents=True, exist_ok=True)
        run(repo, "init", "--quiet", "--initial-branch=main")
    (root / "old-surface").symlink_to("surface")
    found = git_sync.repos(root)
    # Named by the real folder, so a report says `surface` whichever name sorts first.
    assert [p.name for p in found] == ["pronis", "context", "surface"]


def test_a_unit_alias_is_linked_beside_the_unit(tmp_path, monkeypatch):
    root, home = tmp_path / "root", tmp_path / "units"
    (root / "machine/boot/units").mkdir(parents=True)
    unit = root / "machine/boot/units/pronis-x.service"
    unit.write_text("[Service]\nExecStart=/bin/true\n[Install]\nAlias=x.service y.service\n")
    monkeypatch.setattr(git_sync, "_user_units", lambda: home)
    monkeypatch.setattr(git_sync, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 0))
    assert git_sync._enable_new_unit(root, "pronis-x.service")
    assert (home / "pronis-x.service").resolve() == unit
    for name in ("x.service", "y.service"):
        assert os.readlink(home / name) == "pronis-x.service", name


def test_a_server_without_the_repository_is_reported_quietly(forge):
    server, root = forge
    import shutil
    shutil.rmtree(server / "memoryfield.git")
    [report] = git_sync.clone_missing(root)
    assert "not cloned" in report
    assert git_sync.notice_reason(report) is None
    assert not (root / "memoryfield").exists()


def test_dry_run_clones_nothing(forge):
    _, root = forge
    [report] = git_sync.clone_missing(root, dry_run=True)
    assert "would clone" in report
    assert not (root / "memoryfield").exists()


@pytest.fixture(autouse=True)
def no_real_units(monkeypatch, tmp_path):
    """No test reads or restarts this box's own systemd units, reads its sound streams, or moves its root link."""
    monkeypatch.setattr(git_sync, "root_link", lambda: tmp_path / "share" / "pronis" / "root")
    # No test reaches the network or this box's state.
    monkeypatch.setattr(git_sync.companions, "PUBLIC_BASE", f"file://{tmp_path}/no-github")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "no-config"))  # never this box's unit links
    # Nor its ~/.config/pronis, ~/.local/state/pronis: the browser site on here rebuilt (or failed to) in every pass test.
    monkeypatch.setenv("HOME", str(tmp_path / "box"))
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(git_sync, "systemctl", lambda *args: calls.append(args)
                        or subprocess.CompletedProcess(args, 0, "", ""))
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    monkeypatch.setattr(git_sync, "unit_busy", lambda unit: False)
    monkeypatch.setattr(git_sync, "sink_inputs", lambda: [])
    monkeypatch.setattr(git_sync, "guest_chatting", lambda: False)
    monkeypatch.setattr(git_sync, "jarvis_turn_running", lambda: False)
    monkeypatch.setattr(git_sync, "model_in_flight", lambda: False)
    monkeypatch.setattr(git_sync, "ledger_running", lambda lane, unit="": False)
    monkeypatch.setattr(git_sync, "agent_ticking", lambda: False)
    monkeypatch.setattr(git_sync, "approval_pending", lambda: False)
    monkeypatch.setattr(git_sync, "bench_running", lambda: False)
    monkeypatch.setattr(git_sync, "brief_writing", lambda: False)
    monkeypatch.setattr(git_sync, "_browser_stale", lambda repo: False)
    return calls


#: The real one; the fixture above stands a fake in for every other test.
REAL_UNIT_STARTED = git_sync.unit_started
REAL_BENCH_RUNNING = git_sync.bench_running
REAL_BRIEF_WRITING = git_sync.brief_writing
REAL_BROWSER_STALE = git_sync._browser_stale


@pytest.mark.parametrize(("stamp", "awake"), [
    (3600, 1000),  # the clock ran an hour ahead at boot and was pulled back (2026-11-08)
    (0, 100),      # a suspend: the monotonic clock missed 900 s of it
])
def test_a_unit_started_no_later_than_either_clock_says(monkeypatch, stamp, awake):
    """A unit started at `STARTED`, seen 1000 s later. A start read too late hides every change
    made in between, so the old code kept running; too early only costs a spare restart."""
    shown = (f"ActiveState=active\nActiveEnterTimestamp=@{STARTED + stamp}\n"
             "ActiveEnterTimestampMonotonic=50000000\n")
    monkeypatch.setattr(git_sync, "systemctl",
                        lambda *args: subprocess.CompletedProcess(args, 0, shown, ""))
    monkeypatch.setattr(git_sync.time, "time", lambda: STARTED + 1000.0)
    monkeypatch.setattr(git_sync.time, "clock_gettime", lambda clock: 50.0 + awake)
    assert REAL_UNIT_STARTED("pronis-surface") == STARTED


#: Before the change in every `composition` below, and after its first commit.
STARTED = 1_500_000_000


def backdate(repo: Path) -> None:
    """Move every reflog entry so far to before `STARTED`."""
    log = repo / ".git" / "logs" / "HEAD"
    log.write_text(re.sub(r"> \d+ ", "> 1000000000 ", log.read_text()))


@pytest.fixture
def composition(tmp_path: Path, monkeypatch) -> Path:
    """A root with one sidecar, both committed long before the units "started".

    The reflog's timestamps are rewritten into the past rather than slept past:
    `HEAD@{@STARTED}` then names the first commit, and whatever the test commits
    next lands after it.
    """
    root = tmp_path / "pronis"
    for repo in (root, root / "context"):
        (repo / "src").mkdir(parents=True)
        run(repo, "init", "--quiet", "--initial-branch=main")
        run(repo, "config", "user.email", "t@example.invalid")
        run(repo, "config", "user.name", "Test")
        (repo / "src" / "code.py").write_text("one\n")
        run(repo, "add", "src")
        run(repo, "commit", "--quiet", "-m", "one")
        backdate(repo)
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit in ("pronis-context", "pronis-gateway") else None)
    return root


def change(repo: Path, path: str, text: str = "two\n") -> None:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text)
    run(repo, "add", path)
    run(repo, "commit", "--quiet", "-m", f"change {path}")


def restarted(calls) -> list[str]:
    return [args[1] for args in calls if args[0] == "try-restart"]


def test_a_unit_whose_code_changed_after_it_started_is_restarted(composition, no_real_units):
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert sorted(restarted(no_real_units)) == ["pronis-context.service", "pronis-gateway.service"]
    assert ("daemon-reload",) in no_real_units
    assert any(r.startswith("pronis-context: restarted") for r in reports)


def test_a_second_restart_pass_waits_for_the_first(composition, no_real_units):
    """The cockpit's restart button and a running pass once synced the engine's venv together; one lost."""
    import threading
    change(composition / "context", "src/code.py")
    git_sync._state_dir().mkdir(parents=True, exist_ok=True)
    first = open(git_sync._state_dir() / git_sync.RESTART_LOCK, "w")
    fcntl.flock(first, fcntl.LOCK_EX)  # the pass already restarting
    second = threading.Thread(target=git_sync.restart_stale, args=(composition,))
    second.start()
    second.join(timeout=0.3)
    assert second.is_alive() and restarted(no_real_units) == []
    first.close()
    second.join(timeout=30)
    assert sorted(restarted(no_real_units)) == ["pronis-context.service", "pronis-gateway.service"]


def test_docs_and_tests_never_restart_anything(composition, no_real_units):
    change(composition / "context", "README.md")
    change(composition / "context", "src/tests/test_code.py")
    change(composition / "context", "src/test_code.py")

    assert git_sync.restart_stale(composition) == []
    assert no_real_units == []


def test_a_changed_unit_file_restarts_that_unit(composition, no_real_units):
    change(composition, "machine/boot/units/pronis-context.service")

    git_sync.restart_stale(composition)

    assert restarted(no_real_units) == ["pronis-context.service"]


def test_a_unit_that_is_not_running_is_left_stopped(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    change(composition / "context", "src/code.py")

    assert git_sync.restart_stale(composition) == []
    assert no_real_units == []


def test_a_live_coding_run_defers_the_restart(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "unit_busy", lambda unit: unit == "pronis-gateway")
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == ["pronis-context.service"]
    assert any("pronis-gateway" in r and "deferred" in r for r in reports)


def test_sound_playing_in_a_unit_defers_its_restart(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "unit_sounding", lambda unit: unit == "pronis-gateway")
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == ["pronis-context.service"]
    assert any("pronis-gateway" in r and "sound is playing" in r for r in reports)


def test_unit_sounding_counts_only_an_uncorked_stream_of_the_units_own(monkeypatch):
    monkeypatch.setattr(git_sync, "unit_pids", lambda unit: ["41", "42"])
    streams = [{"corked": True, "properties": {"application.process.id": "42"}},
               {"corked": False, "properties": {"application.process.id": "99"}}]
    monkeypatch.setattr(git_sync, "sink_inputs", lambda: streams)
    assert not git_sync.unit_sounding("pronis-window")

    streams.append({"corked": False, "properties": {"application.process.id": "41"}})
    assert git_sync.unit_sounding("pronis-window")


def test_unit_sounding_ignores_an_idle_web_audio_stream(monkeypatch):
    # 2026-11-17: a page in the window held a WebAudio stream uncorked with nothing playing,
    # and the refresh button went amber for "sound is playing".
    monkeypatch.setattr(git_sync, "unit_pids", lambda unit: ["41"])
    monkeypatch.setattr(git_sync, "sink_inputs", lambda: [
        {"corked": False, "properties": {"application.process.id": "41",
                                         "application.process.binary": "WebKitWebProcess",
                                         "media.role": "webaudio"}}])
    assert not git_sync.unit_sounding("pronis-window")


def test_the_windows_own_checks_never_restart_it(composition, no_real_units, monkeypatch):
    surface = composition / "surface"
    (surface / "window").mkdir(parents=True)
    run(surface, "init", "--quiet", "--initial-branch=main")
    run(surface, "config", "user.email", "t@example.invalid")
    run(surface, "config", "user.name", "Test")
    change(surface, "window/music.py", "one\n")
    backdate(surface)
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit == "pronis-window" else None)

    for check in ("selftest.py", "musiccheck.py", "check.sh", "termcheck.py"):
        change(surface, f"window/{check}")
    assert git_sync.restart_stale(composition) == []

    change(surface, "window/music.py")
    git_sync.restart_stale(composition)
    assert restarted(no_real_units) == ["pronis-window.service"]


def test_a_new_voice_lock_syncs_the_live_environment_the_wake_word_runs(
        composition, no_real_units, monkeypatch):
    """pronis-wake runs voice's .venv-live; a sync of .venv would leave it on old wheels."""
    voice = composition / "voice"
    (voice / "src").mkdir(parents=True)
    run(voice, "init", "--quiet", "--initial-branch=main")
    run(voice, "config", "user.email", "t@example.invalid")
    run(voice, "config", "user.name", "Test")
    change(voice, "uv.lock", "one\n")
    backdate(voice)
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit == "pronis-wake" else None)
    synced = []
    monkeypatch.setattr(git_sync, "_uv_sync", lambda repo, extras, environment=None:
                        synced.append((repo.name, environment, extras)) or True)
    change(voice, "uv.lock")

    git_sync.restart_stale(composition)

    assert synced == [("voice", ".venv-live", ("--group", "live", "--group", "stt"))]
    assert restarted(no_real_units) == ["pronis-wake.service"]


def test_a_new_lock_syncs_dependencies_first_and_a_failed_sync_blocks_the_restart(
        composition, no_real_units, monkeypatch):
    synced: list[str] = []
    monkeypatch.setattr(git_sync, "_uv_sync",
                        lambda repo, extras, environment=None: synced.append(repo.name) or False)
    change(composition / "context", "uv.lock")

    reports = git_sync.restart_stale(composition)

    assert synced == ["context"]
    assert restarted(no_real_units) == []
    assert any("dependencies not synced" in r for r in reports)
    assert git_sync.notice_reason(reports[0]) == "deps-failed"


def engine_checkout(root: Path) -> Path:
    """The engine's checkout, committed before the units started like the rest."""
    repo = root / "engine"
    (repo / "src").mkdir(parents=True)
    run(repo, "init", "--quiet", "--initial-branch=main")
    run(repo, "config", "user.email", "t@example.invalid")
    run(repo, "config", "user.name", "Test")
    (repo / "src" / "code.py").write_text("one\n")
    run(repo, "add", "src")
    run(repo, "commit", "--quiet", "-m", "one")
    backdate(repo)
    (repo / ".venv").mkdir()
    return repo


def test_a_rust_change_rebuilds_the_extension_before_the_restart(
        composition, no_real_units, monkeypatch):
    built: list[str] = []
    monkeypatch.setattr(git_sync, "_rust_build", lambda repo: built.append(repo.name) or True)
    change(engine_checkout(composition), "rust/crates/openjarvis-core/src/lib.rs")

    git_sync.restart_stale(composition)

    assert built == ["engine"]
    assert restarted(no_real_units) == ["pronis-gateway.service"]


def test_a_build_older_than_the_unit_start_is_still_caught_up(
        composition, no_real_units, monkeypatch):
    """The Rust change landed before the engine last started, as on a box that
    pulled it before this check existed: only the stamp knows the build is old."""
    repo = engine_checkout(composition)
    change(repo, "rust/lib.rs")
    backdate(repo)
    built: list[str] = []
    monkeypatch.setattr(git_sync, "_rust_build", lambda repo: built.append(repo.name) or True)

    git_sync.restart_stale(composition)
    assert built == ["engine"]

    (repo / git_sync.RUST_STAMP).write_text(git_sync._rust_tree(repo) + "\n")
    no_real_units.clear()
    assert git_sync.restart_stale(composition) == []


def test_a_failed_rust_build_leaves_the_engine_on_its_old_build(
        composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "_rust_build", lambda repo: False)
    change(engine_checkout(composition), "rust/crates/openjarvis-core/src/lib.rs")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == []
    assert any("pronis-gateway" in r and "not synced" in r for r in reports)


def test_an_engine_without_its_browser_gets_the_extra_and_chromium_without_a_restart(
        composition, no_real_units, monkeypatch):
    """A box that pulled the browser tools before this step existed has no file change
    to notice: only the stamp says Playwright or its Chromium is missing."""
    repo = engine_checkout(composition)
    monkeypatch.setattr(git_sync, "_browser_stale", REAL_BROWSER_STALE)
    version: list[str] = []
    monkeypatch.setattr(git_sync, "_browser_version", lambda repo: version[0] if version else None)
    synced: list[tuple[str, ...]] = []

    def sync(repo, extras, environment=None):
        synced.append(extras)
        version.append("1.63.0")
        return True

    def install(repo):
        (repo / git_sync.BROWSER_STAMP).write_text("1.63.0\n")
        return True

    monkeypatch.setattr(git_sync, "_uv_sync", sync)
    monkeypatch.setattr(git_sync, "_browser_install", install)

    reports = git_sync.restart_stale(composition)

    assert synced and "browser" in synced[0]
    assert any("Playwright and Chromium installed" in r for r in reports)
    assert restarted(no_real_units) == []  # the tools import Playwright per call
    assert (repo / git_sync.BROWSER_STAMP).read_text() == "1.63.0\n"
    assert git_sync.restart_stale(composition) == []


def test_a_failed_chromium_download_is_retried_and_restarts_nothing(
        composition, no_real_units, monkeypatch):
    engine_checkout(composition)
    monkeypatch.setattr(git_sync, "_browser_stale", lambda repo: True)
    monkeypatch.setattr(git_sync, "_browser_version", lambda repo: "1.63.0")
    monkeypatch.setattr(git_sync, "_browser_install", lambda repo: False)

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == []
    assert any("did not download, retried next tick" in r for r in reports)
    assert all(git_sync.notice_reason(r) is None for r in reports)


def test_a_console_script_an_exact_sync_deleted_is_put_back_and_its_failed_unit_started(
        composition, no_real_units, monkeypatch):
    """install.sh's exact sync dropped a console script; the unit crash-looped until setup (2026-12-06)."""
    repo = composition / "context"
    (repo / "pyproject.toml").write_text('[project]\nname = "context"\n'
                                         '[project.scripts]\npronis-memory = "context:main"\npronis-context = "context:main"\n')
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / ".venv" / "bin" / "pronis-context").write_text("")
    synced: list[tuple] = []

    def fake_sync(path, groups, environment=None, reinstall=None):
        synced.append((path.name, reinstall))
        (path / ".venv" / "bin" / "pronis-memory").write_text("")
        return True

    monkeypatch.setattr(git_sync, "_uv_sync", fake_sync)
    monkeypatch.setattr(git_sync, "systemctl", lambda *args: no_real_units.append(args) or subprocess.CompletedProcess(
        args, 0 if args[:2] == ("is-failed", "--quiet") and args[2] == "pronis-context.service" else 1, "", ""))

    assert git_sync.restart_stale(composition, dry_run=True) == ["context: would put back pronis-memory"]
    assert synced == []
    reports = git_sync.restart_stale(composition)

    assert synced == [("context", "context")]
    assert "context: put back pronis-memory" in reports
    assert ("start", "pronis-context.service") in no_real_units
    assert ("start", "pronis-gateway.service") not in no_real_units  # not failed: left to its own restart
    assert git_sync.restart_stale(composition) == []


def test_dry_run_restarts_nothing(composition, no_real_units):
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition, dry_run=True)

    assert restarted(no_real_units) == []  # reading a unit's holders is not restarting it
    assert any("would restart" in r for r in reports)


def test_a_dry_run_names_what_the_forced_button_would_cut(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "model_in_flight", lambda: True)
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition, dry_run=True)

    assert ("pronis-context: would restart — context changed since it started;"
            " would cut off: a model call is in flight") in reports


def test_a_change_the_unit_already_started_on_restarts_nothing(composition, no_real_units):
    change(composition / "context", "src/code.py")
    backdate(composition / "context")

    assert git_sync.restart_stale(composition) == []


def test_the_ignore_file_a_pull_installs_names_the_shared_folder_the_box_has(composition, no_real_units, monkeypatch):
    """A pull never changes what a box shares: a box whose checkout still holds the real `.hai-shared` keeps that name."""
    canonical = composition / "machine/sync/pronis.stignore"
    canonical.parent.mkdir(parents=True, exist_ok=True)
    canonical.write_text("!/.pronis-shared/**\n")
    (composition / ".stignore").write_text("old\n")
    (composition / ".hai-shared").mkdir()
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis.target" else None)
    git_sync.shared_stale(composition)
    assert (composition / ".stignore").read_text() == "!/.hai-shared/**\n"
    (composition / ".hai-shared").rmdir()
    (composition / ".pronis-shared").mkdir()
    (composition / ".stignore").write_text("old\n")
    git_sync.shared_stale(composition)
    assert (composition / ".stignore").read_text() == "!/.pronis-shared/**\n"


def test_a_stamp_from_before_the_rename_counts_until_the_new_one_exists(tmp_path):
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv/.hai-rust-build").write_text("abc\n")
    assert git_sync._read_stamp(tmp_path, git_sync.RUST_STAMP) == "abc"
    (tmp_path / ".venv/.rust-build").write_text("def\n")
    assert git_sync._read_stamp(tmp_path, git_sync.RUST_STAMP) == "def"
    with pytest.raises(OSError):
        git_sync._read_stamp(tmp_path, git_sync.BROWSER_STAMP)


def test_a_running_composition_gets_aw_sync_and_the_ignore_list_once(
        composition, no_real_units, monkeypatch, tmp_path):
    """D.93: the other box has to join the ActivityWatch sync with no one at its
    keyboard; a pull brings the unit and the ignore list, this step installs them."""
    unit = composition / "machine/boot/units/pronis-aw-sync.service"
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text("[Unit]\n")
    canonical = composition / "machine/sync/pronis.stignore"
    canonical.parent.mkdir(parents=True, exist_ok=True)
    canonical.write_text("new\n")
    (composition / ".stignore").write_text("old\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis.target" else None)

    reports = git_sync.restart_stale(composition)

    assert ("enable", "--now", "pronis-aw-sync.service") in no_real_units
    assert (tmp_path / "xdg/systemd/user/pronis-aw-sync.service").resolve() == unit
    assert (composition / ".stignore").read_text() == "new\n"
    assert reports == ["syncthing: installed machine/sync/pronis.stignore",
                       "pronis-aw-sync: enabled — ActivityWatch shared between boxes"]

    # Linked but not running (no aw-sync on this box): asked once, not every sync.
    no_real_units.clear()
    assert git_sync.restart_stale(composition) == []
    assert no_real_units == []


def test_a_running_composition_gets_the_machine_senses_unit_once(
        composition, no_real_units, monkeypatch, tmp_path):
    """The other box starts reading its vitals on the pull that brings the unit."""
    unit = composition / "machine/boot/units/pronis-senses-machine.service"
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text("[Unit]\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis.target" else None)

    assert git_sync.restart_stale(composition) == [
        "pronis-senses-machine: enabled — the box's vitals reach the senses"]
    assert ("enable", "--now", "pronis-senses-machine.service") in no_real_units
    assert (tmp_path / "xdg/systemd/user/pronis-senses-machine.service").resolve() == unit

    no_real_units.clear()
    assert git_sync.restart_stale(composition) == []
    assert no_real_units == []


def test_a_box_not_running_the_composition_gets_no_aw_sync(composition, no_real_units):
    (composition / ".stignore").write_text("old\n")
    git_sync.restart_stale(composition)
    assert no_real_units == []
    assert (composition / ".stignore").read_text() == "old\n"


def test_a_merge_refused_over_a_peers_edit_is_transient_not_a_conflict(shared, monkeypatch):
    """Diverged, and the incoming commit touches a tracked file a peer session
    has edited: git refuses the merge, the edit clears on its own, so the
    report must map to a graced key and never to the critical conflict one."""
    _, clone = shared
    push_from_other(shared, "file.txt", "theirs\n", "theirs")
    (clone / "mine.txt").write_text("mine\n")
    run(clone, "add", "mine.txt")
    run(clone, "commit", "--quiet", "-m", "mine")
    (clone / "file.txt").write_text("a peer's unsaved edit\n")
    # The pre-merge clash check sees this edit; the merge itself is refused only
    # when the edit lands in the gap after it, so the check is blinded here.
    monkeypatch.setattr(git_sync, "changed", lambda repo, *span: set())

    before = run(clone, "rev-parse", "HEAD")
    report = git_sync.sync(clone)

    assert "needs a person" not in report
    assert git_sync.notice_reason(report) == "busy"
    assert "busy" in git_sync.TRANSIENT
    assert run(clone, "rev-parse", "HEAD") == before
    assert (clone / "file.txt").read_text() == "a peer's unsaved edit\n"
    assert not (clone / ".git" / "MERGE_HEAD").exists()


def test_every_module_the_window_loads_restarts_it():
    """A change to window/pages.py left pronis-window on its old code: the list named
    four of the nine modules window.py imports, so neither the cockpit's
    refresh nor git_sync saw the unit as stale."""
    import ast

    window = git_sync.ROOT / "surface" / "window"
    if not (window / "window.py").exists():
        pytest.skip("no pronis-surface checkout with window.py")
    local = {p.stem for p in window.glob("*.py")}
    loaded, todo = set(), ["window"]
    while todo:
        name = todo.pop()
        if name in loaded:
            continue
        loaded.add(name)
        for node in ast.walk(ast.parse((window / f"{name}.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                todo += [a.name.split(".")[0] for a in node.names if a.name.split(".")[0] in local]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in local:
                todo.append(node.module)
    assert {"window", "pages", "shared"} <= loaded
    listed = {prefix for repo, prefix in git_sync.RUNS["pronis-window"] if repo == "surface"}
    assert {f"window/{m}.py" for m in loaded} - listed == set()


def test_a_guest_chatting_defers_the_restart_of_context(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "guest_chatting", lambda: True)
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert "pronis-context.service" not in restarted(no_real_units)
    assert "pronis-context: context changed, restart deferred — a guest is chatting" in reports


def test_an_owner_model_call_in_flight_defers_the_restart_of_context(
        composition, no_real_units, monkeypatch):
    # 2026-11-14: a sync restart answered a research run's model call with a 500, 14 min in.
    monkeypatch.setattr(git_sync, "model_in_flight", lambda: True)
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert "pronis-context.service" not in restarted(no_real_units)
    assert "pronis-context: context changed, restart deferred — a model call is in flight" in reports


def test_a_live_research_run_defers_the_units_it_runs_through(composition, no_real_units,
                                                              monkeypatch):
    monkeypatch.setattr(git_sync, "ledger_running", lambda lane, unit="": lane == "research")
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert "pronis-context.service" not in restarted(no_real_units)
    assert "pronis-context: context changed, restart deferred — a research run is live" in reports
    assert ("ledger_running", "a research run is live", "research", "pronis-surface") in git_sync.UNIT_HOLDERS["pronis-surface"]


def test_a_running_bridge_install_holds_the_surface_restart(tmp_path, monkeypatch):
    # The messages addon's bridge login runs in pronis-surface; a restart would cut the owner's QR scan off.
    # The row is the shape pronis-surface's runs.start writes into the addon's ledger.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    ledger = tmp_path / "pronis" / git_sync.LEDGERS["bridge"]
    ledger.parent.mkdir(parents=True)
    argv = Path(f"/proc/{os.getpid()}/cmdline").read_bytes().decode().split("\0")[:-1]
    ledger.write_text(json.dumps({"id": "r1", "status": "running", "pid": os.getpid(), "argv": argv}) + "\n")

    assert git_sync.LEDGERS["bridge"] == "bridges/runs.jsonl"
    assert REAL_LEDGER_RUNNING("bridge")
    assert ("ledger_running", "a bridge install is running", "bridge", "pronis-surface") in git_sync.UNIT_HOLDERS["pronis-surface"]


def test_every_unit_git_sync_restarts_has_a_holders_entry():
    # A new unit needs a decision on what in it a restart would cut off, even "nothing".
    assert git_sync.RUNS
    assert set(git_sync.UNIT_HOLDERS) == set(git_sync.RUNS)
    for probes in git_sync.UNIT_HOLDERS.values():
        assert all(callable(getattr(git_sync, probe)) for probe, *_ in probes)


def test_every_ledger_lane_with_a_pid_is_read_and_held_on(monkeypatch):
    # The lanes are restated from pronis-surface's runs.SOURCES; a new lane needs a decision here.
    # runs.py imports its siblings as `surface.x`; the root's `surface/` folder, imported earlier as a
    # namespace package, would hide the real one.
    monkeypatch.syspath_prepend(str(git_sync.ROOT / "surface" / "src"))
    if getattr(sys.modules.get("surface"), "__file__", True) is None:
        monkeypatch.delitem(sys.modules, "surface")
    spec = importlib.util.spec_from_file_location(
        "surface_runs", git_sync.ROOT / "surface" / "src" / "surface" / "runs.py")
    runs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runs)
    state = Path.home() / ".local" / "state" / "pronis"
    assert git_sync.LEDGERS
    # `coder` is one row per finished agent step: no pid, nothing in flight to see.
    assert {lane: state / rel for lane, rel in git_sync.LEDGERS.items()} == {
        **{lane: path for lane, path in runs.SOURCES.items() if lane != "coder"},
        "talk": runs.TALK_TURNS,
        # The messages addon's lane: it adds itself to SOURCES when pronis-surface loads it.
        "bridge": state / "bridges" / "runs.jsonl"}
    held = {args[0] for probes in git_sync.UNIT_HOLDERS.values()
            for probe, _, *args in probes if probe == "ledger_running"}
    assert held | {"talk"} == set(git_sync.LEDGERS)  # `talk_turn_running` reads the talk lane


def test_a_deferral_names_every_holder(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "model_in_flight", lambda: True)
    monkeypatch.setattr(git_sync, "guest_chatting", lambda: True)
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert ("pronis-context: context changed, restart deferred — a model call is in flight;"
            " a guest is chatting") in reports


def test_a_running_model_bench_holds_the_gateway_and_context(composition, no_real_units,
                                                                 monkeypatch):
    monkeypatch.setattr(git_sync, "bench_running", lambda: True)
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == []
    assert ("pronis-context: context changed, restart deferred — a model bench is running"
            in reports)
    assert any(r.startswith("pronis-gateway:") and r.endswith("a model bench is running")
               for r in reports)


def test_bench_running_reads_the_active_tiiny_units(monkeypatch):
    seen = []

    def fake(*args):
        seen.append(args)
        return subprocess.CompletedProcess(args, 0, "tiiny-night.service loaded active running x\n", "")

    monkeypatch.setattr(git_sync, "systemctl", fake)
    assert REAL_BENCH_RUNNING() is True
    assert seen == [("list-units", "--state=active", "--no-legend", "--plain", "tiiny-*.service")]
    monkeypatch.setattr(git_sync, "systemctl",
                        lambda *a: subprocess.CompletedProcess(a, 0, "", ""))
    assert REAL_BENCH_RUNNING() is False


def test_force_restarts_a_held_unit_and_names_what_it_cut(composition, no_real_units,
                                                          monkeypatch):
    monkeypatch.setattr(git_sync, "ledger_running", lambda lane, unit="": lane == "research")
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition, force=True)

    assert "pronis-context.service" in restarted(no_real_units)
    assert ("pronis-context: restarted — context changed since it started;"
            " cut off: a research run is live") in reports


def test_a_deferral_is_heard_only_after_the_grace():
    assert git_sync.notice_reason("pronis-context: x changed, restart deferred — a guest is chatting") == "held"
    assert "held" in git_sync.TRANSIENT
    assert git_sync.GRACE_S == 3600.0


REAL_LEDGER_RUNNING = git_sync.ledger_running


@pytest.mark.parametrize("lane", sorted(git_sync.LEDGERS))
def test_ledger_running_needs_a_running_row_whose_pid_still_runs_its_argv(tmp_path, monkeypatch,
                                                                           lane):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    log = tmp_path / "pronis" / git_sync.LEDGERS[lane]
    log.parent.mkdir(parents=True)
    argv = [sys.executable, "-c", "import time; time.sleep(30)", "what was asked"]
    cli = subprocess.Popen(argv)
    # Right after Popen returns, /proc/<pid>/cmdline can still read empty (184 of 300 here).
    deadline = time.monotonic() + 10
    while (b"what was asked" not in Path(f"/proc/{cli.pid}/cmdline").read_bytes()
           and time.monotonic() < deadline):
        time.sleep(0.01)
    try:
        dead = [{"id": "a", "status": "running", "pid": cli.pid},  # no argv: predates the field
                {"id": "b", "status": "running", "pid": os.getpid(), "argv": argv},  # pid reused
                {"id": "c", "status": "running", "pid": cli.pid, "argv": argv},
                {"id": "c", "status": "failed"}]
        assert REAL_LEDGER_RUNNING(lane) is False  # no log yet
        log.write_text("\n".join(json.dumps(r) for r in dead) + "\nnot json\n")
        assert REAL_LEDGER_RUNNING(lane) is False
        guest = {"id": "d", "status": "running", "pid": cli.pid, "argv": [*argv[:3], "<question>"]}
        log.write_text("\n".join(json.dumps(r) for r in [*dead, guest]) + "\n")
        assert REAL_LEDGER_RUNNING(lane) is True
    finally:
        cli.kill()
        cli.wait()
    assert REAL_LEDGER_RUNNING(lane) is False  # the run died with its row still `running`


def test_a_run_outside_the_unit_never_holds_that_units_restart(tmp_path, monkeypatch):
    # A coding lane started as its own unit (pbr-lane35.service) wrote a `running` goal row; surface's
    # restart, which cannot cut it off, was held for hours. Inside surface's cgroup it still holds.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    ledger = tmp_path / "pronis" / git_sync.LEDGERS["goal"]
    ledger.parent.mkdir(parents=True)
    argv = Path(f"/proc/{os.getpid()}/cmdline").read_bytes().decode().split("\0")[:-1]
    ledger.write_text(json.dumps({"id": "g1", "status": "running", "pid": os.getpid(), "argv": argv}) + "\n")
    inside: list[str] = []
    monkeypatch.setattr(git_sync, "unit_pids", lambda unit: inside if unit == "pronis-surface" else [])

    assert REAL_LEDGER_RUNNING("goal") is True  # context holds for any live goal: it calls context
    assert REAL_LEDGER_RUNNING("goal", "pronis-surface") is False
    inside.append(str(os.getpid()))
    assert REAL_LEDGER_RUNNING("goal", "pronis-surface") is True
    assert ("ledger_running", "a coding goal is running", "goal", "pronis-surface") in git_sync.UNIT_HOLDERS["pronis-surface"]
    assert ("ledger_running", "a coding goal is running", "goal") in git_sync.UNIT_HOLDERS["pronis-context"]


REAL_AGENT_TICKING = git_sync.agent_ticking
REAL_APPROVAL_PENDING = git_sync.approval_pending


def test_agent_ticking_reads_the_store_the_engine_config_names(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(git_sync, "approval_pending", REAL_APPROVAL_PENDING)
    (tmp_path / "home").mkdir()
    assert REAL_AGENT_TICKING() is False  # no config, no store
    store = tmp_path / "elsewhere" / "agents.db"
    store.parent.mkdir()
    (tmp_path / "home" / "config.toml").write_text(f'[agent_manager]\ndb_path = "{store}"\n')
    db = sqlite3.connect(store)
    db.execute("CREATE TABLE managed_agents (id TEXT, status TEXT, updated_at REAL)")
    now = time.time()
    db.executemany("INSERT INTO managed_agents VALUES (?, ?, ?)",
                   [("idle", "idle", now), ("died", "running", now - 11 * 60)])
    db.commit()
    assert REAL_AGENT_TICKING() is False  # one idle, one tick past the engine's stale bound
    db.execute("INSERT INTO managed_agents VALUES ('live', 'running', ?)", (now,))
    db.commit()
    db.close()
    assert REAL_AGENT_TICKING() is True
    approvals(tmp_path / "home", "pending", timedelta(hours=1))
    assert REAL_AGENT_TICKING() is False  # parked on the owner's approval: holds nothing
    (tmp_path / "home" / "approvals.db").unlink()
    (tmp_path / "home" / "config.toml").write_text("")  # default: agents.db in the engine home
    assert REAL_AGENT_TICKING() is False


def approvals(home: Path, status: str, expires_in: timedelta) -> None:
    """One row in an engine approval store, in the engine's own column shapes."""
    db = sqlite3.connect(home / "approvals.db")
    db.execute("CREATE TABLE IF NOT EXISTS pending_actions (id TEXT, status TEXT, created_at TEXT,"
               " expires_at TEXT)")
    now = datetime.now(UTC)
    db.execute("INSERT INTO pending_actions VALUES (?, ?, ?, ?)",
               (status + str(expires_in), status, now.isoformat(), (now + expires_in).isoformat()))
    db.commit()
    db.close()


def test_a_talk_turn_holds_until_it_parks_on_an_approval(tmp_path, monkeypatch):
    # 2026-11-14: a restart between a Talk turn's model calls left its reply nowhere.
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.setattr(git_sync, "ledger_running", lambda lane, unit="": lane == "talk")
    monkeypatch.setattr(git_sync, "approval_pending", REAL_APPROVAL_PENDING)
    for unit in ("pronis-surface", "pronis-gateway", "pronis-context"):
        assert ("talk_turn_running", "a Talk turn is running") in git_sync.UNIT_HOLDERS[unit]
    assert git_sync.talk_turn_running() is True
    approvals(tmp_path, "approved", timedelta(hours=1))
    approvals(tmp_path, "pending", -timedelta(minutes=1))  # expired
    assert git_sync.talk_turn_running() is True
    approvals(tmp_path, "pending", timedelta(hours=1))
    assert git_sync.talk_turn_running() is False


def test_a_morning_text_being_written_holds_the_surface(tmp_path, monkeypatch):
    # 2026-11-16: a restart cut a chat reading off and the page's press read it all again.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(git_sync, "brief_writing", REAL_BRIEF_WRITING)
    folder = tmp_path / "pronis" / "brief"
    folder.mkdir(parents=True)
    assert git_sync.brief_writing() is False  # no lock file yet
    (folder / ".dawn.generating").touch()  # left by an earlier writer: holds nothing
    assert git_sync.brief_writing() is False
    with open(folder / ".conduct.generating", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert git_sync.brief_writing() is True
    assert git_sync.brief_writing() is False
    assert ("brief_writing", "a Morning page text is being written") in git_sync.UNIT_HOLDERS["pronis-surface"]


def test_a_managed_agent_tick_defers_the_engine(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "agent_ticking", lambda: True)
    assert ("agent_ticking", "a managed agent is running") in git_sync.UNIT_HOLDERS["pronis-gateway"]
    assert git_sync.holders("pronis-gateway") == ["a managed agent is running"]
    assert git_sync.holders("pronis-context") == []


def test_an_at_jarvis_turn_defers_the_units_it_runs_through(composition, no_real_units,
                                                           monkeypatch):
    # 2026-11-12: restarts of pronis-surface and pronis-gateway cut off @jarvis turns mid-answer.
    monkeypatch.setattr(git_sync, "jarvis_turn_running", lambda: True)
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == []
    assert reports == [
        "pronis-gateway: context changed, restart deferred — an @jarvis turn is running",
        "pronis-context: context changed, restart deferred — an @jarvis turn is running"]


def test_a_sync_asked_from_a_chat_leaves_the_units_it_runs_through(composition, no_real_units):
    # 2026-11-14: the engine's git_sync tool runs in pronis-gateway; restarting it cuts its own reply.
    change(composition / "context", "src/code.py")

    reports = git_sync.restart_stale(composition, from_chat=True)

    assert restarted(no_real_units) == []
    assert reports == [
        "pronis-gateway: context changed, restart left to the next tick — the chat that asked for this sync runs on it",
        "pronis-context: context changed, restart left to the next tick — the chat that asked for this sync runs on it"]
    assert all(git_sync.notice_reason(r) is None for r in reports)


REAL_JARVIS_TURN_RUNNING = git_sync.jarvis_turn_running


def test_jarvis_turn_running_reads_only_recent_unfinished_hits(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert REAL_JARVIS_TURN_RUNNING() is False  # no store yet
    (tmp_path / "pronis" / "jarvis").mkdir(parents=True)
    db = sqlite3.connect(tmp_path / "pronis" / "jarvis" / "hits.db")
    db.execute("CREATE TABLE hits(event_id TEXT PRIMARY KEY, room_id TEXT, ts INTEGER, "
               "seen_at INTEGER, text TEXT, status TEXT, sender TEXT)")
    now = int(time.time() * 1000)
    stale = now - 20 * 60 * 1000
    db.executemany("INSERT INTO hits VALUES (?, '!r', 0, ?, 't', ?, '@me')",
                   [("$done", now, "answered"), ("$cut", stale, "running")])
    db.commit()
    assert db.execute("SELECT count(*) FROM hits").fetchone()[0] == 2
    assert REAL_JARVIS_TURN_RUNNING() is False
    for status in ("running", "new"):
        db.execute("INSERT OR REPLACE INTO hits VALUES ('$now', '!r', 0, ?, 't', ?, '@me')",
                   (now, status))
        db.commit()
        assert REAL_JARVIS_TURN_RUNNING() is True
    db.close()


@pytest.fixture
def door(tmp_path, monkeypatch):
    """A stand-in for the owner's `/v1/guests/queue` (answer in `served`) and the transcripts
    database, with the surface token in a throwaway token directory."""
    served: dict = {"lanes": {"card": {"owner_requests": 0, "running": None, "waiting": []},
                              "boxes": {}}, "auth": []}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            served["auth"].append(self.headers.get("Authorization"))
            body = json.dumps(served["lanes"]).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "tokens").mkdir()
    (tmp_path / "tokens" / "surface").write_text("surface-secret\n")
    monkeypatch.setenv("PRONIS_TOKEN_DIR", str(tmp_path / "tokens"))
    monkeypatch.setenv("PRONIS_CONTEXT_DB", str(tmp_path / "transcripts.sqlite3"))
    monkeypatch.setattr(git_sync, "GUEST_QUEUE_URL",
                        f"http://127.0.0.1:{server.server_port}/v1/guests/queue")
    monkeypatch.setattr(git_sync, "guest_chatting", REAL_GUEST_CHATTING)
    monkeypatch.setattr(git_sync, "model_in_flight", REAL_MODEL_IN_FLIGHT)
    served["db"] = tmp_path / "transcripts.sqlite3"
    yield served
    server.shutdown()


REAL_GUEST_CHATTING = git_sync.guest_chatting
REAL_MODEL_IN_FLIGHT = git_sync.model_in_flight


def _usage_row(path, age: timedelta) -> None:
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS guest_usage (day TEXT, at TEXT, login TEXT,"
               " model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER)")
    at = datetime.now(UTC) - age
    db.execute("INSERT INTO guest_usage VALUES (?, ?, 'g', 'm', 1, 1)",
               (at.date().isoformat(), at.isoformat()))
    db.commit()
    db.close()


def test_guest_chatting_reads_the_queue_with_the_surface_token(door):
    assert git_sync.guest_chatting() is False
    assert door["auth"] == ["Bearer surface-secret"]


@pytest.mark.parametrize("lane", [{"running": "g"}, {"waiting": ["g"]}])
def test_guest_chatting_sees_a_chat_queued_or_running_on_any_model(door, lane):
    door["lanes"]["boxes"] = {"tiiny": {"owner_requests": 0, "running": None, "waiting": [],
                                        **lane}}
    assert git_sync.guest_chatting() is True


def test_model_in_flight_sees_an_owner_call_on_any_model(door):
    assert git_sync.model_in_flight() is False
    door["lanes"]["boxes"] = {"tiiny": {"owner_requests": 1, "running": None, "waiting": []}}
    assert git_sync.model_in_flight() is True


@pytest.mark.parametrize("held", [{"card": {"background": True}}, {"cloud_in_flight": 1}])
def test_model_in_flight_sees_a_scheduled_job_or_a_cloud_call(door, held):
    door["lanes"]["card"]["background"] = False
    door["lanes"]["cloud_in_flight"] = 0
    assert git_sync.model_in_flight() is False
    for key, value in held.items():
        if isinstance(value, dict):
            door["lanes"][key].update(value)
        else:
            door["lanes"][key] = value
    assert git_sync.model_in_flight() is True


def test_guest_chatting_ignores_the_owners_own_requests(door):
    door["lanes"]["card"]["owner_requests"] = 2
    assert git_sync.guest_chatting() is False


@pytest.mark.parametrize(("age", "expected"), [(timedelta(minutes=2), True),
                                                (timedelta(minutes=6), False)])
def test_guest_chatting_reads_the_newest_usage_row_when_the_queue_is_empty(door, age, expected):
    _usage_row(door["db"], timedelta(days=1))  # the newest row decides, not an old one
    _usage_row(door["db"], age)
    assert git_sync.guest_chatting() is expected


def test_guest_chatting_is_false_with_context_down_and_no_database(door, monkeypatch):
    monkeypatch.setattr(git_sync, "GUEST_QUEUE_URL", "http://127.0.0.1:9/v1/guests/queue")
    assert git_sync.guest_chatting() is False


def test_guest_chatting_falls_back_to_the_database_when_the_queue_is_down(door, monkeypatch):
    monkeypatch.setattr(git_sync, "GUEST_QUEUE_URL", "http://127.0.0.1:9/v1/guests/queue")
    _usage_row(door["db"], timedelta(minutes=1))
    assert git_sync.guest_chatting() is True


def test_root_link_points_at_the_checkout_and_replaces_a_stale_one(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    link = git_sync.root_link()
    assert not link.exists()

    assert git_sync.ensure_root_link(root) == f"root link: {link} now points at {root}"
    assert link.resolve() == root

    # A checkout moved elsewhere leaves the link naming the old place.
    moved = tmp_path / "moved"
    moved.mkdir()
    assert git_sync.ensure_root_link(moved) is not None
    assert link.resolve() == moved
    assert sorted(p.name for p in link.parent.iterdir()) == ["root"]

    assert git_sync.ensure_root_link(moved) is None


def test_main_makes_the_root_link_before_anything_else(pair):
    _, clone = pair
    assert git_sync.main(["--root", str(clone), "--dry-run"]) == 0
    assert not git_sync.root_link().exists()
    assert git_sync.main(["--root", str(clone)]) == 0
    assert git_sync.root_link().resolve() == clone.resolve()


def _failed_units(monkeypatch, failed_at: dict[str, int]) -> list[tuple[str, ...]]:
    """A systemctl that lists `failed_at`'s units as failed, each at its given unix time."""
    calls: list[tuple[str, ...]] = []

    def fake(*args):
        calls.append(args)
        out = ""
        if args[0] == "list-units":
            out = "".join(f"{u} loaded failed failed pronis\n" for u in failed_at)
        elif args[0] == "show":
            out = f"InactiveEnterTimestamp=@{failed_at[args[-1]]}\n"
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr(git_sync, "systemctl", fake)
    return calls


def test_a_unit_that_failed_before_the_link_existed_is_started_again(monkeypatch, pair):
    """One pass pulled the link and the units naming it: the old code restarted the units
    onto a missing path. The next pass makes the link and starts them again; a unit that
    failed with the link already in place stays failed for a person to read."""
    _, clone = pair
    calls = _failed_units(monkeypatch, {"pronis-surface.service": 1000, "pronis-context.service": 0})
    assert git_sync.main(["--root", str(clone)]) == 0
    os.utime(git_sync.root_link(), (500, 500), follow_symlinks=False)
    calls.clear()
    assert git_sync.heal_link_failures() == [
        "pronis-context.service: failed before the root link existed; started again"]
    assert ("daemon-reload",) in calls
    assert ("reset-failed", "pronis-context.service") in calls
    assert ("start", "--no-block", "pronis-context.service") in calls
    assert not any("pronis-surface.service" in c and c[0] in ("start", "reset-failed") for c in calls)


def test_no_link_or_no_early_failure_starts_nothing(monkeypatch, pair):
    calls = _failed_units(monkeypatch, {"pronis-surface.service": 10**10})
    assert git_sync.heal_link_failures() == []  # no link yet: nothing to tell failures apart by
    git_sync.ensure_root_link(pair[1])
    assert git_sync.heal_link_failures() == []
    assert not any(c[0] in ("daemon-reload", "start", "reset-failed") for c in calls)


def _link_step(home: Path, unit_file: Path, folder: str = "pronis") -> list[str]:
    """The git-sync unit's `ExecStartPre` as systemd would run it, for a unit file at `unit_file`."""
    text = (Path(__file__).resolve().parents[2] / "machine/boot/units/pronis-git-sync.service").read_text()
    line = next(l for l in text.splitlines() if l.startswith("ExecStartPre=-/bin/sh -c "))
    script = line.removeprefix("ExecStartPre=-/bin/sh -c ")[1:-1]
    subst = {"h": str(home), "E": str(home / ".config"), "n": "pronis-git-sync.service", "%": "%"}
    script = re.sub(r"%(.)", lambda m: subst[m.group(1)], script).replace("$$", "$")
    units = home / ".config" / "systemd" / "user"
    units.mkdir(parents=True, exist_ok=True)
    (units / "pronis-git-sync.service").unlink(missing_ok=True)
    if unit_file.is_relative_to(home / ".config"):
        unit_file.write_text("copied\n")
    else:
        (units / "pronis-git-sync.service").symlink_to(unit_file)
    done = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True, timeout=10)
    assert done.returncode == 0, done.stderr
    return sorted(p.name for p in (home / ".local" / "share" / folder).iterdir())


def test_the_unit_makes_the_link_once_and_repairs_a_directory(tmp_path):
    """The unit's own link maker: it makes a missing link, leaves a right one alone (its
    time is what the heal step reads), moves a directory a unit wrote there aside, and
    never points the link at a copied unit file."""
    home, checkout = tmp_path / "home", tmp_path / "pronis"
    (checkout / "machine" / "sync").mkdir(parents=True)
    unit = checkout / "machine" / "boot" / "units" / "pronis-git-sync.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("")
    link = home / ".local" / "share" / "pronis" / "root"
    assert _link_step(home, unit) == ["root"]
    assert os.readlink(link) == str(checkout)
    os.utime(link, (500, 500), follow_symlinks=False)
    _link_step(home, unit)
    assert link.lstat().st_mtime == 500, "a right link is remade, so every failure reads as older"
    link.unlink()
    (link / "surface").mkdir(parents=True)
    names = _link_step(home, unit)
    assert os.readlink(link) == str(checkout)
    assert [n for n in names if n.startswith("root.stale.")], names
    link.unlink()
    assert _link_step(home, home / ".config" / "systemd" / "user" / "pronis-git-sync.service") == [
        n for n in names if n != "root"]
    assert not link.exists() and not link.is_symlink()


def test_a_directory_where_the_link_belongs_is_moved_aside(tmp_path, pair):
    link = git_sync.root_link()
    (link / "surface" / "cockpit").mkdir(parents=True)
    assert git_sync.ensure_root_link(pair[1])
    assert link.resolve() == pair[1].resolve()
    assert any(p.name.startswith("root.stale.") for p in link.parent.iterdir())


def test_a_oneshot_that_failed_before_the_link_is_left_to_its_timer(monkeypatch, pair):
    calls = _failed_units(monkeypatch, {"pronis-scheduler.service": 0})
    real = git_sync.systemctl
    monkeypatch.setattr(git_sync, "systemctl", lambda *a: subprocess.CompletedProcess(
        a, 0, "Type=oneshot\nInactiveEnterTimestamp=@0\n", "") if a[0] == "show" else real(*a))
    git_sync.ensure_root_link(pair[1])
    assert git_sync.heal_link_failures() == []
    assert not any(c[0] == "start" for c in calls)


def test_no_unit_creates_a_directory_through_a_missing_link():
    """`mkdir -p` through the link on a box without it makes a real directory there,
    which every link maker then has to move aside (the cockpit's data folder did)."""
    units = sorted((Path(__file__).resolve().parents[2] / "machine/boot/units").glob("*.service"))
    assert units
    for unit in units:
        for line in unit.read_text().splitlines():
            if "mkdir" in line and ".local/share/pronis/root/" in line:
                assert "test -L %h/.local/share/pronis/root &&" in line, f"{unit.name}: {line}"


def test_addons_sync_runs_before_any_restart_and_only_on_a_running_box(composition, no_real_units, monkeypatch):
    """A pull that changes the gateway's core PYTHONPATH must rewrite addons.env before the gateway restarts."""
    script = composition / "machine/addons/addons.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    log = composition / "sync.log"
    script.write_text("import json, pathlib, sys\n"
                      f"sys.argv[1:] in (['inputs'], ['sync-scripts']) or pathlib.Path({str(log)!r}).write_text(' '.join(sys.argv[1:]))\n"
                      "print(json.dumps({'cloned': ['research'], 'applied': True, 'errors': ['money: git clone failed: x']}))\n")
    assert git_sync.addons_stale(composition) == [] and not log.exists()
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: 0)
    change(composition, "machine/boot/units/pronis-context.service")
    reports = git_sync.restart_stale(composition)
    assert log.read_text() == "sync"
    assert reports[:2] == ["addons: cloned research",
                           "addon money: git clone failed: x; this box's git login may have no access to that repository"]
    assert git_sync.notice_reason(reports[1]) == "addon-not-installed"
    assert git_sync.addons_stale(composition, dry_run=True) == []
    script.write_text("import sys\nprint('boom', file=sys.stderr)\nsys.exit(1)\n")
    assert git_sync.addons_stale(composition) == ["addons: sync failed — boom"]


def test_an_addon_enabled_or_cloned_after_a_unit_started_restarts_that_unit(composition, no_real_units, monkeypatch):
    """A newly adopted addon's checkout holds commits older than the unit and an enable is no commit,
    so only the files `addons.py inputs` names can tell pronis-surface it never imported the handlers."""
    head = composition / "addon/.git/HEAD"
    head.parent.mkdir(parents=True)
    head.write_text("ref\n")
    script = composition / "machine/addons/addons.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("import json, sys\n"
                      f"print(json.dumps({{'cloned': [], 'applied': False, 'errors': []}} if sys.argv[1:] == ['sync'] "
                      f"else {{'pronis-surface': [{str(head)!r}, {str(composition / 'absent')!r}]}}))\n")
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis-surface" else None)
    os.utime(head, (STARTED - 60, STARTED - 60))
    assert git_sync.restart_stale(composition) == []
    os.utime(head, (STARTED + 60, STARTED + 60))
    reports = git_sync.restart_stale(composition)
    assert restarted(no_real_units) == ["pronis-surface.service"]
    assert reports == ["pronis-surface: restarted — addons changed since it started"]


def test_a_settings_file_edited_after_a_unit_started_restarts_it(composition, no_real_units, monkeypatch, tmp_path):
    """systemd reads EnvironmentFile= only at start: a line added to surface.env afterwards is not
    in effect, so the restart button must light for it as for a code change."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    env = tmp_path / "home/.config/pronis/surface.env"
    env.parent.mkdir(parents=True)
    env.write_text("PRONIS_TERMINAL_SHELL=1\n")
    unit = composition / "machine/boot/units/pronis-surface.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\nEnvironmentFile=-%h/.config/pronis/absent.env\nEnvironmentFile=-%h/.config/pronis/surface.env\n")
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis-surface" else None)
    os.utime(env, (STARTED - 60, STARTED - 60))
    assert git_sync.restart_stale(composition) == []
    os.utime(env, (STARTED + 60, STARTED + 60))
    assert git_sync.restart_stale(composition, dry_run=True) == [
        "pronis-surface: would restart — surface.env changed since it started"]
    assert git_sync.restart_stale(composition) == ["pronis-surface: restarted — surface.env changed since it started"]
    assert restarted(no_real_units) == ["pronis-surface.service"]


def test_an_addon_checkout_on_its_pin_is_routine_and_any_other_detached_head_a_notice(pair):
    _, clone = pair
    run(clone, "checkout", "--quiet", "--detach")
    assert git_sync.notice_reason(git_sync.sync(clone)) == "detached"
    (clone / "addon.toml").write_text('id = "x"\n')
    line = git_sync.sync(clone)
    assert line == "clone: at its addons catalogue pin" and git_sync.notice_reason(line) is None


def test_addon_news_is_one_notice_each_and_never_a_condition(composition, no_real_units, monkeypatch):
    script = composition / "machine/addons/addons.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("import json, sys\n"
                      "print(json.dumps({'news': ['Gone is now an addon.'], 'cloned': [], 'applied': False, 'errors': []}"
                      " if sys.argv[1:] == ['sync'] else {}))\n")
    # addons_stale runs only on a box whose pronis.target is up.
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis.target" else None)
    sent, notices = [], []
    monkeypatch.setattr(git_sync.notify, "send", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(git_sync.notify, "notice", lambda *a, **k: notices.append(a))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **k: None)
    monkeypatch.setattr(git_sync, "repos", lambda root: [])
    git_sync.main(["--root", str(composition), "--restart-only"])
    assert sent == [(f"{NAME} addons", "Gone is now an addon.")] and notices == []


# ---- addons' own sync scripts: git_sync only runs what `addons.py sync-scripts` names ----

@pytest.fixture
def sync_scripts(composition, no_real_units, monkeypatch, tmp_path):
    """A composition whose addons.py names two stand-in `[sync]` scripts: one that reports and one that fails."""
    ok = tmp_path / "ok.py"
    ok.write_text("import sys\nprint('stand-in: ran with', ' '.join(sys.argv[1:]))\nprint()\n")
    bad = tmp_path / "bad.py"
    bad.write_text("import sys\nsys.stderr.write('boom\\n')\nsys.exit(3)\n")
    addons = composition / "machine/addons/addons.py"
    addons.parent.mkdir(parents=True, exist_ok=True)
    addons.write_text(f"import sys\nassert sys.argv[1:] == ['sync-scripts']\nprint({str(ok)!r})\nprint({str(bad)!r})\n")
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis.target" else None)
    return composition, ok, bad


def test_an_addons_sync_script_runs_with_the_root_and_its_lines_are_reported(sync_scripts):
    root, ok, bad = sync_scripts
    reports = git_sync.addon_sync(root)
    assert reports[0] == f"stand-in: ran with --root {root}"
    assert "addon sync bad.py: exit 3 (boom)" in reports
    assert len(reports) == 2


def test_a_dry_run_passes_dry_run_to_the_script(sync_scripts):
    root, _, _ = sync_scripts
    assert git_sync.addon_sync(root, dry_run=True)[0] == f"stand-in: ran with --root {root} --dry-run"


def test_addon_sync_waits_for_the_target_and_for_the_seam(sync_scripts, monkeypatch, tmp_path):
    root, _, _ = sync_scripts
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    assert git_sync.addon_sync(root) == []
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED)
    assert git_sync.addon_sync(tmp_path / "nowhere") == []


def test_restart_stale_runs_the_addon_sync_scripts(sync_scripts):
    root, _, _ = sync_scripts
    assert f"stand-in: ran with --root {root}" in git_sync.restart_stale(root)


def test_a_pull_that_changes_the_constitution_recomposes_the_personas(tmp_path, monkeypatch):
    """Only install.sh and a cockpit save ran compose.py, so another box kept its old
    constitution after a pull changed SOUL.shared.md (the product rename, 2026-11-27)."""
    home, root = tmp_path / "home", tmp_path / "root"
    monkeypatch.setenv("HOME", str(home))
    proposals = root / "machine/alignment/proposals"
    proposals.mkdir(parents=True)
    target = home / ".openjarvis/personas/owner/SOUL.md"
    (root / "machine/alignment/compose.py").write_text(
        "import pathlib\n"
        f"pathlib.Path({str(target)!r}).write_text(pathlib.Path({str(proposals / 'SOUL.shared.md')!r}).read_text())\n")
    shared = proposals / "SOUL.shared.md"
    shared.write_text(f"{NAME}\n")

    assert git_sync.personas_stale(root) == [], "a box install.sh never composed on is left alone"
    target.parent.mkdir(parents=True)
    target.write_text("pronis\n")
    os.utime(target, (time.time() - 60,) * 2)
    os.utime(root / "machine/alignment/compose.py", (time.time() - 120,) * 2)

    assert git_sync.personas_stale(root, dry_run=True) == []
    assert git_sync.personas_stale(root) == ["personas: recomposed from machine/alignment"]
    assert target.read_text() == f"{NAME}\n"
    assert git_sync.personas_stale(root) == [], "nothing changed since: no second compose"


def _script_pages_box(tmp_path, monkeypatch, *, cli_body="touch \"$RAN\"\n"):
    """A tmp box: a checkout with scanned scripts and a fake `pronis-memory` that records its run."""
    home, root = tmp_path / "home", tmp_path / "root"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PRONIS_MEMORYFIELD_ROOT", str(tmp_path / "field"))
    monkeypatch.setenv("RAN", str(tmp_path / "ran"))
    (root / "background").mkdir(parents=True)
    (root / "surface/scripts").mkdir(parents=True)
    script = root / "surface/scripts/tool.py"
    script.write_text('"""What the tool does."""\n')
    cli = tmp_path / "pronis-memory"
    cli.write_text("#!/bin/sh\n" + cli_body)
    cli.chmod(0o755)
    monkeypatch.setenv("PRONIS_MEMORY_CLI", str(cli))
    monkeypatch.setattr(git_sync, "_embedder_up", lambda: True)
    # No real unit from a test: the same command, run as a plain child.
    monkeypatch.setattr(git_sync, "_spawn_script_seed",
                        lambda command, env: subprocess.run(command, env={**os.environ, **env}) and None)
    marker = home / ".local/state/pronis/memory" / git_sync.SCRIPT_PAGES_MARKER
    return root, script, marker, tmp_path / "ran"


def test_a_pull_that_changes_a_script_seeds_the_script_pages_again(tmp_path, monkeypatch):
    """The script pages are written from each script's docstring, so a pull that edits one
    must reseed; a pull that changes none must not (nor may a box already current)."""
    root, script, marker, ran = _script_pages_box(tmp_path, monkeypatch)
    assert marker.parent == git_sync.pronis_home("state") / "memory"

    assert git_sync.script_pages_stale(root, dry_run=True) == ["memoryfield: would write the script pages again"]
    assert not ran.exists()
    [line] = git_sync.script_pages_stale(root)
    assert "script pages being written again" in line
    assert marker.exists() and ran.exists()
    assert not marker.with_name(marker.name + ".started").exists()

    ran.unlink()
    assert git_sync.script_pages_stale(root) == [], "nothing changed since: no second seed"
    os.utime(script, (marker.stat().st_mtime + 60,) * 2)
    assert git_sync.script_pages_stale(root)
    assert ran.exists()


def test_the_scanned_list_names_each_script_once(tmp_path):
    """`machine/scripts` is named outright and is also a top folder's `scripts/`: listed once."""
    (tmp_path / "machine/scripts").mkdir(parents=True)
    (tmp_path / "machine/scripts/tool.py").write_text("")
    found = git_sync._scanned_scripts(tmp_path)
    assert str(tmp_path / "machine/scripts/tool.py") in found
    assert len(found) == len(set(found))


def test_a_script_page_seed_that_fails_leaves_the_marker_and_is_tried_next_tick(tmp_path, monkeypatch):
    root, _, marker, ran = _script_pages_box(tmp_path, monkeypatch, cli_body='touch "$RAN"\nexit 3\n')

    assert git_sync.script_pages_stale(root)
    assert ran.exists()
    assert not marker.exists(), "a failed seed is not recorded as done"
    assert git_sync.script_pages_stale(root), "so the next tick tries again"


def test_the_script_pages_wait_for_the_embedder_and_never_fail_the_pass(tmp_path, monkeypatch):
    root, _, marker, ran = _script_pages_box(tmp_path, monkeypatch)
    monkeypatch.setattr(git_sync, "_embedder_up", lambda: False)

    [line] = git_sync.script_pages_stale(root)

    assert "pending" in line and "embedder is not up" in line
    assert not ran.exists() and not marker.exists()


def test_the_script_pages_are_written_again_for_a_deleted_script_and_a_newer_seed(tmp_path, monkeypatch):
    """A deleted script leaves no newer file, only a shorter list; a status file written in a script
    folder is no script; and pronis can arrive before the context that knows script pages, whose old
    seed succeeds without writing any."""
    root, script, marker, _ = _script_pages_box(tmp_path, monkeypatch)
    seed_code = root / "context/src/context/memory/code_seed.py"
    seed_code.parent.mkdir(parents=True)
    seed_code.write_text("")
    old = time.time() - 60
    for path in (seed_code, script, script.parent, root / "background"):
        os.utime(path, (old, old))
    assert git_sync.script_pages_stale(root) and git_sync.script_pages_stale(root) == []

    (root / "background" / "jobs_status.json").write_text("{}")
    os.utime(root / "background", (marker.stat().st_mtime + 5,) * 2)
    assert git_sync.script_pages_stale(root) == [], "a folder written to is no changed script"

    script.unlink()
    assert git_sync.script_pages_stale(root), "the deleted script's page goes"
    assert git_sync.script_pages_stale(root) == []

    os.utime(seed_code, (marker.stat().st_mtime + 5,) * 2)
    assert git_sync.script_pages_stale(root)


def test_a_box_without_the_memory_cli_starts_no_seed(tmp_path, monkeypatch):
    root, _, _, _ = _script_pages_box(tmp_path, monkeypatch)
    monkeypatch.setenv("PRONIS_MEMORY_CLI", str(tmp_path / "absent"))
    assert git_sync.script_pages_stale(root) == [], "no context venv yet: not this step's to start"


def test_the_script_pages_seed_outlives_the_tick_and_a_second_one_is_refused(tmp_path, monkeypatch):
    """The tick runs in a oneshot unit, whose leftovers systemd kills: the seed needs a unit of its own."""
    spawn = git_sync._spawn_script_seed
    root, _, marker, ran = _script_pages_box(tmp_path, monkeypatch)
    monkeypatch.setattr(git_sync, "_spawn_script_seed", spawn)
    calls = []

    def systemd_run(argv, **_):
        calls.append(argv)
        refused = len(calls) > 1
        return subprocess.CompletedProcess(argv, int(refused), "", "Unit was already loaded" if refused else "")

    monkeypatch.setattr(git_sync.subprocess, "run", systemd_run)

    [first], [second] = git_sync.script_pages_stale(root), git_sync.script_pages_stale(root)
    assert not marker.with_name(marker.name + ".started").exists(), \
        "a refused tick stamps no list on the seed still running"

    assert calls[0][0] == "systemd-run" and f"--unit={git_sync.SCRIPT_SEED_UNIT}" in calls[0]
    assert f"--setenv=PRONIS_MEMORYFIELD_ROOT={tmp_path / 'field'}" in calls[0]
    assert "being written again" in first
    assert "did not start (Unit was already loaded)" in second


def test_a_checkout_with_only_a_forgejo_remote_is_skipped(tmp_path):
    """A box nobody moved off the discontinued Forgejo has no sync remote: the pass skips it and does not crash."""
    repo = tmp_path / "old-box"
    run(tmp_path, "init", "--quiet", str(repo))
    run(repo, "remote", "add", "forgejo", "file:///nowhere")
    assert git_sync.remote_of(repo) is None
    assert git_sync.sync(repo) == "old-box: no sync remote, skipped"


def test_remotes_toml_stays_for_boxes_that_have_not_moved_yet():
    """Nothing in this checkout reads `remotes.toml`. Boxes running older code that never pressed the move to
    GitHub fetch it from the GitHub copy of `main` and move only when it says `cutover = true`: deleting it
    would leave them on a Forgejo that has stopped."""
    import tomllib
    assert tomllib.loads((git_sync.ROOT / "machine/sync/remotes.toml").read_text())["cutover"] is True


def test_the_sync_is_daily():
    units = git_sync.ROOT / "machine/boot/units"
    timer = (units / "pronis-git-sync.timer").read_text()
    assert re.search(r"^OnCalendar=daily$", timer, re.M) and re.search(r"^Persistent=true$", timer, re.M)
    for unit in ("pronis-git-sync.timer", "pronis-git-sync.service"):
        description = re.search(r"^Description=(.*)$", (units / unit).read_text(), re.M).group(1)
        assert "forgejo" not in description.lower() and "fifteen" not in description.lower()


def test_config_private_locks_an_open_config_folder(tmp_path: Path) -> None:
    """A folder left group-readable by the default umask is locked to its owner."""
    folder = tmp_path / "pronis"
    folder.mkdir(mode=0o775)
    folder.chmod(0o775)
    assert git_sync.config_private(dry_run=True, folder=folder)
    assert folder.stat().st_mode & 0o777 == 0o775  # a dry run changes nothing
    assert git_sync.config_private(folder=folder) == [f"config: {folder} locked to its owner (was 775)"]
    assert folder.stat().st_mode & 0o777 == 0o700
    assert git_sync.config_private(folder=folder) == []  # once is enough
    assert git_sync.config_private(folder=tmp_path / "absent") == []


# --- a root that cannot move holds the sidecars back ---------------------------------------


@pytest.fixture
def with_sidecar(pair, tmp_path: Path, monkeypatch):
    """The root `clone`, and a sidecar inside it with one commit waiting on its own server."""
    server, clone = pair
    side_server = tmp_path / "side.git"
    seed = tmp_path / "side-seed"
    seed.mkdir()
    run(seed, "init", "--quiet", "--initial-branch=main")
    run(seed, "config", "user.email", "t@example.invalid")
    run(seed, "config", "user.name", "Test")
    (seed / "a.txt").write_text("one\n")
    run(seed, "add", "a.txt")
    run(seed, "commit", "--quiet", "-m", "one")
    run(seed, "clone", "--bare", "--quiet", str(seed), str(side_server))
    side = clone / "side"
    run(clone, "clone", "--quiet", "--origin", "origin", str(side_server), str(side))
    (seed / "a.txt").write_text("two\n")
    run(seed, "commit", "--quiet", "-am", "two")
    run(seed, "push", "--quiet", str(side_server), "HEAD:main")
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **kw: None)
    monkeypatch.setattr(git_sync.notify, "notice", lambda *a, **kw: None)
    assert [p.name for p in git_sync.repos(clone)] == [clone.name, "side"]
    return pair, side


def _side_behind(side: Path) -> str:
    run(side, "fetch", "--quiet")
    return run(side, "rev-list", "--count", "main..origin/main")


def _root_clash(pair):
    _, clone = pair
    _dirty_and_behind(pair, run, commit)


def _root_diverged(pair):
    _, clone = pair
    push_from_other(pair, "file.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine")


def _root_held_back(pair):
    _, clone = pair
    push_from_other(pair, "file.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine", "other.txt")
    commit(clone, "mine again\n", "mine again", "file.txt")


@pytest.mark.parametrize("make_stuck", [_root_clash, _root_diverged, _root_held_back])
@pytest.mark.parametrize("dry_run", [False, True])
def test_a_root_that_cannot_move_leaves_the_sidecars_unpulled(with_sidecar, make_stuck, dry_run, capsys):
    pair, side = with_sidecar
    _, clone = pair
    make_stuck(pair)

    assert git_sync.main(["--root", str(clone), *(["--dry-run"] if dry_run else [])]) == 0
    out = capsys.readouterr().out
    assert f"{clone.name}: cannot take its waiting commits" in out
    assert "the sidecars are not pulled this pass" in out
    assert "side: " not in out
    assert _side_behind(side) == "1"


def test_a_stuck_root_still_lets_the_memoryfield_pages_go(with_sidecar, capsys):
    pair, side = with_sidecar
    _, clone = pair
    _root_clash(pair)
    side.rename(side.parent / "memoryfield")  # the PUSHED name

    assert git_sync.main(["--root", str(clone)]) == 0
    assert "memoryfield: " in capsys.readouterr().out


def test_a_root_that_took_its_commits_does_not_hold_the_sidecars(with_sidecar, capsys):
    """Edits that do not touch what comes in never block (the commit that arrives is a new file)."""
    pair, side = with_sidecar
    _, clone = pair
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    (clone / "file.txt").write_text("mine, not committed\n")

    assert git_sync.main(["--root", str(clone)]) == 0
    out = capsys.readouterr().out
    assert "cannot take" not in out and "fast-forwarded 1 commit" in out
    assert _side_behind(side) == "0"


def test_a_root_waiting_for_update_changes_nothing_for_the_sidecars(with_sidecar, settings, capsys):
    pair, side = with_sidecar
    _, clone = pair
    settings.unlink()
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")

    assert git_sync.main(["--root", str(clone)]) == 0
    out = capsys.readouterr().out
    assert "cannot take" not in out
    assert "waiting for Update" in out and "side: 1 update(s) waiting for Update" in out


def test_a_level_root_changes_nothing(with_sidecar, capsys):
    pair, side = with_sidecar
    _, clone = pair
    assert git_sync.main(["--root", str(clone)]) == 0
    assert "cannot take" not in capsys.readouterr().out
    assert _side_behind(side) == "0"


def test_holders_and_run_tables_use_the_new_names(monkeypatch):
    assert set(git_sync.UNIT_HOLDERS) == set(git_sync.RUNS)
    assert all(unit.startswith("pronis-") for unit in git_sync.RUNS)
    monkeypatch.setattr(git_sync, "unit_busy", lambda unit: False)
    monkeypatch.setattr(git_sync, "unit_sounding", lambda unit: False)
    monkeypatch.setattr(git_sync, "agent_ticking", lambda: True)
    assert git_sync.holders("pronis-gateway") == ["a managed agent is running"]


def test_a_pass_on_a_box_whose_folders_have_not_moved_makes_no_second_folder(tmp_path):
    """The sync runs the new code before setup moves the folders: an empty `pronis` folder beside the box's own `hai`
    one would read as the box's data gone, and migrate_pronis would refuse to merge the two."""
    home, root = tmp_path / "home", tmp_path / "root"
    (home / ".local/share/hai").mkdir(parents=True)
    (home / ".local/state/hai").mkdir(parents=True)
    (root / ".git").mkdir(parents=True)
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    (fakebin / "systemctl").write_text("#!/bin/sh\nexit 1\n")
    (fakebin / "systemctl").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "PRONIS_"))}
    subprocess.run([sys.executable, git_sync.__file__, "--root", str(root)], capture_output=True, text=True, timeout=60,
                   env={**env, "HOME": str(home), "PATH": f"{fakebin}:{env['PATH']}", "GIT_CEILING_DIRECTORIES": str(tmp_path)})
    for base in (home / ".local/share", home / ".local/state"):
        assert (base / "pronis").is_symlink() and (base / "pronis").resolve() == base / "hai", base
    assert (home / ".local/share/hai/root").is_symlink()


def engine_copy(root: Path, name: str = "texting", installed: bool = True, extra: str = "") -> Path:
    """A sidecar that copies openjarvis from ../engine (a uv path source), as texting does; with
    `extra`, only behind that optional extra, as senses does behind `bridge`."""
    repo = root / name
    repo.mkdir(exist_ok=True)
    needs = f'[project.optional-dependencies]\n{extra} = ["openjarvis"]\n' if extra else ""
    (repo / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n'
                                         f'dependencies = {"[]" if extra else '["openjarvis"]'}\n{needs}'
                                         '[tool.uv.sources]\nopenjarvis = { path = "../engine" }\n')
    site = repo / ".venv" / "lib" / "python3.12" / "site-packages"
    site.mkdir(parents=True)
    if installed:
        (site / "openjarvis-0.1.0.dist-info").mkdir()
    return repo


def test_a_sidecar_copy_of_the_engine_is_reinstalled_when_the_engine_src_moves(
        composition, no_real_units, monkeypatch):
    """uv sync keeps a path dependency whose version did not move: texting's copy stayed on the
    2 December engine, and bridges-update died importing coder for 16 hours (2026-12-11)."""
    engine = engine_checkout(composition)
    texting = engine_copy(composition)
    (composition / "hai-texting").symlink_to("texting")  # the old name, not a second sidecar
    engine_copy(composition, "senses", installed=False)  # an extra this box never installed
    synced: list[tuple] = []

    def fake_sync(path, groups, environment=None, reinstall=None):
        synced.append((path.name, reinstall))
        return True

    monkeypatch.setattr(git_sync, "_uv_sync", fake_sync)

    assert git_sync.restart_stale(composition, dry_run=True) == ["texting: would reinstall the engine it copies"]
    assert synced == []
    assert "texting: reinstalled the engine it copies" in git_sync.restart_stale(composition)
    assert synced == [("texting", "openjarvis")]
    assert (texting / ".venv" / git_sync.ENGINE_STAMP).read_text().strip() == run(engine, "rev-parse", "HEAD:src")
    assert restarted(no_real_units) == []  # no unit runs from texting
    assert git_sync.restart_stale(composition) == []
    change(engine, "docs.md")  # outside src/: the copy is still current
    assert git_sync.restart_stale(composition) == []
    change(engine, "src/code.py")
    git_sync.restart_stale(composition)
    assert synced == [("texting", "openjarvis")] * 2


def test_a_failed_reinstall_is_retried_and_a_held_unit_defers_it(composition, no_real_units, monkeypatch):
    engine_checkout(composition)
    senses = engine_copy(composition, "senses")
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis-senses" else None)
    monkeypatch.setattr(git_sync, "_uv_sync", lambda path, groups, environment=None, reinstall=None: False)
    reports = git_sync.restart_stale(composition)
    assert "senses: the engine it copies did not reinstall, retried next tick" in reports
    assert not (senses / ".venv" / git_sync.ENGINE_STAMP).exists() and restarted(no_real_units) == []

    monkeypatch.setattr(git_sync, "holders", lambda unit: ["a recording"] if unit == "pronis-senses" else [])
    monkeypatch.setattr(git_sync, "_uv_sync", lambda *a, **k: pytest.fail("reinstalled under a held unit"))
    assert any("senses: engine copy left as it is" in r and "a recording" in r
               for r in git_sync.restart_stale(composition))

    monkeypatch.setattr(git_sync, "holders", lambda unit: [])
    monkeypatch.setattr(git_sync, "_uv_sync", lambda path, groups, environment=None, reinstall=None: True)
    assert "senses: reinstalled the engine it copies" in git_sync.restart_stale(composition)
    assert "pronis-senses.service" in restarted(no_real_units)


def test_only_a_unit_running_from_the_sidecar_venv_restarts_and_an_extra_only_copy_is_left(
        composition, no_real_units, monkeypatch):
    """The gateway lists research's src/ but runs from the engine's venv: restarting it here, before
    the engine's own uv.lock sync and Rust build, put it on new code with old dependencies (review,
    2026-12-12). A copy behind an extra install.sh never asks for is left: a sync without that extra
    does not reinstall it, so it is not this step's to stamp."""
    engine_checkout(composition)
    engine_copy(composition, "research")
    engine_copy(composition, "voice", extra="matrix")
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "pronis-gateway" else None)
    monkeypatch.setattr(git_sync, "holders", lambda unit: pytest.fail(f"asked {unit}, which runs elsewhere"))
    synced = []
    monkeypatch.setattr(git_sync, "_uv_sync",
                        lambda path, groups, environment=None, reinstall=None: synced.append(path.name) or True)
    assert git_sync.engine_copies_stale(composition) == ["research: reinstalled the engine it copies"]
    assert synced == ["research"] and restarted(no_real_units) == []



def test_senses_copy_behind_the_bridge_extra_install_asks_for_is_reinstalled_with_it(
        composition, no_real_units, monkeypatch):
    """senses-sources' tests import senses.channel, which needs openjarvis behind senses' `bridge`
    extra; install.sh's exact sync without it stripped the copy and its gate went red (2026-12-21).
    install.sh now asks for `bridge`, so the copy is kept level with the engine like texting's."""
    engine_checkout(composition)
    engine_copy(composition, "senses", extra="bridge")
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    synced = []
    monkeypatch.setattr(git_sync, "_uv_sync", lambda path, groups, environment=None, reinstall=None:
                        synced.append((path.name, groups, reinstall)) or True)
    assert git_sync.engine_copies_stale(composition) == ["senses: reinstalled the engine it copies"]
    assert synced == [("senses", ("--extra", "bridge"), "openjarvis")]
    assert git_sync.EXTRAS["senses"] == tuple(
        subprocess.run(["bash", "-c", 'source <(sed -n "/^extras_for()/,/^}/p" "$1"); extras_for senses',
                        "_", str(Path(git_sync.__file__).parents[1] / "install" / "install.sh")],
                       capture_output=True, text=True, check=True).stdout.replace("--extra dev", "").split())

def test_a_systemctl_that_outlasts_its_timeout_reads_as_failed_not_a_crashed_pass(monkeypatch):
    """`try-restart` of a unit slow to stop raised TimeoutExpired and aborted the whole pass
    (2026-12-11 13:55), leaving every later unit unrestarted."""
    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])

    # an autouse fixture stubs `systemctl`, so read the real one from a fresh copy of the file
    spec = importlib.util.spec_from_file_location("git_sync_real", git_sync.__file__)
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    monkeypatch.setattr(real.subprocess, "run", slow)
    done = real.systemctl("try-restart", "pronis-gateway.service")
    assert done.returncode != 0
    assert "timed out" in done.stderr


def test_web_site_stale_rebuilds_only_where_the_site_is_on(tmp_path):
    """The browser site (D.209) is rebuilt with install's own settings, so the stamps agree."""
    root, cfg = tmp_path / "root", tmp_path / "cfg"
    (root / "machine/boot").mkdir(parents=True)
    cfg.mkdir()
    calls = tmp_path / "calls"
    (root / "machine/boot/build-webui.sh").write_text(
        f'echo "$*" >> {calls}\n[ "${{PRONIS_PUBLIC_BUILD:-}}" = 1 ] || {{ echo "not a public build"; exit 1; }}\n[ -f {tmp_path}/fail ] && {{ echo "web UI build failed"; exit 1; }}\n'
        f'[ -f {tmp_path}/built ] && echo "web UI built" || echo "web UI up to date"\n'
    )
    assert git_sync.web_site_stale(root, folder=cfg) == [], "a box with the site off builds nothing"
    assert not calls.exists()

    (cfg / "web.env").write_text("PRONIS_WEB_PORT=18717\nWEB_DOMAIN=ai.example.org\nWEB_SITE=/srv/site\n")
    assert git_sync.web_site_stale(root, folder=cfg) == []
    assert calls.read_text().splitlines() == ["/srv/site VITE_REMOTE_AGENT=1 VITE_API_URL=https://ai.example.org/agent"]
    (tmp_path / "built").touch()
    assert git_sync.web_site_stale(root, folder=cfg) == ["web: the browser site rebuilt"]
    (tmp_path / "fail").touch()
    [line] = git_sync.web_site_stale(root, folder=cfg)
    assert line.startswith("web: the browser site did not rebuild (web UI build failed)")
    assert git_sync.web_site_stale(root, dry_run=True, folder=cfg)[0].startswith("web: would rebuild")


# --- packages a cut-off coding run left -----------------------------------------------------------


@pytest.fixture
def coding_runs(tmp_path, monkeypatch):
    """A state folder with coding runs; `add(id, status, pid, argv)` makes one that installed packages."""
    state = tmp_path / "state" / "pronis" / "coder"
    (state / "runs").mkdir(parents=True)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))

    def add(run: str, row: dict | None) -> Path:
        repo = state / "runs" / run / "repo"
        for env, marker in ((".deps", "conda-meta/history"), ("tools/half", "conda-meta/zlib-1.3.json"), ("build/env", "pyvenv.cfg")):
            (repo / env / marker).parent.mkdir(parents=True)
            (repo / env / marker).write_text("made by the installer")
            (repo / env / "lib.so").write_bytes(b"x" * 1000)
        (repo / "main.cpp").write_text("work nobody committed")
        (repo / "tools" / "own.sh").write_text("work nobody committed")
        (repo.parent / "sessions").mkdir()
        if row is not None:
            with (state / "goals.jsonl").open("a") as out:
                out.write(json.dumps({"id": run, **row}) + "\n")
        return repo

    return add


DEAD = {"status": "running", "pid": 2**22 + 1, "argv": ["python", "coder.py"]}


def test_a_cut_off_runs_packages_go_and_its_work_stays(coding_runs):
    repo = coding_runs("cut", DEAD)
    (report,) = git_sync.coder_leftovers()
    assert "cut" in report and "3 package folders" in report
    assert not (repo / ".deps").exists() and not (repo / "tools/half").exists() and not (repo / "build/env").exists()
    assert (repo / "main.cpp").read_text() == (repo / "tools/own.sh").read_text() == "work nobody committed"
    assert (repo.parent / "sessions").is_dir()
    assert git_sync.coder_leftovers() == []


def test_a_live_runs_packages_stay(coding_runs):
    live = [a for a in Path("/proc/self/cmdline").read_bytes().decode().split("\0")[:-1]]
    repo = coding_runs("live", {"status": "running", "pid": os.getpid(), "argv": live})
    assert git_sync.coder_leftovers() == [] and (repo / ".deps").is_dir()


def test_a_reused_pid_does_not_keep_a_dead_runs_packages(coding_runs):
    repo = coding_runs("reused", {"status": "running", "pid": os.getpid(), "argv": ["python", "coder.py"]})
    assert len(git_sync.coder_leftovers()) == 1 and not (repo / ".deps").exists()


def test_a_run_with_no_row_is_left_alone(coding_runs):
    # A run writes its row a moment after its folder; the chat's `code` tool writes none.
    repo = coding_runs("starting", None)
    coding_runs("cut", DEAD)
    assert len(git_sync.coder_leftovers()) == 1 and (repo / ".deps").is_dir()


def test_a_dry_run_names_the_packages_and_keeps_them(coding_runs):
    repo = coding_runs("cut", DEAD)
    assert "would remove" in git_sync.coder_leftovers(dry_run=True)[0] and (repo / ".deps").is_dir()


def test_a_link_an_agent_planted_is_never_followed(coding_runs, tmp_path):
    repo = coding_runs("cut", DEAD)
    mine = tmp_path / "mine"
    (mine / "conda-meta").mkdir(parents=True)
    (mine / "conda-meta" / "history").write_text("the owner's own environment")
    (repo / "linked").symlink_to(mine)
    (repo / ".deps" / "out").symlink_to(mine)
    git_sync.coder_leftovers()
    assert (mine / "conda-meta" / "history").exists() and not (repo / ".deps").exists()


def test_a_repository_that_is_itself_an_environment_is_kept(coding_runs):
    repo = coding_runs("cut", DEAD)
    (repo / ".git").write_text("gitdir: elsewhere")
    (repo / "pyvenv.cfg").write_text("at the repository's own root")
    git_sync.coder_leftovers()
    assert (repo / "main.cpp").exists() and not (repo / ".deps").exists()


def test_a_daily_pass_clears_them(pair, coding_runs, monkeypatch, capsys):
    _, root = pair[0], pair[1]
    repo = coding_runs("cut", DEAD)
    monkeypatch.setattr(git_sync, "restart_stale", lambda *a, **k: [])
    git_sync.main(["--root", str(root)])
    assert not (repo / ".deps").exists() and "package folders" in capsys.readouterr().out


# The person's own repositories (`projects.toml` in the shared folder), beside this one.


@pytest.fixture
def projects(tmp_path: Path, monkeypatch):
    """A root whose shared folder names a code folder holding one clone, `clone`; returns
    `(root, (server, clone), sent)`, `sent` the notices that went out. The grace is off."""
    code = tmp_path / "code"
    code.mkdir()
    pair = _pair(code, "app")
    shutil.rmtree(code / "seed")
    root = tmp_path / "pronis"
    (root / ".pronis-shared").mkdir(parents=True)
    (root / ".pronis-shared" / "projects.toml").write_text(f'folder = "{code}"\nrepos = ["app", "two", "bad", "gone", "alias", "tree", "notes", "empty", "pronis", "absent"]\n')
    sent: list[tuple[str, str]] = []
    real = git_sync.notify.notice
    state = tmp_path / "notices.json"
    monkeypatch.setattr(git_sync, "GRACE_S", 0.0)
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, title, body, **kw: real(
        key, title, body, **{"send": lambda t, b, u, key="": sent.append((t, b)), **kw}, state_file=state))
    monkeypatch.setattr(git_sync.notify, "send", lambda t, b, u="normal", key="": sent.append((t, b)))
    clear = git_sync.notify.clear_resolved
    monkeypatch.setattr(git_sync.notify, "clear_resolved",
                        lambda keys, *, prefix: clear(keys, prefix=prefix, state_file=state))
    return root, pair, sent


def standing(root: Path) -> dict:
    (path,) = (root / ".pronis-shared" / "projects").glob("*.json")
    return json.loads(path.read_text())["repos"]


def test_without_the_projects_file_nothing_beside_pronis_is_touched(projects):
    root, pair, _ = projects
    (root / ".pronis-shared" / "projects.toml").unlink()
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    assert git_sync.sync_projects(root) == []
    assert not (pair[1] / "theirs.txt").exists() and not (root / ".pronis-shared" / "projects").exists()


def test_an_unreadable_projects_file_is_said(projects):
    root, _, _ = projects
    for text in ("folder = [", "folder = 3", 'folder = "~"\nrepos = "x"', 'folder = "~"',
                 'folder = "~nobody-here/x"\nrepos = ["x"]', 'folder = "/no/such/folder"\nrepos = ["x"]'):
        (root / ".pronis-shared" / "projects.toml").write_text(text)
        (root / ".pronis-shared" / "projects").mkdir(exist_ok=True)
        (root / ".pronis-shared" / "projects" / f"{git_sync.socket.gethostname()}.json").write_text("{}")
        (line,) = git_sync.sync_projects(root)
        assert "your own repositories are not synced" in line
        assert not list((root / ".pronis-shared" / "projects").iterdir()), "old counts taken back"


def test_a_project_takes_what_the_other_box_pushed_even_with_updates_off(projects, settings):
    root, pair, sent = projects
    settings.write_text("auto_update = false\n")
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    (pair[1] / "file.txt").write_text("an edit the pull does not touch\n")
    assert any("app: fast-forwarded 1" in line for line in git_sync.sync_projects(root))
    assert (pair[1] / "theirs.txt").exists() and "an edit" in (pair[1] / "file.txt").read_text()
    assert standing(root)["app"]["state"] == "level" and not sent


def test_a_projects_own_commit_is_never_pushed_and_said_once(projects):
    root, (server, clone), sent = projects
    commit(clone, "mine\n", "mine")
    before = run(server, "rev-parse", "main")
    git_sync.sync_projects(root)
    git_sync.sync_projects(root)
    assert run(server, "rev-parse", "main") == before
    assert len(sent) == 1 and "1 commit(s) only here" in sent[0][1]
    assert standing(root)["app"]["state"] == "unpushed" and standing(root)["app"]["count"] == 1
    commit(clone, "more\n", "more")
    git_sync.sync_projects(root)
    assert len(sent) == 1 and standing(root)["app"]["count"] == 2
    run(clone, "push", "--quiet", "origin", "main")
    git_sync.sync_projects(root)
    commit(clone, "later\n", "later")
    git_sync.sync_projects(root)
    assert len(sent) == 2, "once it was level, the next one is news again"


def test_a_project_committed_to_every_day_is_still_said(projects, monkeypatch):
    root, (_, clone), sent = projects
    monkeypatch.setattr(git_sync, "GRACE_S", 3600.0)
    clock = [1_000_000.0]
    monkeypatch.setattr(git_sync.notify.time, "time", lambda: clock[0])
    for n in range(3):
        commit(clone, f"{n}\n", f"day {n}")
        git_sync.sync_projects(root)
        clock[0] += 86400
    assert len(sent) == 1


def test_an_ignored_file_is_never_replaced_by_an_incoming_one(projects):
    root, pair, _ = projects
    (pair[1] / ".git" / "info" / "exclude").write_text(".env\n")
    (pair[1] / ".env").write_text("my secret\n")
    push_from_other(pair, ".env", "theirs\n", "theirs")
    git_sync.sync_projects(root)
    assert (pair[1] / ".env").read_text() == "my secret\n" and standing(root)["app"]["state"] == "stopped"


def test_staged_work_stays_staged_and_no_hook_runs(projects):
    root, pair, _ = projects
    clone = pair[1]
    run(clone, "config", "merge.autostash", "true")
    hook = clone / ".git" / "hooks" / "post-merge"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\ntouch hooked\n")
    hook.chmod(0o755)
    (clone / "file.txt").write_text("staged\n")
    run(clone, "add", "file.txt")
    (clone / "file.txt").write_text("edited after\n")
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    git_sync.sync_projects(root)
    assert (clone / "theirs.txt").exists() and not (clone / "hooked").exists()
    assert run(clone, "show", ":file.txt").strip() == "staged" and (clone / "file.txt").read_text() == "edited after\n"


def test_a_commit_pushed_under_another_branch_is_not_called_unpushed(projects):
    root, (_, clone), sent = projects
    commit(clone, "mine\n", "mine")
    run(clone, "push", "--quiet", "origin", "main:topic")
    git_sync.sync_projects(root)
    assert standing(root)["app"]["state"] == "elsewhere" and not sent


def test_a_submodule_the_last_update_moved_holds_nothing_up(projects):
    root, pair, _ = projects
    clone = pair[1]
    first = run(clone, "rev-parse", "HEAD").strip()
    other = clone.parent.parent / "mover"
    run(other.parent, "clone", "--quiet", str(pair[0]), str(other))
    run(other, "config", "user.email", "t@example.invalid")
    run(other, "config", "user.name", "t")

    def bump(to: str) -> None:
        run(other, "update-index", "--add", "--cacheinfo", f"160000,{to},sm")
        run(other, "commit", "--quiet", "-m", "bump")
        run(other, "push", "--quiet", "origin", "main")

    bump(first)
    git_sync.sync_projects(root)
    shutil.rmtree(clone / "sm", ignore_errors=True)
    run(clone.parent, "clone", "--quiet", str(pair[0]), str(clone / "sm"))  # checked out, at another commit
    assert "sm" in run(clone, "status", "--porcelain")
    bump(run(other, "rev-parse", "HEAD").strip())
    git_sync.sync_projects(root)
    assert run(clone, "rev-parse", "HEAD") == run(other, "rev-parse", "HEAD")


def test_a_server_that_is_down_is_one_notice_and_forgets_nothing(projects):
    root, pair, sent = projects
    code = pair[1].parent
    run(code, "clone", "--quiet", str(pair[0]), str(code / "two"))
    commit(pair[1], "mine\n", "mine")
    git_sync.sync_projects(root)
    assert len(sent) == 1
    pair[0].rename(code.parent / "away")
    git_sync.sync_projects(root)
    assert len(sent) == 2 and "app, two" in sent[1][1]
    git_sync.sync_projects(root)
    assert len(sent) == 2
    (code.parent / "away").rename(pair[0])
    git_sync.sync_projects(root)
    assert len(sent) == 2, "the commit was said before the server went down"


def test_a_repository_that_always_fails_is_said_once_whatever_others_do(projects, monkeypatch):
    root, pair, sent = projects
    code, away = pair[1].parent, pair[1].parent.parent / "away"
    run(code.parent, "clone", "--quiet", "--bare", str(pair[0]), str(code.parent / "flaky.git"))
    run(code, "clone", "--quiet", str(code.parent / "flaky.git"), str(code / "two"))
    pair[0].rename(code.parent / "gone")
    monkeypatch.setattr(git_sync, "GRACE_S", 3600.0)
    clock = [1_000_000.0]
    monkeypatch.setattr(git_sync.notify.time, "time", lambda: clock[0])
    for _ in range(3):  # a pass a day, as the timer is shipped; the other fails every second one
        (code.parent / "flaky.git").rename(away)
        git_sync.sync_projects(root)
        clock[0] += 86400
        away.rename(code.parent / "flaky.git")
        git_sync.sync_projects(root)
        clock[0] += 86400
    assert [body for _, body in sent] == ["app"]


def test_a_notice_about_fetches_that_was_not_sent_is_sent_later(projects, monkeypatch):
    root, pair, sent = projects
    pair[0].rename(pair[1].parent.parent / "gone")
    with monkeypatch.context() as m:
        m.setattr(git_sync.notify, "send", lambda *a, **k: 1 / 0)
        assert "was not sent" in git_sync.sync_projects(root)[-1]
    git_sync.sync_projects(root)
    assert [body for _, body in sent] == ["app"]


@pytest.mark.parametrize("ref", ["refs/pull/7/head", "refs/heads/topic"])
def test_commits_the_server_holds_elsewhere_are_not_only_here(projects, ref):
    root, pair, sent = projects
    clone = pair[1]
    run(clone, "config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main")
    commit(clone, "mine\n", "mine")
    run(clone, "push", "--quiet", "origin", f"HEAD:{ref}")
    push_from_other(pair, "squashed.txt", "mine\n", "mine, squashed")
    git_sync.sync_projects(root)
    assert standing(root)["app"]["state"] == "elsewhere" and not sent
    commit(clone, "more\n", "more")
    git_sync.sync_projects(root)
    assert standing(root)["app"] | {"head": ""} == {"state": "diverged", "branch": "main", "head": "", "count": 1}


def test_a_typo_in_the_projects_file_says_nothing_twice(projects):
    root, pair, sent = projects
    said = (root / ".pronis-shared" / "projects.toml").read_text()
    commit(pair[1], "mine\n", "mine")
    git_sync.sync_projects(root)
    (root / ".pronis-shared" / "projects.toml").write_text("folder = [")
    git_sync.sync_projects(root)
    (root / ".pronis-shared" / "projects.toml").write_text(said)
    git_sync.sync_projects(root)
    assert len(sent) == 1


def test_switching_it_off_takes_back_what_the_other_box_reads(projects):
    root, (_, clone), _ = projects
    commit(clone, "mine\n", "mine")
    git_sync.sync_projects(root)
    (root / ".pronis-shared" / "projects.toml").unlink()
    git_sync.sync_projects(root)
    assert not list((root / ".pronis-shared" / "projects").iterdir())


def test_a_broken_project_never_moves_the_repository_around_it(projects):
    root, pair, _ = projects
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    (pair[1] / "bad" / ".git").mkdir(parents=True)
    (root / ".pronis-shared" / "projects.toml").write_text(f'folder = "{pair[1]}"\nrepos = ["bad"]\n')
    git_sync.sync_projects(root)
    assert standing(root)["bad"]["state"] == "stopped" and not (pair[1] / "theirs.txt").exists()


def test_a_project_git_cannot_read_stops_alone(projects):
    root, pair, _ = projects
    code = pair[1].parent
    run(code, "clone", "--quiet", str(pair[0]), str(code / "bad"))
    (code / "bad" / ".git" / "HEAD").write_text("")
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    git_sync.sync_projects(root)
    assert standing(root)["bad"]["state"] == "stopped" and (pair[1] / "theirs.txt").exists()


def test_a_diverged_project_is_left_as_it_is(projects):
    root, pair, sent = projects
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    commit(pair[1], "mine\n", "mine")
    head = run(pair[1], "rev-parse", "HEAD")
    git_sync.sync_projects(root)
    assert run(pair[1], "rev-parse", "HEAD") == head
    assert standing(root)["app"]["state"] == "diverged" and len(sent) == 1


def test_a_commit_reworded_elsewhere_moves_the_branch_and_no_file(projects):
    root, pair, sent = projects
    commit(pair[1], "mine\n", "mine")
    run(pair[1], "push", "--quiet", "origin", "HEAD:refs/heads/tmp")
    tree = run(pair[1], "rev-parse", "HEAD^{tree}")
    reworded = run(pair[1], "commit-tree", tree, "-p", "HEAD^", "-m", "reworded")
    run(pair[1], "push", "--quiet", "origin", f"{reworded}:refs/heads/main")
    (pair[1] / "file.txt").write_text("an edit\n")
    (pair[1] / "staged.txt").write_text("staged\n")
    run(pair[1], "add", "staged.txt")
    before = run(pair[1], "status", "--porcelain")
    git_sync.sync_projects(root)
    assert run(pair[1], "rev-parse", "HEAD") == reworded and not sent
    assert run(pair[1], "status", "--porcelain") == before and (pair[1] / "file.txt").read_text() == "an edit\n"


def test_an_edit_or_an_untracked_file_in_the_way_is_kept(projects):
    root, pair, sent = projects
    push_from_other(pair, "file.txt", "theirs\n", "theirs")
    (pair[1] / "file.txt").write_text("mine\n")
    git_sync.sync_projects(root)
    assert (pair[1] / "file.txt").read_text() == "mine\n" and standing(root)["app"]["state"] == "edits"
    run(pair[1], "checkout", "--", "file.txt")
    push_from_other(pair, "new.txt", "theirs\n", "new")
    (pair[1] / "new.txt").write_text("mine\n")
    git_sync.sync_projects(root)
    assert (pair[1] / "new.txt").read_text() == "mine\n" and standing(root)["app"]["state"] == "stopped"
    assert len(sent) == 2


def test_a_branch_the_server_lacks(projects):
    root, (_, clone), sent = projects
    run(clone, "checkout", "--quiet", "-b", "topic")
    git_sync.sync_projects(root)
    assert standing(root)["app"]["state"] == "no-upstream" and not sent
    commit(clone, "mine\n", "mine")
    git_sync.sync_projects(root)
    assert standing(root)["app"]["state"] == "unpushed" and len(sent) == 1


def test_a_server_that_refuses_one_project_does_not_stop_the_others(projects):
    root, pair, _ = projects
    code = pair[1].parent
    run(code, "clone", "--quiet", str(pair[0]), str(code / "gone"))
    run(code / "gone", "remote", "set-url", "origin", str(code / "nowhere.git"))
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    git_sync.sync_projects(root)
    assert standing(root)["gone"]["state"] == "fetch-failed" and (pair[1] / "theirs.txt").exists()


def test_what_is_not_a_project_is_left_out(projects):
    root, pair, _ = projects
    code = pair[1].parent
    run(code, "clone", "--quiet", str(pair[0]), str(code / "left"))  # never chosen
    run(pair[1], "worktree", "add", "--quiet", str(code / "tree"), "-b", "tree")
    (code / "alias").symlink_to(pair[1])
    (code / "notes").mkdir()
    (code / "empty").mkdir()
    run(code / "empty", "init", "--quiet")
    root.rename(code / "pronis")
    run(code / "pronis", "init", "--quiet")
    assert [p.name for p in git_sync.project_repos(code / "pronis")] == ["app", "empty"]
    git_sync.sync_projects(code / "pronis")
    assert standing(code / "pronis")["empty"]["state"] == "local"


def test_an_unmoved_pass_rewrites_nothing(projects):
    root, _, _ = projects
    git_sync.sync_projects(root)
    (path,) = (root / ".pronis-shared" / "projects").glob("*.json")
    os.utime(path, (1, 1))
    git_sync.sync_projects(root)
    assert path.stat().st_mtime == 1


def test_a_dry_run_only_says_what_a_project_would_take(projects):
    root, pair, sent = projects
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    assert any("would fast-forward 1" in line for line in git_sync.sync_projects(root, dry_run=True))
    assert not (pair[1] / "theirs.txt").exists() and not (root / ".pronis-shared" / "projects").exists() and not sent


def test_a_whole_pass_syncs_the_projects_too(projects, monkeypatch, capsys):
    root, pair, _ = projects
    run(root.parent, "clone", "--quiet", str(pair[0]), str(root.parent / "box"))
    (root / ".pronis-shared").rename(root.parent / "box" / ".pronis-shared")
    monkeypatch.setattr(git_sync, "restart_stale", lambda *a, **k: [])
    monkeypatch.setattr(git_sync, "clone_missing", lambda *a, **k: [])
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")
    assert git_sync.main(["--root", str(root.parent / "box")]) == 0
    assert "project app: fast-forwarded 1" in capsys.readouterr().out
