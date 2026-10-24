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
    monkeypatch.setenv("HAI_TOKEN", SECRET)
    return real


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


class _Noop:
    name = "noop"

    def run(self, copy, prompt):
        return CandidateResult(stdout="", cost_usd=0.5, turns=1)
