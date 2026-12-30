"""Which repository and branch CI builds each sidecar from (.github/ci/sidecar-source.sh)."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/ci/sidecar-source.sh"
OURS = "https://github.com/pronis/context.git"
FORK = "https://github.com/someone/context.git"


def source(tmp_path, *, head="", owner="", branches=(), fork_status="200", broken=()):
    """Run the script with a git that knows `branches` ("<url> <branch>") and a curl that answers for the fork."""
    known = "\n".join(f'  "{b.split()[0]} refs/heads/{b.split()[1]}") exit 0 ;;' for b in branches)
    dead = "\n".join(f'  "{url} "*) exit 128 ;;' for url in broken)
    fakes = {
        "git": f'case "$4 $5" in\n{dead}\n{known}\n  *) exit 2 ;;\nesac\n',
        "curl": f"printf %s {fork_status}\n[ {fork_status} != 000 ]\n",
    }
    for name, body in fakes.items():
        (tmp_path / name).write_text("#!/bin/sh\n" + body)
        (tmp_path / name).chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_HEAD_REF": head, "HEAD_OWNER": owner}
    return subprocess.run(["sh", str(SCRIPT), "context"], env=env, capture_output=True, text=True, timeout=20)


@pytest.mark.parametrize(
    ("case", "want"),
    [
        ({}, f"{OURS} main"),
        ({"head": "x", "owner": "pronis", "branches": [f"{OURS} x"]}, f"{OURS} x"),
        ({"head": "x", "owner": "someone", "branches": [f"{FORK} x", f"{OURS} x"]}, f"{FORK} x"),
        ({"head": "x", "owner": "someone", "branches": [f"{OURS} x"]}, f"{OURS} x"),
        ({"head": "x", "owner": "someone"}, f"{OURS} main"),
        ({"head": "x", "owner": "someone", "fork_status": "404"}, f"{OURS} main"),
        # A deleted fork leaves the pull request without an owner.
        ({"head": "x", "owner": ""}, f"{OURS} main"),
        # A pull request from a fork's own main must not pull in that person's stale sidecar mains.
        ({"head": "main", "owner": "someone", "branches": [f"{FORK} main", f"{OURS} main"]}, f"{OURS} main"),
    ],
)
def test_source(tmp_path, case, want):
    out = source(tmp_path, **case)
    assert (out.returncode, out.stdout.strip()) == (0, want), out.stderr


@pytest.mark.parametrize("fault", [{"fork_status": "000"}, {"fork_status": "503"}, {"broken": [FORK]}, {"broken": [OURS]}])
def test_an_unreachable_github_stops_the_run(tmp_path, fault):
    out = source(tmp_path, head="x", owner="someone", **fault)
    assert out.returncode != 0 and out.stdout == "" and "sidecar-source.sh" in out.stderr
