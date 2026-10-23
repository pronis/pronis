"""A wake from sleep restarts the bridges, and nothing else does (bridges-resume.sh)."""

import os
import subprocess
from pathlib import Path

BOOT = Path(__file__).parent
SCRIPT = BOOT / "bridges-resume.sh"
UNIT = BOOT / "units/hai-bridges-resume.service"
# What `gdbus monitor` prints for logind's signal, one line per event.
SLEEP = "/org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForSleep (true,)\n"
WAKE = "/org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForSleep (false,)\n"
OTHER = "/org/freedesktop/login1: org.freedesktop.login1.Manager.SessionNew ('3', objectpath '/x')\n"


def feed(tmp_path: Path, lines: str) -> list[str]:
    """Run the script on `lines` with a fake systemctl; the calls it made."""
    log = tmp_path / "calls"
    fake = tmp_path / "bin/systemctl"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\necho "$*" >> {log}\n')
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{fake.parent}:{os.environ['PATH']}"}
    done = subprocess.run(["sh", str(SCRIPT)], input=lines, env=env, capture_output=True, text=True, timeout=10)
    assert done.returncode == 0, done.stderr
    return log.read_text().splitlines() if log.exists() else []


def test_a_wake_restarts_every_loaded_bridge(tmp_path):
    assert feed(tmp_path, SLEEP + OTHER + WAKE) == ["--user restart --no-block hai-bridge@*.service"]


def test_going_to_sleep_or_other_signals_restart_nothing(tmp_path):
    assert feed(tmp_path, SLEEP + OTHER) == []


def test_the_unit_pipes_logind_into_the_script():
    unit = UNIT.read_text(encoding="utf-8")
    assert "gdbus monitor --system --dest org.freedesktop.login1" in unit
    assert "%h/Documents/GitHub/hai-os/machine/boot/bridges-resume.sh" in unit
    assert "Restart=always" in unit and "WantedBy=hai.target" in unit
