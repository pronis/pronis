"""The cockpit tab row's state dot, as both agents' hooks write it.

`pane_state.sh` sets the tmux pane option `@hai_state` that surface's
terminal.py reads back. Every case here writes into a tmux server of its own,
on a socket in a fresh temporary directory, so nothing can mark a real cockpit
terminal — including the one this suite may be running inside.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

import bun_runtime

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "pane_state.sh"
HAVE_BUN = bun_runtime.RUNTIME is not None

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is what the state is written into")

#: What each Claude Code hook event means for the tab.
CLAUDE_STATES = {
    "UserPromptSubmit": "working",
    "PermissionRequest": "waiting",
    "PostToolUse": "working",
    "PostToolUseFailure": "working",
    "Stop": "done",
    "StopFailure": "done",
    "Interrupt": "done",
}


class Pane:
    """One throwaway tmux pane, and the environment an agent inside it has."""

    def __init__(self, socket: str = "s") -> None:
        # A short directory: a unix socket path is capped near 108 bytes.
        self.dir = tempfile.mkdtemp(prefix="ps-")
        self.tmux = ["tmux", "-S", f"{self.dir}/{socket}", "-f", "/dev/null"]
        subprocess.run([*self.tmux, "new-session", "-d", "-s", "t", "--", "sleep", "120"], check=True, timeout=5)
        self.id = subprocess.run(
            [*self.tmux, "display-message", "-p", "-t", "t", "#{pane_id}"],
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip()
        self.env = {**os.environ, "TMUX": f"{self.dir}/{socket},0,0", "TMUX_PANE": self.id,
                    "PRONIS_PANE_STATE_LOG": f"{self.dir}/pane_state.log",
                    # Every throwaway pane is `%0`, and so is a real one: without this a subagent
                    # working there turns the tests red, and their SessionStart deletes its marker.
                    "PRONIS_SUBAGENT_DIR": f"{self.dir}/subagents"}

    def state(self) -> str:
        return subprocess.run(
            [*self.tmux, "show-options", "-pqv", "-t", self.id, "@hai_state"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()

    def session(self) -> str:
        return subprocess.run(
            [*self.tmux, "show-options", "-pqv", "-t", self.id, "@hai_session"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()

    def clear(self) -> None:
        subprocess.run([*self.tmux, "set-option", "-pu", "-t", self.id, "@hai_state"], timeout=5)

    def close(self) -> None:
        subprocess.run([*self.tmux, "kill-server"], capture_output=True, timeout=5)
        shutil.rmtree(self.dir, ignore_errors=True)


@pytest.fixture
def pane():
    p = Pane()
    yield p
    p.close()


def test_each_claude_code_hook_marks_its_moment(pane: Pane) -> None:
    hooks = json.loads((HERE / "claude_hooks.json").read_text())["hooks"]
    marking = {
        event: [h["command"] for group in groups for h in group["hooks"] if "pane_state.sh" in h["command"]]
        for event, groups in hooks.items()
    }
    # Exactly one marker per event it matters for, and none anywhere else.
    # SessionStart carries the same script but not a state: it records which
    # conversation the pane is in (`test_session_start_records_the_conversation`).
    assert {e: len(c) for e, c in marking.items() if c} == {
        e: 1 for e in [*CLAUDE_STATES, "SessionStart", "SubagentStart", "SubagentStop", "PreCompact", "PostCompact"]
    }
    for event, want in CLAUDE_STATES.items():
        pane.clear()
        subprocess.run(["sh", "-c", marking[event][0]], env=pane.env, check=True, timeout=5)
        assert pane.state() == want, event


def test_a_subagents_tool_call_leaves_a_waiting_question_alone(pane: Pane) -> None:
    """A subagent's tool call fires the parent session's PostToolUse with its
    `agent_id` (payloads measured from Claude Code 2026-11-24). Re-marking
    working on it turned a tab asking AskUserQuestion violet while background
    agents ran; only the main agent's own call, which carries no id, ends the wait."""
    hooks = json.loads((HERE / "claude_hooks.json").read_text())["hooks"]

    def run(event: str, payload: str) -> None:
        [command] = [h["command"] for g in hooks[event] for h in g["hooks"] if "pane_state.sh" in h["command"]]
        subprocess.run(["sh", "-c", command], input=payload, text=True, env=pane.env, check=True, timeout=5)

    run("PermissionRequest", '{"tool_name":"AskUserQuestion"}')
    run("PostToolUse", '{"tool_name":"Bash","agent_id":"a410cd858cbaaf071","agent_type":"general-purpose"}')
    run("PostToolUseFailure", '{"tool_name":"Bash", "agent_id" : "a2"}')
    assert pane.state() == "waiting"
    # A main-agent call that merely mentions the key, escaped inside its input.
    run("PostToolUse", '{"tool_name":"Bash","tool_input":{"command":"echo \\"agent_id\\": 1"}}')
    assert pane.state() == "working"


def test_a_subagents_answered_approval_gives_the_tab_back(pane: Pane, tmp_path: Path) -> None:
    """A background subagent's approval marked the tab waiting; once the owner
    answered it, the subagent's next calls were skipped like any other, so the
    tab stayed orange until the main agent's next turn (2026-12-08). Its own
    next call ends its own wait; another subagent's does not, and a question
    the main agent asks is still left alone."""
    hooks = json.loads((HERE / "claude_hooks.json").read_text())["hooks"]
    env = {**pane.env, "PRONIS_SUBAGENT_DIR": str(tmp_path)}

    def run(event: str, payload: str = "{}") -> None:
        [command] = [h["command"] for g in hooks[event] for h in g["hooks"] if "pane_state.sh" in h["command"]]
        subprocess.run(["sh", "-c", command], input=payload, text=True, env=env, check=True, timeout=5)

    run("SubagentStart", '{"agent_id":"a1"}')
    run("SubagentStart", '{"agent_id":"b2"}')
    run("Stop")
    assert pane.state() == "working"
    run("PermissionRequest", '{"tool_name":"Bash","agent_id":"a1"}')
    assert pane.state() == "waiting"
    run("PostToolUse", '{"tool_name":"Bash","agent_id":"b2"}')
    assert pane.state() == "waiting"
    run("PostToolUse", '{"tool_name":"Bash","agent_id":"a1"}')
    assert pane.state() == "working"
    # Still held: the last subagent's stop finishes the tab.
    run("SubagentStop", '{"agent_id":"a1"}')
    run("SubagentStop", '{"agent_id":"b2"}')
    assert pane.state() == "done"

    # The main agent's own question is never ended by a subagent.
    run("UserPromptSubmit")
    run("SubagentStart", '{"agent_id":"c3"}')
    run("PermissionRequest", '{"tool_name":"Bash","agent_id":"c3"}')
    run("PermissionRequest", '{"tool_name":"AskUserQuestion"}')
    run("PostToolUse", '{"tool_name":"Bash","agent_id":"c3"}')
    assert pane.state() == "waiting"


def test_an_answered_prompt_gives_the_tab_back_only_to_the_agent_that_asked(pane: Pane) -> None:
    """`answered` (claude_permission_hook.py) ends a wait while the approved call still
    runs; late, after the turn ended, or from another agent, it changes nothing."""
    def mark(word: str, payload: str = "{}") -> None:
        subprocess.run(["sh", str(SCRIPT), word], input=payload, text=True, env=pane.env, check=True, timeout=5)

    mark("waiting")
    mark("answered", '{"agent_id":"a1"}')
    assert pane.state() == "waiting"
    mark("answered")
    assert pane.state() == "working"
    mark("done")
    mark("answered")
    assert pane.state() == "done"
    mark("waiting", '{"agent_id":"a1"}')
    mark("answered")
    assert pane.state() == "waiting"
    mark("answered", '{"agent_id":"a1"}')
    assert pane.state() == "working"


def test_session_start_records_the_conversation_the_pane_is_in(pane: Pane) -> None:
    """Claude Code owns its conversation id and a resume can come back under a
    new one, so the id the tab was launched with is not the one to resume next
    time. surface reads `@hai_session` back into its record of what to bring
    back after a reboot (`terminal.SESSION_ID_OPTION`)."""
    hooks = json.loads((HERE / "claude_hooks.json").read_text())["hooks"]
    [command] = [h["command"] for g in hooks["SessionStart"] for h in g["hooks"]]
    event = json.dumps({
        "session_id": "5e6b0f22-1d3c-4a55-9b77-0c1d2e3f4a5b",
        "source": "resume",
        "cwd": "/tmp",
    })
    subprocess.run(
        ["sh", "-c", command], input=event, text=True, env=pane.env, check=True, timeout=5,
    )
    assert pane.session() == "5e6b0f22-1d3c-4a55-9b77-0c1d2e3f4a5b"
    # The state dot is a different option and this event says nothing about it.
    assert pane.state() == ""


def test_subagent_hooks_keep_one_file_per_running_agent(pane: Pane, tmp_path: Path) -> None:
    """surface's shutdown reads these files (`terminal.has_subagents`): a
    file between an agent's start and stop, none after, none after a new session."""
    hooks = json.loads((HERE / "claude_hooks.json").read_text())["hooks"]
    env = {**pane.env, "PRONIS_SUBAGENT_DIR": str(tmp_path)}

    def run(event: str, payload: str) -> None:
        command = hooks[event][0]["hooks"][0]["command"]
        subprocess.run(["sh", "-c", command], input=payload, text=True, env=env, check=True, timeout=5)

    mine = tmp_path / pane.id
    run("SubagentStart", '{"agent_id":"agent-a1"}')
    run("SubagentStart", '{"agent_id":"agent-b2"}')
    assert sorted(f.name for f in mine.iterdir()) == ["agent-a1", "agent-b2"]
    run("SubagentStop", '{"agent_id":"agent-a1"}')
    assert [f.name for f in mine.iterdir()] == ["agent-b2"]
    run("SubagentStart", "{}")  # no id: silence
    run("SessionStart", '{"session_id":"5e6b0f22-1d3c-4a55-9b77-0c1d2e3f4a5b"}')
    assert not mine.exists()


def test_a_turn_that_ends_under_a_background_subagent_stays_working(pane: Pane, tmp_path: Path) -> None:
    """The parent's Stop fires while a background subagent still works: the tab
    stays violet until the last one stops, then turns done. A file past
    `SUBAGENT_MAX_S` (a stop that never came) holds nothing."""
    hooks = json.loads((HERE / "claude_hooks.json").read_text())["hooks"]
    env = {**pane.env, "PRONIS_SUBAGENT_DIR": str(tmp_path)}

    def run(event: str, payload: str = "{}") -> None:
        [command] = [h["command"] for g in hooks[event] for h in g["hooks"] if "pane_state.sh" in h["command"]]
        subprocess.run(["sh", "-c", command], input=payload, text=True, env=env, check=True, timeout=5)

    run("SubagentStart", '{"agent_id":"agent-a1"}')
    run("SubagentStart", '{"agent_id":"agent-b2"}')
    run("Stop")
    assert pane.state() == "working"
    run("SubagentStop", '{"agent_id":"agent-a1"}')
    assert pane.state() == "working"
    run("SubagentStop", '{"agent_id":"agent-b2"}')
    assert pane.state() == "done"

    # Not held: a subagent stopping under a working turn leaves it working.
    run("UserPromptSubmit")
    run("SubagentStart", '{"agent_id":"agent-c3"}')
    run("SubagentStop", '{"agent_id":"agent-c3"}')
    assert pane.state() == "working"

    stale = tmp_path / pane.id / "agent-d4"
    stale.parent.mkdir(exist_ok=True)
    stale.touch()
    old = time.time() - 5 * 3600
    os.utime(stale, (old, old))
    run("Stop")
    assert pane.state() == "done"


def test_a_compaction_reads_working_and_hands_back_the_dot_it_found(pane: Pane) -> None:
    """A /compact after the turn ended keeps the agent busy, so the tab is
    violet until it ends; then the finish it had comes back with its own
    stamp, so a finish already seen is not lit again. One inside a turn, or
    one that something else re-marked meanwhile, is left alone."""
    hooks = json.loads((HERE / "claude_hooks.json").read_text())["hooks"]

    def run(event: str) -> None:
        [command] = [h["command"] for g in hooks[event] for h in g["hooks"] if "pane_state.sh" in h["command"]]
        subprocess.run(["sh", "-c", command], input="{}", text=True, env=pane.env, check=True, timeout=5)

    def stamp() -> str:
        return subprocess.run(
            [*pane.tmux, "show-options", "-pqv", "-t", pane.id, "@hai_state_at"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()

    run("UserPromptSubmit")
    run("Stop")
    finished = stamp()
    assert pane.state() == "done" and finished
    run("PreCompact")
    assert pane.state() == "working"
    assert stamp() != finished
    run("PostCompact")
    assert (pane.state(), stamp()) == ("done", finished)

    # Inside a turn: working throughout, and the turn's own Stop finishes it.
    run("UserPromptSubmit")
    during = stamp()
    run("PreCompact")
    run("PostCompact")
    assert (pane.state(), stamp()) == ("working", during)

    # Re-marked while compacting: that mark stands.
    run("Stop")
    run("PreCompact")
    run("PermissionRequest")
    run("PostCompact")
    assert pane.state() == "waiting"

    # A pane never marked before goes back to no dot at all.
    pane.clear()
    subprocess.run([*pane.tmux, "set-option", "-pu", "-t", pane.id, "@hai_state_at"], timeout=5)
    run("PreCompact")
    assert pane.state() == "working"
    run("PostCompact")
    assert (pane.state(), stamp()) == ("", "")


def test_an_event_with_no_id_in_it_writes_nothing(pane: Pane) -> None:
    """A hook that exits non-zero interrupts the agent, so a payload this cannot
    read is silence, not a failure — and never an empty id in the record."""
    for payload in ["", "{}", "not json at all", '{"session_id":"../../etc/passwd"}']:
        done = subprocess.run(
            ["sh", str(SCRIPT), "session"], input=payload, text=True, env=pane.env, timeout=5,
        )
        assert done.returncode == 0, payload
        assert pane.session() == "", payload


def test_the_stamp_moves_only_when_the_state_changes(pane: Pane) -> None:
    """The cockpit keys a finished tab's "seen" to `@hai_state_at`: a finish
    already read stays read across a reload, the next one reads as new. So
    `working`, re-sent on every tool call, must not move it."""
    def stamp() -> str:
        return subprocess.run(
            [*pane.tmux, "show-options", "-pqv", "-t", pane.id, "@hai_state_at"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()

    stamps = []
    for word in ["working", "working", "done", "done", "working", "done"]:
        subprocess.run(["sh", str(SCRIPT), word], env=pane.env, check=True, timeout=5)
        stamps.append(stamp())
    assert stamps[0]
    assert stamps[0] == stamps[1] and stamps[2] == stamps[3]
    assert len({stamps[1], stamps[3], stamps[4], stamps[5]}) == 4


def test_the_script_never_fails_and_writes_only_a_known_word(pane: Pane) -> None:
    """A hook that exits non-zero puts an error in front of the agent, so every
    refusal here is silent — and a word it does not know is never written."""
    outside = {k: v for k, v in pane.env.items() if k != "TMUX_PANE"}
    gone = {**pane.env, "TMUX": f"{pane.dir}/no-such-socket,0,0"}
    for env, word in [(outside, "working"), (pane.env, "rm -rf ~"), (gone, "working")]:
        assert subprocess.run(["sh", str(SCRIPT), word], env=env, timeout=5).returncode == 0
    assert pane.state() == ""


@pytest.mark.skipif(not HAVE_BUN, reason="bun is the runtime omp runs its hooks on")
def test_the_omp_state_hook_follows_the_agent(pane: Pane, tmp_path: Path) -> None:
    driver = tmp_path / "drive.mjs"
    driver.write_text(
        f"import hook from {json.dumps(str(HERE / 'omp_state_hook.js'))};\n"
        "const handlers = {};\n"
        "hook({ on: (name, fn) => { handlers[name] = fn; } });\n"
        "handlers[process.argv[2]](JSON.parse(process.argv[3]), {});\n"
    )
    steps = [
        ("agent_start", {}, "working"),
        ("tool_approval_requested", {"toolName": "bash"}, "waiting"),
        ("tool_approval_resolved", {"toolName": "bash", "approved": True}, "working"),
        ("tool_call", {"toolName": "ask"}, "waiting"),
        ("tool_result", {"toolName": "ask"}, "working"),
        # Neither of these is the agent settling or asking anything.
        ("agent_end", {"willContinue": True}, "working"),
        ("tool_call", {"toolName": "bash"}, "working"),
        ("agent_end", {}, "done"),
        ("session_before_compact", {}, "working"),
        ("session_compact", {}, "done"),
    ]
    for name, event, want in steps:
        subprocess.run(
            bun_runtime.argv(str(driver), name, json.dumps(event)),
            env=bun_runtime.env(pane.env), check=True, timeout=30,
        )
        assert pane.state() == want, (name, event)


@pytest.mark.skipif(not HAVE_BUN, reason="bun is the runtime omp runs its hooks on")
def test_the_omp_state_hook_records_the_tab_s_own_session(pane: Pane, tmp_path: Path) -> None:
    """omp has no SessionStart with an id: the hook reads the session file off
    the context on start, switch and branch, and a subagent's start, which omp
    fires in the subagent's own session, leaves the tab's id alone."""
    driver = tmp_path / "drive.mjs"
    driver.write_text(
        f"import hook from {json.dumps(str(HERE / 'omp_state_hook.js'))};\n"
        "const handlers = {};\n"
        "hook({ on: (name, fn) => { handlers[name] = fn; } });\n"
        "const [name, kind, file] = process.argv.slice(2);\n"
        "handlers[name]({ type: name }, { agent: { kind }, sessionManager: { getSessionFile: () => file } });\n"
    )
    stems = [
        "2026-11-03T08-12-33-123Z_01a0e2d3-f67d-70b2-ac4f-668a55343951",
        "2026-11-03T09-00-01-000Z_01a0e2d3-f67d-70b2-ac4f-000000000002",
        "2026-11-03T09-30-45-500Z_01a0e2d3-f67d-70b2-ac4f-000000000003",
    ]

    def fire(name: str, kind: str, file: str) -> None:
        subprocess.run(bun_runtime.argv(str(driver), name, kind, file),
                       env=bun_runtime.env(pane.env), check=True, timeout=30)

    for name, stem in zip(["session_start", "session_switch", "session_branch"], stems, strict=True):
        fire(name, "main", f"/sessions/-proj/{stem}.jsonl")
        assert pane.session() == stem, name
    fire("session_start", "sub", f"/sessions/-proj/{stems[2]}/0-Explore.jsonl")
    assert pane.session() == stems[2]
    fire("session_start", "main", "")
    assert pane.session() == stems[2]


@pytest.mark.skipif(not HAVE_BUN, reason="bun is the runtime omp runs its hooks on")
def test_the_omp_state_hook_prefills_a_fresh_main_session_only(pane: Pane, tmp_path: Path) -> None:
    """A cockpit ask opens an omp tab with `PRONIS_PREFILL`: the text lands in the
    input box once, for a fresh main session, never a resumed one (its file is
    already on disk), a subagent's, or with no ui or no text to place."""
    driver = tmp_path / "drive.mjs"
    driver.write_text(
        f"import hook from {json.dumps(str(HERE / 'omp_state_hook.js'))};\n"
        "const handlers = {};\n"
        "hook({ on: (name, fn) => { (handlers[name] ??= []).push(fn); } });\n"
        "const [kind, onDisk, ui] = process.argv.slice(2);\n"
        "const set = [];\n"
        "const ctx = { agent: { kind }, sessionManager: { isSessionOnDisk: () => onDisk === 'disk' } };\n"
        "if (ui === 'ui') ctx.ui = { setEditorText: (t) => set.push(t) };\n"
        "for (const fn of handlers.session_start) fn({ type: 'session_start' }, ctx);\n"
        "console.log(JSON.stringify(set));\n"
    )

    def placed(kind: str, disk: str, ui: str, text: str | None) -> list[str]:
        env = bun_runtime.env({k: v for k, v in pane.env.items() if k != "PRONIS_PREFILL"})
        if text is not None:
            env["PRONIS_PREFILL"] = text
        out = subprocess.run(bun_runtime.argv(str(driver), kind, disk, ui), env=env,
                             check=True, capture_output=True, text=True, timeout=30)
        return json.loads(out.stdout.splitlines()[-1])

    assert placed("main", "fresh", "ui", "why did sync fail?") == ["why did sync fail?"]
    assert placed("main", "disk", "ui", "why did sync fail?") == []
    assert placed("sub", "fresh", "ui", "why did sync fail?") == []
    assert placed("main", "fresh", "ui", None) == []
    assert placed("main", "fresh", "ui", "") == []
    assert placed("main", "fresh", "none", "why did sync fail?") == []


def test_an_omp_session_stem_is_an_id_and_a_path_is_not(pane: Pane) -> None:
    for payload, want in [
        ('{"session_id":"2026-11-03T08-12-33-123Z_01a0e2d3-f67d"}', "2026-11-03T08-12-33-123Z_01a0e2d3-f67d"),
        ('{"session_id":"../x"}', "2026-11-03T08-12-33-123Z_01a0e2d3-f67d"),
        ('{"session_id":"a/b"}', "2026-11-03T08-12-33-123Z_01a0e2d3-f67d"),
    ]:
        subprocess.run(["sh", str(SCRIPT), "session"], input=payload, text=True, env=pane.env, timeout=5)
        assert pane.session() == want, payload


@pytest.mark.skipif(not HAVE_BUN, reason="bun is the runtime omp runs its hooks on")
def test_the_omp_hai_gate_shows_a_parked_ask_as_waiting(pane: Pane) -> None:
    """omp's own approval events never see a row the gate parks, so the gate
    marks it: waiting while nobody has answered, working again after."""
    proc = subprocess.Popen(
        bun_runtime.argv(str(HERE / "omp_hook_cases.mjs"), "ask_nobody_answers"),
        env={**bun_runtime.env(), "PRONIS_TEST_TMUX": pane.env["TMUX"], "PRONIS_TEST_TMUX_PANE": pane.id},
        cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )
    seen = set()
    deadline = time.monotonic() + 20
    while proc.poll() is None and time.monotonic() < deadline:
        seen.add(pane.state())
        time.sleep(0.05)
    assert proc.wait(timeout=10) == 0, proc.stderr.read()
    assert "waiting" in seen
    assert pane.state() == "working"


def test_name_is_the_cockpit_tab_only_on_the_cockpits_own_server(pane: Pane) -> None:
    """An approval names the tab it was asked from: the session on the
    cockpit's `cockpit` socket, or `hai`, the one an older surface used until
    setup's switch (plan F5), and nothing from any other tmux server."""
    def name(env: dict) -> str:
        return subprocess.run(["sh", str(SCRIPT), "name"], env=env, capture_output=True,
                              text=True, timeout=5).stdout.strip()

    for socket in ("cockpit", "hai"):
        cockpit = Pane(socket=socket)
        try:
            assert name(cockpit.env) == "t", socket
        finally:
            cockpit.close()
    assert name(pane.env) == ""
    assert name({k: v for k, v in pane.env.items() if k != "TMUX_PANE"}) == ""
