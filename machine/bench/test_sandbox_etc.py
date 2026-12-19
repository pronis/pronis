"""`bwrap_argv(etc=[...])` shows a sandbox only the named entries of /etc."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from sandbox import SandboxRefused, bwrap_argv, etc_binds

needs_bwrap = pytest.mark.skipif(shutil.which("bwrap") is None, reason="bwrap is unusable here")


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)


def test_the_default_still_binds_the_whole_of_etc(tmp_path):
    argv = bwrap_argv(["true"], tmp_path)
    pairs = [(argv[i + 1], argv[i + 2]) for i, a in enumerate(argv) if a == "--ro-bind"]
    assert ("/etc", "/etc") in pairs


def test_a_list_replaces_the_whole_bind_with_the_entries_that_exist(tmp_path):
    argv = bwrap_argv(["true"], tmp_path, etc=["os-release", "no-such-entry-xyz"])
    pairs = [(argv[i + 1], argv[i + 2]) for i, a in enumerate(argv) if a == "--ro-bind"]
    assert ("/etc", "/etc") not in pairs
    assert Path("/etc/os-release").exists(), "the box has no /etc/os-release to bind"
    assert ("/etc/os-release", "/etc/os-release") in pairs
    assert not [p for p in pairs if "no-such-entry-xyz" in p[0]]


@pytest.mark.parametrize("name", ["", ".", "..", "ssl/certs", "../root"])
def test_a_name_that_is_not_a_plain_entry_is_refused(name):
    with pytest.raises(SandboxRefused):
        etc_binds([name], pasta_resolv=False)


def test_a_resolver_link_stays_a_link_under_pasta():
    link = Path("/etc/resolv.conf")
    argv = etc_binds(["resolv.conf"], pasta_resolv=True)
    if link.is_symlink():
        assert argv == ["--symlink", os.readlink(link), "/etc/resolv.conf"]
    else:
        assert argv == ["--ro-bind", "/etc/resolv.conf", "/etc/resolv.conf"]


@needs_bwrap
def test_the_host_identity_files_are_absent_inside_and_the_named_ones_are_there(tmp_path):
    for name in ("machine-id", "hostname"):
        if not Path("/etc", name).exists():
            pytest.skip(f"/etc/{name} is absent on this box, so its absence proves nothing")
    script = "ls /etc; test -e /etc/machine-id && echo LEAK-machine-id; test -e /etc/hostname && echo LEAK-hostname; true"
    kept = run(bwrap_argv(["sh", "-c", script], tmp_path))
    assert "LEAK-machine-id" in kept.stdout and "LEAK-hostname" in kept.stdout, kept.stdout + kept.stderr
    done = run(bwrap_argv(["sh", "-c", script], tmp_path, etc=["os-release", "passwd"]))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "LEAK" not in done.stdout
    assert set(done.stdout.split()) <= {"os-release", "passwd"}
    assert "passwd" in done.stdout.split()
