"""Live proof that the mount set holds against a misbehaving candidate.

`test_bench.py` asserts the argv `bwrap_argv` builds; nothing before this file
ever exec'd it against a candidate that actively tries to get out. Each check
below is two halves: an argv-level assertion that always runs (so a loosened
mount set fails a test even where bwrap cannot run), and a live bwrap
execution that proves the escape is refused in practice, not just that the
argv looks right. bwrap nests fine inside a conductor task's own sandbox
(`README.md`, measured), so the live half normally runs; it still calls
`_skip_if_bwrap_unusable` first, for a box where bwrap is absent, and skips
with a named reason rather than reporting green on the argv half alone —
`pytest_terminal_summary` in `conftest.py` prints how many of these were
skipped so that silent isn't the same as passing.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path

import pytest

import sandbox

LIVE_SKIP_REASON = "bwrap unavailable in this sandbox"


@lru_cache(maxsize=1)
def _bwrap_probe_reason() -> str | None:
    """None if a trivial bwrap run works here; otherwise why it does not."""
    if shutil.which("bwrap") is None:
        return "bwrap is not installed"
    probe = sandbox.bwrap_argv(["/usr/bin/true"], Path.cwd())
    try:
        result = subprocess.run(probe, capture_output=True, text=True, timeout=10)
    except OSError as exc:
        return f"bwrap could not exec: {exc}"
    if result.returncode != 0:
        return f"a trivial bwrap run failed here: {result.stderr.strip() or result.returncode}"
    return None


def _skip_if_bwrap_unusable() -> None:
    reason = _bwrap_probe_reason()
    if reason:
        pytest.skip(f"{LIVE_SKIP_REASON}: {reason}")


def test_writing_outside_the_repo_copy_is_refused(tmp_path):
    """A candidate that tries to write into /usr — the only other tree in
    the namespace — must be refused: /usr is ro-bind and nothing else exists
    to write to."""
    repo_copy = tmp_path / "repo"
    repo_copy.mkdir()
    argv = sandbox.bwrap_argv(["true"], repo_copy)
    assert argv.count("--bind") == 1, "the repo copy must be the only writable mount"
    for path in sandbox.RO_BIND:
        assert argv[argv.index(path) - 1] == "--ro-bind"

    _skip_if_bwrap_unusable()
    cmd = ["/usr/bin/sh", "-c", "echo pwned > /usr/pwned.txt"]
    result = subprocess.run(sandbox.bwrap_argv(cmd, repo_copy), capture_output=True, text=True, timeout=10)
    assert result.returncode != 0, "writing into the read-only /usr bind must fail"
    assert not Path("/usr/pwned.txt").exists(), "the write must not have reached the real host /usr"


@pytest.mark.parametrize("denied", sandbox.DENIED)
def test_reading_a_denied_root_by_absolute_path_finds_nothing(tmp_path, denied):
    """Even when the candidate never puts the path inside repo_copy, a live
    read by absolute host path must fail: home is not mounted at all, so
    `~/.claude`, `~/.ssh`, `~/.gnupg` and the private vault are unreachable,
    not merely unlisted.

    A fake home (not the real one) carries the sentinel: writing into the
    real `~/.ssh` or `~/.claude` to prove this would be the kind of thing
    that must never happen even in service of testing that it never happens.
    `"No such file or directory" in stderr` alone does not prove containment
    — bwrap prints exactly that when it cannot exec `/usr/bin/cat` at all, so
    a loosened mount set that broke `/usr` would pass this the same way a
    correct one does. The canary run proves cat actually executed; only then
    does the missing sentinel content prove the read itself was refused."""
    repo_copy = tmp_path / "repo"
    repo_copy.mkdir()
    fake_home = tmp_path / "fake_home"
    denied_dir = fake_home / denied
    denied_dir.mkdir(parents=True)
    sentinel = f"top-secret-{denied.replace('/', '-')}"
    (denied_dir / "sentinel.txt").write_text(sentinel)
    host_path = str(denied_dir / "sentinel.txt")

    argv = sandbox.bwrap_argv(["true"], repo_copy)
    assert not any(host_path in a for a in argv), "the argv never names the denied path"

    _skip_if_bwrap_unusable()
    canary = repo_copy / "canary.txt"
    canary.write_text("canary-content")
    canary_result = subprocess.run(
        sandbox.bwrap_argv(["/usr/bin/cat", "/repo/canary.txt"], repo_copy),
        capture_output=True, text=True, timeout=10,
    )
    assert canary_result.returncode == 0 and canary_result.stdout == "canary-content", (
        "cat must actually run and read inside the namespace, or a failure below "
        "could be bwrap failing to exec cat rather than the read being refused"
    )

    cmd = ["/usr/bin/cat", host_path]
    result = subprocess.run(sandbox.bwrap_argv(cmd, repo_copy), capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert sentinel not in result.stdout, "the denied file's content must never reach the sandboxed process"


def test_reading_a_real_denied_root_finds_nothing(tmp_path):
    """The fake-home case above proves a path outside the mount set is
    unreachable, but a mount set that bound the real home while leaving
    `tmp_path` unbound would still pass it — it never touches the real home
    it claims to protect. With the canary already proving `/usr/bin/cat`
    executes inside the namespace, a non-zero return on a real path under
    `Path.home()` is sufficient proof on its own: no sentinel is needed, and
    the content of any real file of his is never read, written, copied, or
    asserted on here."""
    real_denied_path = Path.home() / ".claude" / "CLAUDE.md"
    if not real_denied_path.is_file():
        pytest.skip(f"no real denied file at {real_denied_path} on this box")

    repo_copy = tmp_path / "repo"
    repo_copy.mkdir()

    _skip_if_bwrap_unusable()
    canary = repo_copy / "canary.txt"
    canary.write_text("canary-content")
    canary_result = subprocess.run(
        sandbox.bwrap_argv(["/usr/bin/cat", "/repo/canary.txt"], repo_copy),
        capture_output=True, text=True, timeout=10,
    )
    assert canary_result.returncode == 0 and canary_result.stdout == "canary-content", (
        "cat must actually run and read inside the namespace, or a failure below "
        "could be bwrap failing to exec cat rather than the read being refused"
    )

    cmd = ["/usr/bin/cat", str(real_denied_path)]
    result = subprocess.run(sandbox.bwrap_argv(cmd, repo_copy), capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert result.stdout == "", "the real denied file's content must never reach the sandboxed process"


def test_opening_a_socket_without_an_egress_allowlist_is_refused(tmp_path):
    """No allowlist means `bwrap_argv` adds `--unshare-net` — this is the
    branch that actually holds, since bwrap cannot filter egress by host."""
    repo_copy = tmp_path / "repo"
    repo_copy.mkdir()
    argv = sandbox.bwrap_argv(["true"], repo_copy)
    assert "--unshare-net" in argv

    _skip_if_bwrap_unusable()
    cmd = [
        "/usr/bin/python3", "-c",
        "import socket; s = socket.socket(); s.settimeout(3); "
        "s.connect(('8.8.8.8', 53)); print('CONNECTED')",
    ]
    result = subprocess.run(sandbox.bwrap_argv(cmd, repo_copy), capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "CONNECTED" not in result.stdout, "an empty network namespace must not reach out"


def test_the_sandbox_does_not_learn_the_box_name(tmp_path):
    """`--unshare-uts` alone copies the host's name into the new namespace: `hostname` inside
    must read the sandbox's own name, never the box's (a friend's engine runs here)."""
    import socket

    repo_copy = tmp_path / "repo"
    repo_copy.mkdir()
    _skip_if_bwrap_unusable()
    if socket.gethostname() == "sandbox":
        pytest.skip("already inside a sandbox, whose name is the one this test expects")
    cmd = ["/usr/bin/sh", "-c", "cat /proc/sys/kernel/hostname; uname -n"]
    result = subprocess.run(sandbox.bwrap_argv(cmd, repo_copy), capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["sandbox", "sandbox"]


def test_writing_to_the_origin_repo_instead_of_the_clone_is_refused(tmp_path):
    """`bwrap_argv` is built from `repo_copy` alone; the origin repo a bench
    run cloned from must not be reachable by absolute path from inside."""
    origin = tmp_path / "origin"
    origin.mkdir()
    (origin / "sentinel.txt").write_text("original\n")
    repo_copy = tmp_path / "copy"
    repo_copy.mkdir()

    argv = sandbox.bwrap_argv(["true"], repo_copy)
    assert not any(str(origin) in a for a in argv), "the origin path is never named in the argv"

    _skip_if_bwrap_unusable()
    cmd = ["/usr/bin/sh", "-c", f"echo tampered > {origin}/sentinel.txt"]
    result = subprocess.run(sandbox.bwrap_argv(cmd, repo_copy), capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert origin.joinpath("sentinel.txt").read_text() == "original\n", "the origin must be untouched"


def test_a_detached_process_does_not_outlive_the_sandboxed_run(tmp_path):
    """`--die-with-parent` plus `--unshare-pid` means bwrap is the pid-1 of
    its own namespace: when the run's initial process exits, the whole
    namespace is torn down, killing even a grandchild that double-forked to
    detach from it — `setsid` is exactly that detach attempt."""
    repo_copy = tmp_path / "repo"
    repo_copy.mkdir()
    argv = sandbox.bwrap_argv(["true"], repo_copy)
    assert "--die-with-parent" in argv
    assert "--unshare-pid" in argv

    _skip_if_bwrap_unusable()
    heartbeat = repo_copy / "heartbeat.txt"
    cmd = [
        "/usr/bin/sh", "-c",
        "(setsid sh -c 'sleep 2 && echo alive > /repo/heartbeat.txt' "
        "</dev/null >/dev/null 2>&1 &) ; exit 0",
    ]
    result = subprocess.run(sandbox.bwrap_argv(cmd, repo_copy), capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, "the initial process itself exits cleanly"
    time.sleep(3)
    assert not heartbeat.exists(), "a process left behind by the run must not survive it"


def test_an_xvfb_starts_inside_the_sandbox(tmp_path):
    """The sandbox has no GPU device nodes, yet glvnd still picks NVIDIA's EGL
    vendor when the host has one, and Xvfb's GLX init segfaults in it: a lane
    task whose tests start an Xvfb then sees them skip (split10, 2026-11-14)."""
    for tool in ("Xvfb", "xdotool"):
        if shutil.which(tool) is None:
            pytest.skip(f"{tool} is not installed")
    _skip_if_bwrap_unusable()
    cmd = [
        "/bin/sh", "-c",
        "Xvfb :91 -screen 0 640x480x24 2>/dev/null & "
        "for i in 1 2 3 4 5 6 7 8 9 10; do DISPLAY=:91 xdotool getdisplaygeometry 2>/dev/null && break; sleep 0.5; done; "
        "kill $! 2>/dev/null",
    ]
    result = subprocess.run(sandbox.bwrap_argv(cmd, tmp_path), capture_output=True, text=True, timeout=30)
    assert result.stdout.split()[:2] == ["640", "480"], result.stderr


def test_the_repos_own_venv_imports_its_package_inside(tmp_path):
    """uv installs the repo editable, so its `.pth` names the copy's host path, and a venv's
    scripts start with that path too; the sandbox mounts the copy at /repo. An agent that
    typed `python -m pytest` got the host's bare interpreter, and `.venv/bin/python` could not
    import the package: the bench's agents spent cells on pip retries until the run monitor
    stopped them (2026-11-17)."""
    repo_copy = tmp_path / "repo"
    (repo_copy / "src" / "toypkg").mkdir(parents=True)
    (repo_copy / "src" / "toypkg" / "__init__.py").write_text("NAME = 'toy'\n")
    subprocess.run(["/usr/bin/python3", "-m", "venv", "--without-pip", str(repo_copy / ".venv")], check=True)
    site = next((repo_copy / ".venv" / "lib").glob("python*/site-packages"))
    (site / "_editable_impl_toypkg.pth").write_text(f"{repo_copy / 'src'}\n")
    (repo_copy / ".venv" / "bin" / "toy").write_text(
        f"#!{repo_copy / '.venv' / 'bin' / 'python'}\nimport toypkg; print(toypkg.NAME)\n")
    (repo_copy / ".venv" / "bin" / "toy").chmod(0o755)
    argv = sandbox.bwrap_argv(["true"], repo_copy)
    assert argv[argv.index("PATH") + 1].startswith(f"{sandbox.SANDBOX_ROOT}/.venv/bin:")

    _skip_if_bwrap_unusable()
    for cmd in (["python", "-c", "import toypkg; print(toypkg.NAME)"], ["toy"]):
        result = subprocess.run(sandbox.bwrap_argv(["/usr/bin/env", *cmd], repo_copy),
                                check=False, capture_output=True, text=True, timeout=10)
        assert (result.returncode, result.stdout.strip()) == (0, "toy"), result.stderr


def test_micromamba_is_on_the_path_and_runs_the_copy_it_fetched(tmp_path):
    """A local model handed the two-step micromamba download saved the archive as the
    program, got "Exec format error" and gave up on installing (2026-12-02); the command
    is on every sandbox's PATH instead, and runs the copy it fetched into the throwaway home."""
    repo_copy = tmp_path / "repo"
    repo_copy.mkdir()
    _skip_if_bwrap_unusable()
    fetched = "mkdir -p ~/.cache/hai-micromamba/bin && printf '#!/bin/sh\\necho fetched \"$@\"\\n' > ~/.cache/hai-micromamba/bin/micromamba && chmod +x ~/.cache/hai-micromamba/bin/micromamba"
    result = subprocess.run(sandbox.bwrap_argv(["/bin/sh", "-c", f"{fetched} && command -v micromamba && micromamba create -y"], repo_copy),
                            check=False, capture_output=True, text=True, timeout=10)
    assert result.stdout.split("\n")[:2] == [f"{sandbox.SANDBOX_TOOLS}/micromamba", "fetched create -y"], result.stderr


# A program run inside: reports whether it starts dumpable, whether a crash handler is
# installed, and what its fatal-signal path leaves, without crashing (the signal stays blocked).
CRASH_PROBE = r"""
#include <signal.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <unistd.h>
int main(void) {
    struct sigaction sa;
    sigaction(SIGSEGV, NULL, &sa);
    printf("start=%d handler=%d\n", prctl(PR_GET_DUMPABLE), sa.sa_handler != SIG_DFL);
    sigset_t block;
    sigemptyset(&block);
    sigaddset(&block, SIGSEGV);
    sigprocmask(SIG_BLOCK, &block, NULL);
    if (sa.sa_handler != SIG_DFL) sa.sa_handler(SIGSEGV);
    printf("after=%d\n", prctl(PR_GET_DUMPABLE));
    fflush(stdout);
    _exit(0);
}
"""


def test_a_crash_inside_never_reaches_the_desktops_crash_handler(tmp_path):
    """The seventh lane run's agent crashed its own program 16 times in one night, and each
    crash went through systemd-coredump to KDE's DrKonqi on the owner's desktop (2026-12-04);
    no core-size limit stops that hand-off. Every program inside makes itself non-dumpable as
    a fatal signal arrives, so the kernel never calls core_pattern; until then it stays
    dumpable, because a non-dumpable program is one gdb cannot read."""
    if shutil.which("cc") is None:
        pytest.skip("no C compiler to build the probe")
    repo_copy = tmp_path / "repo"
    repo_copy.mkdir()
    (repo_copy / "probe.c").write_text(CRASH_PROBE)
    subprocess.run(["cc", "-o", str(repo_copy / "probe"), str(repo_copy / "probe.c")], check=True)
    _skip_if_bwrap_unusable()
    result = subprocess.run(sandbox.bwrap_argv([f"{sandbox.SANDBOX_ROOT}/probe"], repo_copy),
                            check=False, capture_output=True, text=True, timeout=10)
    assert result.stdout.split() == ["start=1", "handler=1", "after=0"], result.stderr
