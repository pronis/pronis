"""The vendored omp-hooks fork (`omp-hooks/`), driven through a real `omp -p`.

The model is a scripted stub on a free port: it calls `bash` twice (a command
touching a code file, then `git push`) and stops, and logs every request, so
the test reads exactly what omp handed the model after each hook ran. The
hooks are throwaway Claude-format ones, so nothing of the owner's ~/.claude
runs here.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import bun_runtime

ENTRY = Path(__file__).parent / "omp-hooks" / "src" / "omp-hooks.ts"
OMP = shutil.which("omp")
SCRIPT = [{"command": "ls probe.py"}, {"command": "git push origin main"}]

pytestmark = pytest.mark.skipif(OMP is None, reason="the fork is an omp extension")


def _stub(requests: list[dict]) -> HTTPServer:
    class Model(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            step = sum(m.get("role") == "tool" for m in body["messages"])
            if step < len(SCRIPT):
                delta = {"tool_calls": [{"index": 0, "id": f"call_{step}", "type": "function",
                                         "function": {"name": "bash", "arguments": json.dumps(SCRIPT[step])}}]}
                finish = "tool_calls"
            else:
                delta, finish = {"content": "done"}, "stop"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for choice in ({"index": 0, "delta": {"role": "assistant", **delta}},
                           {"index": 0, "delta": {}, "finish_reason": finish}):
                chunk = {"id": "x", "object": "chat.completion.chunk", "model": "stub", "choices": [choice]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

    server = HTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _text(message: dict) -> str:
    content = message["content"]
    return content if isinstance(content, str) else "".join(p.get("text", "") for p in content)


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> dict:
    assert OMP is not None
    root = tmp_path_factory.mktemp("omp-hooks")
    agent, project, ids = root / "agent", root / "project", root / "session-ids"
    agent.mkdir()
    project.mkdir()
    (project / "probe.py").write_text("x = 1\n")
    requests: list[dict] = []
    server = _stub(requests)
    (agent / "models.yml").write_text(
        "providers:\n  stub:\n"
        f"    baseUrl: http://127.0.0.1:{server.server_port}/v1\n"
        "    api: openai-completions\n    apiKey: STUB_KEY\n    authHeader: true\n"
        "    models:\n      - id: stub\n        contextWindow: 32768\n        maxTokens: 1024\n"
    )
    settings = root / "settings.json"
    settings.write_text(json.dumps({"hooks": {
        "PreToolUse": [{"matcher": "Bash", "hooks": [{
            "type": "command", "if": "Bash(git push*)",
            "command": "echo 'git push is blocked from this agent' >&2; exit 2"}]}],
        "PostToolUse": [{"matcher": "Bash", "hooks": [{
            "type": "command",
            "command": f"jq -r .session_id >> {ids}; "
                       "echo '{\"hookSpecificOutput\":{\"hookEventName\":\"PostToolUse\",\"additionalContext\":\"RULE-MARK\"}}'"}]}],
    }}))
    # A throwaway HOME, so the owner's Claude plugins and their MCP servers stay out; mise keeps
    # its real dirs, since omp is a mise shim that re-resolves for a minute in an empty home.
    home = Path.home()
    env = {**os.environ, "HOME": str(root), "PI_CODING_AGENT_DIR": str(agent), "OMP_HOOKS_SETTINGS": str(settings),
           "STUB_KEY": "x", "OMP_SKIP_SETUP": "1",
           "MISE_CONFIG_DIR": os.environ.get("MISE_CONFIG_DIR", str(home / ".config" / "mise")),
           "MISE_DATA_DIR": os.environ.get("MISE_DATA_DIR", str(home / ".local" / "share" / "mise")),
           "MISE_CACHE_DIR": os.environ.get("MISE_CACHE_DIR", str(home / ".cache" / "mise"))}
    try:
        done = subprocess.run(
            [OMP, "-p", "--model", "stub/stub", "--thinking", "off", "--no-skills", "--no-lsp", "--no-rules",
             "--no-title", "--tools=bash", "-e", str(ENTRY), "go"],
            cwd=project, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
        )
    finally:
        server.shutdown()
    assert done.returncode == 0, done.stderr[-2000:]
    assert "MCP server" not in done.stderr, done.stderr[-2000:]
    tools = [[_text(m) for m in r["messages"] if m["role"] == "tool"] for r in requests]
    return {"tools": tools, "ids": ids.read_text().split() if ids.exists() else []}


def test_a_post_tool_use_context_reaches_the_model_with_that_tool_result(run: dict) -> None:
    # Upstream queued it for the next user prompt, so the model's next request lacked it.
    assert len(run["tools"]) == 3, run["tools"]
    # omp's own bash output varies by version (18.3.4 adds a "Wall time" footer).
    result = run["tools"][1][0]
    assert result.startswith("probe.py\n") and result.endswith("\nRULE-MARK"), result


def test_a_hook_gets_the_session_id_not_the_session_file(run: dict) -> None:
    # context-rules.sh names a marker file after it; a path made the write fail.
    assert run["ids"], "the PostToolUse hook never ran"
    assert all(sid and "/" not in sid and not sid.endswith(".jsonl") for sid in run["ids"]), run["ids"]


def test_a_blocking_pre_tool_use_hook_blocks_with_its_reason(run: dict) -> None:
    assert run["tools"][2][1] == "git push is blocked from this agent\n"


@pytest.mark.skipif(bun_runtime.RUNTIME is None, reason="config.ts is read under bun")
def test_the_settings_path_takes_a_leading_tilde() -> None:
    # terminals.toml hands a launcher's env over unexpanded.
    script = f"import {{ GLOBAL_SETTINGS_PATH }} from {json.dumps(str(ENTRY.parent / 'config.ts'))}; console.log(GLOBAL_SETTINGS_PATH)"
    done = subprocess.run(bun_runtime.argv("-e", script), capture_output=True, text=True, timeout=60,
                          env=bun_runtime.env({**os.environ, "OMP_HOOKS_SETTINGS": "~/.claude/settings.json"}))
    assert done.stdout.strip() == str(Path.home() / ".claude" / "settings.json"), done.stderr


@pytest.mark.skipif(bun_runtime.RUNTIME is None, reason="executor.ts is run under bun")
def test_a_hook_that_exits_without_reading_its_input_does_not_crash_omp() -> None:
    # A blocking hook (`echo reason >&2; exit 2`) need not read stdin; omp wrote it
    # after the hook had exited and died on the uncaught EPIPE, under load only.
    # A payload past the 64 KiB pipe buffer makes the late write certain.
    script = (f"import {{ executeHook }} from {json.dumps(str(ENTRY.parent / 'executor.ts'))};"
              "const r = await executeHook({ type: 'command', command: 'exit 2' }, { pad: 'x'.repeat(1 << 20) }, '.');"
              "console.log(r.exitCode)")
    done = subprocess.run(bun_runtime.argv("-e", script), capture_output=True, text=True, timeout=60,
                          env=bun_runtime.env())
    assert (done.returncode, done.stdout.strip()) == (0, "2"), done.stderr[-2000:]
