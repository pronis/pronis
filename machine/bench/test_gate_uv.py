"""The sandboxed gate finds `uv` where the sidecars' gates call it.

Every repository's `.conductor-check` runs `"$HOME/.local/bin/uv"`, and the grading sandbox's
HOME is a tmpfs, so with uv mounted only on PATH the gate failed on the golden patch
itself and the bench skipped every sidecar task (2026-11-12).
"""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

import run


def test_a_snap_style_link_to_another_program_is_not_taken_for_uv(tmp_path, monkeypatch):
    snap, real = tmp_path / "snap", tmp_path / "local"
    snap.mkdir()
    real.mkdir()
    (snap / "uv").symlink_to("/usr/bin/true")  # /snap/bin/uv is a link to /usr/bin/snap
    (real / "uv").write_text("#!/bin/sh\n")
    (real / "uv").chmod(0o755)
    monkeypatch.setenv("PATH", f"{snap}{os.pathsep}{real}")
    assert run._uv() == (real / "uv").resolve()


@pytest.mark.skipif(shutil.which("bwrap") is None or run._uv() is None, reason="needs bwrap and uv")
def test_a_gate_calling_home_local_bin_uv_runs_in_the_sandbox(tmp_path):
    copy = tmp_path / "repo"
    copy.mkdir()
    gate = copy / ".conductor-check"
    gate.write_text('#!/bin/sh\nset -eu\n"$HOME/.local/bin/uv" --version\nuv --version\n')
    gate.chmod(0o755)
    done = run._check([str(gate)], copy)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count("uv ") == 2
    assert subprocess.run([str(run._uv()), "--version"], capture_output=True, text=True).stdout in done.stdout
