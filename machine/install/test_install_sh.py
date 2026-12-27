"""install.sh's --trust flag: the printed TOML is trust.py's own
security_toml, never a shell-side copy of the table.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "machine" / "install" / "install.sh"

sys.path.insert(0, str(ROOT / "background"))
from trust import Dial, budget_for  # noqa: E402


def test_dry_run_trust_flag_prints_the_dials_own_approval_bars(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cargo = bin_dir / "cargo"  # as the Rust test below: the box's own toolchain is not this test's
    cargo.write_text("#!/bin/sh\necho cargo 1.94.1\n")
    cargo.chmod(0o755)
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    # See test_install.py's `box` fixture: HOME alone does not redirect the
    # engine config, OpenJarvis prefers $OPENJARVIS_HOME/$XDG_DATA_HOME.
    env.pop("XDG_DATA_HOME", None)
    env.pop("OPENJARVIS_HOME", None)
    env.pop("XDG_CONFIG_HOME", None)
    result = subprocess.run(
        ["sh", str(INSTALL), "--dry-run", "--trust", "observer"],
        env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    bars = budget_for(Dial.OBSERVER).approval_bars
    assert f'autonomous = "{bars.autonomous}"' in result.stdout
    assert 'autonomous = "none"' in result.stdout


def test_missing_cairo_headers_fail_the_hands_install_hook_with_the_apt_line(tmp_path: Path) -> None:
    """The pygobject build dependencies belong to the hands addon: its hook checks them before syncing."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # A pkg-config that answers "not installed" for everything, which is what a
    # stock desktop's missing libcairo2-dev looks like.
    stub = bin_dir / "pkg-config"
    stub.write_text("#!/bin/sh\nexit 1\n")
    stub.chmod(0o755)
    uv = bin_dir / "uv"
    uv.write_text(f"#!/bin/sh\necho ran > {tmp_path}/uv-ran\n")
    uv.chmod(0o755)
    hook = INSTALL.parents[2] / "hands" / "scripts" / "addon-install.sh"
    result = subprocess.run(
        ["sh", str(hook)], env=dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}"),
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 1, result.stdout
    assert "libcairo2-dev libgirepository1.0-dev" in result.stderr
    assert not (tmp_path / "uv-ran").exists(), "the sync ran before the check"


def test_the_core_install_no_longer_checks_pygobject_headers(tmp_path: Path) -> None:
    """A box without the hands addon needs no cairo headers, so the installer's step 1 stays silent about them."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "pkg-config"
    stub.write_text("#!/bin/sh\nexit 1\n")
    stub.chmod(0o755)
    result = _dry_run(tmp_path, f"{bin_dir}:{os.environ['PATH']}")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "pygobject" not in result.stdout + result.stderr


def _dry_run(tmp_path: Path, path: str) -> subprocess.CompletedProcess:
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ, PATH=path, HOME=str(home), PRONIS_REPOS=str(tmp_path / "repos"))
    for key in ("XDG_DATA_HOME", "OPENJARVIS_HOME", "XDG_CONFIG_HOME"):
        env.pop(key, None)
    return subprocess.run(
        ["sh", str(INSTALL), "--dry-run"], env=env, capture_output=True, text=True, timeout=60
    )


def test_the_rust_memory_extension_is_rebuilt_after_every_engine_sync(tmp_path: Path) -> None:
    """`uv sync` deletes openjarvis_rust; without the rebuild the document tier
    never opens (MemoryBackendUnavailable at every gateway start, 2026-09-27)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cargo = bin_dir / "cargo"
    cargo.write_text("#!/bin/sh\necho cargo 1.94.1\n")
    cargo.chmod(0o755)
    result = _dry_run(tmp_path, f"{bin_dir}:{os.environ['PATH']}")
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    sync = next(i for i, l in enumerate(lines) if "EvolveJarvis" in l and "sync --locked" in l)
    build = lines[sync + 1]
    assert "maturin develop --release -m rust/crates/openjarvis-python/Cargo.toml" in build
    assert "run --no-sync" in build  # a plain `uv run` re-syncs and drops the extras
    assert f"PATH={bin_dir}:" in build


def test_a_current_rust_extension_is_not_rebuilt(tmp_path: Path) -> None:
    """Every install recompiled 140+ crates (2026-10-22) though rust/ had not
    changed; a build matching the stamp is kept, a stale one rebuilt."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cargo = bin_dir / "cargo"
    cargo.write_text("#!/bin/sh\necho cargo 1.94.1\n")
    cargo.chmod(0o755)
    engine = tmp_path / "repos" / "EvolveJarvis"
    (engine / "rust").mkdir(parents=True)
    (engine / "rust" / "lib.rs").write_text("")
    git = ["git", "-C", str(engine), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(engine)], check=True)
    subprocess.run([*git, "add", "rust"], check=True)
    subprocess.run([*git, "commit", "-qm", "rust"], check=True)
    tree = subprocess.run([*git, "rev-parse", "HEAD:rust"], check=True,
                          capture_output=True, text=True).stdout.strip()
    venv = engine / ".venv"
    (venv / "lib" / "python3.12" / "site-packages" / "openjarvis_rust").mkdir(parents=True)
    (venv / ".rust-build").write_text(tree + "\n")

    def maturin_lines() -> list[str]:
        result = _dry_run(tmp_path, f"{bin_dir}:{os.environ['PATH']}")
        assert result.returncode == 0, result.stderr
        assert "EvolveJarvis" in result.stdout and "sync --locked" in result.stdout
        return [l for l in result.stdout.splitlines() if "maturin develop" in l]

    assert maturin_lines() == []
    shutil.rmtree(tmp_path / "home")
    (venv / ".rust-build").write_text("0" * 40 + "\n")
    assert len(maturin_lines()) == 1


def test_missing_cargo_fails_in_step_1_with_the_rustup_line(tmp_path: Path) -> None:
    # A distro cargo sits in /usr/bin beside sh itself, so a directory holding cargo
    # is replaced by links to everything in it but cargo, never dropped.
    dirs = []
    for i, d in enumerate(os.environ["PATH"].split(":")):
        if not (Path(d) / "cargo").exists():
            dirs.append(d)
            continue
        copy = tmp_path / f"path{i}"
        copy.mkdir()
        for entry in Path(d).iterdir():
            if entry.name != "cargo":
                (copy / entry.name).symlink_to(entry)
        dirs.append(str(copy))
    path = ":".join(dirs)
    result = _dry_run(tmp_path, path)
    assert result.returncode == 1, result.stdout
    assert "sh.rustup.rs" in result.stderr
    assert "2/6" not in result.stdout


def _with_nvidia_smi(tmp_path: Path, listing: str) -> str:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    smi = bin_dir / "nvidia-smi"
    smi.write_text(f"#!/bin/sh\n{listing}\n")
    smi.chmod(0o755)
    cargo = bin_dir / "cargo"
    cargo.write_text("#!/bin/sh\necho cargo 1.94.1\n")
    cargo.chmod(0o755)
    return f"{bin_dir}:{os.environ['PATH']}"


def test_a_gpu_box_syncs_voice_with_the_gpu_group_and_enables_the_socket(tmp_path: Path) -> None:
    result = _dry_run(tmp_path, _with_nvidia_smi(tmp_path, "echo 'GPU 0: NVIDIA RTX (UUID: x)'"))
    assert result.returncode == 0, result.stderr
    voice = [l for l in result.stdout.splitlines() if "/repos/voice " in l and "sync --locked" in l and ".venv-live" not in l]
    assert len(voice) == 1 and "--group gpu" in voice[0], voice
    assert "systemctl --user enable pronis-whisper.socket" in result.stdout
    assert "GPU transcription is skipped" not in result.stdout


def test_a_driver_updated_but_not_rebooted_keeps_the_gpu_group(tmp_path: Path) -> None:
    """2026-12-05: until the reboot nvidia-smi only errors, and each setup run removed the GPU engine."""
    error = "echo 'Failed to initialize NVML: Driver/library version mismatch'; exit 18"
    result = _dry_run(tmp_path, _with_nvidia_smi(tmp_path, error))
    assert result.returncode == 0, result.stderr
    voice = [l for l in result.stdout.splitlines() if "/repos/voice " in l and "sync --locked" in l and ".venv-live" not in l]
    assert len(voice) == 1 and "--group gpu" in voice[0], voice


def test_a_box_without_a_gpu_skips_gpu_transcription_in_one_line(tmp_path: Path) -> None:
    result = _dry_run(tmp_path, _with_nvidia_smi(tmp_path, "echo 'No devices were found'"))
    assert result.returncode == 0, result.stderr
    voice = [l for l in result.stdout.splitlines() if "/repos/voice " in l and "sync --locked" in l and ".venv-live" not in l]
    assert len(voice) == 1 and "--group gpu" not in voice[0], voice
    assert "pronis-whisper" not in result.stdout.replace("GPU transcription is skipped", "")
    assert result.stdout.count("GPU transcription is skipped") == 1


def test_an_oom_kill_in_a_tab_no_longer_ends_the_whole_tab(tmp_path: Path) -> None:
    result = _dry_run(tmp_path, os.environ["PATH"])
    assert result.returncode == 0, result.stderr
    assert "would: write " + str(tmp_path / "home/.config/systemd/user/tmux-spawn-.scope.d/oom-policy.conf") in result.stdout


def test_voice_engines_sync_only_when_ticked_or_already_there(tmp_path: Path) -> None:
    """Voice is an optional companion (1.7 GB): a fresh box gets a note, not the download."""
    path = _with_nvidia_smi(tmp_path, "echo 'No devices were found'")
    fresh = _dry_run(tmp_path, path)
    assert fresh.returncode == 0, fresh.stderr
    assert ".venv-live" not in fresh.stdout
    assert fresh.stdout.count("voice not installed (optional, 1.7 GB)") == 1

    home = tmp_path / "ticked"
    (home / ".config/pronis").mkdir(parents=True)
    (home / ".config/pronis/companions").write_text("obsidian voice\n")
    env = dict(os.environ, PATH=path, HOME=str(home), PRONIS_REPOS=str(tmp_path / "repos"))
    for key in ("XDG_DATA_HOME", "OPENJARVIS_HOME", "XDG_CONFIG_HOME"):
        env.pop(key, None)
    ticked = subprocess.run(["sh", str(INSTALL), "--dry-run"], env=env, capture_output=True, text=True, timeout=60)
    assert ticked.returncode == 0, ticked.stderr
    live = [l for l in ticked.stdout.splitlines() if "UV_PROJECT_ENVIRONMENT=.venv-live" in l]
    assert len(live) == 1 and "--group live --group stt" in live[0], live
    assert "voice not installed" not in ticked.stdout
    fetch = [l for l in ticked.stdout.splitlines() if "whisper.load(); sherpa_onnx.load(); kokoro.load()" in l]
    assert len(fetch) == 1, "Talk runs offline: install must fetch the voice weights"
    assert "whisper.load()" not in fresh.stdout


def _dry_run_with(tmp_path: Path, sessions: Path) -> subprocess.CompletedProcess:
    """A dry run with a fake cargo and `sessions` as the box's desktop-session directory."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cargo = bin_dir / "cargo"
    cargo.write_text("#!/bin/sh\necho cargo 1.94.1\n")
    cargo.chmod(0o755)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", HOME=str(home),
               PRONIS_REPOS=str(tmp_path / "repos"), PRONIS_DESKTOP_SESSIONS=str(sessions))
    for key in ("XDG_DATA_HOME", "OPENJARVIS_HOME", "XDG_CONFIG_HOME"):
        env.pop(key, None)
    return subprocess.run(["sh", str(INSTALL), "--dry-run"], env=env, capture_output=True, text=True, timeout=60)


def test_a_box_with_no_desktop_session_masks_the_avatar_window(tmp_path: Path) -> None:
    """A server VM restarted pronis-window every 2 s, 1,700+ times (VM report, 2026-11-18)."""
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    result = _dry_run_with(tmp_path, sessions)
    assert result.returncode == 0, result.stderr
    assert "systemctl --user mask --force pronis-window.service" in result.stdout


def test_a_desktop_box_keeps_the_avatar_window(tmp_path: Path) -> None:
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / "plasma.desktop").write_text("[Desktop Entry]\n")
    result = _dry_run_with(tmp_path, sessions)
    assert result.returncode == 0, result.stderr
    assert "pronis-window" not in result.stdout


def test_a_box_without_anneal_installs_it_before_the_gateway_needs_it(tmp_path: Path) -> None:
    """pronis-gateway.service crash-looped on a fresh VM: anneal-memory is a companion nobody ticked."""
    result = _dry_run_with(tmp_path, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "companions.py add anneal && " in result.stdout


def test_a_box_with_shared_memory_off_is_not_given_anneal_back(tmp_path: Path) -> None:
    for name, text in ((".config/pronis/addons", "research"), (".local/state/pronis/addons-seen", "memory research")):
        path = tmp_path / "home" / name
        path.parent.mkdir(parents=True)
        path.write_text(text)
    result = _dry_run_with(tmp_path, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "companions.py add anneal" not in result.stdout



def _closing_ssh_hint(ssh_connection: str | None) -> str:
    """Run install.sh's closing SSH block alone: a dry run exits before the closing lines."""
    text = INSTALL.read_text(encoding="utf-8")
    marker = "# Over SSH (a VM, a box with no screen)"
    assert marker in text, "the SSH block's marker comment moved"
    env = {k: v for k, v in os.environ.items() if k != "SSH_CONNECTION"}
    env["USER"] = "hai"
    if ssh_connection:
        env["SSH_CONNECTION"] = ssh_connection
    return subprocess.run(["sh", "-c", text[text.index(marker):]], env=env, capture_output=True,
                          text=True, check=True, timeout=10).stdout


def test_an_install_over_ssh_ends_with_the_tunnel_to_the_cockpit() -> None:
    """A VM reached over SSH has no desktop for xdg-open; the cockpit opens on the person's own machine."""
    import shlex
    out = _closing_ssh_hint("10.0.2.2 50000 10.0.2.15 22")
    tunnel = next(l for l in out.splitlines() if l.strip().startswith("ssh -N"))
    assert shlex.split(tunnel) == ["ssh", "-N", "-L", "18704:127.0.0.1:18704", "-L", "18700:127.0.0.1:18700",
                                   "hai@<this", "box>"]
    assert 'xdg-open "http://127.0.0.1:18704/?token=$(ssh hai@<this box> cat .config/pronis/tokens/cockpit)"' in out
    assert "run-in-a-vm.md" in out


def test_a_local_install_prints_no_tunnel() -> None:
    assert _closing_ssh_hint(None) == ""


def _copy_of_the_installer(tmp_path: Path, name: str, git: str) -> Path:
    """A checkout holding just what install.sh reads before its first step; `git` is `.git`'s kind."""
    copy = tmp_path / name
    (copy / "machine" / "install").mkdir(parents=True)
    (copy / "machine" / "boot").mkdir()
    shutil.copy(INSTALL, copy / "machine" / "install" / "install.sh")
    shutil.copy(ROOT / "machine" / "boot" / "journal-tee.sh", copy / "machine" / "boot")
    shutil.copy(ROOT / "NAME", copy / "NAME")
    if git == "worktree":
        (copy / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n")
    else:
        (copy / ".git").mkdir()
    return copy


def _install_from(copy: Path, home: Path, **extra: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, HOME=str(home), PRONIS_GIT_BASE="https://example.invalid", **extra)
    for key in ("XDG_DATA_HOME", "OPENJARVIS_HOME", "XDG_CONFIG_HOME"):
        env.pop(key, None)
    return subprocess.run(
        ["sh", str(copy / "machine" / "install" / "install.sh"), "--dry-run"],
        env=env, capture_output=True, text=True, timeout=60,
    )


def test_a_worktree_never_takes_over_a_box_whose_root_is_another_checkout(tmp_path: Path) -> None:
    # 2026-12-09: install.sh run from a peer's rename worktree repointed the live root link and
    # every unit at a checkout with no engine, and every Claude hook on the box failed.
    home = tmp_path / "home"
    live = _copy_of_the_installer(tmp_path, "pronis", "repo")
    (home / ".local" / "share" / "pronis").mkdir(parents=True)
    (home / ".local" / "share" / "pronis" / "root").symlink_to(live)
    worktree = _copy_of_the_installer(tmp_path, "pronis-f5", "worktree")

    refused = _install_from(worktree, home)
    assert refused.returncode != 0
    assert "is a git worktree" in refused.stderr and str(live) in refused.stderr
    assert "== 1/" not in refused.stdout

    # The box's own checkout, a box with no root yet, and an explicit override all go on.
    assert "is a git worktree" not in _install_from(live, home).stderr
    assert "is a git worktree" not in _install_from(worktree, tmp_path / "fresh").stderr
    assert "is a git worktree" not in _install_from(worktree, home, PRONIS_INSTALL_FROM_WORKTREE="1").stderr


def test_a_fresh_box_starts_in_privacy_mode_for_the_cloud_only(tmp_path: Path) -> None:
    """Privacy mode ships on (owner, 2026-12-11, D.199): a box with no token yet gets
    `PRONIS_CONTEXT_LOCAL_ONLY=cloud` in the file context's unit reads, said in the output."""
    result = _dry_run_with(tmp_path, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "PRONIS_CONTEXT_LOCAL_ONLY=cloud" in result.stdout
    assert "privacy mode is on" in result.stdout


def test_an_installed_box_keeps_its_privacy_setting(tmp_path: Path) -> None:
    """No invisible changes: a box that already has its tokens is never switched on."""
    tokens = tmp_path / "home" / ".config" / "hai" / "tokens"
    tokens.mkdir(parents=True)
    (tokens / "gateway").write_text("secret")
    result = _dry_run_with(tmp_path, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "PRONIS_CONTEXT_LOCAL_ONLY=cloud" not in result.stdout
    assert "privacy mode is off on this box" in result.stdout  # how to turn it on is named


def test_the_privacy_file_is_written_before_any_token_is_minted(tmp_path: Path) -> None:
    """A first run that mints `gateway` and dies before the privacy file leaves a rerun that
    reads the box as installed, and it would stay off. The file comes first."""
    result = _dry_run_with(tmp_path, tmp_path)
    assert result.returncode == 0, result.stderr
    privacy, token = (result.stdout.find(s) for s in ("PRONIS_CONTEXT_LOCAL_ONLY=cloud", "token_hex"))
    assert 0 <= privacy < token


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is what the state is written into")
def test_the_key_prompt_marks_the_cockpit_tab_waiting_then_working(tmp_path: Path) -> None:
    """A setup run that had stopped to ask for the key looked like one still working."""
    text = INSTALL.read_text(encoding="utf-8")
    start = text.index("  # The cockpit's tab shows amber while this waits")
    block = text[start:text.index("  unset CLOUD_KEY", start)]
    script = tmp_path / "prompt.sh"
    script.write_text(f"set -eu\nnote() {{ echo \"$*\"; }}\nROOT='{ROOT}'\nCLOUD_CRED='{tmp_path}/key'\n{block}\nsleep 60\n")
    folder = tempfile.mkdtemp(prefix="ps-")  # short: a unix socket path is capped near 108 bytes
    tmux = ["tmux", "-S", f"{folder}/s", "-f", "/dev/null"]

    def wait_for(state: str) -> None:
        deadline = time.monotonic() + 10
        while (seen := subprocess.run([*tmux, "show-options", "-pqv", "-t", "t", "@hai_state"],
                                      capture_output=True, text=True, timeout=5).stdout.strip()) != state:
            assert time.monotonic() < deadline, f"{seen!r}, not {state!r}"
            time.sleep(0.05)

    try:
        subprocess.run([*tmux, "new-session", "-d", "-s", "t", "-e", f"PRONIS_PANE_STATE_LOG={folder}/log",
                        "sh", str(script)], check=True, timeout=5)
        wait_for("waiting")
        subprocess.run([*tmux, "send-keys", "-t", "t", "a-key", "Enter"], check=True, timeout=5)
        wait_for("working")
    finally:
        subprocess.run([*tmux, "kill-server"], capture_output=True, timeout=5)
        shutil.rmtree(folder, ignore_errors=True)


def test_marking_the_tab_prints_nothing_on_a_box_with_no_state_folder_yet(tmp_path: Path) -> None:
    """A fresh box showed "cannot create .../pane_state.log" right above the key prompt."""
    done = subprocess.run(
        ["sh", str(ROOT / "machine" / "policy" / "pane_state.sh"), "waiting"],
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TMUX_PANE": "%0", "TMUX": f"{tmp_path}/none,1,0"},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
