"""openjarvis-open.sh hands the engine page its token without putting it on a command line.

A process's argv is readable by every local process and is copied into crash
reports: a Brave crash report carried the cockpit token on 2026-11-13. The test
runs the script's opening step (everything after its build) with a recording
`xdg-open`, so it never reaches the desktop.
"""

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parent / "openjarvis-open.sh"
TOKEN = "ab" * 32
URL = "http://127.0.0.1:8000"


def opening_step() -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    marker = "# Foreground:"
    assert marker in text, "the opening step's marker comment moved"
    return "set -eu\n" + text[text.index(marker) :]


def run(tmp_path: Path, browser_exec: str) -> tuple[str, Path]:
    """What xdg-open was handed, and the runtime dir the script may write into."""
    bin_dir, runtime, data = tmp_path / "bin", tmp_path / "run", tmp_path / "share"
    for d in (bin_dir, runtime, data / "applications"):
        d.mkdir(parents=True)
    runtime.chmod(0o700)
    argv_log = tmp_path / "argv"
    (bin_dir / "xdg-open").write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {argv_log}\n')
    (bin_dir / "xdg-mime").write_text("#!/bin/sh\necho browser.desktop\n")
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    (data / "applications" / "browser.desktop").write_text(f"[Desktop Entry]\nExec={browser_exec} %U\n")
    token_file = tmp_path / "cockpit"
    token_file.write_text(TOKEN)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "URL": URL,
        "HAI_OPENJARVIS_TOKEN_FILE": str(token_file),
        "XDG_RUNTIME_DIR": str(runtime),
        "XDG_DATA_HOME": str(tmp_path / "nohome"),
        "XDG_DATA_DIRS": str(data),
    }
    subprocess.run(["/bin/sh", "-c", opening_step()], env=env, check=True, timeout=10, capture_output=True)
    return argv_log.read_text(), runtime


def test_token_reaches_the_page_not_the_command_line(tmp_path: Path) -> None:
    argv, runtime = run(tmp_path, "/opt/brave.com/brave/brave")
    assert TOKEN not in argv
    page = Path(argv.strip())
    assert page.parent == runtime / "hai"
    assert f'location.replace("{URL}/?token={TOKEN}")' in page.read_text()
    assert page.stat().st_mode & 0o777 == 0o600


def test_a_snap_browser_that_cannot_read_the_runtime_dir_keeps_the_url(tmp_path: Path) -> None:
    argv, runtime = run(tmp_path, "env BAMF_DESKTOP_FILE_HINT=x /snap/bin/firefox")
    assert argv.strip() == f"{URL}/?token={TOKEN}"
    assert not (runtime / "hai").exists()
