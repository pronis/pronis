"""A script that sources journal-tee.sh on a terminal prints to it and to the journal both."""

import os
import pty
import subprocess
from pathlib import Path

HELPER = Path(__file__).parent / "journal-tee.sh"
SCRIPT = f"""set -eu
. {HELPER}
journal_tee probe-tag
echo out-line
echo err-line >&2
IFS= read -r answer
echo "read $answer"
exit 3
"""


def run(tmp_path: Path, *, with_journal: bool = True, on_terminal: bool = True):
    """The exit code, what the terminal (or the captured stdout) showed, and the journal's copy."""
    journal = tmp_path / "journal"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    if with_journal:
        fake = bin_dir / "systemd-cat"
        fake.write_text(f'#!/bin/sh\necho "tag=$2" > {journal}\ncat >> {journal}\n')
        fake.chmod(0o755)
    # Only the tools the helper needs, so "no systemd-cat" is a box without it.
    for tool in ("mktemp", "mkfifo", "tee", "rm", "cat"):
        (bin_dir / tool).symlink_to(subprocess.check_output(["sh", "-c", f"command -v {tool}"], text=True).strip())
    env = {**os.environ, "PATH": str(bin_dir), "TMPDIR": str(tmp_path)}
    if on_terminal:
        master, slave = pty.openpty()
        proc = subprocess.Popen(["/bin/sh", "-c", SCRIPT], stdin=subprocess.PIPE, stdout=slave, stderr=slave, env=env)
        os.close(slave)
        assert proc.stdin is not None
        proc.stdin.write(b"yes\n")
        proc.stdin.close()
        code = proc.wait(timeout=10)
        shown = b""
        while True:
            try:
                chunk = os.read(master, 4096)
            except OSError:  # EIO: every writer of the terminal has closed it
                break
            if not chunk:
                break
            shown += chunk
        os.close(master)
        lines = shown.decode().replace("\r\n", "\n").splitlines()
    else:
        done = subprocess.run(["/bin/sh", "-c", SCRIPT], input="yes\n", env=env, capture_output=True, text=True, timeout=10)
        code, lines = done.returncode, done.stdout.splitlines()
    return code, lines, journal.read_text().splitlines() if journal.exists() else None


def test_a_run_on_a_terminal_reaches_the_journal_and_the_terminal(tmp_path):
    code, shown, journal = run(tmp_path)
    assert code == 3
    assert journal == ["tag=probe-tag", "out-line", "err-line", "read yes"]
    assert shown == ["out-line", "err-line", "read yes"]
    assert not list(tmp_path.glob("journal-tee.*")), "the fifo is removed once opened"


def test_captured_output_is_never_journaled(tmp_path):
    # A test or a unit: the caller already has the output.
    code, shown, journal = run(tmp_path, on_terminal=False)
    assert code == 3
    assert journal is None
    assert shown == ["out-line", "read yes"]


def test_a_box_without_systemd_cat_runs_unlogged(tmp_path):
    code, shown, journal = run(tmp_path, with_journal=False)
    assert code == 3
    assert journal is None
    assert shown == ["out-line", "err-line", "read yes"]
