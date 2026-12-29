"""The composition's anneal store, created by pronis-gateway.service, must let the dream wrap it.

anneal-memory 1.0 made `init` create a store that only a session holding the consolidate
baton may wrap; the gateway serves with no session id, so on a new box every nightly wrap
would fall to capture-only and the episodes would pile up unwrapped (2026-11-08). Every box now runs the
pinned 4.0.5 (`machine/install/companions.py`), where `init --no-baton` and `baton status` are unchanged."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

UNIT = Path(__file__).parent / "units" / "pronis-gateway.service"


def _store_init_line() -> str:
    lines = [line for line in UNIT.read_text().splitlines()
             if line.startswith("ExecStartPre=") and "anneal/memory.db" in line]
    assert len(lines) == 1, lines
    return lines[0].removeprefix("ExecStartPre=")


def test_the_gateway_creates_a_store_the_dream_may_wrap(tmp_path):
    binary = shutil.which("anneal-memory")
    if binary is None:
        pytest.skip("anneal-memory is not installed")
    if subprocess.run([binary, "baton", "--help"], capture_output=True).returncode:
        pytest.skip("anneal-memory before 1.0 has no baton: any session may wrap its store")
    (tmp_path / ".local" / "bin").mkdir(parents=True)
    (tmp_path / ".local" / "bin" / "anneal-memory").symlink_to(binary)
    command = _store_init_line().replace("%h", str(tmp_path))
    argv = re.match(r"/bin/sh -c '(.*)'$", command)
    assert argv, command
    subprocess.run(["/bin/sh", "-c", argv.group(1)], check=True, capture_output=True)
    db = tmp_path / ".local" / "state" / "pronis" / "anneal" / "memory.db"
    status = subprocess.run([binary, "--db", str(db), "baton", "status"], check=True,
                            capture_output=True, text=True).stdout
    assert "Policy: open" in status, status


def test_a_box_without_anneal_still_starts_the_gateway(tmp_path):
    """Dreaming, off by default, was never switched on, so anneal is not installed: an ExecStartPre that fails stops the engine."""
    argv = re.match(r"/bin/sh -c '(.*)'$", _store_init_line().replace("%h", str(tmp_path)))
    subprocess.run(["/bin/sh", "-c", argv.group(1)], check=True, capture_output=True)
    assert not (tmp_path / ".local/state/pronis/anneal").exists()
