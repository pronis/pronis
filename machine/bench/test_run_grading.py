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
