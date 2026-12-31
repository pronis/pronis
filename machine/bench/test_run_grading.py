"""The grader runs code a candidate wrote, so it runs it in `sandbox.py` with no
tokens, and its host-side git never executes what the candidate planted in `.git`."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import run as bench_run
from candidate import CandidateResult
from test_bench import _copy, _mini_repo, _solved

SECRET = "tok-SECRET-123"


@pytest.fixture
def home(tmp_path_factory, monkeypatch):
    real = tmp_path_factory.mktemp("realhome")
    monkeypatch.setenv("HOME", str(real))
    monkeypatch.setenv("PRONIS_TOKEN", SECRET)
    return real


def test_the_gate_sees_no_token_and_cannot_write_the_real_home(tmp_path, home):
    gate = f"#!/bin/sh\necho token=[$PRONIS_TOKEN]\necho gate-ran\necho x > {home}/pwned\necho x > ../outside\necho gate-ran\nexit 1\n"
    repo, start, golden = _mini_repo(tmp_path, gate=gate, golden_tests=False)
    copy = _copy(repo, start, tmp_path)
    out: list[str] = []
    assert bench_run.score(copy, golden, repo, gate_output=out)[0] is False
    assert "gate-ran" in out[-1], out
    assert SECRET not in out[-1] and "PRONIS_TOKEN" not in out[-1]
    assert not (home / "pwned").exists()
    assert not (tmp_path / "outside").exists()


@pytest.mark.parametrize("mounted", [False, True], ids=["reference", "after-an-agent"])
def test_the_gate_can_start_the_python_of_a_repo_linked_into_the_copy(tmp_path, home, mounted):
    real = home / "uv/python/bin/python3"
    real.parent.mkdir(parents=True)
    real.write_text("#!/bin/sh\necho engine-python-ran\n")
    real.chmod(0o755)
    gate = "#!/bin/sh\nexec engine/.venv/bin/python\n"
    repo, start, golden = _mini_repo(tmp_path, gate=gate, golden_tests=False)
    (repo / ".git/info/exclude").write_text("engine\n")
    subprocess.run(["git", "init", "-q", str(repo / "engine")], check=True)
    (repo / "engine/.venv/bin").mkdir(parents=True)
    (repo / "engine/.venv/bin/python").symlink_to(real)
    copy = _copy(repo, start, tmp_path)
    if mounted:  # The agent's sandbox mounts the engine there, and its empty mount point stays behind.
        (copy / "engine").mkdir()
    out: list[str] = []
    assert bench_run.score(copy, golden, repo, gate_output=out)[0] is True, out


def test_grading_changes_nothing_through_a_folder_the_candidate_turned_into_a_link(tmp_path):
    repo, start, _ = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    (repo / ".git/info/exclude").write_text("/a/b/\n")
    (repo / "a/b").mkdir(parents=True)
    (repo / "a/b/state").write_text("x")
    (repo / "a/kept").write_text("x")
    copy = _copy(repo, start, tmp_path)
    outside = tmp_path / "outside"
    (outside / "b").mkdir(parents=True)
    (copy / "a").symlink_to(outside)
    bench_run._link_ignored(repo, copy)
    assert (outside / "b").is_dir() and not (outside / "b").is_symlink()


def test_a_venv_on_the_systems_python_does_not_mount_the_whole_disk(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/python").symlink_to("/bin/python3")
    assert bench_run._interpreter_roots(str(tmp_path / "bin/python")) == [tmp_path]


def test_the_golden_tests_see_no_token(tmp_path, home):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    copy = _copy(repo, start, tmp_path)
    (copy / "calc.py").write_text(
        "import os\n\n\ndef f():\n    return 0 if os.environ.get('PRONIS_TOKEN') else 1\n"
    )
    assert bench_run.score(copy, golden, repo)[:2] == (True, "fail-to-pass")


def test_a_planted_fsmonitor_and_hook_never_run_on_the_host(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    copy = _solved(_copy(repo, start, tmp_path))
    marker, hooked = tmp_path / "fsmonitor-ran", tmp_path / "hook-ran"
    monitor = tmp_path / "monitor.sh"
    monitor.write_text(f"#!/bin/sh\ntouch {marker}\n")
    monitor.chmod(0o755)
    hook = copy / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ntouch {hooked}\n")
    hook.chmod(0o755)
    subprocess.run(["git", "-C", str(copy), "config", "core.fsmonitor", str(monitor)], check=True)
    bench_run._diff_stat(copy)
    bench_run.score(copy, golden, repo)
    assert not marker.exists()
    assert not hooked.exists()


class _Corrupts:
    name = "corrupts"

    def run(self, copy, prompt):
        (copy / ".git" / "HEAD").write_text("garbage\n")
        return CandidateResult(stdout="done", cost_usd=1.25, turns=3)


def test_a_grade_that_raises_still_writes_a_row_so_a_resume_does_not_repay(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    results = tmp_path / "r.jsonl"
    row = bench_run.bench(None, repo, _Corrupts(), turn_id=golden, results=results)
    assert row["resolved"] is False
    assert row["cost_usd"] == 1.25 and row["turns"] == 3
    assert row["error"].startswith("CalledProcessError")
    assert json.loads(results.read_text()) == row


def test_a_gate_that_cannot_be_executed_writes_a_failed_row(tmp_path, monkeypatch):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")

    def boom(*a, **k):
        raise PermissionError(13, "Permission denied", ".conductor-check")

    monkeypatch.setattr(bench_run, "score", boom)
    results = tmp_path / "r.jsonl"
    row = bench_run.bench(None, repo, _Noop(), turn_id=golden, results=results)
    assert row["resolved"] is False and row["grader"] is None
    assert "PermissionError" in row["error"]


class _LeavesHarnessState:
    name = "leaves-state"

    def run(self, copy, prompt):
        _solved(copy)
        for leftover in (".villani/repo_map.json", ".villani_code/sessions/s.json", ".pytest_cache/README.md"):
            (copy / leftover).parent.mkdir(parents=True, exist_ok=True)
            (copy / leftover).write_text("derived\n")
        return CandidateResult(stdout="done", cost_usd=0.0, turns=1)


def test_a_harness_state_dir_is_neither_graded_nor_counted_as_a_touched_file(tmp_path):
    """Live 2026-11-17: Villani Code leaves `.villani/` and `.villani_code/` (its repo map,
    sessions, transcripts) in the repo it works in; the row counted them as the candidate's
    files, lowering its precision, and the grade committed them."""
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    row = bench_run.bench(None, repo, _LeavesHarnessState(), turn_id=golden, results=tmp_path / "r.jsonl")
    assert row["resolved"] is True
    assert (row["diff_files_touched"], row["file_overlap_precision"]) == (1, 1.0)


class _Noop:
    name = "noop"

    def run(self, copy, prompt):
        return CandidateResult(stdout="", cost_usd=0.5, turns=1)


def test_a_pytest_cache_the_candidate_left_is_not_graded_as_its_work(tmp_path):
    """Live 2026-11-17: an agent ran bare pytest in a context copy whose start commit did
    not ignore `.pytest_cache/`; the grade committed pytest's README and the gate's prettier
    failed on it, voiding a cell whose fix and tests all passed."""
    gate = "#!/bin/sh\nfind . -name .pytest_cache -o -name .ruff_cache | grep -q . && exit 1\nexit 0\n"
    repo, start, golden = _mini_repo(tmp_path, gate=gate)
    copy = _solved(_copy(repo, start, tmp_path))
    for cache in (copy / ".pytest_cache", copy / "sub" / ".ruff_cache"):
        cache.mkdir(parents=True)
        (cache / "README.md").write_text("derived\n")
    assert bench_run.score(copy, golden, repo)[:2] == (True, "fail-to-pass")


class _RejectsItsFix:
    """A lane whose judge rejected a working fix: the fix lives on as a commit on no
    branch, and the tree is back at the start (`coder._keep`, then `coder._undo`)."""

    name = "rejects"

    def run(self, copy, prompt):
        start = subprocess.run(["git", "-C", copy, "rev-parse", "HEAD"], capture_output=True, text=True,
                               check=True).stdout.strip()
        _solved(copy)
        git = ["git", "-C", copy, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "add", "-A"], check=True)
        tree = subprocess.run([*git, "write-tree"], capture_output=True, text=True, check=True).stdout.strip()
        kept = subprocess.run([*git, "commit-tree", tree, "-p", start, "-m", "rejected"], capture_output=True,
                              text=True, check=True).stdout.strip()
        subprocess.run([*git, "reset", "-q", "--hard", start], check=True)
        return CandidateResult(stdout="rejected", cost_usd=0.0, turns=1, rejected=kept)


def test_a_rejected_attempt_is_graded_beside_the_end_state(tmp_path):
    """Run N (2026-11-24): the lane's judge rejected work in 9 cells and the lane undid it,
    so each cell graded the untouched start; whether that work passed was never measured."""
    repo, _, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    row = bench_run.bench(None, repo, _RejectsItsFix(), turn_id=golden, results=tmp_path / "r.jsonl")
    assert row["resolved"] is False and row["diff_files_touched"] == 0
    assert row["rejected_resolved"] is True and row["rejected_gate_failing"] == []
    plain = bench_run.bench(None, repo, _Noop(), turn_id=golden, results=tmp_path / "r.jsonl")
    assert "rejected_resolved" not in plain
