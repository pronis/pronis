"""``install.sh`` on a box that is not this one.

The real run is driven against a fake ``$HOME`` and fake checkouts, with ``uv``
and ``systemctl`` stubbed on ``PATH`` — the two commands that would otherwise
reach the network or the owner's live session bus. Everything else is the real
script: the real token mint, the real ``machine/boot/install.sh``, the real
engine config, the real ``hai-doctor``.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "machine" / "install" / "install.sh"
UNITS = ROOT / "machine" / "boot" / "units"
REPO_NAMES = (
    "EvolveJarvis", "hai-context", "hai-surface", "hai-senses",
    "hai-voice", "hai-texting", "hai-research", "hai-hands",
)


def stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def box(tmp_path: Path) -> dict:
    """A fresh account: an empty home, a stub PATH, and no checkouts yet."""
    home = tmp_path / "home"
    home.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    stub(bin_dir, "uv", f'echo "uv $*" >> {calls}\n'
                        '[ "${1:-}" = "--version" ] && echo "uv 0.0.0-stub"\nexit 0')
    stub(bin_dir, "systemctl", f'echo "systemctl $*" >> {calls}\nexit 0')
    env = dict(os.environ)
    env.update(
        HOME=str(home), PATH=f"{bin_dir}:{env['PATH']}", HAI_REPOS=str(tmp_path / "repos"),
        HAI_DOCTOR_JSON=str(tmp_path / "doctor-last.json"),
    )
    env.pop("HAI_TOKEN_FILE", None)
    # A fake box has to be fake in every variable that decides where a file
    # lands. OpenJarvis resolves its config dir as $OPENJARVIS_HOME >
    # $XDG_DATA_HOME/openjarvis > ~/.openjarvis, so leaving either inherited
    # sends install.sh's engine config into the real home even though HOME is
    # redirected — on Arch/Omarchy, where XDG_DATA_HOME is exported, that is
    # every run.
    env.pop("XDG_DATA_HOME", None)
    env.pop("OPENJARVIS_HOME", None)
    # Same hole one variable over: machine/boot/install.sh installs units into
    # "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user", so an inherited
    # XDG_CONFIG_HOME symlinks this test's units into the owner's live systemd
    # instead of the fake box.
    env.pop("XDG_CONFIG_HOME", None)
    return {"home": home, "env": env, "repos": tmp_path / "repos", "calls": calls}


def install(box: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(INSTALL), *args], env=box["env"], capture_output=True, text=True, timeout=180
    )


def make_checkouts(box: dict) -> None:
    """Checkouts as Syncthing leaves them: real git repos with no origin."""
    for name in REPO_NAMES:
        repo = box["repos"] / name
        repo.mkdir(parents=True)
        (repo / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n', encoding="utf-8")
        subprocess.run(["git", "init", "--quiet", str(repo)], check=True)


def test_dry_run_prints_every_action_and_executes_none(box: dict) -> None:
    result = install(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    out = result.stdout

    for name in REPO_NAMES:
        assert f"would: git clone --branch " in out
        assert f"{box['repos']}/{name}\n" in out or f"{box['repos']}/{name} " in out
        assert f"would: cd {box['repos']}/{name} && " in out
    assert out.count("uv sync --locked --python 3.12") == len(REPO_NAMES)
    assert "would: umask 077 && python3 -c" in out
    assert str(box["home"] / ".config" / "hai" / "token") in out
    assert f"would: sh {ROOT}/machine/boot/install.sh" in out
    assert 'host = "http://127.0.0.1:18701"' in out
    assert f"would: {ROOT}/machine/doctor/hai-doctor" in out
    assert "nothing was written" in out

    # The whole point of the mode: an empty home is still empty afterwards.
    assert list(box["home"].rglob("*")) == []
    assert not box["repos"].exists()
    # uv was asked its version and nothing else — that probe is the only call.
    assert box["calls"].read_text(encoding="utf-8").split() == ["uv", "--version"]


def test_real_run_installs_the_whole_box_then_says_unchanged(box: dict) -> None:
    make_checkouts(box)
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr

    token = box["home"] / ".config" / "hai" / "token"
    secret = token.read_text(encoding="utf-8")
    assert re.fullmatch(r"[0-9a-f]{64}", secret), secret
    assert stat.S_IMODE(token.stat().st_mode) == 0o600
    # The one secret is never echoed by the installer that minted it.
    assert secret not in first.stdout

    config = box["home"] / ".openjarvis" / "config.toml"
    assert 'host = "http://127.0.0.1:18701"' in config.read_text(encoding="utf-8")

    units = box["home"] / ".config" / "systemd" / "user"
    assert sorted(p.name for p in units.iterdir()) == sorted(
        p.name for p in UNITS.iterdir() if not p.name.startswith(".")
    )

    calls = box["calls"].read_text(encoding="utf-8").splitlines()
    # EvolveJarvis alone carries `--extra server`: without it `jarvis serve`
    # exits 1 with "Server dependencies not installed" and hai-gateway.service
    # crash-loops, while every other command in the repo works fine — so the
    # gap only shows on a box nobody ever ran the extra on by hand.
    assert [c for c in calls if c.startswith("uv sync")] == [
        "uv sync --locked --python 3.12 --extra server"
    ] + ["uv sync --locked --python 3.12"] * (len(REPO_NAMES) - 1)
    assert "systemctl --user daemon-reload" in calls
    # No checkout had an origin, so nothing was fetched and nothing was cloned.
    assert "no origin remote" in first.stdout
    assert "git clone" not in first.stdout
    # hai-doctor ran last, and it read the token this run minted.
    assert first.stdout.index("6/6  hai-doctor") > first.stdout.index("4/6  shared local token")
    assert f"{token}: 64 bytes, mode 0600" in first.stdout

    second = install(box)
    assert second.returncode == 0, second.stdout + second.stderr
    assert f"{token} exists and is non-empty — unchanged" in second.stdout
    assert f"{config} already points the engine at http://127.0.0.1:18701 — unchanged" in second.stdout
    assert token.read_text(encoding="utf-8") == secret


def test_existing_engine_config_is_never_overwritten(box: dict) -> None:
    make_checkouts(box)
    config = box["home"] / ".openjarvis" / "config.toml"
    config.parent.mkdir(parents=True)
    original = '[engine.llamacpp]\nhost = "http://127.0.0.1:8080"\n'
    config.write_text(original, encoding="utf-8")

    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text(encoding="utf-8") == original
    assert "not overwritten" in result.stdout


def test_a_missing_checkout_stops_the_sync_instead_of_resolving_fresh(box: dict) -> None:
    make_checkouts(box)
    (box["repos"] / "hai-senses" / "pyproject.toml").unlink()
    result = install(box)
    assert result.returncode == 1
    assert "has no pyproject.toml" in result.stderr


def test_unknown_option_is_refused(box: dict) -> None:
    result = install(box, "--yolo")
    assert result.returncode == 2
    assert "unknown option" in result.stderr


def test_help_needs_no_box_at_all() -> None:
    result = subprocess.run(["sh", str(INSTALL), "--help"], capture_output=True, text=True)
    assert result.returncode == 0
    assert "--dry-run" in result.stdout
