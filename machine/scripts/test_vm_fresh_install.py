"""vm-fresh-install.sh: the dry run lists the steps and boots nothing; a host
missing the tools is refused with the apt line before anything is downloaded."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "vm-fresh-install.sh"


def run(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["/bin/sh", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)


def test_dry_run_lists_every_step_and_creates_nothing(tmp_path: Path) -> None:
    work = tmp_path / "work"
    env = dict(os.environ, PRONIS_VM_DIR=str(work))
    result = run(["--dry-run", "--probe", "--model"], env)
    assert result.returncode == 0, result.stderr
    steps = [line for line in result.stdout.splitlines() if line.startswith("would run:")]
    assert len(steps) >= 12
    for needle in ("SHA256SUMS", "install.sh", "hai-doctor", "model-backend.sh", "vm_probe.py", "overlay"):
        assert any(needle in s for s in steps), needle
    assert "https://github.com/pronis/pronis.git" in result.stdout
    assert not work.exists()


def test_missing_tools_are_refused_with_the_apt_line(tmp_path: Path) -> None:
    empty = tmp_path / "bin"
    empty.mkdir()
    work = tmp_path / "work"
    result = run([], {"PATH": str(empty), "HOME": str(tmp_path), "PRONIS_VM_DIR": str(work)})
    assert result.returncode == 2
    assert "missing tools:" in result.stderr
    assert "qemu-system-x86_64" in result.stderr
    assert "sudo apt install qemu-system-x86 qemu-utils genisoimage" in result.stderr
    assert not work.exists()


def test_unknown_flag_is_refused() -> None:
    assert run(["--nope"], dict(os.environ)).returncode == 2
