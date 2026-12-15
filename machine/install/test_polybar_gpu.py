"""The polybar GPU label, one tick of the real script against a stubbed card."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent / "polybar/scripts/gpu.sh"


def _exe(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)
    return path


def _label(tmp_path: Path, holder: str, temperature: str) -> str:
    script = tmp_path / "root/machine/install/polybar/scripts/gpu.sh"
    script.parent.mkdir(parents=True)
    shutil.copy(SCRIPT, script)
    _exe(tmp_path / "root/surface/.venv/bin/python", "echo pronis-memory")
    status = tmp_path / "card/power/runtime_status"
    status.parent.mkdir(parents=True)
    status.write_text("active\n")
    # A script's comm is its own file name, so this stands in for the program holding the card.
    proc = subprocess.Popen([_exe(tmp_path / holder, "echo up; read -r _")],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert proc.stdout.readline() == b"up\n"
        _exe(tmp_path / "bin/ls", f"echo {tmp_path / 'card'}")
        _exe(tmp_path / "bin/find", f"echo /proc/{proc.pid}/fd/3")
        _exe(tmp_path / "bin/nvidia-smi", f"echo '{temperature}'")
        _exe(tmp_path / "bin/sleep", "kill $PPID")  # ends the loop after one tick
        env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"}
        run = subprocess.run(["sh", script], env=env, capture_output=True, text=True, timeout=20)
    finally:
        proc.communicate()
    assert run.stderr == ""
    return run.stdout.strip()


@pytest.mark.parametrize(("holder", "temperature", "label"), [
    ("llama-server", "50", "%{F#707880}GPU llama-server: pronis-memory%{F-}"),
    ("brave", "50", "%{F#707880}GPU brave%{F-}"),
    ("brave", "80", "%{F#A54242}GPU 80° brave%{F-}"),
    ("brave", "[GPU requires reset]", "%{F#A54242}GPU crashed, reboot%{F-}"),
    ("brave", "[N/A]", "%{F#707880}GPU brave%{F-}"),
])
def test_label(tmp_path, holder, temperature, label):
    assert _label(tmp_path, holder, temperature) == label
