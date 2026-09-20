"""install.sh writes the D-Bus claim that decides who owns the desktop's
notification name. A fake `systemctl` on PATH keeps the test off the real
user manager.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "machine" / "boot" / "install.sh"


def _run(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    systemctl = fakebin / "systemctl"
    systemctl.write_text("#!/bin/sh\nexit 0\n")
    systemctl.chmod(0o755)
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["PATH"] = f"{fakebin}:{env['PATH']}"
    env.pop("XDG_CONFIG_HOME", None)
    env.pop("XDG_DATA_HOME", None)
    result = subprocess.run(
        ["sh", str(INSTALL)], env=env, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    return home


def test_the_notification_name_is_claimed_for_this_box(tmp_path: Path) -> None:
    home = _run(tmp_path)
    claim = home / ".local/share/dbus-1/services/org.freedesktop.Notifications.service"
    assert claim.is_file(), "the bus would activate dunst or plasma instead"
    text = claim.read_text()
    assert "Name=org.freedesktop.Notifications" in text
    assert "SystemdService=hai-surface.service" in text


def test_the_claim_names_this_boxs_own_home_since_a_service_file_has_no_percent_h(
    tmp_path: Path,
) -> None:
    home = _run(tmp_path)
    claim = home / ".local/share/dbus-1/services/org.freedesktop.Notifications.service"
    exec_line = next(l for l in claim.read_text().splitlines() if l.startswith("Exec="))
    path = exec_line.removeprefix("Exec=")
    # The checkout this script was run from, which on a real box is under $HOME
    # and in this test is the repo itself: a .service file has no %h, so the
    # Exec line has to carry a real path, and the right one is the binary's.
    assert path == str(ROOT / "hai-surface/.venv/bin/hai-surface"), path
    assert "%h" not in path and "$HOME" not in path


def test_every_unit_in_the_repo_reaches_the_managers_directory(tmp_path: Path) -> None:
    home = _run(tmp_path)
    installed = {p.name for p in (home / ".config/systemd/user").iterdir()}
    # `units/*` is a glob, so a dotted sibling (`.claude/`) is not a unit and
    # never reaches the manager; the comparison has to skip it the same way.
    units = {p.name for p in (ROOT / "machine/boot/units").iterdir() if not p.name.startswith(".")}
    assert units, "the units directory is empty; the rest of this asserts nothing"
    assert installed == units


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-q"]))
