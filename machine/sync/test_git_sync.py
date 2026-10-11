"""git_sync against real git repositories, not a fake.

Every assertion here is about what an unattended process must *refuse* to do.
A sync that only ever fast-forwards a clean checkout is easy; the value is in
the cases where it stops — a dirty worktree, a divergence, an operation in
progress — because those are the ones that lose work when they go wrong.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

import git_sync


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


def test_a_dirty_worktree_is_never_fast_forwarded_over(pair):
    """The case that would destroy work: uncommitted edits here, new commits
    there. The edit must survive and the sync must decline."""
    server, clone = pair
    other = clone.parent / "other"
    run(clone.parent, "clone", "--quiet", str(server), str(other))
    run(other, "config", "user.email", "t@example.invalid")
    run(other, "config", "user.name", "Test")
    commit(other, "theirs\n", "theirs")
    run(other, "push", "--quiet", "origin", "main")

    (clone / "file.txt").write_text("mine, not committed\n")
    report = git_sync.sync(clone)
    assert "skipped" in report and "worktree has changes" in report
    assert (clone / "file.txt").read_text() == "mine, not committed\n"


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


def test_divergence_is_handed_back_not_merged(pair):
    """Both sides committed. Anything automatic here — a merge, a rebase, a
    force — is a decision an unattended process must not make."""
    server, clone = pair
    other = clone.parent / "other"
    run(clone.parent, "clone", "--quiet", str(server), str(other))
    run(other, "config", "user.email", "t@example.invalid")
    run(other, "config", "user.name", "Test")
    commit(other, "theirs\n", "theirs")
    run(other, "push", "--quiet", "origin", "main")
    commit(clone, "mine\n", "mine")

    before = run(clone, "rev-parse", "HEAD")
    report = git_sync.sync(clone)
    assert "diverged" in report and "needs a person" in report
    assert run(clone, "rev-parse", "HEAD") == before
    assert run(server, "rev-parse", "main") != before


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
    """Routine lines (level, fast-forwarded, pushed, no remote, a dry-run
    'would ...') never match; the rest name the stuck conditions T12 named:
    dirty, busy (rebase/merge/cherry-pick/index lock), diverged, a failed
    fetch or push, and a detached HEAD."""
    cases = {
        "x: 5 behind but the worktree has changes, skipped": "dirty",
        "x: 5 behind but a rebase is in progress, skipped": "busy",
        "x: 5 behind but a merge is in progress, skipped": "busy",
        "x: 5 behind but a cherry-pick is in progress, skipped": "busy",
        "x: 5 behind but another git process holds the index, skipped": "busy",
        "x: diverged, 1 here and 2 there — needs a person, skipped": "diverged",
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
    — the exact T12 shape: behind, and unable to fast-forward over the edit."""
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
    assert notified == [f"git_sync:{clone.name}:dirty"]
    # The still-active key is passed through to housekeeping so a later,
    # genuinely resolved tick is what prunes it — not this one.
    assert cleared == [{f"git_sync:{clone.name}:dirty"}]


def test_main_does_not_notify_for_a_routine_sync(pair, monkeypatch):
    _, clone = pair
    notified: list[str] = []
    monkeypatch.setattr(git_sync.notify, "notice", lambda key, *a, **kw: notified.append(key))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda active, **kw: None)

    assert git_sync.main(["--root", str(clone)]) == 0
    assert notified == []


def test_dry_run_never_calls_notify_even_when_dirty_and_behind(pair, monkeypatch):
    """sync() still reports 'worktree has changes' under --dry-run (the dirty
    check runs before the dry-run branch) — main() must not let that reach
    notify regardless, so checking on it by hand never fires a notice."""
    _, clone = pair
    _dirty_and_behind(pair, run, commit)

    calls: list[str] = []
    monkeypatch.setattr(git_sync.notify, "notice", lambda *a, **kw: calls.append("notice"))
    monkeypatch.setattr(git_sync.notify, "clear_resolved", lambda *a, **kw: calls.append("clear"))

    assert git_sync.main(["--root", str(clone), "--dry-run"]) == 0
    assert calls == []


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
def no_real_units(monkeypatch):
    """No test reads or restarts this box's own systemd units, or reads its sound streams."""
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(git_sync, "systemctl", lambda *args: calls.append(args)
                        or subprocess.CompletedProcess(args, 0, "", ""))
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    monkeypatch.setattr(git_sync, "unit_busy", lambda unit: False)
    monkeypatch.setattr(git_sync, "sink_inputs", lambda: [])
    return calls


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


def test_a_new_lock_syncs_dependencies_first_and_a_failed_sync_blocks_the_restart(
        composition, no_real_units, monkeypatch):
    synced: list[str] = []
    monkeypatch.setattr(git_sync, "_uv_sync",
                        lambda repo, extras: synced.append(repo.name) or False)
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


def test_dry_run_restarts_nothing(composition, no_real_units):
    change(composition / "hai-context", "src/code.py")

    reports = git_sync.restart_stale(composition, dry_run=True)

    assert no_real_units == []
    assert any("would restart" in r for r in reports)


def test_a_change_the_unit_already_started_on_restarts_nothing(composition, no_real_units):
    change(composition / "hai-context", "src/code.py")
    backdate(composition / "hai-context")

    assert git_sync.restart_stale(composition) == []


# ---- Messages: a bridge's pin or config shape, and Cinny's pin ------------

@pytest.fixture
def messages_box(composition, tmp_path, monkeypatch, no_real_units):
    """The composition plus a hai-texting sidecar and one enabled bridge, `signal`."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    arch = {"x86_64": "amd64", "aarch64": "arm64"}[os.uname().machine]
    repo = composition / "hai-texting"
    (repo / "src/hai_texting").mkdir(parents=True)
    run(repo, "init", "--quiet", "--initial-branch=main")
    run(repo, "config", "user.email", "t@example.invalid")
    run(repo, "config", "user.name", "Test")
    (repo / "src/hai_texting/bridges.toml").write_text(f'[signal]\n[signal.sha256]\n{arch} = "pinned1"\n')
    (repo / "src/hai_texting/bridge_run.py").write_text("one\n")
    run(repo, "add", "src")
    run(repo, "commit", "--quiet", "-m", "one")
    backdate(repo)
    d = tmp_path / "home/.local/share/hai-texting/bridges/signal"
    d.mkdir(parents=True)
    (d / ".registered.sha256").write_text("x\n")
    (d / ".binary.sha256").write_text("pinned1\n")
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit == "hai-bridge@signal" else None)
    calls: list[tuple] = []
    monkeypatch.setattr(git_sync, "texting", lambda root, *a: calls.append(a)
                        or subprocess.CompletedProcess(a, 0, "", ""))
    return composition, d, calls


def test_a_bridge_on_its_pinned_binary_is_left_alone(messages_box, no_real_units):
    root, _, calls = messages_box
    assert git_sync.restart_stale(root) == [] and calls == []


def test_a_moved_pin_re_enables_and_restarts_that_bridge(messages_box, no_real_units):
    root, d, calls = messages_box
    (d / ".binary.sha256").write_text("older\n")

    reports = git_sync.restart_stale(root)

    assert calls == [("bridges", "enable", "signal")]
    assert "hai-bridge@signal.service" in restarted(no_real_units)
    assert any("hai-bridge@signal: re-enabled" in r for r in reports)


def test_a_changed_bridge_run_re_enables_it(messages_box, no_real_units):
    root, _, calls = messages_box
    change(root / "hai-texting", "src/hai_texting/bridge_run.py")

    git_sync.restart_stale(root)

    assert calls == [("bridges", "enable", "signal")]


def test_a_failed_re_enable_is_reported_and_does_not_restart(messages_box, no_real_units, monkeypatch):
    root, d, _ = messages_box
    (d / ".binary.sha256").write_text("older\n")
    monkeypatch.setattr(git_sync, "texting", lambda root, *a: subprocess.CompletedProcess(a, 1, "", "boom"))

    reports = git_sync.restart_stale(root)

    assert restarted(no_real_units) == [] and any("re-enable failed (boom)" in r for r in reports)


def test_a_disabled_bridge_is_not_re_enabled(messages_box, no_real_units):
    root, d, calls = messages_box
    (d / ".registered.sha256").unlink()
    (d / ".binary.sha256").write_text("older\n")
    assert git_sync.restart_stale(root) == [] and calls == []


def test_a_running_cinny_asks_for_its_install_and_reports_a_new_one(messages_box, monkeypatch):
    root, _, calls = messages_box
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: STARTED if unit == "hai-cinny" else None)
    monkeypatch.setattr(git_sync, "texting", lambda root, *a: calls.append(a)
                        or subprocess.CompletedProcess(a, 0, "installed cinny 9 at x", ""))

    reports = git_sync.restart_stale(root)

    assert calls == [("install-cinny",)] and reports == ["hai-cinny: installed cinny 9 at x"]


def _tuwunel_box(messages_box, monkeypatch, rewrite):
    root, _, calls = messages_box
    toml = Path.home() / ".config/hai/tuwunel/tuwunel.toml"
    toml.parent.mkdir(parents=True)
    toml.write_text("old\n")
    change(root / "hai-texting", "src/hai_texting/matrix.py")
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit == "hai-tuwunel" else None)

    def fake(root, *a):
        calls.append(a)
        if rewrite:
            toml.write_text("new\n")
        return subprocess.CompletedProcess(a, 0, "", "")
    monkeypatch.setattr(git_sync, "texting", fake)
    return root, calls


def test_a_changed_matrix_py_re_renders_and_restarts_tuwunel(messages_box, no_real_units, monkeypatch):
    root, calls = _tuwunel_box(messages_box, monkeypatch, rewrite=True)

    reports = git_sync.restart_stale(root)

    assert calls == [("init",), ("backup-keys",)]
    assert "hai-tuwunel.service" in restarted(no_real_units)
    assert any("hai-tuwunel: config rewritten" in r for r in reports)


def test_an_identical_config_does_not_restart_tuwunel(messages_box, no_real_units, monkeypatch):
    root, calls = _tuwunel_box(messages_box, monkeypatch, rewrite=False)

    assert git_sync.restart_stale(root) == [] and calls == [("init",), ("backup-keys",)]
    assert restarted(no_real_units) == []


def test_a_stopped_tuwunel_is_left_alone(messages_box, no_real_units, monkeypatch):
    root, calls = _tuwunel_box(messages_box, monkeypatch, rewrite=True)
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)

    assert git_sync.restart_stale(root) == [] and calls == []


def test_dry_run_runs_nothing_for_tuwunel(messages_box, no_real_units, monkeypatch):
    root, calls = _tuwunel_box(messages_box, monkeypatch, rewrite=True)

    reports = git_sync.restart_stale(root, dry_run=True)

    assert calls == [] and restarted(no_real_units) == []
    assert any("hai-tuwunel: would" in r for r in reports)


def _backup_box(messages_box, monkeypatch, returncode, out, err=""):
    root, _, calls = messages_box
    monkeypatch.setattr(git_sync, "unit_started",
                        lambda unit: STARTED if unit == "hai-tuwunel" else None)
    monkeypatch.setattr(git_sync, "texting", lambda root, *a: calls.append(a)
                        or subprocess.CompletedProcess(a, returncode, out, err))
    return root, calls


def test_a_running_tuwunel_backs_up_keys_every_tick_and_reports_only_new_ones(
        messages_box, monkeypatch):
    root, calls = _backup_box(messages_box, monkeypatch, 0, "uploaded 7\nwhatsapp: 7\n")
    assert git_sync.restart_stale(root) == ["hai-tuwunel: uploaded 7 room keys to the server backup"]
    assert calls == [("backup-keys",)]

    monkeypatch.setattr(git_sync, "texting", lambda root, *a: subprocess.CompletedProcess(a, 0, "uploaded 0\n", ""))
    assert git_sync.restart_stale(root) == []


def test_a_failed_key_backup_is_reported(messages_box, monkeypatch):
    root, _ = _backup_box(messages_box, monkeypatch, 1, "", "boom")
    assert git_sync.restart_stale(root) == ["hai-tuwunel: key backup failed (boom)"]


def test_a_dry_run_or_stopped_tuwunel_backs_up_nothing(messages_box, monkeypatch):
    root, calls = _backup_box(messages_box, monkeypatch, 0, "uploaded 7\n")
    git_sync.restart_stale(root, dry_run=True)
    monkeypatch.setattr(git_sync, "unit_started", lambda unit: None)
    git_sync.restart_stale(root)
    assert calls == []


def test_hai_texting_venv_is_synced_once_per_lock_change(messages_box, monkeypatch):
    root, _, _ = messages_box
    repo = root / "hai-texting"
    (repo / ".venv").mkdir()
    (repo / "uv.lock").write_text("one\n")
    synced = []
    monkeypatch.setattr(git_sync, "_uv_sync", lambda repo, extras: synced.append(repo) or True)

    git_sync.restart_stale(root)
    git_sync.restart_stale(root)
    assert synced == [repo]

    (repo / "uv.lock").write_text("two\n")
    git_sync.restart_stale(root, dry_run=True)
    assert synced == [repo]
    git_sync.restart_stale(root)
    assert synced == [repo, repo]


def test_a_failed_hai_texting_sync_is_reported_and_retried(messages_box, monkeypatch):
    root, _, _ = messages_box
    repo = root / "hai-texting"
    (repo / ".venv").mkdir()
    (repo / "uv.lock").write_text("one\n")
    monkeypatch.setattr(git_sync, "_uv_sync", lambda repo, extras: False)

    assert "hai-texting: dependencies not synced (uv sync failed)" in git_sync.restart_stale(root)
    assert not (repo / git_sync.TEXTING_STAMP).exists()
