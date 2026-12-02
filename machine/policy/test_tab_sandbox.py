"""tab_sandbox.py: what a sandboxed cockpit tab can see, reach and relay."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tab_sandbox

MODELS = "providers:\n  hai:\n    baseUrl: http://127.0.0.1:18701/v1\n  far:\n    baseUrl: https://example.org/v1\n"


def test_the_profile_is_the_one_the_command_names():
    home = Path("/h")
    assert tab_sandbox.profile_dir(["omp", "--profile", "hai", "-p", "x"], home) == home / ".omp/profiles/hai"
    assert tab_sandbox.profile_dir(["omp", "--profile=cloud"], home) == home / ".omp/profiles/cloud"
    assert tab_sandbox.profile_dir(["omp"], home) == home / ".omp/agent"


def test_only_the_models_loopback_port_and_the_gate_are_bridged(tmp_path):
    (tmp_path / "agent").mkdir()
    (tmp_path / "agent" / "models.yml").write_text(MODELS)
    assert tab_sandbox.ports(tmp_path, {}) == [8000, 18701]
    assert tab_sandbox.ports(tmp_path, {"HAI_POLICY_URL": "http://127.0.0.1:8123"}) == [8123, 18701]


def test_a_key_in_the_tabs_environment_stays_outside():
    passed = [k for k in ("TERM", "LANG", "LC_ALL", "TMUX_PANE", "HAI_TOKEN", "HAI_POLICY_URL", "HAI_MEMORY_TOOLS",
                          "OMP_SKIP_SETUP", "HAI_SURFACE_UPSTREAM_KEY", "OPENROUTER_API_KEY", "TMUX", "SSH_AUTH_SOCK")
              if tab_sandbox.PASSED.match(k)]
    assert passed == ["TERM", "LANG", "LC_ALL", "TMUX_PANE", "HAI_TOKEN", "HAI_POLICY_URL", "HAI_MEMORY_TOOLS",
                      "OMP_SKIP_SETUP"]


def test_a_profile_file_linked_into_a_checkout_is_mounted_at_the_links_path(tmp_path):
    home, checkout = tmp_path / "home", tmp_path / "checkout"
    profile = home / ".omp" / "profiles" / "hai" / "agent"
    profile.mkdir(parents=True)
    checkout.mkdir()
    (checkout / "models.yml").write_text(MODELS)
    (profile / "models.yml").symlink_to(tmp_path / "old-name" / "models.yml")  # a path that moved
    (tmp_path / "old-name").symlink_to(checkout)
    ro, rw = tab_sandbox.binds(["omp", "--profile", "hai"], home, home)
    assert rw == [(profile.parent, str(profile.parent))]
    assert ((checkout / "models.yml").resolve(), str(tmp_path / "old-name" / "models.yml")) in ro


def test_the_relay_runs_pane_state_verbs_and_nothing_else(tmp_path, monkeypatch):
    seen = tmp_path / "seen"
    script = tmp_path / "pane_state.sh"
    script.write_text(f'#!/bin/sh\necho "$* $(cat)" >> {seen}\n')
    monkeypatch.setattr(tab_sandbox, "PANE_STATE", script)
    relay = tmp_path / "relay"
    relay.write_text("\n".join([
        json.dumps({"args": ["working"]}),
        json.dumps({"args": ["session"], "input": '{"session_id": "a"}'}),
        json.dumps({"args": ["name"]}),
        json.dumps({"args": ["done", "; rm -rf ~"]}),
        "not json",
        json.dumps({"args": ["done"]}),
    ]) + "\n")
    stop = threading.Event()
    thread = threading.Thread(target=tab_sandbox.relay, args=(relay, {}, stop))
    thread.start()
    for _ in range(50):
        if seen.exists() and seen.read_text().count("\n") >= 3:
            break
        stop.wait(0.1)
    stop.set()
    thread.join()
    assert seen.read_text().splitlines() == ["working ", 'session {"session_id": "a"}', "done "]


@pytest.mark.skipif(shutil.which("bwrap") is None, reason="needs bwrap")
def test_the_agent_gets_its_folder_and_none_of_the_home(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    probe = 'echo "$HOME"; ls -A "$HOME/.ssh" "$HOME/.config" 2>&1 | head -c 0; [ -e "$HOME/.config/hai" ] && echo SEEN; touch made; env'
    out = subprocess.run([sys.executable, tab_sandbox.__file__, "--", "sh", "-c", probe], cwd=work,
                         capture_output=True, text=True, timeout=60, check=False,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "HAI_SURFACE_UPSTREAM_KEY": "k"})
    assert out.returncode == 0, out.stderr
    assert "SEEN" not in out.stdout and "HAI_SURFACE_UPSTREAM_KEY" not in out.stdout
    assert (work / "made").exists()
