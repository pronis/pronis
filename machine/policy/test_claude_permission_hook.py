"""Claude Code's permission hook (`claude_permission_hook.py`), against a stub engine.

The hook is a second door to a dialog Claude Code is already showing, so the
property most of these guard is the opposite of omp's gate: anything that goes
wrong must print nothing, leaving the dialog to decide. Only a row the owner
actually resolved may answer on his behalf.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from machine.name import NAME

HOOK = Path(__file__).resolve().parent / "claude_permission_hook.py"
TOKEN = "claude-code-secret"
PROMPT = {
    "hook_event_name": "PermissionRequest",
    "tool_name": "Bash",
    "tool_input": {"command": "touch hello.txt"},
}


class Engine:
    """`/v1/approvals` as the hook meets it: park, poll, withdraw."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows  # what successive polls answer; the last one repeats
        self.hits: list[tuple[str, str, dict]] = []
        self.auth: set[str] = set()
        engine = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):  # noqa: ANN002 - silence the stub
                pass

            def _answer(self, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _record(self) -> dict:
                length = int(self.headers.get("content-length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
                engine.hits.append((self.command, self.path, body))
                engine.auth.add(self.headers.get("authorization", ""))
                return body

            def do_POST(self):  # noqa: N802 - http.server's name
                self._record()
                if self.path == "/v1/approvals":
                    self._answer({"action_id": "r1", "poll": "/v1/approvals/r1"})
                else:
                    self._answer({"status": "expired", "id": "r1"})

            def do_GET(self):  # noqa: N802
                self._record()
                row = engine.rows.pop(0) if len(engine.rows) > 1 else engine.rows[0]
                self._answer({"id": "r1", **row})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def paths(self) -> list[str]:
        return [f"{method} {path}" for method, path, _ in self.hits]


@pytest.fixture
def token_file(tmp_path: Path) -> Path:
    path = tmp_path / "claude-code"
    path.write_text(TOKEN + "\n")
    return path


def start(url: str, token_file: Path, *, wait_s: float = 5.0, prompt: dict = PROMPT,
          path: str = "/usr/bin:/bin", tmux: dict | None = None) -> subprocess.Popen:
    env = {
        "PRONIS_POLICY_URL": url,
        "PRONIS_CLAUDE_TOKEN_FILE": str(token_file),
        "PRONIS_APPROVAL_POLL_S": "0.02",
        "PRONIS_APPROVAL_WAIT_S": str(wait_s),
        "PATH": path,
        # Nothing listens here, so the notice falls back to the fake notify-send
        # rather than reaching a live surface's avatar.
        "PRONIS_SURFACE_URL": "ws://127.0.0.1:9",
        "XDG_RUNTIME_DIR": str(token_file.parent),
        # Never the owner's real approvals state or skip log.
        "PRONIS_APPROVAL_STATE_DIR": str(token_file.parent / "approvals"),
        **(tmux or {}),
    }
    proc = subprocess.Popen(
        [sys.executable, str(HOOK)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, env=env,
    )
    proc.stdin.write(json.dumps(prompt))
    proc.stdin.close()
    return proc


def finish(proc: subprocess.Popen) -> dict | None:
    out = proc.stdout.read()
    assert proc.wait(timeout=10) == 0, proc.stderr.read()
    return json.loads(out) if out.strip() else None


def run(rows: list[dict], token_file: Path, **kw) -> tuple[dict | None, Engine]:
    engine = Engine(rows)
    try:
        return finish(start(engine.url, token_file, **kw)), engine
    finally:
        engine.server.shutdown()


def behaviour(output: dict | None) -> dict:
    assert output is not None, "the hook printed no decision"
    assert output["hookSpecificOutput"]["hookEventName"] == "PermissionRequest"
    return output["hookSpecificOutput"]["decision"]


def test_an_approval_on_the_orb_allows_the_call(token_file: Path) -> None:
    output, engine = run([{"status": "pending"}, {"status": "approved"}], token_file)
    assert behaviour(output) == {"behavior": "allow"}
    assert engine.hits[0] == ("POST", "/v1/approvals",
                              {"tool": "Bash", "input": {"command": "touch hello.txt"},
                               "preview": "Runs a shell command."})
    assert engine.auth == {f"Bearer {TOKEN}"}


@pytest.mark.skipif(shutil.which("tmux") is None, reason="the tab is read from tmux")
@pytest.mark.parametrize(("socket", "tab"), [("cockpit", "claude-2"), ("hai", "hai-claude-2")])
def test_a_prompt_from_a_cockpit_tab_names_it(token_file: Path, socket: str, tab: str) -> None:
    """The cockpit dims the approval once this tab is on screen, so the row
    names the tab: the session on the cockpit's own tmux server, `cockpit`, or
    `hai` with its old names before setup's switch (plan F5)."""
    folder = tempfile.mkdtemp(prefix="cph-")  # short: a socket path is capped near 108 bytes
    server = ["tmux", "-S", f"{folder}/{socket}", "-f", "/dev/null"]
    try:
        subprocess.run([*server, "new-session", "-d", "-s", tab, "--", "sleep", "60"],
                       check=True, timeout=5)
        pane = subprocess.run([*server, "display-message", "-p", "-t", tab, "#{pane_id}"],
                              capture_output=True, text=True, check=True, timeout=5).stdout.strip()
        tmux = {"TMUX": f"{folder}/{socket},0,0", "TMUX_PANE": pane}
        _, engine = run([{"status": "pending"}, {"status": "approved"}], token_file,
                        path=os.environ["PATH"], tmux=tmux)
    finally:
        subprocess.run([*server, "kill-server"], capture_output=True, timeout=5)
        shutil.rmtree(folder, ignore_errors=True)
    assert engine.hits[0][2]["terminal"] == tab


#: The last lines of Claude Code 2.1.346's permission dialog, and of its prompt while a call runs.
DIALOG = " Do you want to proceed?\\n ❯ 1. Yes\\n   2. No\\n tab to amend · ctrl+x r to report unwanted prompt · esc to cancel"
RUNNING = "● Bash(echo esc to cancel)\\n  Running…\\n─────\\n❯ \\n─────\\n  ⏸ manual mode on · esc to interrupt"


@pytest.fixture
def tab(tmp_path: Path):
    """A tmux pane drawing whatever `show` gives it, marked waiting as `pane_state.sh` leaves it."""
    folder = tempfile.mkdtemp(prefix="cph-")  # short: a socket path is capped near 108 bytes
    server = ["tmux", "-S", f"{folder}/cockpit", "-f", "/dev/null"]
    screen = tmp_path / "screen"

    class Tab:
        def tmux(self, *args: str) -> str:
            return subprocess.run([*server, *args], capture_output=True, text=True, check=True, timeout=5).stdout.strip()

        def show(self, text: str) -> None:
            screen.write_text(text)
            self.tmux("respawn-pane", "-k", "-t", "claude-1", f"printf \"$(cat '{screen}')\"; sleep 60")

        def state(self) -> str:
            return self.tmux("show-options", "-pqv", "-t", "claude-1", "@hai_state")

        def reaches(self, want: str) -> bool:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if self.state() == want:
                    return True
                time.sleep(0.02)
            return False

    made = Tab()
    try:
        made.tmux("new-session", "-d", "-s", "claude-1", "-x", "60", "-y", "20", "--", "sleep", "60")
        made.tmux("set-option", "-p", "-t", "claude-1", "@hai_state", "waiting")
        made.env = {"TMUX": f"{folder}/cockpit,0,0",
                    "TMUX_PANE": made.tmux("display-message", "-p", "-t", "claude-1", "#{pane_id}"),
                    "LC_ALL": "C.UTF-8", "PRONIS_PANE_STATE_LOG": f"{folder}/log"}
        yield made
    finally:
        subprocess.run([*server, "kill-server"], capture_output=True, timeout=5)
        shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.skipif(shutil.which("tmux") is None, reason="the tab is marked in tmux")
@pytest.mark.parametrize("status", ["approved", "denied"])
def test_an_answer_on_the_card_ends_the_tabs_wait(token_file: Path, tab, status: str) -> None:
    """Nothing fires between the answer and the end of the approved call, so the tab
    stayed orange for as long as the call ran (2026-12-15: two minutes)."""
    run([{"status": "pending"}, {"status": status}], token_file, path=os.environ["PATH"], tmux=tab.env)
    assert tab.state() == "working"


@pytest.mark.skipif(shutil.which("tmux") is None, reason="the tab is marked in tmux")
def test_an_answer_leaves_the_tab_waiting_on_a_sibling_dialog(token_file: Path, tab) -> None:
    prompt = {**PROMPT, "session_id": "s1", "tool_use_id": "t1"}
    sibling = token_file.parent / "approvals" / "s1" / "t2"
    sibling.parent.mkdir(parents=True)
    sibling.write_text("r2")
    run([{"status": "approved"}], token_file, path=os.environ["PATH"], tmux=tab.env, prompt=prompt)
    assert tab.state() == "waiting"


@pytest.mark.skipif(shutil.which("tmux") is None, reason="the tab is marked in tmux")
def test_a_dialog_answered_in_the_terminal_ends_the_tabs_wait(token_file: Path, tab) -> None:
    """Claude Code (2.1.346) neither kills this hook nor fires another on a Yes typed in
    the terminal: the dialog leaving the screen is the only sign. Back on screen (a
    second dialog, or the transcript view closed), the tab waits again."""
    engine = Engine([{"status": "pending"}])
    proc = start(engine.url, token_file, wait_s=30, path=os.environ["PATH"], tmux=tab.env)
    try:
        time.sleep(0.3)  # no dialog drawn yet: nothing to conclude from its absence
        assert tab.state() == "waiting"
        tab.show(DIALOG)
        time.sleep(0.5)
        assert tab.state() == "waiting"
        tab.show(RUNNING)
        assert tab.reaches("working")
        tab.show(DIALOG)
        assert tab.reaches("waiting")
    finally:
        proc.kill()
        proc.wait()
        engine.server.shutdown()


def test_a_chat_send_shows_its_text_on_the_card(token_file: Path, tmp_path: Path) -> None:
    """The card would otherwise show `matrix_send.py <room> <file>`: a path, not the message."""
    note = tmp_path / "msg.txt"
    note.write_text("Hello Nelson, here is the guide.\n")
    send = {**PROMPT, "cwd": str(tmp_path), "tool_input": {
        "command": f"python scripts/matrix_send.py '!room:example' {note.name} guide.html"}}
    # HOME has no Matrix token, so the room name stays unresolved and nothing live is asked.
    _, engine = run([{"status": "approved"}], token_file, prompt=send,
                    tmux={"HOME": str(tmp_path)})
    said = engine.hits[0][2]["preview"]
    assert said.startswith("Messages\n")  # the messaging add-on's name, from the catalogue
    assert "!room:example" in said and "Hello Nelson, here is the guide." in said
    assert "guide.html" in said

    # A command that only reads the script is no send, and the card says what it does instead.
    look = {**PROMPT, "cwd": str(tmp_path), "tool_input": {
        "command": "grep -n upload texting/scripts/matrix_send.py",
        "description": "Check send script for file support", "dangerouslyDisableSandbox": True}}
    _, read = run([{"status": "approved"}], token_file, prompt=look, tmux={"HOME": str(tmp_path)})
    assert read.hits[0][2]["preview"] == (
        "Check send script for file support. Runs outside the sandbox.")


def test_a_command_an_addon_claims_shows_the_addon_name(token_file: Path, tmp_path: Path) -> None:
    catalogue = tmp_path / "catalogue.toml"
    catalogue.write_text(
        '[addons.shots]\nrepo = "shots"\ncommit = ""\ndir = "shots"\ndefault = false\n'
        'name = "Screenshots"\ncommands = ["chromium.* --screenshot"]\n')
    shot = {**PROMPT, "tool_input": {
        "command": "chromium --headless --screenshot=/tmp/a.png https://example.com",
        "description": "Capture the page", "dangerouslyDisableSandbox": True}}
    _, engine = run([{"status": "approved"}], token_file, prompt=shot,
                    tmux={"PRONIS_ADDONS_CATALOGUE": str(catalogue)})
    assert engine.hits[0][2]["preview"] == "Screenshots: Capture the page. Runs outside the sandbox."
    # The same command with no add-on claiming it carries no category.
    plain = {**PROMPT, "tool_input": {"command": "git status", "description": "Show the tree"}}
    _, engine = run([{"status": "approved"}], token_file, prompt=plain,
                    tmux={"PRONIS_ADDONS_CATALOGUE": str(catalogue)})
    assert engine.hits[0][2]["preview"] == "Show the tree."


def test_a_denial_tells_claude_the_owners_message(token_file: Path) -> None:
    row = {"status": "denied", "payload": {"message": "use mkdir instead"}}
    output, _ = run([row], token_file)
    assert behaviour(output) == {"behavior": "deny", "message": "use mkdir instead"}


def test_a_denial_without_a_message_still_says_who_denied(token_file: Path) -> None:
    output, _ = run([{"status": "denied", "payload": {}}], token_file)
    assert NAME in behaviour(output)["message"]


def test_an_expired_row_leaves_the_dialog_to_decide(token_file: Path) -> None:
    output, _ = run([{"status": "expired"}], token_file)
    assert output is None


def test_no_token_asks_nobody_and_decides_nothing(tmp_path: Path) -> None:
    output, engine = run([{"status": "approved"}], tmp_path / "missing")
    assert output is None
    assert engine.hits == []
    # 2026-11-13: a dialog that never reached the app left no trace of why.
    lines = (tmp_path / "claude-approvals.log").read_text().splitlines()
    assert len(lines) == 1 and lines[0].endswith(f"\t{PROMPT['tool_name']}\tno token file")


def test_an_engine_that_is_down_logs_why_no_card_came(token_file: Path) -> None:
    engine = Engine([{"status": "approved"}])
    url = engine.url
    engine.server.shutdown()
    engine.server.server_close()
    assert finish(start(url, token_file)) is None
    log = (token_file.parent / "claude-approvals.log").read_text()
    assert "\tthe engine refused the card: " in log and PROMPT["tool_name"] in log


def test_an_engine_that_is_down_decides_nothing(token_file: Path) -> None:
    engine = Engine([{"status": "approved"}])
    url = engine.url
    engine.server.shutdown()
    engine.server.server_close()
    assert finish(start(url, token_file)) is None


def test_nobody_answering_withdraws_the_card_and_decides_nothing(token_file: Path) -> None:
    output, engine = run([{"status": "pending"}], token_file, wait_s=0.2)
    assert output is None
    assert engine.paths()[-1] == "POST /v1/approvals/r1/withdraw"


@pytest.mark.parametrize(("tool", "tool_input", "said"), [
    ("AskUserQuestion",
     {"questions": [{"question": "Which schema?", "header": "Schema", "multiSelect": False,
                     "options": [{"label": "A", "description": ""}, {"label": "B", "description": ""}]},
                    {"question": "Ship it?", "header": "Ship", "multiSelect": False, "options": []}]},
     "Which schema? (+1 more)"),
    ("ExitPlanMode", {"plan": "1. read\n2. write"}, "plan to review"),
])
def test_a_question_parks_nothing_and_points_at_the_terminal(
    token_file: Path, tmp_path: Path, tool: str, tool_input: dict, said: str,
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    notify = bin_dir / "notify-send"
    notify.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$0.args\"\n")
    notify.chmod(0o755)
    engine = Engine([{"status": "approved"}])
    try:
        prompt = {"hook_event_name": "PermissionRequest", "tool_name": tool, "tool_input": tool_input}
        output = finish(start(engine.url, token_file, prompt=prompt, path=f"{bin_dir}:/usr/bin:/bin"))
    finally:
        engine.server.shutdown()
    assert output is None, "a question must be answered in the dialog, never by the hook"
    assert engine.hits == [], "a question is not an approval row"
    sent = (bin_dir / "notify-send.args").read_text()
    assert said in sent
    assert "claude terminal" in sent


def test_an_announced_question_marks_its_session_until_the_sweep(
    token_file: Path, tmp_path: Path,
) -> None:
    """The desktop's Notification hook drops its generic popup while the mark is there."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "notify-send").write_text("#!/bin/sh\n")
    (bin_dir / "notify-send").chmod(0o755)
    mark = tmp_path / "claude-notified" / "s1"
    engine = Engine([{"status": "pending"}])
    try:
        prompt = {"hook_event_name": "PermissionRequest", "tool_name": "AskUserQuestion",
                  "session_id": "s1", "tool_use_id": "toolu_q",
                  "tool_input": {"questions": [{"question": "Which?"}]}}
        finish(start(engine.url, token_file, prompt=prompt, path=f"{bin_dir}:/usr/bin:/bin"))
        assert mark.exists()
        sweep(engine.url, token_file, tmp_path / "state",
              {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_use_id": "toolu_q"})
        assert not mark.exists(), "an answered question must not hide the next permission popup"
    finally:
        engine.server.shutdown()


class Surface:
    """surface's socket, enough of it: a snapshot on connect, then every frame kept."""

    def __init__(self) -> None:
        from websockets.sync.server import serve

        self.frames: list[dict] = []

        def handler(ws) -> None:
            ws.send(json.dumps({"type": "STATE_SNAPSHOT"}))
            for raw in ws:
                self.frames.append(json.loads(raw))

        self.server = serve(handler, "127.0.0.1", 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"ws://127.0.0.1:{self.server.socket.getsockname()[1]}"

    def kinds(self) -> list[tuple[str, str]]:
        time.sleep(0.2)  # the hook has exited; the server thread may still be reading
        return [(f["type"], f.get("ref", "")) for f in self.frames]


def test_an_answered_question_marks_its_notice_read(token_file: Path, tmp_path: Path) -> None:
    """The question's Activity row dims once the terminal answered it, and only once."""
    surface, engine = Surface(), Engine([{"status": "pending"}])
    try:
        prompt = {"hook_event_name": "PermissionRequest", "tool_name": "AskUserQuestion",
                  "session_id": "s1", "tool_use_id": "toolu_q",
                  "tool_input": {"questions": [{"question": "Which?"}]}}
        finish(start(engine.url, token_file, prompt=prompt,
                     tmux={"PRONIS_SURFACE_URL": surface.url}))
        assert surface.kinds() == [("notify", "question-s1")]
        answered = {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_use_id": "toolu_q"}
        sweep(engine.url, token_file, tmp_path / "state", answered, surface.url)
        sweep(engine.url, token_file, tmp_path / "state",
              {"hook_event_name": "Stop", "session_id": "s1"}, surface.url)
        assert surface.kinds() == [("notify", "question-s1"), ("notify.done", "question-s1")]
    finally:
        engine.server.shutdown()
        surface.server.shutdown()


def test_an_answer_in_the_terminal_withdraws_the_card(token_file: Path) -> None:
    engine = Engine([{"status": "pending"}])
    try:
        proc = start(engine.url, token_file, wait_s=30)
        for _ in range(250):
            if any(p.startswith("GET") for p in engine.paths()):
                break
            time.sleep(0.02)
        proc.send_signal(signal.SIGTERM)  # what Claude Code does on a terminal answer
        assert finish(proc) is None
        assert "POST /v1/approvals/r1/withdraw" in engine.paths()
    finally:
        engine.server.shutdown()


PARKED = {**PROMPT, "session_id": "s1", "tool_use_id": "toolu_01"}


def sweep(url: str, token_file: Path, state: Path, event: dict,
          surface: str = "ws://127.0.0.1:9") -> Engine | None:
    """`--sweep` as a hook runs it, against the same stub engine; never the live surface."""
    proc = subprocess.Popen(
        [sys.executable, str(HOOK), "--sweep"], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={"PRONIS_POLICY_URL": url, "PRONIS_CLAUDE_TOKEN_FILE": str(token_file),
             "PRONIS_APPROVAL_STATE_DIR": str(state), "PATH": "/usr/bin:/bin",
             "XDG_RUNTIME_DIR": str(token_file.parent), "PRONIS_SURFACE_URL": surface},
    )
    proc.stdin.write(json.dumps(event))
    proc.stdin.close()
    assert proc.wait(timeout=10) == 0, proc.stderr.read()
    assert proc.stdout.read().strip() == "", "a sweep decides nothing"
    return None


def test_a_parked_row_is_remembered_under_its_tool_call(token_file: Path, tmp_path: Path) -> None:
    state = tmp_path / "state"
    engine = Engine([{"status": "pending"}])
    env_proc = None
    try:
        env_proc = subprocess.Popen(
            [sys.executable, str(HOOK)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True,
            env={"PRONIS_POLICY_URL": engine.url, "PRONIS_CLAUDE_TOKEN_FILE": str(token_file),
                 "PRONIS_APPROVAL_POLL_S": "0.02", "PRONIS_APPROVAL_WAIT_S": "30",
                 "PRONIS_APPROVAL_STATE_DIR": str(state), "PATH": "/usr/bin:/bin"},
        )
        env_proc.stdin.write(json.dumps(PARKED))
        env_proc.stdin.close()
        trail = state / "s1" / "toolu_01"
        for _ in range(250):
            if trail.exists():
                break
            time.sleep(0.02)
        assert trail.read_text().strip() == "r1"

        # The call ran, so the dialog is gone: the orphaned hook never saw it.
        sweep(engine.url, token_file, state,
              {"hook_event_name": "PostToolUse", "session_id": "s1",
               "tool_use_id": "toolu_01", "tool_name": "Bash"})
        assert "POST /v1/approvals/r1/withdraw" in engine.paths()
        assert not trail.exists()
    finally:
        if env_proc is not None:
            env_proc.kill()
            env_proc.wait(timeout=10)
        engine.server.shutdown()


def test_a_sweep_leaves_a_sibling_dialogs_row_parked(token_file: Path, tmp_path: Path) -> None:
    state = tmp_path / "state" / "s1"
    state.mkdir(parents=True)
    (state / "toolu_01").write_text("r1")
    (state / "toolu_02").write_text("r2")
    engine = Engine([{"status": "pending"}])
    try:
        sweep(engine.url, token_file, tmp_path / "state",
              {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_use_id": "toolu_01"})
        assert engine.paths() == ["POST /v1/approvals/r1/withdraw"]
        assert (state / "toolu_02").exists()

        # The turn ended: nothing can still be on screen, so the rest goes too.
        sweep(engine.url, token_file, tmp_path / "state",
              {"hook_event_name": "Stop", "session_id": "s1"})
        assert "POST /v1/approvals/r2/withdraw" in engine.paths()
        assert list(state.iterdir()) == []
    finally:
        engine.server.shutdown()


def test_a_sweep_with_nothing_parked_asks_nobody(token_file: Path, tmp_path: Path) -> None:
    engine = Engine([{"status": "pending"}])
    try:
        for event in ({"hook_event_name": "Stop", "session_id": "s1"},
                      {"hook_event_name": "Stop", "session_id": "../../etc"},
                      {"hook_event_name": "PostToolUse", "session_id": "s1"}):
            sweep(engine.url, token_file, tmp_path / "state", event)
        assert engine.hits == []
    finally:
        engine.server.shutdown()


def test_an_interrupt_a_new_prompt_or_a_session_end_retires_what_esc_left_behind(
    token_file: Path, tmp_path: Path,
) -> None:
    """Esc on a dialog runs Interrupt and no Stop hook; the next prompt, or the session ending, says it is gone too."""
    for event_name in ("Interrupt", "UserPromptSubmit", "SessionEnd"):
        state = tmp_path / event_name / "s1"
        state.mkdir(parents=True)
        (state / "toolu_01").write_text("r1")
        engine = Engine([{"status": "pending"}])
        try:
            sweep(engine.url, token_file, tmp_path / event_name,
                  {"hook_event_name": event_name, "session_id": "s1"})
            assert "POST /v1/approvals/r1/withdraw" in engine.paths(), event_name
            assert list(state.iterdir()) == [], event_name
        finally:
            engine.server.shutdown()


def test_the_cockpit_hooks_sweep_on_a_new_prompt_and_at_session_end() -> None:
    hooks = json.loads((HOOK.parent / "claude_hooks.json").read_text())["hooks"]
    for event_name in ("Stop", "Interrupt", "UserPromptSubmit", "SessionEnd"):
        commands = [h["command"] for entry in hooks.get(event_name, []) for h in entry["hooks"]]
        assert any("claude_permission_hook.py" in c and "--sweep" in c for c in commands), (
            f"{event_name} does not sweep: a question cancelled with Esc stays open on the phone"
        )
