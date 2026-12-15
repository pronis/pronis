"""tiiny-login.sh logs in only when the box is locked and a stored login exists."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "machine/boot/tiiny-login.sh"
# dash is the strict shell Ubuntu's /bin/sh is; a box without it runs the unit under its own /bin/sh
SHELL = shutil.which("dash") or "/bin/sh"


def _run(tmp_path: Path, status: str, config: str) -> list[str]:
    """Run the script under dash (else /bin/sh) against a fake CLI; return the subcommands it called."""
    calls = tmp_path / "calls"
    cli = tmp_path / "tiiny"
    cli.write_text(f'#!/bin/sh\necho "$1" >> "{calls}"\n'
                   f'[ "$1" = status ] && printf %s "{status}"\nexit 0\n')
    cli.chmod(0o755)
    conf = tmp_path / "config.json"
    conf.write_text(config)
    env = {**os.environ, "PRONIS_TIINY_CLI": str(cli), "PRONIS_TIINY_CONFIG": str(conf)}
    subprocess.run([SHELL, str(SCRIPT)], env=env, check=True, capture_output=True,
                   stdin=subprocess.DEVNULL)
    return calls.read_text().split() if calls.exists() else []


STORED = '{"account": {"authKey": "k"}}'
LOCKED = "Device locked. Use 'tiiny login' to unlock the device."  # the CLI's own string


@pytest.mark.parametrize(("status", "config", "expected"), [
    (LOCKED, STORED, ["status", "login"]),
    ("Connected: True\nActivated: True", STORED, ["status"]),
    (LOCKED, '{"account": {"authKey": ""}}', []),
    (LOCKED, "{}", []),
])
def test_login_runs_only_when_locked_with_a_stored_login(tmp_path: Path, status: str,
                                                          config: str, expected: list[str]) -> None:
    assert _run(tmp_path, status, config) == expected


def test_timer_is_started_with_the_composition() -> None:
    target = (ROOT / "machine/boot/units/pronis.target").read_text()
    timer = (ROOT / "machine/boot/units/pronis-tiiny-login.timer").read_text()
    service = (ROOT / "machine/boot/units/pronis-tiiny-login.service").read_text()
    assert "pronis-tiiny-login.timer" in target
    assert "WantedBy=pronis.target" in timer and "PartOf=pronis.target" in timer
    assert "ConditionPathExists=%h/.local/tiiny/bin/tiiny" in service
    assert "machine/boot/tiiny-login.sh" in service
