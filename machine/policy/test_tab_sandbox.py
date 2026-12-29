"""tab_sandbox.py: what a sandboxed cockpit tab can see, reach and relay."""

from __future__ import annotations

import http.client
import json
import shutil
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tab_sandbox

MODELS = "providers:\n  hai:\n    baseUrl: http://127.0.0.1:18701/v1\n  far:\n    baseUrl: https://example.org/v1\n"


def test_the_profile_is_the_one_the_command_names():
    home = Path("/h")
    assert tab_sandbox.profile_dir(["omp", "--profile", "door", "-p", "x"], home) == home / ".omp/profiles/door"
    assert tab_sandbox.profile_dir(["omp", "--profile=cloud"], home) == home / ".omp/profiles/cloud"
    assert tab_sandbox.profile_dir(["omp"], home) == home / ".omp/agent"


def test_only_the_models_loopback_port_the_gate_and_the_embedder_are_bridged(tmp_path):
    (tmp_path / "agent").mkdir()
    (tmp_path / "agent" / "models.yml").write_text(MODELS)
    assert tab_sandbox.ports(tmp_path, {}) == [8000, 18701, 18706]
    assert tab_sandbox.ports(tmp_path, {"PRONIS_POLICY_URL": "http://127.0.0.1:8123"}) == [8123, 18701, 18706]


def test_a_key_in_the_tabs_environment_stays_outside():
    passed = [k for k in ("TERM", "LANG", "LC_ALL", "TMUX_PANE", "PRONIS_TOKEN", "PRONIS_POLICY_URL", "PRONIS_MEMORY_TOOLS",
                          "OMP_SKIP_SETUP", "PRONIS_SURFACE_UPSTREAM_KEY", "OPENROUTER_API_KEY", "TMUX", "SSH_AUTH_SOCK")
              if tab_sandbox.PASSED.match(k)]
    assert passed == ["TERM", "LANG", "LC_ALL", "TMUX_PANE", "PRONIS_TOKEN", "PRONIS_POLICY_URL", "PRONIS_MEMORY_TOOLS",
                      "OMP_SKIP_SETUP"]


def test_a_profile_file_linked_into_a_checkout_is_mounted_at_the_links_path(tmp_path):
    home, checkout = tmp_path / "home", tmp_path / "checkout"
    profile = home / ".omp" / "profiles" / "door" / "agent"
    profile.mkdir(parents=True)
    checkout.mkdir()
    (checkout / "models.yml").write_text(MODELS)
    (profile / "models.yml").symlink_to(tmp_path / "old-name" / "models.yml")  # a path that moved
    (tmp_path / "old-name").symlink_to(checkout)
    ro, rw = tab_sandbox.binds(["omp", "--profile", "door"], home, home)
    assert rw == [(profile.parent, str(profile.parent))]
    assert ((checkout / "models.yml").resolve(), str(tmp_path / "old-name" / "models.yml")) in ro


def test_the_root_is_also_mounted_at_the_name_of_a_link_to_it(tmp_path, monkeypatch):
    # A link to the checkout under another name is mounted there too: a venv's shebang may carry it.
    root = tmp_path / "pronis"
    root.mkdir()
    (tmp_path / "old-checkout").symlink_to("pronis")
    (tmp_path / "other").mkdir()
    monkeypatch.setattr(tab_sandbox, "ROOT", root)
    ro, _ = tab_sandbox.binds(["sh"], tmp_path / "home", tmp_path)
    assert (root, str(tmp_path / "old-checkout")) in ro
    assert not any(path == str(tmp_path / "other") for _, path in ro)


def test_the_embedder_proxy_adds_the_key_outside_and_serves_embeddings_only(tmp_path, monkeypatch):
    seen = []

    class Embedder(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, self.headers.get("Authorization"), self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_):
            pass

    upstream = HTTPServer(("127.0.0.1", 0), Embedder)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    (tmp_path / "llama").write_text("k3y\n")
    monkeypatch.setenv("PRONIS_LLAMA_KEY_FILE", str(tmp_path / "llama"))
    port = upstream.server_address[1]

    def post(path, body=b'{"input": ["a"]}'):
        conn = http.client.HTTPConnection("localhost")
        conn.sock = socket.socket(socket.AF_UNIX)
        conn.sock.connect(str(tmp_path / f"{port}.sock"))
        conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
        return conn.getresponse().status

    with tab_sandbox.embed_proxy(tmp_path, port):
        assert post("/v1/embeddings") == 200
        # More than a socket buffer: a refusal sent before the body is read breaks the client's pipe instead.
        assert post("/v1/chat/completions", b"x" * 2_000_000) == 404
    upstream.shutdown()
    assert seen == [("/v1/embeddings", "Bearer k3y", b'{"input": ["a"]}')]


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
    probe = 'echo "$HOME"; ls -A "$HOME/.ssh" "$HOME/.config" 2>&1 | head -c 0; [ -e "$HOME/.config/pronis" ] && echo SEEN; touch made; env'
    out = subprocess.run([sys.executable, tab_sandbox.__file__, "--", "sh", "-c", probe], cwd=work,
                         capture_output=True, text=True, timeout=60, check=False,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "PRONIS_SURFACE_UPSTREAM_KEY": "k"})
    assert out.returncode == 0, out.stderr
    assert "SEEN" not in out.stdout and "PRONIS_SURFACE_UPSTREAM_KEY" not in out.stdout
    assert (work / "made").exists()


@pytest.mark.skipif(shutil.which("bwrap") is None, reason="needs bwrap")
def test_a_tab_is_told_when_shared_memory_is_off(tmp_path):
    home, work = tmp_path / "home", tmp_path / "work"
    work.mkdir()
    for file, text in ((".config/pronis/addons", "voice"), (".local/state/pronis/addons-seen", "memory voice")):
        (home / file).parent.mkdir(parents=True)
        (home / file).write_text(text)

    def inside() -> str:
        out = subprocess.run([sys.executable, tab_sandbox.__file__, "--", "sh", "-c", 'echo "off=$PRONIS_ADDONS_OFF"'],
                             cwd=work, capture_output=True, text=True, timeout=60, check=False,
                             env={"PATH": "/usr/bin:/bin", "HOME": str(home)})
        assert out.returncode == 0, out.stderr
        return out.stdout.strip()

    assert inside() == "off=memory"
    (home / ".config/pronis/addons").write_text("memory voice")
    assert inside() == "off="
