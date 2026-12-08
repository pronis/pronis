"""The gateway unit's boot touch starts SearXNG under its plain name, or under the old one on a box not yet renamed (D.192)."""

import re
import subprocess
from pathlib import Path

import pytest

UNIT = Path(__file__).parent / "units" / "pronis-gateway.service"


def _touch() -> str:
    lines = [line for line in UNIT.read_text().splitlines()
             if line.startswith("ExecStartPre=") and "docker start" in line]
    assert len(lines) == 1, lines
    found = re.match(r"ExecStartPre=-/bin/sh -c '(.*)'$", lines[0])
    assert found, lines[0]
    return found.group(1)


def _boot(tmp_path: Path, containers: set[str]) -> list[str]:
    """Run the touch with a docker that starts only the containers named, and return the starts it was asked for."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    docker = bin_dir / "docker"
    docker.write_text(f'#!/bin/sh\necho "$*" >> {log}\ncase " {" ".join(sorted(containers))} " in *" $2 "*) exit 0 ;; esac\nexit 1\n')
    docker.chmod(0o755)
    subprocess.run(["/bin/sh", "-c", _touch()], env={"PATH": f"{bin_dir}:/usr/bin:/bin"}, capture_output=True, check=False)
    return log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize("held, asked", [
    ({"searxng"}, ["start searxng"]),
    ({"hai-searxng"}, ["start searxng", "start hai-searxng"]),
    (set(), ["start searxng", "start hai-searxng"]),
])
def test_the_boot_touch_starts_whichever_name_the_box_has(tmp_path, held, asked):
    assert _boot(tmp_path, held) == asked


def test_a_box_without_docker_runs_no_start(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    subprocess.run(["/bin/sh", "-c", _touch()], env={"PATH": str(empty)}, capture_output=True, check=False)
    assert not (tmp_path / "calls.log").exists()
