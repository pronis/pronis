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
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import git_sync
from machine.name import NAME


def run(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture
def pair(tmp_path: Path) -> tuple[Path, Path]:
    """A bare 'server' with one commit, and a clone of it whose remote is named
    `forgejo` — the shape the real boxes are in."""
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

    clone = tmp_path / "clone"
    run(tmp_path, "clone", "--quiet", "--origin", "forgejo", str(server), str(clone))
    run(clone, "config", "user.email", "t@example.invalid")
    run(clone, "config", "user.name", "Test")
    return server, clone


def commit(repo: Path, text: str, message: str) -> None:
    (repo / "file.txt").write_text(text)
    run(repo, "add", "file.txt")
    run(repo, "commit", "--quiet", "-m", message)


def test_nothing_to_do_is_said_plainly(pair):
    _, clone = pair
    assert "level at" in git_sync.sync(clone)


def test_a_local_commit_is_pushed(pair):
    server, clone = pair
    commit(clone, "two\n", "two")
    assert "pushed 1 commit" in git_sync.sync(clone)
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")


def test_a_checkout_that_opted_out_keeps_its_commits_and_still_takes_the_remotes(pair):
    """A branch this box's account may not push (hai-memoryfield on a friend's box): its
    own commits stay here, routinely, and what others pushed still arrives."""
    server, clone = pair
    run(clone, "config", "hai.push", "false")
    (clone / "mine.txt").write_text("mine\n")
    run(clone, "add", "mine.txt")
    run(clone, "commit", "--quiet", "-m", "mine")
    push_from_other(pair, "theirs.txt", "theirs\n", "theirs")

    report = git_sync.sync(clone)

    assert "1 local commit(s) kept here" in report and "merged 1 commit" in report
    assert git_sync.notice_reason(report) is None
    assert (clone / "theirs.txt").read_text() == "theirs\n"
    assert "mine" not in run(server, "log", "--format=%s", "main")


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
    assert git_sync.notice_reason(report) == "conflict"


def test_an_edit_to_another_file_does_not_block_a_fast_forward(pair):
    """The 2026-10-14 case: hai-surface sat 7 commits behind over a CSS edit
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


def test_a_conflicting_divergence_is_handed_back_untouched(pair):
    """Both sides changed the same lines: the one decision an unattended
    process must not make. Nothing moves — not HEAD, not the worktree, not
    the index — and a person is asked."""
    server, clone = pair
    push_from_other(pair, "file.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine")

    before = run(clone, "rev-parse", "HEAD")
    report = git_sync.sync(clone)
    assert "diverged" in report and "needs a person" in report and "file.txt" in report
    assert git_sync.notice_reason(report) == "conflict"
    assert run(clone, "rev-parse", "HEAD") == before
    assert run(clone, "status", "--porcelain", "--untracked-files=no") == ""
    assert run(server, "rev-parse", "main") != before


def test_a_clean_divergence_is_merged_and_pushed(pair):
    """The 2026-10-12 case: each box committed to different files. The merge
    keeps the local commit's hash, and the server ends up with both sides."""
    server, clone = pair
    push_from_other(pair, "other.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine")
    mine = run(clone, "rev-parse", "HEAD")

    report = git_sync.sync(clone)
    assert "merged 1 commit(s)" in report and "pushed" in report, report
    assert git_sync.notice_reason(report) is None
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")
    run(clone, "merge-base", "--is-ancestor", mine, "HEAD")
    assert (clone / "file.txt").read_text() == "mine\n"
    assert (clone / "other.txt").read_text() == "theirs\n"


def test_a_clean_divergence_merges_past_an_unrelated_edit(pair):
    """Diverged and dirty at once: the edit is in a file neither side's
    commits touch, so the merge goes through and leaves it as it was."""
    server, clone = pair
    push_from_other(pair, "other.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine")
    (clone / "third.txt").write_text("tracked\n")
    run(clone, "add", "third.txt")
    run(clone, "commit", "--quiet", "-m", "third")
    (clone / "third.txt").write_text("edited, not committed\n")

    assert "merged" in git_sync.sync(clone)
    assert (clone / "third.txt").read_text() == "edited, not committed\n"
    assert run(clone, "rev-parse", "HEAD") == run(server, "rev-parse", "main")


def test_a_merge_stopped_by_a_hook_leaves_no_half_merge(pair):
    """merge-tree said clean but the real merge failed: the repository goes
    back to where it was, never to a MERGE_HEAD the next tick trips on."""
    _, clone = pair
    push_from_other(pair, "other.txt", "theirs\n", "theirs")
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


def test_dry_run_never_merges(pair):
    _, clone = pair
    push_from_other(pair, "other.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine")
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
    assert "no forgejo remote" in git_sync.sync(repo)


def test_dry_run_changes_nothing(pair):
    server, clone = pair
    commit(clone, "two\n", "two")
    before = run(server, "rev-parse", "main")
    assert "would push 1 commit" in git_sync.sync(clone, dry_run=True)
    assert run(server, "rev-parse", "main") == before


def test_notice_reason_classifies_report_lines():
    """Routine lines (level, fast-forwarded, merged, pushed, no remote, a
    dry-run 'would ...') never match; the rest name a stuck condition: a
    conflict, busy (rebase/merge/cherry-pick/index lock), a failed fetch or
    push, and a detached HEAD."""
    cases = {
        "x: 5 behind and uncommitted edits to a.py conflict with them — needs a person, skipped": "conflict",
        "x: 5 behind but a rebase is in progress, skipped": "busy",
        "x: 5 behind but a merge is in progress, skipped": "busy",
        "x: 5 behind but a cherry-pick is in progress, skipped": "busy",
        "x: 5 behind but another git process holds the index, skipped": "busy",
        "x: diverged, 1 here and 2 there, and the merge conflicts in a.py — needs a person, skipped": "conflict",
        "x: merged 2 commit(s) from forgejo under 1 local, then pushed 1 commit(s)": None,
        "x: merged 2 commit(s) from forgejo under 1 local, then push failed (boom), skipped": "push-failed",
        "x: git merge --ff-only: error: The following untracked working tree files would be overwritten by merge": "conflict",
        "x: fetch failed (boom), skipped": "fetch-failed",
        "x: push failed (boom), skipped": "push-failed",
        "x: detached HEAD, skipped": "detached",
        "x: level at abc1234": None,
        "x: fast-forwarded 1 commit(s) to abc1234": None,
        "x: pushed 1 commit(s)": None,
        "x: no forgejo remote, skipped": None,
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
    assert notified == [f"git_sync:{clone.name}:conflict"]
    # The still-active key is passed through to housekeeping so a later,
    # genuinely resolved tick is what prunes it — not this one.
    assert cleared == [{f"git_sync:{clone.name}:conflict"}]


def test_a_pass_leaves_a_checkout_under_its_old_name(pair, monkeypatch):
    """The daily pass never renames a folder: the setup card names the rename and the person's run does it (D.180)."""
    _, clone = pair
    (clone / "hai-voice").mkdir()
    run(clone / "hai-voice", "init", "--quiet", "--initial-branch=main")
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda active, **kw: None)

    assert git_sync.main(["--root", str(clone)]) == 0
    assert (clone / "hai-voice" / ".git").is_dir() and not (clone / "hai-voice").is_symlink()
    assert not (clone / "voice").exists()


def test_main_tells_the_owner_once_about_a_merge_it_handled(pair, monkeypatch):
    """A clean merge is no condition to escalate, but the owner hears that his
    boxes diverged: one low-urgency notice, and nothing kept in notice state."""
    _, clone = pair
    push_from_other(pair, "other.txt", "theirs\n", "theirs")
    commit(clone, "mine\n", "mine")

    sent: list[tuple] = []
    notified: list[str] = []
    monkeypatch.setattr(git_sync.notify, "send", lambda *a: sent.append(a))
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, *a, **kw: notified.append(key))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda active, **kw: None)

    assert git_sync.main(["--root", str(clone)]) == 0
    assert len(sent) == 1 and sent[0][2] == "low" and "merged" in sent[0][1]
    assert notified == []


def test_main_gives_a_transient_condition_its_grace_and_a_conflict_none(pair, monkeypatch):
    """An index lock is someone mid-commit and clears by itself; a conflict
    does not. The first waits out GRACE_S, the second is critical at once."""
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
    assert calls == [(f"git_sync:{clone.name}:conflict", {"urgency": "critical"})]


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
    """A 'server' directory holding hai-os.git and hai-memoryfield.git side by
    side, and a composition root cloned from the first — the shape a box is in
    before anything has cloned the shared memoryfield (D.52). One entry in
    `CLONED` stands for all of them."""
    monkeypatch.setattr(git_sync, "CLONED", ("hai-memoryfield",))
    server = tmp_path / "server"
    for name in ("hai-os", "hai-memoryfield"):
        seed = tmp_path / f"seed-{name}"
        seed.mkdir()
        run(seed, "init", "--quiet", "--initial-branch=main")
        run(seed, "-c", "user.name=T", "-c", "user.email=t", "commit", "--quiet",
            "--allow-empty", "-m", name)
        run(tmp_path, "clone", "--bare", "--quiet", str(seed), str(server / f"{name}.git"))
    root = tmp_path / "hai-os"
    run(tmp_path, "clone", "--quiet", "--origin", "forgejo", str(server / "hai-os.git"), str(root))
    return server, root


def test_a_missing_shared_checkout_is_cloned_beside_the_root(forge):
    _, root = forge
    [report] = git_sync.clone_missing(root)
    assert "cloned" in report
    assert run(root / "hai-memoryfield", "remote") == "forgejo"
    assert git_sync.notice_reason(report) is None
    assert git_sync.clone_missing(root) == []


def test_an_existing_directory_is_never_cloned_over(forge):
    _, root = forge
    (root / "hai-memoryfield").mkdir()
    (root / "hai-memoryfield" / "note.md").write_text("mine\n")
    assert git_sync.clone_missing(root) == []
    assert (root / "hai-memoryfield" / "note.md").read_text() == "mine\n"


def test_a_checkout_under_its_new_name_is_not_cloned_again(forge):
    _, root = forge
    (root / "memoryfield").mkdir()
    assert git_sync.clone_missing(root) == []
    assert not (root / "hai-memoryfield").exists()


def test_a_renamed_symlinked_sidecar_lists_one_repository(tmp_path):
    root = tmp_path / "pronis"
    for repo in (root, root / "surface", root / "context"):
        repo.mkdir(parents=True, exist_ok=True)
        run(repo, "init", "--quiet", "--initial-branch=main")
    (root / "hai-surface").symlink_to("surface")
    found = git_sync.repos(root)
    # Named by the real folder, so a report says `surface` whichever name sorts first.
    assert [p.name for p in found] == ["pronis", "context", "surface"]


def test_a_unit_alias_is_linked_beside_the_unit(tmp_path, monkeypatch):
    root, home = tmp_path / "root", tmp_path / "units"
    (root / "machine/boot/units").mkdir(parents=True)
    unit = root / "machine/boot/units/pronis-x.service"
    unit.write_text("[Service]\nExecStart=/bin/true\n[Install]\nAlias=hai-x.service hai-y.service\n")
    monkeypatch.setattr(git_sync, "_user_units", lambda: home)
    monkeypatch.setattr(git_sync, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 0))
    assert git_sync._enable_new_unit(root, "pronis-x.service")
    for name in ("pronis-x.service", "hai-x.service", "hai-y.service"):
        assert (home / name).resolve() == unit


def test_a_server_without_the_repository_is_reported_quietly(forge):
    server, root = forge
    import shutil
    shutil.rmtree(server / "hai-memoryfield.git")
    [report] = git_sync.clone_missing(root)
    assert "not cloned" in report
    assert git_sync.notice_reason(report) is None
    assert not (root / "hai-memoryfield").exists()


def test_dry_run_clones_nothing(forge):
    _, root = forge
    [report] = git_sync.clone_missing(root, dry_run=True)
    assert "would clone" in report
    assert not (root / "hai-memoryfield").exists()


@pytest.fixture(autouse=True)
def no_real_units(monkeypatch, tmp_path):
    """No test reads or restarts this box's own systemd units, reads its sound streams, or moves its root link."""
    monkeypatch.setattr(git_sync, "root_link", lambda: tmp_path / "share" / "hai" / "root")
    # The move's GitHub check and its backups never reach the network or this box's state.
    monkeypatch.setattr(git_sync.companions, "PUBLIC_BASE", f"file://{tmp_path}/no-github")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(git_sync, "systemctl", lambda *args: calls.append(args)
                        or subprocess.CompletedProcess(args, 0, "", ""))
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    monkeypatch.setattr(git_sync, "unit_busy", lambda unit: False)
    monkeypatch.setattr(git_sync, "sink_inputs", lambda: [])
    monkeypatch.setattr(git_sync, "guest_chatting", lambda: False)
    monkeypatch.setattr(git_sync, "jarvis_turn_running", lambda: False)
    monkeypatch.setattr(git_sync, "model_in_flight", lambda: False)
    monkeypatch.setattr(git_sync, "ledger_running", lambda lane: False)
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
    assert REAL_UNIT_STARTED("hai-surface") == STARTED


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
    root = tmp_path / "hai-os"
    for repo in (root, root / "hai-context"):
        (repo / "src").mkdir(parents=True)
        run(repo, "init", "--quiet", "--initial-branch=main")
        run(repo, "config", "user.email", "t@example.invalid")
        run(repo, "config", "user.name", "Test")
        (repo / "src" / "code.py").write_text("one\n")
        run(repo, "add", "src")
        run(repo, "commit", "--quiet", "-m", "one")
        backdate(repo)
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit in ("hai-context", "hai-gateway") else None)
    return root


def change(repo: Path, path: str, text: str = "two\n") -> None:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text)
    run(repo, "add", path)
    run(repo, "commit", "--quiet", "-m", f"change {path}")


def restarted(calls) -> list[str]:
    return [args[1] for args in calls if args[0] == "try-restart"]


def test_a_unit_whose_code_changed_after_it_started_is_restarted(composition, no_real_units):
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert sorted(restarted(no_real_units)) == ["hai-context.service", "hai-gateway.service"]
    assert ("daemon-reload",) in no_real_units
    assert any(r.startswith("hai-context: restarted") for r in reports)


def test_a_second_restart_pass_waits_for_the_first(composition, no_real_units):
    """The cockpit's restart button and a running pass once synced the engine's venv together; one lost."""
    import threading
    change(composition / "hai-context", "src/code.py")
    git_sync._state_dir().mkdir(parents=True, exist_ok=True)
    first = open(git_sync._state_dir() / git_sync.RESTART_LOCK, "w")
    fcntl.flock(first, fcntl.LOCK_EX)  # the pass already restarting
    second = threading.Thread(target=git_sync.restart_stale, args=(composition,))
    second.start()
    second.join(timeout=0.3)
    assert second.is_alive() and restarted(no_real_units) == []
    first.close()
    second.join(timeout=30)
    assert sorted(restarted(no_real_units)) == ["hai-context.service", "hai-gateway.service"]


def test_docs_and_tests_never_restart_anything(composition, no_real_units):
    change(composition / "hai-context", "README.md")
    change(composition / "hai-context", "src/tests/test_code.py")
    change(composition / "hai-context", "src/test_code.py")

    assert git_sync.restart_stale(composition) == []
    assert no_real_units == []


def test_a_changed_unit_file_restarts_that_unit(composition, no_real_units):
    change(composition, "machine/boot/units/hai-context.service")

    git_sync.restart_stale(composition)

    assert restarted(no_real_units) == ["hai-context.service"]


def test_a_unit_that_is_not_running_is_left_stopped(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    change(composition / "hai-context", "src/code.py")

    assert git_sync.restart_stale(composition) == []
    assert no_real_units == []


def test_a_live_coding_run_defers_the_restart(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "unit_busy", lambda unit: unit == "hai-gateway")
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == ["hai-context.service"]
    assert any("hai-gateway" in r and "deferred" in r for r in reports)


def test_sound_playing_in_a_unit_defers_its_restart(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "unit_sounding", lambda unit: unit == "hai-gateway")
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == ["hai-context.service"]
    assert any("hai-gateway" in r and "sound is playing" in r for r in reports)


def test_unit_sounding_counts_only_an_uncorked_stream_of_the_units_own(monkeypatch):
    monkeypatch.setattr(git_sync, "unit_pids", lambda unit: ["41", "42"])
    streams = [{"corked": True, "properties": {"application.process.id": "42"}},
               {"corked": False, "properties": {"application.process.id": "99"}}]
    monkeypatch.setattr(git_sync, "sink_inputs", lambda: streams)
    assert not git_sync.unit_sounding("hai-window")

    streams.append({"corked": False, "properties": {"application.process.id": "41"}})
    assert git_sync.unit_sounding("hai-window")


def test_unit_sounding_ignores_an_idle_web_audio_stream(monkeypatch):
    # 2026-11-17: a page in the window held a WebAudio stream uncorked with nothing playing,
    # and the refresh button went amber for "sound is playing".
    monkeypatch.setattr(git_sync, "unit_pids", lambda unit: ["41"])
    monkeypatch.setattr(git_sync, "sink_inputs", lambda: [
        {"corked": False, "properties": {"application.process.id": "41",
                                         "application.process.binary": "WebKitWebProcess",
                                         "media.role": "webaudio"}}])
    assert not git_sync.unit_sounding("hai-window")


def test_the_windows_own_checks_never_restart_it(composition, no_real_units, monkeypatch):
    surface = composition / "hai-surface"
    (surface / "window").mkdir(parents=True)
    run(surface, "init", "--quiet", "--initial-branch=main")
    run(surface, "config", "user.email", "t@example.invalid")
    run(surface, "config", "user.name", "Test")
    change(surface, "window/music.py", "one\n")
    backdate(surface)
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit == "hai-window" else None)

    for check in ("selftest.py", "musiccheck.py", "check.sh", "termcheck.py"):
        change(surface, f"window/{check}")
    assert git_sync.restart_stale(composition) == []

    change(surface, "window/music.py")
    git_sync.restart_stale(composition)
    assert restarted(no_real_units) == ["hai-window.service"]


def test_a_new_voice_lock_syncs_the_live_environment_the_wake_word_runs(
        composition, no_real_units, monkeypatch):
    """hai-wake runs hai-voice's .venv-live; a sync of .venv would leave it on old wheels."""
    voice = composition / "hai-voice"
    (voice / "src").mkdir(parents=True)
    run(voice, "init", "--quiet", "--initial-branch=main")
    run(voice, "config", "user.email", "t@example.invalid")
    run(voice, "config", "user.name", "Test")
    change(voice, "uv.lock", "one\n")
    backdate(voice)
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit == "hai-wake" else None)
    synced = []
    monkeypatch.setattr(git_sync, "_uv_sync", lambda repo, extras, environment=None:
                        synced.append((repo.name, environment, extras)) or True)
    change(voice, "uv.lock")

    git_sync.restart_stale(composition)

    assert synced == [("hai-voice", ".venv-live", ("--group", "live", "--group", "stt"))]
    assert restarted(no_real_units) == ["hai-wake.service"]


def test_a_new_lock_syncs_dependencies_first_and_a_failed_sync_blocks_the_restart(
        composition, no_real_units, monkeypatch):
    synced: list[str] = []
    monkeypatch.setattr(git_sync, "_uv_sync",
                        lambda repo, extras, environment=None: synced.append(repo.name) or False)
    change(composition / "hai-context", "uv.lock")

    reports = git_sync.restart_stale(composition)

    assert synced == ["hai-context"]
    assert restarted(no_real_units) == []
    assert any("dependencies not synced" in r for r in reports)
    assert git_sync.notice_reason(reports[0]) == "deps-failed"


def engine_checkout(root: Path) -> Path:
    """The engine's checkout, committed before the units started like the rest."""
    repo = root / "EvolveJarvis"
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

    assert built == ["EvolveJarvis"]
    assert restarted(no_real_units) == ["hai-gateway.service"]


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
    assert built == ["EvolveJarvis"]

    (repo / git_sync.RUST_STAMP).write_text(git_sync._rust_tree(repo) + "\n")
    no_real_units.clear()
    assert git_sync.restart_stale(composition) == []


def test_a_failed_rust_build_leaves_the_engine_on_its_old_build(
        composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "_rust_build", lambda repo: False)
    change(engine_checkout(composition), "rust/crates/openjarvis-core/src/lib.rs")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == []
    assert any("hai-gateway" in r and "not synced" in r for r in reports)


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


def test_dry_run_restarts_nothing(composition, no_real_units):
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition, dry_run=True)

    assert restarted(no_real_units) == []  # reading a unit's holders is not restarting it
    assert any("would restart" in r for r in reports)


def test_a_dry_run_names_what_the_forced_button_would_cut(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "model_in_flight", lambda: True)
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition, dry_run=True)

    assert ("hai-context: would restart — hai-context changed since it started;"
            " would cut off: a model call is in flight") in reports


def test_a_change_the_unit_already_started_on_restarts_nothing(composition, no_real_units):
    change(composition / "hai-context", "src/code.py")
    backdate(composition / "hai-context")

    assert git_sync.restart_stale(composition) == []


def test_a_running_composition_gets_aw_sync_and_the_ignore_list_once(
        composition, no_real_units, monkeypatch, tmp_path):
    """D.93: the other box has to join the ActivityWatch sync with no one at its
    keyboard; a pull brings the unit and the ignore list, this step installs them."""
    unit = composition / "machine/boot/units/hai-aw-sync.service"
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text("[Unit]\n")
    canonical = composition / "machine/sync/hai-os.stignore"
    canonical.parent.mkdir(parents=True, exist_ok=True)
    canonical.write_text("new\n")
    (composition / ".stignore").write_text("old\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "hai.target" else None)

    reports = git_sync.restart_stale(composition)

    assert ("enable", "--now", "hai-aw-sync.service") in no_real_units
    assert (tmp_path / "xdg/systemd/user/hai-aw-sync.service").resolve() == unit
    assert (composition / ".stignore").read_text() == "new\n"
    assert reports == ["syncthing: installed machine/sync/hai-os.stignore",
                       "hai-aw-sync: enabled — ActivityWatch shared between boxes"]

    # Linked but not running (no aw-sync on this box): asked once, not every sync.
    no_real_units.clear()
    assert git_sync.restart_stale(composition) == []
    assert no_real_units == []


def test_a_running_composition_gets_the_machine_senses_unit_once(
        composition, no_real_units, monkeypatch, tmp_path):
    """The other box starts reading its vitals on the pull that brings the unit."""
    unit = composition / "machine/boot/units/hai-senses-machine.service"
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text("[Unit]\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "hai.target" else None)

    assert git_sync.restart_stale(composition) == [
        "hai-senses-machine: enabled — the box's vitals reach the senses"]
    assert ("enable", "--now", "hai-senses-machine.service") in no_real_units
    assert (tmp_path / "xdg/systemd/user/hai-senses-machine.service").resolve() == unit

    no_real_units.clear()
    assert git_sync.restart_stale(composition) == []
    assert no_real_units == []


def test_a_box_not_running_the_composition_gets_no_aw_sync(composition, no_real_units):
    (composition / ".stignore").write_text("old\n")
    git_sync.restart_stale(composition)
    assert no_real_units == []
    assert (composition / ".stignore").read_text() == "old\n"


def test_a_merge_refused_over_a_peers_edit_is_transient_not_a_conflict(pair, monkeypatch):
    """Diverged, and the incoming commit touches a tracked file a peer session
    has edited: git refuses the merge, the edit clears on its own, so the
    report must map to a graced key and never to the critical conflict one."""
    _, clone = pair
    push_from_other(pair, "file.txt", "theirs\n", "theirs")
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
    """A change to window/pages.py left hai-window on its old code: the list named
    four of the nine modules hai_window.py imports, so neither the cockpit's
    refresh nor git_sync saw the unit as stale."""
    import ast

    window = git_sync.ROOT / "hai-surface" / "window"
    if not (window / "hai_window.py").exists():
        pytest.skip("no hai-surface checkout")
    local = {p.stem for p in window.glob("*.py")}
    loaded, todo = set(), ["hai_window"]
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
    assert {"hai_window", "pages", "shared"} <= loaded
    listed = {prefix for repo, prefix in git_sync.RUNS["hai-window"] if repo == "hai-surface"}
    assert {f"window/{m}.py" for m in loaded} - listed == set()


def test_a_guest_chatting_defers_the_restart_of_hai_context(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "guest_chatting", lambda: True)
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert "hai-context.service" not in restarted(no_real_units)
    assert "hai-context: hai-context changed, restart deferred — a guest is chatting" in reports


def test_an_owner_model_call_in_flight_defers_the_restart_of_hai_context(
        composition, no_real_units, monkeypatch):
    # 2026-11-14: a sync restart answered a research run's model call with a 500, 14 min in.
    monkeypatch.setattr(git_sync, "model_in_flight", lambda: True)
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert "hai-context.service" not in restarted(no_real_units)
    assert "hai-context: hai-context changed, restart deferred — a model call is in flight" in reports


def test_a_live_research_run_defers_the_units_it_runs_through(composition, no_real_units,
                                                              monkeypatch):
    monkeypatch.setattr(git_sync, "ledger_running", lambda lane: lane == "research")
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert "hai-context.service" not in restarted(no_real_units)
    assert "hai-context: hai-context changed, restart deferred — a research run is live" in reports
    assert ("ledger_running", "a research run is live", "research") in git_sync.UNIT_HOLDERS["hai-surface"]


def test_a_running_bridge_install_holds_the_surface_restart(tmp_path, monkeypatch):
    # The messages addon's bridge login runs in hai-surface; a restart would cut the owner's QR scan off.
    # The row is the shape hai-surface's runs.start writes into the addon's ledger.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    ledger = tmp_path / "hai" / git_sync.LEDGERS["bridge"]
    ledger.parent.mkdir(parents=True)
    argv = Path(f"/proc/{os.getpid()}/cmdline").read_bytes().decode().split("\0")[:-1]
    ledger.write_text(json.dumps({"id": "r1", "status": "running", "pid": os.getpid(), "argv": argv}) + "\n")

    assert git_sync.LEDGERS["bridge"] == "bridges/runs.jsonl"
    assert REAL_LEDGER_RUNNING("bridge")
    assert ("ledger_running", "a bridge install is running", "bridge") in git_sync.UNIT_HOLDERS["hai-surface"]


def test_every_unit_git_sync_restarts_has_a_holders_entry():
    # A new unit needs a decision on what in it a restart would cut off, even "nothing".
    assert git_sync.RUNS
    assert set(git_sync.UNIT_HOLDERS) == set(git_sync.RUNS)
    for probes in git_sync.UNIT_HOLDERS.values():
        assert all(callable(getattr(git_sync, probe)) for probe, *_ in probes)


def test_every_ledger_lane_with_a_pid_is_read_and_held_on():
    # The lanes are restated from hai-surface's runs.SOURCES; a new lane needs a decision here.
    spec = importlib.util.spec_from_file_location(
        "surface_runs", git_sync.ROOT / "hai-surface" / "src" / "hai_surface" / "runs.py")
    runs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runs)
    state = Path.home() / ".local" / "state" / "hai"
    assert git_sync.LEDGERS
    # `coder` is one row per finished agent step: no pid, nothing in flight to see.
    assert {lane: state / rel for lane, rel in git_sync.LEDGERS.items()} == {
        **{lane: path for lane, path in runs.SOURCES.items() if lane != "coder"},
        "talk": runs.TALK_TURNS,
        # The messages addon's lane: it adds itself to SOURCES when hai-surface loads it.
        "bridge": state / "bridges" / "runs.jsonl"}
    held = {args[0] for probes in git_sync.UNIT_HOLDERS.values()
            for probe, _, *args in probes if probe == "ledger_running"}
    assert held | {"talk"} == set(git_sync.LEDGERS)  # `talk_turn_running` reads the talk lane


def test_a_deferral_names_every_holder(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "model_in_flight", lambda: True)
    monkeypatch.setattr(git_sync, "guest_chatting", lambda: True)
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert ("hai-context: hai-context changed, restart deferred — a model call is in flight;"
            " a guest is chatting") in reports


def test_a_running_model_bench_holds_the_gateway_and_hai_context(composition, no_real_units,
                                                                 monkeypatch):
    monkeypatch.setattr(git_sync, "bench_running", lambda: True)
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == []
    assert ("hai-context: hai-context changed, restart deferred — a model bench is running"
            in reports)
    assert any(r.startswith("hai-gateway:") and r.endswith("a model bench is running")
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
    monkeypatch.setattr(git_sync, "ledger_running", lambda lane: lane == "research")
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition, force=True)

    assert "hai-context.service" in restarted(no_real_units)
    assert ("hai-context: restarted — hai-context changed since it started;"
            " cut off: a research run is live") in reports


def test_a_deferral_is_heard_only_after_the_grace():
    assert git_sync.notice_reason("hai-context: x changed, restart deferred — a guest is chatting") == "held"
    assert "held" in git_sync.TRANSIENT
    assert git_sync.GRACE_S == 3600.0


REAL_LEDGER_RUNNING = git_sync.ledger_running


@pytest.mark.parametrize("lane", sorted(git_sync.LEDGERS))
def test_ledger_running_needs_a_running_row_whose_pid_still_runs_its_argv(tmp_path, monkeypatch,
                                                                           lane):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    log = tmp_path / "hai" / git_sync.LEDGERS[lane]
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
    monkeypatch.setattr(git_sync, "ledger_running", lambda lane: lane == "talk")
    monkeypatch.setattr(git_sync, "approval_pending", REAL_APPROVAL_PENDING)
    for unit in ("hai-surface", "hai-gateway", "hai-context"):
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
    folder = tmp_path / "hai" / "brief"
    folder.mkdir(parents=True)
    assert git_sync.brief_writing() is False  # no lock file yet
    (folder / ".dawn.generating").touch()  # left by an earlier writer: holds nothing
    assert git_sync.brief_writing() is False
    with open(folder / ".conduct.generating", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert git_sync.brief_writing() is True
    assert git_sync.brief_writing() is False
    assert ("brief_writing", "a Morning page text is being written") in git_sync.UNIT_HOLDERS["hai-surface"]


def test_a_managed_agent_tick_defers_the_engine(composition, no_real_units, monkeypatch):
    monkeypatch.setattr(git_sync, "agent_ticking", lambda: True)
    assert ("agent_ticking", "a managed agent is running") in git_sync.UNIT_HOLDERS["hai-gateway"]
    assert git_sync.holders("hai-gateway") == ["a managed agent is running"]
    assert git_sync.holders("hai-context") == []


def test_an_at_jarvis_turn_defers_the_units_it_runs_through(composition, no_real_units,
                                                           monkeypatch):
    # 2026-11-12: restarts of hai-surface and hai-gateway cut off @jarvis turns mid-answer.
    monkeypatch.setattr(git_sync, "jarvis_turn_running", lambda: True)
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition)

    assert restarted(no_real_units) == []
    assert reports == [
        "hai-gateway: hai-context changed, restart deferred — an @jarvis turn is running",
        "hai-context: hai-context changed, restart deferred — an @jarvis turn is running"]


def test_a_sync_asked_from_a_chat_leaves_the_units_it_runs_through(composition, no_real_units):
    # 2026-11-14: the engine's git_sync tool runs in hai-gateway; restarting it cuts its own reply.
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition, from_chat=True)

    assert restarted(no_real_units) == []
    assert reports == [
        "hai-gateway: hai-context changed, restart left to the next tick — the chat that asked for this sync runs on it",
        "hai-context: hai-context changed, restart left to the next tick — the chat that asked for this sync runs on it"]
    assert all(git_sync.notice_reason(r) is None for r in reports)


REAL_JARVIS_TURN_RUNNING = git_sync.jarvis_turn_running


def test_jarvis_turn_running_reads_only_recent_unfinished_hits(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert REAL_JARVIS_TURN_RUNNING() is False  # no store yet
    (tmp_path / "hai" / "jarvis").mkdir(parents=True)
    db = sqlite3.connect(tmp_path / "hai" / "jarvis" / "hits.db")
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
    monkeypatch.setenv("HAI_TOKEN_DIR", str(tmp_path / "tokens"))
    monkeypatch.setenv("HAI_CONTEXT_DB", str(tmp_path / "transcripts.sqlite3"))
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


def test_guest_chatting_is_false_with_hai_context_down_and_no_database(door, monkeypatch):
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
            out = "".join(f"{u} loaded failed failed HAI\n" for u in failed_at)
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
    calls = _failed_units(monkeypatch, {"hai-surface.service": 1000, "hai-context.service": 0})
    assert git_sync.main(["--root", str(clone)]) == 0
    os.utime(git_sync.root_link(), (500, 500), follow_symlinks=False)
    calls.clear()
    assert git_sync.heal_link_failures() == [
        "hai-context.service: failed before the root link existed; started again"]
    assert ("daemon-reload",) in calls
    assert ("reset-failed", "hai-context.service") in calls
    assert ("start", "--no-block", "hai-context.service") in calls
    assert not any("hai-surface.service" in c and c[0] in ("start", "reset-failed") for c in calls)


def test_no_link_or_no_early_failure_starts_nothing(monkeypatch, pair):
    calls = _failed_units(monkeypatch, {"hai-surface.service": 10**10})
    assert git_sync.heal_link_failures() == []  # no link yet: nothing to tell failures apart by
    git_sync.ensure_root_link(pair[1])
    assert git_sync.heal_link_failures() == []
    assert not any(c[0] in ("daemon-reload", "start", "reset-failed") for c in calls)


def _link_step(home: Path, unit_file: Path) -> list[str]:
    """The git-sync unit's `ExecStartPre` as systemd would run it, for a unit file at `unit_file`."""
    text = (Path(__file__).resolve().parents[2] / "machine/boot/units/hai-git-sync.service").read_text()
    line = next(l for l in text.splitlines() if l.startswith("ExecStartPre=-/bin/sh -c "))
    script = line.removeprefix("ExecStartPre=-/bin/sh -c ")[1:-1]
    subst = {"h": str(home), "E": str(home / ".config"), "n": "hai-git-sync.service", "%": "%"}
    script = re.sub(r"%(.)", lambda m: subst[m.group(1)], script).replace("$$", "$")
    units = home / ".config" / "systemd" / "user"
    units.mkdir(parents=True, exist_ok=True)
    (units / "hai-git-sync.service").unlink(missing_ok=True)
    if unit_file.is_relative_to(home / ".config"):
        unit_file.write_text("copied\n")
    else:
        (units / "hai-git-sync.service").symlink_to(unit_file)
    done = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True, timeout=10)
    assert done.returncode == 0, done.stderr
    return sorted(p.name for p in (home / ".local" / "share" / "hai").iterdir())


def test_the_unit_makes_the_link_once_and_repairs_a_directory(tmp_path):
    """The unit's own link maker: it makes a missing link, leaves a right one alone (its
    time is what the heal step reads), moves a directory a unit wrote there aside, and
    never points the link at a copied unit file."""
    home, checkout = tmp_path / "home", tmp_path / "hai-os"
    (checkout / "machine" / "sync").mkdir(parents=True)
    unit = checkout / "machine" / "boot" / "units" / "hai-git-sync.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("")
    link = home / ".local" / "share" / "hai" / "root"
    assert _link_step(home, unit) == ["root"]
    assert os.readlink(link) == str(checkout)
    os.utime(link, (500, 500), follow_symlinks=False)
    _link_step(home, unit)
    assert link.lstat().st_mtime == 500, "a right link is remade, so every failure reads as older"
    link.unlink()
    (link / "hai-surface").mkdir(parents=True)
    names = _link_step(home, unit)
    assert os.readlink(link) == str(checkout)
    assert [n for n in names if n.startswith("root.stale.")], names
    link.unlink()
    assert _link_step(home, home / ".config" / "systemd" / "user" / "hai-git-sync.service") == [
        n for n in names if n != "root"]
    assert not link.exists() and not link.is_symlink()


def test_a_directory_where_the_link_belongs_is_moved_aside(tmp_path, pair):
    link = git_sync.root_link()
    (link / "hai-surface" / "cockpit").mkdir(parents=True)
    assert git_sync.ensure_root_link(pair[1])
    assert link.resolve() == pair[1].resolve()
    assert any(p.name.startswith("root.stale.") for p in link.parent.iterdir())


def test_a_oneshot_that_failed_before_the_link_is_left_to_its_timer(monkeypatch, pair):
    calls = _failed_units(monkeypatch, {"hai-scheduler.service": 0})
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
            if "mkdir" in line and ".local/share/hai/root/" in line:
                assert "test -L %h/.local/share/hai/root &&" in line, f"{unit.name}: {line}"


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
    change(composition, "machine/boot/units/hai-context.service")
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
    so only the files `addons.py inputs` names can tell hai-surface it never imported the handlers."""
    head = composition / "hai-addon/.git/HEAD"
    head.parent.mkdir(parents=True)
    head.write_text("ref\n")
    script = composition / "machine/addons/addons.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("import json, sys\n"
                      f"print(json.dumps({{'cloned': [], 'applied': False, 'errors': []}} if sys.argv[1:] == ['sync'] "
                      f"else {{'hai-surface': [{str(head)!r}, {str(composition / 'absent')!r}]}}))\n")
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "hai-surface" else None)
    os.utime(head, (STARTED - 60, STARTED - 60))
    assert git_sync.restart_stale(composition) == []
    os.utime(head, (STARTED + 60, STARTED + 60))
    reports = git_sync.restart_stale(composition)
    assert restarted(no_real_units) == ["hai-surface.service"]
    assert reports == ["hai-surface: restarted — addons changed since it started"]


def test_a_settings_file_edited_after_a_unit_started_restarts_it(composition, no_real_units, monkeypatch, tmp_path):
    """systemd reads EnvironmentFile= only at start: a line added to surface.env afterwards is not
    in effect, so the restart button must light for it as for a code change."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    env = tmp_path / "home/.config/hai/surface.env"
    env.parent.mkdir(parents=True)
    env.write_text("HAI_TERMINAL_SHELL=1\n")
    unit = composition / "machine/boot/units/hai-surface.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\nEnvironmentFile=-%h/.config/hai/absent.env\nEnvironmentFile=-%h/.config/hai/surface.env\n")
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "hai-surface" else None)
    os.utime(env, (STARTED - 60, STARTED - 60))
    assert git_sync.restart_stale(composition) == []
    os.utime(env, (STARTED + 60, STARTED + 60))
    assert git_sync.restart_stale(composition, dry_run=True) == [
        "hai-surface: would restart — surface.env changed since it started"]
    assert git_sync.restart_stale(composition) == ["hai-surface: restarted — surface.env changed since it started"]
    assert restarted(no_real_units) == ["hai-surface.service"]


def test_an_addon_checkout_on_its_pin_is_routine_and_any_other_detached_head_a_notice(pair):
    _, clone = pair
    run(clone, "checkout", "--quiet", "--detach")
    assert git_sync.notice_reason(git_sync.sync(clone)) == "detached"
    (clone / "hai-addon.toml").write_text('id = "x"\n')
    line = git_sync.sync(clone)
    assert line == "clone: at its addons catalogue pin" and git_sync.notice_reason(line) is None


def test_addon_news_is_one_notice_each_and_never_a_condition(composition, no_real_units, monkeypatch):
    script = composition / "machine/addons/addons.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("import json, sys\n"
                      "print(json.dumps({'news': ['Gone is now an addon.'], 'cloned': [], 'applied': False, 'errors': []}"
                      " if sys.argv[1:] == ['sync'] else {}))\n")
    # addons_stale runs only on a box whose hai.target is up.
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "hai.target" else None)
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
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "hai.target" else None)
    return composition, ok, bad


def test_an_addons_sync_script_runs_with_the_root_and_its_lines_are_reported(sync_scripts):
    root, ok, bad = sync_scripts
    reports = git_sync.addon_sync(root)
    assert reports[0] == f"stand-in: ran with --root {root}"
    assert f"addon sync bad.py: exit 3 (boom)" in reports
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
    target.write_text("HAI OS\n")
    os.utime(target, (time.time() - 60,) * 2)
    os.utime(root / "machine/alignment/compose.py", (time.time() - 120,) * 2)

    assert git_sync.personas_stale(root, dry_run=True) == []
    assert git_sync.personas_stale(root) == ["personas: recomposed from machine/alignment"]
    assert target.read_text() == f"{NAME}\n"
    assert git_sync.personas_stale(root) == [], "nothing changed since: no second compose"


# --- the move from Forgejo to GitHub (docs/plans/2026-12-01-github-cutover.md) ---

def _flag(value: bool) -> str:
    return f"cutover = {'true' if value else 'false'}\n"


def _seed(path: Path, files: dict[str, str]) -> None:
    path.mkdir(parents=True)
    run(path, "init", "--quiet", "--initial-branch=main")
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text)
    run(path, "add", "-A")
    run(path, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "--quiet", "-m", "seed")


@pytest.fixture
def cut(tmp_path, monkeypatch):
    """A box on the old history (remote `forgejo`) and a stand-in GitHub whose copies carry
    an unrelated history, as the filter-repo output does: hai-os (`pronis.git`) and, with
    `sidecar=True`, hai-surface (`surface.git`) checked out beside it."""
    gh = tmp_path / "gh"
    gh.mkdir()
    monkeypatch.setattr(git_sync.companions, "PUBLIC_BASE", f"file://{gh}")

    def pair(name: str, public: str, at: Path, extra_old: dict, extra_new: dict) -> Path:
        old, new = tmp_path / f"{name}-old", tmp_path / f"{name}-new"
        _seed(old, {"file.txt": "old\n", "notes.txt": "n\n", **extra_old})
        run(tmp_path, "clone", "--bare", "--quiet", str(old), str(tmp_path / f"{name}-forgejo.git"))
        _seed(new, {"file.txt": "new\n", "notes.txt": "n\n", **extra_new})
        run(tmp_path, "clone", "--bare", "--quiet", str(new), str(gh / f"{public}.git"))
        run(tmp_path, "clone", "--quiet", "--origin", "forgejo", str(tmp_path / f"{name}-forgejo.git"), str(at))
        run(at, "config", "user.email", "t@example.invalid")
        run(at, "config", "user.name", "Test")
        return at

    def build(local: bool = False, github: bool = True, sidecar: bool = False) -> Path:
        flag = "machine/sync/remotes.toml"
        root = pair("hai-os", "pronis", tmp_path / "hai-os", {flag: _flag(local)}, {flag: _flag(github)})
        if sidecar:
            pair("hai-surface", "surface", root / "hai-surface", {}, {})
        return root

    build.gh_head = lambda public="pronis": run(gh / f"{public}.git", "rev-parse", "main")
    build.forgejo = lambda name="hai-os": tmp_path / f"{name}-forgejo.git"
    return build


def bundles() -> list[Path]:
    return sorted((git_sync.state_dir() / "before-github").glob("*.bundle"))


def test_the_box_moves_onto_the_github_history_and_keeps_an_unrelated_edit(cut):
    root = cut()
    (root / "notes.txt").write_text("my edit\n")
    (report,) = git_sync.move_all(root)
    assert "moved to GitHub" in report and git_sync.notice_reason(report) is None
    assert run(root, "remote") == "origin"
    assert run(root, "remote", "get-url", "origin") == f"{git_sync.companions.PUBLIC_BASE}/pronis.git"
    assert run(root, "rev-parse", "HEAD") == cut.gh_head()
    assert (root / "file.txt").read_text() == "new\n"
    assert (root / "notes.txt").read_text() == "my edit\n"
    assert run(root, "rev-parse", "origin/main") == cut.gh_head()
    assert "level at" in git_sync.sync(root, root=root)  # the steady state afterwards syncs `origin`


def test_the_backup_holds_the_old_history_and_the_uncommitted_and_untracked_files(cut, tmp_path):
    root = cut()
    old = run(root, "rev-parse", "HEAD")
    (root / "notes.txt").write_text("my edit\n")
    (root / "scratch.txt").write_text("untracked\n")
    git_sync.move_all(root)
    (bundle,) = bundles()
    restored = tmp_path / "restored"
    run(tmp_path, "clone", "--quiet", "--mirror", str(bundle), str(restored))
    assert run(restored, "rev-parse", "refs/hai/before-github/head") == old
    snap = "refs/hai/before-github/worktree"
    assert run(restored, "show", f"{snap}:notes.txt") == "my edit"
    assert run(restored, "show", f"{snap}:scratch.txt") == "untracked"
    assert (root / "scratch.txt").read_text() == "untracked\n"
    assert run(root, "status", "--porcelain", "--", "file.txt") == ""  # the real index was never touched


def test_a_timer_pass_never_moves_and_says_the_move_is_ready(cut, monkeypatch):
    root = cut()
    sent = []
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, *a, **k: sent.append(key))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **k: None)
    assert "level at" in git_sync.sync(root, root=root)
    git_sync.main(["--root", str(root)])
    assert run(root, "remote") == "forgejo"
    assert run(root, "rev-parse", "HEAD") != cut.gh_head()
    assert "git_sync:hai-os:move-due" in sent
    assert bundles() == []


def test_a_commit_that_never_reached_forgejo_is_carried_over(cut):
    root = cut()
    old = run(root, "rev-parse", "HEAD")
    (root / "mine.txt").write_text("mine\n")
    run(root, "add", "mine.txt")
    run(root, "commit", "--quiet", "-m", "mine")
    (report,) = git_sync.move_all(root)
    assert "carried over 1 local commit" in report and git_sync.notice_reason(report) is None
    assert run(root, "log", "--format=%s", "-1") == "mine"
    assert run(root, "rev-parse", "HEAD~1") == cut.gh_head()
    assert (root / "mine.txt").read_text() == "mine\n"
    assert run(root, "rev-parse", "before-github/main~1") == old  # the old line stays reachable
    assert "mine" not in run(cut.forgejo(), "log", "--format=%s", "main")  # Forgejo is never pushed to


def test_a_commit_github_already_has_is_dropped_and_the_next_one_still_carried(cut):
    root = cut()
    commit(root, "new\n", "same as github")  # file.txt as the GitHub history has it
    (root / "mine.txt").write_text("mine\n")
    run(root, "add", "mine.txt")
    run(root, "commit", "--quiet", "-m", "mine")
    (report,) = git_sync.move_all(root)
    assert "carried over 2 local commit" in report and git_sync.notice_reason(report) is None
    assert run(root, "log", "--format=%s", "-1") == "mine"
    assert run(root, "rev-parse", "HEAD~1") == cut.gh_head()


def test_a_commit_that_cannot_be_carried_cleanly_stays_on_its_own_branch(cut):
    root = cut()
    commit(root, "mine\n", "mine")  # edits file.txt, which the GitHub history changed too
    mine = run(root, "rev-parse", "HEAD")
    (report,) = git_sync.move_all(root)
    assert "local commits kept on branch before-github/main" in report
    assert git_sync.notice_reason(report) == "move-blocked"
    assert run(root, "rev-parse", "HEAD") == cut.gh_head()
    assert run(root, "rev-parse", "before-github/main") == mine
    assert run(root, "status", "--porcelain", "--untracked-files=no") == ""
    assert run(root, "remote") == "origin"


def test_local_changes_in_a_file_that_differs_stop_the_move_and_leave_the_box_as_it_was(cut):
    root = cut()
    (root / "file.txt").write_text("my edit\n")
    head = run(root, "rev-parse", "HEAD")
    (report,) = git_sync.move_all(root)
    assert "local changes block the move" in report and git_sync.notice_reason(report) == "move-blocked"
    assert run(root, "remote") == "forgejo"
    assert run(root, "remote", "get-url", "forgejo") == str(cut.forgejo())
    assert run(root, "rev-parse", "HEAD") == head
    assert (root / "file.txt").read_text() == "my edit\n"
    assert len(bundles()) == 1


def test_the_move_needs_no_forgejo(cut):
    root = cut()
    import shutil
    shutil.rmtree(cut.forgejo())
    (report,) = git_sync.move_all(root)
    assert "moved to GitHub" in report
    assert run(root, "rev-parse", "HEAD") == cut.gh_head()


def test_an_origin_that_is_only_a_second_name_for_forgejo_does_not_stop_the_move(cut):
    root = cut(sidecar=True)
    side = root / "hai-surface"
    run(side, "remote", "add", "origin", run(side, "remote", "get-url", "forgejo"))
    reports = git_sync.move_all(root)
    assert [r.split(":")[0] for r in reports] == ["hai-os", "hai-surface"]
    assert run(side, "remote") == "origin"
    assert run(side, "rev-parse", "HEAD") == cut.gh_head("surface")


def test_an_origin_elsewhere_is_left_alone(cut, tmp_path):
    root = cut(sidecar=True)
    side = root / "hai-surface"
    run(side, "remote", "add", "origin", str(tmp_path / "someone-else.git"))
    assert git_sync.move_to_github(side, root, due=True) is None
    assert sorted(run(side, "remote").split()) == ["forgejo", "origin"]


def test_hai_os_moves_first_and_the_sidecar_then_syncs_with_github(cut):
    root = cut(sidecar=True)
    reports = git_sync.move_all(root)
    assert [r.split(":")[0] for r in reports] == ["hai-os", "hai-surface"]
    side = root / "hai-surface"
    assert run(side, "rev-parse", "HEAD") == cut.gh_head("surface")
    assert git_sync.remote_of(side, root) == "origin"
    assert "level at" in git_sync.sync(side, root=root)


def test_after_the_move_a_plain_push_and_status_know_the_github_branch(cut):
    """The owner's box came out of the move with no upstream on main: `git push` refused, `git status` said nothing."""
    root = cut()
    run(root, "branch", "--unset-upstream")
    git_sync.move_all(root)
    assert run(root, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/main"


def test_a_sync_gives_a_branch_without_an_upstream_its_remote_one(cut):
    """Boxes moved before the move set it heal on their next pass."""
    root = cut()
    git_sync.move_all(root)
    run(root, "branch", "--unset-upstream")
    git_sync.sync(root, root=root)
    assert run(root, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/main"


def test_the_move_says_each_checkout_as_it_starts_it(cut):
    """A person pressed Run setup and the terminal sat on one line for minutes while the box moved."""
    root = cut(sidecar=True)
    said: list[str] = []
    git_sync.move_all(root, say=said.append)
    assert len(said) == 2
    assert said[0].startswith("   hai-os (1/2):") and said[1].startswith("   hai-surface (2/2):")


def test_a_move_waits_for_a_running_sync_instead_of_skipping(cut, capsys):
    """install.sh goes on as if moved once the move returns, so a skipped move left the box on Forgejo."""
    import threading
    root = cut()
    first = open(root / ".git" / git_sync.LOCK, "w")
    fcntl.flock(first, fcntl.LOCK_EX)  # a timer pass in flight
    move = threading.Thread(target=git_sync.main, args=(["--move", "--root", str(root)],))
    move.start()
    move.join(timeout=0.5)
    assert move.is_alive() and run(root, "remote") == "forgejo"
    first.close()
    move.join(timeout=60)
    assert run(root, "remote") == "origin"
    assert "waiting for it to finish" in capsys.readouterr().out


def test_the_engine_on_evolve_moves_onto_the_github_main_and_works_on_main(cut, tmp_path):
    """The engine's box works on `evolve` while `main` copies the OpenJarvis upstream; its GitHub
    copy has only `main` (the rewritten `evolve`), which a fresh install clones as `main`."""
    root = cut()
    old = tmp_path / "engine-old"
    _seed(old, {"file.txt": "upstream\n"})
    upstream = run(old, "rev-parse", "HEAD")
    run(old, "checkout", "--quiet", "-b", "evolve")
    commit(old, "fork\n", "fork")
    run(tmp_path, "clone", "--bare", "--quiet", str(old), str(tmp_path / "engine-forgejo.git"))
    _seed(tmp_path / "engine-new", {"file.txt": "rewritten fork\n"})
    run(tmp_path, "clone", "--bare", "--quiet", str(tmp_path / "engine-new"), str(tmp_path / "gh/engine.git"))
    side = root / "EvolveJarvis"
    run(tmp_path, "clone", "--quiet", "--origin", "forgejo", "--branch", "evolve",
        str(tmp_path / "engine-forgejo.git"), str(side))
    run(side, "branch", "main", upstream)
    reports = git_sync.move_all(root)
    assert any(r.startswith("EvolveJarvis: moved to GitHub") for r in reports), reports
    assert run(side, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert run(side, "rev-parse", "HEAD") == cut.gh_head("engine")
    assert run(side, "rev-parse", "before-github/main") == upstream  # the upstream copy is kept, renamed
    assert run(side, "rev-parse", "--abbrev-ref", "main@{upstream}") == "origin/main"
    assert "level at" in git_sync.sync(side, root=root)


def test_a_checkout_at_an_addon_pin_only_changes_remote(cut):
    root = cut(sidecar=True)
    side = root / "hai-surface"
    run(side, "checkout", "--quiet", "--detach")
    pinned = run(side, "rev-parse", "HEAD")
    reports = git_sync.move_all(root)
    assert any(r.startswith("hai-surface: moved to GitHub at its pin") for r in reports)
    assert run(side, "rev-parse", "HEAD") == pinned
    assert run(side, "remote", "get-url", "origin").endswith("/surface.git")


def test_a_pinned_checkout_github_will_not_serve_stays_on_forgejo(cut, tmp_path):
    # A private addon and git without a GitHub login: renamed anyway, it pointed at a remote it
    # could never fetch its next pin from, and the checkout failed on the missing commit.
    root = cut(sidecar=True)
    side = root / "hai-surface"
    run(side, "checkout", "--quiet", "--detach")
    shutil.rmtree(tmp_path / "gh" / "surface.git")
    reports = git_sync.move_all(root)
    (line,) = [r for r in reports if r.startswith("hai-surface")]
    assert "the move to GitHub waits" in line and "fetch failed" in line
    assert run(side, "remote") == "forgejo"


def test_no_move_onto_a_github_copy_that_predates_the_cutover(cut):
    root = cut(local=True, github=False)
    assert git_sync.move_all(root) == ["the GitHub copy does not say the move is due yet; nothing moved"]
    assert run(root, "remote") == "forgejo"
    assert run(root, "rev-parse", "HEAD") != cut.gh_head()
    assert bundles() == []


def test_while_dormant_a_github_only_checkout_is_still_left_alone(cut):
    root = cut(local=False)
    run(root, "remote", "rename", "forgejo", "origin")
    assert "no forgejo remote" in git_sync.sync(root, root=root)
    assert git_sync.remote_of(root, root) is None


def test_the_shipped_switch_exists_and_the_sync_is_daily():
    import tomllib
    flag = tomllib.loads((git_sync.ROOT / "machine/sync/remotes.toml").read_text())["cutover"]
    assert isinstance(flag, bool)
    units = git_sync.ROOT / "machine/boot/units"
    timer = (units / "hai-git-sync.timer").read_text()
    assert re.search(r"^OnCalendar=daily$", timer, re.M) and re.search(r"^Persistent=true$", timer, re.M)
    for unit in ("hai-git-sync.timer", "hai-git-sync.service"):
        description = re.search(r"^Description=(.*)$", (units / unit).read_text(), re.M).group(1)
        assert "forgejo" not in description.lower() and "fifteen" not in description.lower()


def test_config_private_locks_an_open_config_folder(tmp_path: Path) -> None:
    """A folder left group-readable by the default umask is locked to its owner."""
    folder = tmp_path / "hai"
    folder.mkdir(mode=0o775)
    folder.chmod(0o775)
    assert git_sync.config_private(dry_run=True, folder=folder)
    assert folder.stat().st_mode & 0o777 == 0o775  # a dry run changes nothing
    assert git_sync.config_private(folder=folder) == [f"config: {folder} locked to its owner (was 775)"]
    assert folder.stat().st_mode & 0o777 == 0o700
    assert git_sync.config_private(folder=folder) == []  # once is enough
    assert git_sync.config_private(folder=tmp_path / "absent") == []
