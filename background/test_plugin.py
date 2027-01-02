"""The two actuation tools, against fakes.

Nothing here spawns `notify-send`, opens a socket, or starts an omp process:
`send`, `run_plan` and the lane are all injected. The engine's registry is
touched only by importing the module, which is what the plugin loader does.
"""

from __future__ import annotations

import contextvars
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from openjarvis.agents import turn_stop

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from background import coder, plugin  # noqa: E402


@pytest.fixture(autouse=True)
def _slot_free():
    """No test may leave the one-run slot held for the next one."""
    yield
    for slot in (plugin._running, plugin._learning):
        if slot.locked():
            slot.release()


@pytest.fixture(autouse=True)
def links(monkeypatch) -> list[tuple]:
    """Every `code.*` frame a test's run would have sent the live surface, kept here instead."""
    sent: list[tuple] = []
    monkeypatch.setattr(plugin, "talk_link", lambda kind, **fields: sent.append((kind, fields)))
    return sent


@pytest.fixture(autouse=True)
def _no_home_places(monkeypatch) -> None:
    """The cockpit's folders come from the owner's home; a test that wants some names them."""
    monkeypatch.setattr(plugin, "places", list)


class Recorder:
    def __init__(self, boom: Exception | None = None) -> None:
        self.calls: list[tuple] = []
        self._boom = boom

    def __call__(self, *args, **_) -> None:
        self.calls.append(args)
        if self._boom is not None:
            raise self._boom


# --- notify ---------------------------------------------------------------


@pytest.fixture(autouse=True)
def _acts_off(monkeypatch):
    """Off as on a fresh box: this one's own switch and dial never decide a test."""
    monkeypatch.setattr(plugin.trust, "claude_acts", lambda *_: False)


def test_a_notification_reaches_the_bus_with_the_app_name_every_surface_filters_on() -> None:
    sent = Recorder()
    result = plugin.NotifyTool(notify=sent).execute(
        title="Approval waiting", body="rm -rf", urgency="critical"
    )
    assert result.success
    assert sent.calls == [("Approval waiting", "rm -rf", "critical")]


def test_an_urgency_notify_send_would_reject_never_reaches_it() -> None:
    sent = Recorder()
    result = plugin.NotifyTool(notify=sent).execute(title="x", body="y", urgency="screaming")
    assert not result.success
    assert sent.calls == []


def test_a_notification_that_did_not_land_is_reported_as_a_failure() -> None:
    # The model has to know the owner was not told; a silent success here is how
    # something urgent goes nowhere.
    sent = Recorder(boom=FileNotFoundError("notify-send"))
    result = plugin.NotifyTool(notify=sent).execute(title="x", body="y")
    assert not result.success
    assert "not delivered" in result.content


def test_a_titleless_notification_is_refused() -> None:
    assert not plugin.NotifyTool(notify=Recorder()).execute(title="  ", body="y").success


def test_a_notification_from_the_owners_own_talk_is_refused() -> None:
    # A Talk turn notified the owner of the message he had just sent while he watched
    # the reply (2026-12-09): the reply is where he reads it.
    sent = Recorder()

    def in_talk(asker: str = ""):
        plugin.talk_scope.begin("talk-1")
        plugin.talk_scope.ASKER.set(asker)
        return plugin.NotifyTool(notify=sent).execute(title="x", body="y")

    refused = contextvars.copy_context().run(in_talk)
    assert not refused.success and "reply" in refused.content
    assert sent.calls == []
    # Someone else's turn (a trusted @jarvis caller) and a job outside any talk still notify.
    assert contextvars.copy_context().run(in_talk, "a friend").success
    assert plugin.NotifyTool(notify=sent).execute(title="x", body="y").success
    assert len(sent.calls) == 2


# --- system_status ----------------------------------------------------------


def test_system_status_asks_nothing_and_returns_the_summary(monkeypatch) -> None:
    from machine.system import status

    tool = plugin.SystemStatusTool()
    # One optional parameter, nothing required, and no approval card for a read.
    assert set(tool.spec.parameters["properties"]) == {"part"}
    assert not tool.spec.parameters.get("required")
    assert not tool.spec.requires_confirmation
    monkeypatch.setattr(status, "summary", lambda: "Nothing is wrong.")
    monkeypatch.setattr(status, "part_detail", lambda name: f"detail of {name}")
    assert tool.execute().content == "Nothing is wrong."
    assert tool.execute(part="  ").content == "Nothing is wrong."
    assert tool.execute(part="embed").content == "detail of embed"


def test_a_status_that_could_not_be_read_is_reported_as_a_failure(monkeypatch) -> None:
    from machine.system import status

    monkeypatch.setattr(status, "summary", lambda: (_ for _ in ()).throw(OSError("gone")))
    result = plugin.SystemStatusTool().execute()
    assert not result.success and "could not be read" in result.content


# --- git_sync ---------------------------------------------------------------


def test_git_sync_runs_a_from_chat_pass_outside_the_gateway_and_returns_its_report(monkeypatch) -> None:
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "pronis: level at 967dc8e\nsurface: pushed 1 commit(s)\n", "")

    monkeypatch.setattr(plugin.subprocess, "run", run)
    tool = plugin.GitSyncTool()
    assert tool.spec.parameters["properties"] == {} and not tool.spec.requires_confirmation
    result = tool.execute()
    assert result.success
    assert result.content == ("Sync pass finished. Its report, one line each:\n"
                              "pronis: level at 967dc8e\nsurface: pushed 1 commit(s)")
    (argv,) = calls
    # Its own transient unit, so the pass's restarts never kill the process that asked.
    assert argv[:2] == ["systemd-run", "--user"] and "--wait" in argv
    assert argv[-2:] == [str(plugin.ROOT / "machine" / "sync" / "git_sync.py"), "--from-chat"]


def test_a_git_sync_that_failed_says_why(monkeypatch) -> None:
    monkeypatch.setattr(plugin.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(
        argv, 1, "", "Failed to connect to bus"))
    result = plugin.GitSyncTool().execute()
    assert not result.success
    assert result.content == "the sync failed (exit 1): Failed to connect to bus"


# --- tab_messages -----------------------------------------------------------

TABS = [
    {"name": "hai-claude-3", "title": "Claude Code", "task": "\u2733 List the TODOs", "state": "done",
     "cwd": "/home/someone/code", "reply": {"agent": "claude-code", "text": "Found 3 TODOs.",
                                            "at": "2026-11-13T09:00:00Z"}},
    {"name": "hai-omp-4", "title": "omp (local)", "task": "", "state": "working",
     "cwd": "/home/someone/code", "reply": None},
]


def test_tab_messages_reads_every_tab_or_the_named_one(monkeypatch) -> None:
    asked = []
    monkeypatch.setattr(plugin, "_records", lambda *args: asked.append(args) or TABS)
    tool = plugin.TabMessagesTool()
    assert not tool.spec.parameters.get("required") and not tool.spec.requires_confirmation
    text = tool.execute().content
    assert asked == [("--replies", "")]
    assert text.splitlines() == [
        "2 agent tabs are open.",
        "Tab hai-claude-3 (Claude Code, done, in /home/someone/code), task: List the TODOs."
        " Its last message, at 2026-11-13T09:00:00Z: Found 3 TODOs.",
        "Tab hai-omp-4 (omp (local), working, in /home/someone/code), task: none shown."
        " It has not written a message yet.",
    ]
    tool.execute(tab=" hai-omp-4 ")
    assert asked[-1] == ("--replies", "hai-omp-4")


def _clock(monkeypatch, polls: list) -> list:
    """A fake clock: each sleep advances it, so a wait runs without waiting."""
    now = [0.0]
    monkeypatch.setattr(plugin.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(plugin, "_sleep", lambda s: (polls.append(s), now.__setitem__(0, now[0] + s)))
    return now


def test_wait_holds_until_the_named_tab_is_done(monkeypatch) -> None:
    # Owner, 2026-11-13: the tab's answer, once Claude Code is done, as an option.
    states = iter(["working", "working", "done"])
    asked = []

    def records(*args):
        asked.append(args)
        return [{**TABS[0], "state": next(states) if args == ("--tabs",) else "done"}]

    monkeypatch.setattr(plugin, "_records", records)
    polls: list = []
    _clock(monkeypatch, polls)
    tool = plugin.TabMessagesTool()
    assert set(tool.spec.parameters["properties"]) == {"tab", "wait"}
    assert tool.spec.timeout_seconds > plugin.TAB_WAIT_S
    text = tool.execute(tab="hai-claude-3", wait=True).content
    assert polls == [plugin.TAB_POLL_S, plugin.TAB_POLL_S]
    # The cheap row is polled; the transcripts are read once, at the end.
    assert asked == [("--tabs",)] * 3 + [("--replies", "hai-claude-3")]
    assert "done" in text and "Found 3 TODOs." in text and "may not be" not in text


def test_wait_gives_up_at_the_cap_and_says_so(monkeypatch) -> None:
    monkeypatch.setattr(plugin, "_records", lambda *a: [{**TABS[0], "state": "working"}])
    polls: list = []
    _clock(monkeypatch, polls)
    text = plugin.TabMessagesTool().execute(tab="hai-claude-3", wait=True).content
    assert sum(polls) == plugin.TAB_WAIT_S
    assert text.startswith(f"Tab hai-claude-3 is still working after {plugin.TAB_WAIT_S // 60} minutes")
    assert "may not be its final answer" in text


def test_wait_returns_at_once_for_a_tab_waiting_on_the_owner_or_with_no_tab_named(monkeypatch) -> None:
    asked = []
    monkeypatch.setattr(plugin, "_records", lambda *a: asked.append(a) or [{**TABS[0], "state": "waiting"}])
    polls: list = []
    _clock(monkeypatch, polls)
    plugin.TabMessagesTool().execute(tab="hai-claude-3", wait=True)
    plugin.TabMessagesTool().execute(wait=True)  # every tab: never held
    assert polls == [] and ("--replies", "") in asked


def test_a_stopped_turn_ends_the_wait(monkeypatch) -> None:
    monkeypatch.setattr(plugin, "_records", lambda *a: [{**TABS[0], "state": "working"}])
    polls: list = []
    _clock(monkeypatch, polls)
    monkeypatch.setattr(plugin.turn_stop, "stopped", lambda: len(polls) >= 2)
    plugin.TabMessagesTool().execute(tab="hai-claude-3", wait=True)
    assert len(polls) == 2


def test_tab_messages_says_when_a_working_tab_may_not_be_done() -> None:
    working = {**TABS[0], "state": "working"}
    line = plugin._tab_line(working)
    assert "still working, so this may not be its final answer" in line


def test_tab_messages_states_no_tab_outright(monkeypatch) -> None:
    monkeypatch.setattr(plugin, "_records", lambda *args: [])
    assert plugin.TabMessagesTool().execute().content == "No agent tab is open."
    named = plugin.TabMessagesTool().execute(tab="hai-claude-9").content
    assert named.startswith("No tab named hai-claude-9 is open.")
    monkeypatch.setattr(plugin, "_records", lambda *args: (_ for _ in ()).throw(ValueError("exit 1")))
    failed = plugin.TabMessagesTool().execute()
    assert not failed.success and "could not be read" in failed.content


def test_a_long_message_is_cut_and_says_so() -> None:
    long = {**TABS[0], "reply": {**TABS[0]["reply"], "text": "x" * 5000}}
    line = plugin._tab_line(long)
    assert line.endswith("[cut]") and len(line) < plugin.TAB_TEXT_CAP + 300


def test_one_tab_asked_by_name_gives_its_whole_answer(monkeypatch) -> None:
    # A 1500 cut made an @jarvis turn open four tabs, each to read the last one's rest (2026-11-15).
    long = {**TABS[0], "reply": {**TABS[0]["reply"], "text": "word " * 1000}}
    monkeypatch.setattr(plugin, "_records", lambda *a: [long] if a[-1] else [long, long])
    one = plugin.TabMessagesTool().execute(tab=long["name"]).content
    assert "[cut]" not in one and one.count("word") == 1000
    every = plugin.TabMessagesTool().execute().content
    assert every.count("[cut]") == 2
    assert "earlier ones cannot" in one and "earlier ones cannot" not in every


# --- code: the ask runner ---------------------------------------------------


def _step(text: str = "the journal is about X", ok: bool = True) -> coder.StepResult:
    return coder.StepResult(instruction="", ok=ok, session_id="s", session_path=None, text=text,
                            exit_code=0 if ok else 1, seconds=12.0)


def test_ask_answers_inside_the_call_with_no_tab_and_no_lane(tmp_path: Path) -> None:
    asked: list = []

    def ask(task, cwd, *, runner):
        asked.append((task, cwd))
        return _step()

    tool = plugin.CodeTool(run=Recorder(), list_launchers=_no_socket, spawn=_no_socket, ask=ask)
    result = tool.execute(levels=["read the journal", "sum it up"], cwd=str(tmp_path), runner="ask")
    assert result.success and "the journal is about X" in result.content
    assert "finished answer" in result.content
    # Any folder, not only a repository; the steps reach it as one task.
    assert asked == [("Do these steps in order: 1. read the journal 2. sum it up", tmp_path)]
    assert tool._run.calls == []


def test_ask_says_when_the_run_failed_and_what_it_said(tmp_path: Path) -> None:
    tool = plugin.CodeTool(ask=lambda *a, **k: _step("could not read it", ok=False))
    result = tool.execute(levels=["read"], cwd=str(tmp_path), runner="ask")
    assert not result.success and "could not read it" in result.content
    broke = plugin.CodeTool(ask=lambda *a, **k: (_ for _ in ()).throw(coder.CoderError("no claude")))
    result = broke.execute(levels=["read"], cwd=str(tmp_path), runner="ask")
    assert not result.success and "no claude" in result.content


def test_ask_runs_read_only_on_the_ask_tier(tmp_path: Path, monkeypatch) -> None:
    seen: dict = {}

    def run_tier(tier, prompt, **kw):
        seen.update(kw, tier=tier.name, kind=tier.runner, prompt=prompt)
        return _step()

    monkeypatch.setattr(plugin.coder, "run_tier", run_tier)
    plugin.run_ask("read the journal", tmp_path, runner=plugin.Stoppable())
    assert seen["tier"] == coder.load_catalogue().ask and seen["kind"] == "claude"
    assert seen["read_only"] is True and seen["max_time_s"] == plugin.ASK_MAX_S
    assert seen["prompt"].endswith("read the journal") and "headless" in seen["prompt"]


# --- code: the act runner, Claude Code that may change things ----------------


@pytest.fixture
def acts_on(monkeypatch):
    monkeypatch.setattr(plugin.trust, "claude_acts", lambda *_: True)


def test_act_is_neither_offered_nor_run_until_the_owner_turned_it_on(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(plugin.trust, "claude_acts", lambda *_: False)
    asked: list = []
    tool = plugin.CodeTool(run=Recorder(), list_launchers=lambda: [], ask=lambda *a, **k: asked.append(a) or _step())
    assert tool.spec.parameters["properties"]["runner"]["enum"] == ["lane", "ask"]
    assert "`act`" not in tool.spec.description
    call = {"levels": ["x"], "cwd": str(tmp_path), "runner": "act"}
    assert "pronis trust claude-acts" in tool.precheck(call)
    assert not tool.execute(**call).success and asked == []


def test_act_runs_with_full_access_and_its_answer_is_relayed(tmp_path: Path, monkeypatch, acts_on) -> None:
    seen: dict = {}

    def run_tier(tier, prompt, **kw):
        seen.update(kw, tier=tier.name, prompt=prompt)
        return _step("the node is up")

    monkeypatch.setattr(plugin.coder, "run_tier", run_tier)
    tool = plugin.CodeTool(run=Recorder(), list_launchers=lambda: [])
    assert tool.spec.parameters["properties"]["runner"]["enum"] == ["lane", "ask", "act"]
    result = tool.execute(levels=["is the node up"], cwd=str(tmp_path), runner="act")
    # `finished answer:` is what @claude's reply is cut from (texting jarvis_turn.RELAYED).
    assert result.success and result.content.endswith("This is its finished answer:\nthe node is up")
    assert "read-only" not in result.content
    assert seen["unsafe"] is True and seen["read_only"] is False and seen["max_time_s"] == plugin.ASK_MAX_S
    assert "Never send a message" in seen["prompt"] and seen["prompt"].endswith("is the node up")


def test_act_turned_off_between_the_card_and_the_run_does_not_run(tmp_path: Path, monkeypatch) -> None:
    on = [True]
    monkeypatch.setattr(plugin.trust, "claude_acts", lambda *_: on[0])
    tool = plugin.CodeTool(list_launchers=lambda: [], ask=lambda *a, **k: pytest.fail("it ran"))
    call = {"levels": ["x"], "cwd": str(tmp_path), "runner": "act"}
    assert tool.precheck(call) is None
    on[0] = False
    assert not tool.execute(**call).success


def test_act_is_never_for_someone_else(guest_home, acts_on) -> None:
    tool = plugin.CodeTool(ask=lambda *a, **k: pytest.fail("it ran"))
    token = _asker("a friend")
    try:
        refused = tool.execute(levels=["x"], cwd=str(plugin.guest_dir()), runner="act")
        assert not refused.success and "only runner `ask`" in refused.content
    finally:
        plugin.talk_scope.ASKER.reset(token)


# --- today ------------------------------------------------------------------


def _surface(tmp_path: Path, monkeypatch) -> Path:
    """A stand-in surface checkout: the tool only needs its python and script to exist."""
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "today.py").write_text("")
    (tmp_path / "scripts" / "mail.py").write_text("")
    monkeypatch.setattr(plugin, "SURFACE", tmp_path)
    monkeypatch.setattr(plugin, "SURFACE_ENV", tmp_path / "surface.env")
    return tmp_path


def _ran(stdout: str = "Calendar today:\n- 09:00 Standup", code: int = 0):
    calls: list = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, code, stdout, "")

    run.calls = calls
    return run


def test_today_is_picked_for_planning_words_and_marked_as_outside_content(tmp_path: Path, monkeypatch) -> None:
    _surface(tmp_path, monkeypatch)
    tool = plugin.TodayTool()
    words = tool.spec.description.casefold()
    for word in ("planning", "agenda", "schedule", "tasks", "what do i have today"):
        assert word in words, word
    assert not tool.spec.requires_confirmation and not tool.spec.parameters.get("required")
    # Invites carry strangers' text: the executor stamps a non-local tool's result EXTERNAL.
    assert tool.is_local is False
    from openjarvis.core.types import ToolCall
    from openjarvis.tools._stubs import ToolExecutor

    fake = _ran("Calendar today:\n- 09:00 Standup")
    tool._run = fake
    result = ToolExecutor([tool], taint_tracking=True).execute(ToolCall(id="1", name="today", arguments="{}"))
    assert result.success and "external" in result.metadata["taint"]
    # The owner's day is secret whatever it says: the talk that read it stays home (D.130).
    from openjarvis.security.taint import TaintLabel
    assert TaintLabel.SECRET in result.metadata["_taint"].labels


def test_today_runs_the_surface_reader_and_returns_its_text(tmp_path: Path, monkeypatch) -> None:
    surface = _surface(tmp_path, monkeypatch)
    fake = _ran()
    result = plugin.TodayTool(run=fake).execute(days=3)
    assert result.success and result.content.startswith("Calendar today:")
    cmd, kw = fake.calls[0]
    assert cmd == [str(surface / ".venv/bin/python"), str(surface / "scripts/today.py"), "3"]
    assert kw["timeout"] == plugin.TODAY_TIMEOUT_S
    # A bad or absent `days` is one day, a far one is a week.
    for given, wanted in ((None, "1"), ("x", "1"), (99, "7"), (0, "1")):
        plugin.TodayTool(run=(f2 := _ran())).execute(days=given)
        assert f2.calls[0][0][-1] == wanted, given


def test_today_reports_a_reader_that_failed_never_an_empty_day(tmp_path: Path, monkeypatch) -> None:
    surface = _surface(tmp_path, monkeypatch)
    for fake in (_ran("", 1), _ran("   ", 0),
                 lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("x", 1))):
        result = plugin.TodayTool(run=fake).execute()
        assert not result.success and "could not be read" in result.content
    for gone in (surface / ".venv/bin/python", surface / "scripts/today.py"):
        gone.unlink()
        result = plugin.TodayTool(run=_ran()).execute()
        assert not result.success and "not installed" in result.content
        gone.write_text("")


def test_today_takes_only_named_keys_from_the_surface_env(tmp_path: Path, monkeypatch) -> None:
    _surface(tmp_path, monkeypatch)
    (tmp_path / "surface.env").write_text(
        'PRONIS_TASKS_FILE="/x/Tasks.md"\nPRONIS_BRIEF_FILES=/a.md:/b.md\nPRONIS_SECRET_THING=hunter2\n# c=1\n')
    monkeypatch.delenv("PRONIS_TASKS_FILE", raising=False)
    monkeypatch.setenv("PRONIS_BRIEF_FILES", "/mine.md")
    env = plugin._surface_env()
    assert env["PRONIS_TASKS_FILE"] == "/x/Tasks.md"
    assert env["PRONIS_BRIEF_FILES"] == "/mine.md"  # the process's own value wins
    assert "PRONIS_SECRET_THING" not in env
    (tmp_path / "surface.env").unlink()
    assert "PRONIS_TASKS_FILE" not in plugin._surface_env()


# --- code -----------------------------------------------------------------


def test_a_run_starts_with_the_levels_and_the_repo_it_was_given(tmp_path: Path) -> None:
    started = Recorder()
    root = _git_repo(tmp_path)
    result = plugin.CodeTool(run=started).execute(levels=["one", "two"], cwd=str(root))
    assert result.success
    assert started.calls == [(["one", "two"], root)]


def test_a_second_run_is_refused_while_one_is_going(tmp_path: Path) -> None:
    # The thread this starts never releases the slot, because `run` is a stub
    # that is not `run_plan` — which is the state a live run is in for minutes.
    held = Recorder()
    plugin._running.acquire()
    result = plugin.CodeTool(run=held).execute(levels=["one"], cwd=str(_git_repo(tmp_path)))
    assert not result.success
    assert "already going" in result.content
    assert held.calls == []


def test_a_finished_run_gives_the_slot_back(tmp_path: Path) -> None:
    done = Recorder()
    plugin.CodeTool(run=done).execute(levels=["one"], cwd=str(_git_repo(tmp_path)))
    for thread in __import__("threading").enumerate():
        if thread.name == "pronis-coder":
            thread.join(timeout=5)
    assert not plugin._running.locked()


def test_a_run_in_a_directory_that_is_not_there_never_starts(tmp_path: Path) -> None:
    started = Recorder()
    result = plugin.CodeTool(run=started).execute(levels=["one"], cwd=str(tmp_path / "nope"))
    assert not result.success
    assert started.calls == []
    assert not plugin._running.locked(), "a refused run must not eat the slot"


def test_an_empty_plan_is_refused(tmp_path: Path) -> None:
    assert not plugin.CodeTool(run=Recorder()).execute(levels=[], cwd=str(_git_repo(tmp_path))).success


# --- code: runners ---------------------------------------------------------

OPTIONS = [{"key": "omp-door", "title": "omp on the local model"}, {"key": "claude", "title": "Claude Code"}]


def _no_socket(*a, **k):
    raise AssertionError("the surface was called")


def test_the_spec_offers_the_lane_and_every_launcher_in_the_listing() -> None:
    spec = plugin.CodeTool(list_launchers=lambda: OPTIONS).spec
    assert spec.parameters["properties"]["runner"]["enum"] == ["lane", "ask", "omp-door", "claude"]
    assert "omp on the local model" in spec.description and "Claude Code" in spec.description
    assert spec.parameters["required"] == ["levels", "cwd"]


def _composition(tmp_path: Path, monkeypatch) -> Path:
    """A stand-in composition root holding two repositories and a plain folder."""
    root = tmp_path / "root"
    for name in ("", "pronis-a", "zeta"):
        (root / name / ".git").mkdir(parents=True)
    (root / "docs").mkdir()
    monkeypatch.setattr(plugin, "ROOT", root)
    return root


def test_the_spec_names_this_boxs_repositories(tmp_path: Path, monkeypatch) -> None:
    # A local model given only "absolute path" guessed /, /root, /home/<a name> (2026-11-12).
    root = _composition(tmp_path, monkeypatch)
    cwd = plugin.CodeTool(list_launchers=list).spec.parameters["properties"]["cwd"]["description"]
    assert f"{root}, {root}/pronis-a, {root}/zeta" in cwd
    assert f"{root}/docs" not in cwd


def test_a_refused_folder_names_the_repositories_to_pick_from(tmp_path: Path, monkeypatch) -> None:
    root = _composition(tmp_path, monkeypatch)
    tool = plugin.CodeTool(run=Recorder(), list_launchers=list)
    for guess in ("/nowhere/at/all", str(tmp_path)):
        result = tool.execute(levels=["look"], cwd=guess)
        assert not result.success
        assert f"{root}/pronis-a" in result.content, result.content


def test_a_tab_is_offered_the_cockpits_folders_and_the_lane_only_repositories(
    tmp_path: Path, monkeypatch,
) -> None:
    # A Talk tab opened in a guessed folder when the work sat outside the root (2026-11-12).
    root = _composition(tmp_path, monkeypatch)
    folders = lambda: ["/home/someone/work/app", "/home/someone/notes"]
    cwd = plugin.CodeTool(list_launchers=lambda: OPTIONS, list_places=folders).spec.parameters[
        "properties"]["cwd"]["description"]
    assert f"{root}/pronis-a" in cwd and "/home/someone/work/app, /home/someone/notes" in cwd
    alone = plugin.CodeTool(list_launchers=list, list_places=folders).spec.parameters[
        "properties"]["cwd"]["description"]
    assert "/home/someone" not in alone, "the lane alone cannot use a folder outside a repository"
    tool = plugin.CodeTool(run=Recorder(), list_launchers=lambda: OPTIONS, list_places=folders,
                           spawn=_no_socket)
    refused = tool.execute(levels=["look"], cwd="/nowhere/at/all", runner="claude")
    assert not refused.success and "/home/someone/work/app" in refused.content


def test_the_talk_lane_runs_on_whichever_local_model_is_loaded() -> None:
    # Pinned to this box's own model, a run spun 5 minutes on refused calls while the owner
    # had switched it off for the Tiiny (2026-11-12).
    import yaml

    models = yaml.safe_load((plugin.SURFACE / "omp-door-models.yml").read_text())
    ids = {m["id"] for m in models["providers"]["hai"]["models"]}
    assert coder.MODEL == "hai/any-local" and coder.MODEL.split("/", 1)[1] in ids
    assert plugin.JUDGE_MODEL == "any-local"


def test_the_start_reply_says_the_report_comes_back_into_the_talk(tmp_path: Path) -> None:
    result = plugin.CodeTool(run=Recorder()).execute(levels=["look"], cwd=str(_git_repo(tmp_path)))
    assert result.success and "added to this talk as a message" in result.content
    assert "do not wait for it" in result.content


def test_a_run_tells_the_surface_it_started_then_hands_it_the_report(
    tmp_path: Path, links: list[tuple], monkeypatch,
) -> None:
    notices: list[tuple] = []
    monkeypatch.setattr(plugin, "send", lambda *a: notices.append(a))

    def finished(levels, cwd, *, runner, notify) -> None:
        notify("Coding run finished — 1/1 levels", "Fixed.", "normal")

    plugin.CodeTool(run=finished).execute(levels=["one"], cwd=str(_git_repo(tmp_path)))
    for thread in __import__("threading").enumerate():
        if thread.name == "pronis-coder":
            thread.join(timeout=5)
    assert [kind for kind, _ in links] == ["code.started", "code.ended"]
    run = links[0][1]["run"]
    assert run and links[1][1] == {"run": run, "title": "Coding run finished — 1/1 levels", "body": "Fixed."}
    assert notices == [("Coding run finished — 1/1 levels", "Fixed.", "normal")]


def test_the_precheck_refuses_a_doomed_call_before_any_card(tmp_path: Path, monkeypatch) -> None:
    # The engine asks `precheck` before the owner's approval: a guessed folder never reaches him.
    _composition(tmp_path, monkeypatch)
    tool = plugin.CodeTool(run=Recorder(), list_launchers=lambda: OPTIONS, spawn=_no_socket)
    assert "not a directory" in tool.precheck({"levels": ["look"], "cwd": "/home/nobody-here"})
    assert "not inside a git repository" in tool.precheck({"levels": ["look"], "cwd": str(tmp_path)})
    assert tool.precheck({"levels": ["look"], "cwd": str(_git_repo(tmp_path))}) is None


def test_every_start_asks_the_owner() -> None:
    assert plugin.CodeTool(list_launchers=lambda: OPTIONS).spec.requires_confirmation is True


def _listing(tmp_path: Path, monkeypatch, body: str) -> Path:
    """A stand-in surface whose python prints `body` and counts its runs."""
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    python = tmp_path / ".venv" / "bin" / "python"
    python.write_text(f"#!/bin/sh\necho x >> '{tmp_path}/runs'\n{body}\n")
    python.chmod(0o755)
    (tmp_path / "terminals.toml").write_text("")
    monkeypatch.setattr(plugin, "SURFACE", tmp_path)
    monkeypatch.setattr(plugin, "SURFACE_ENV", tmp_path / "surface.env")
    monkeypatch.setattr(plugin, "_launchers_cache", None)
    monkeypatch.delenv("PRONIS_SURFACE_TERMINALS", raising=False)
    return tmp_path


def test_a_listing_that_fails_leaves_the_lane_alone(tmp_path: Path, monkeypatch) -> None:
    _listing(tmp_path, monkeypatch, "exit 1")
    spec = plugin.CodeTool().spec
    assert spec.parameters["properties"]["runner"]["enum"] == ["lane", "ask"]
    assert "terminal tab" not in spec.description


def test_the_listing_is_read_once_until_a_launcher_table_changes(tmp_path: Path, monkeypatch) -> None:
    _listing(tmp_path, monkeypatch, """echo '[{"key": "omp", "title": "omp"}]'""")
    assert plugin.launchers() == [{"key": "omp", "title": "omp"}]
    assert plugin.launchers() == [{"key": "omp", "title": "omp"}]
    assert (tmp_path / "runs").read_text().count("x") == 1
    (tmp_path / "user_terminals.toml").write_text("")
    plugin.launchers()
    assert (tmp_path / "runs").read_text().count("x") == 2


def _fake_surface(replies: list[dict], before: list[dict] = ()):
    """A gateway socket: a snapshot first, then, once asked, `before` and `replies`."""
    from websockets.sync.server import serve

    got: list = []

    def handler(ws) -> None:
        ws.send(json.dumps({"snapshot": {}}))
        got.append({"token": ws.request.headers["x-pronis-token"], "frame": json.loads(ws.recv(timeout=5))})
        for frame in [*before, *replies]:
            ws.send(json.dumps(frame))
        time.sleep(0.2)

    server = serve(handler, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"ws://127.0.0.1:{server.socket.getsockname()[1]}", got


def _token(tmp_path: Path) -> tuple[Path, ...]:
    path = tmp_path / "gateway-token"
    path.write_text("secret\n")
    return (path,)


def test_a_spawn_sends_the_frame_the_surface_expects_and_returns_its_reply(tmp_path: Path) -> None:
    server, url, got = _fake_surface([{"spawned": "hai-omp-door-3", "title": "omp"}])
    try:
        reply = plugin.spawn_tab("omp-door", "/work/proj", "do it", url=url, token_files=_token(tmp_path))
    finally:
        server.shutdown()
    assert reply == {"spawned": "hai-omp-door-3", "title": "omp"}
    assert got == [{"token": "secret", "frame": {
        "type": "terminal.spawn", "launcher": "omp-door", "cwd": "/work/proj", "task": "do it"}}]


def test_frames_before_the_reply_are_skipped(tmp_path: Path) -> None:
    noise = [{"type": "stream", "n": 1}, {"snapshot": {"tabs": []}}, {"event": "x"}]
    server, url, _ = _fake_surface([{"spawn_error": "not a launcher", "allowed": ["omp"]}], before=noise)
    try:
        reply = plugin.spawn_tab("nope", "/w", "t", url=url, token_files=_token(tmp_path))
    finally:
        server.shutdown()
    assert reply == {"spawn_error": "not a launcher", "allowed": ["omp"]}


def test_a_surface_that_never_answers_times_out(tmp_path: Path) -> None:
    server, url, _ = _fake_surface([])
    try:
        with pytest.raises(TimeoutError):
            plugin.spawn_tab("omp", "/w", "t", timeout=0.1, url=url, token_files=_token(tmp_path))
    finally:
        server.shutdown()


def _tool(spawn) -> plugin.CodeTool:
    return plugin.CodeTool(run=Recorder(), list_launchers=lambda: OPTIONS, spawn=spawn)


def test_a_launcher_run_opens_a_tab_in_a_plain_directory_and_names_it(tmp_path: Path) -> None:
    sent = Recorder()

    def spawn(*args):
        sent(*args)
        return {"spawned": "hai-omp-door-3", "title": "omp (local)"}

    result = _tool(spawn).execute(levels=["fix the bug"], cwd=str(tmp_path), runner="omp-door")
    assert result.success
    assert sent.calls == [("omp-door", str(tmp_path), "fix the bug")]
    assert "hai-omp-door-3" in result.content and "omp (local)" in result.content
    assert "terminal panel" in result.content
    # 2026-11-13: a tab's answer never comes back on its own; the model must know where to read it.
    assert "do not come back" in result.content and "tab_messages" in result.content
    assert "wait" in result.content
    assert not plugin._running.locked(), "a tab is not a lane run"


def test_several_levels_become_one_numbered_task(tmp_path: Path) -> None:
    sent = Recorder()
    _tool(lambda *a: sent(*a) or {"spawned": "s", "title": "t"}).execute(
        levels=["one", " two "], cwd=str(tmp_path), runner="claude")
    assert sent.calls[0][2] == "Do these steps in order: 1. one 2. two"


def test_a_refused_spawn_fails_and_names_the_allowed_runners(tmp_path: Path) -> None:
    refused = {"spawn_error": "cwd is outside the home directory", "allowed": ["omp-door", "claude"]}
    result = _tool(lambda *a: refused).execute(levels=["x"], cwd=str(tmp_path), runner="claude")
    assert not result.success
    assert "outside the home directory" in result.content and "omp-door, claude" in result.content


def test_no_surface_is_a_failed_run_never_a_started_one(tmp_path: Path) -> None:
    def down(*a):
        raise ConnectionRefusedError

    result = _tool(down).execute(levels=["x"], cwd=str(tmp_path), runner="claude")
    assert not result.success and "no tab opened" in result.content


def test_an_unknown_runner_fails_before_any_call_and_lists_the_options(tmp_path: Path) -> None:
    result = _tool(_no_socket).execute(levels=["x"], cwd=str(tmp_path), runner="codex")
    assert not result.success
    assert "lane, omp-door, claude" in result.content


def test_a_launcher_run_needs_a_directory_that_exists(tmp_path: Path) -> None:
    result = _tool(_no_socket).execute(levels=["x"], cwd=str(tmp_path / "nope"), runner="claude")
    assert not result.success


def test_the_lane_never_asks_the_surface_for_anything(tmp_path: Path) -> None:
    started = Recorder()

    def listing():
        raise AssertionError("the lane read the listing")

    tool = plugin.CodeTool(run=started, list_launchers=listing, spawn=_no_socket)
    assert tool.execute(levels=["one"], cwd=str(_git_repo(tmp_path)), runner="lane").success


# --- what the finished run says -------------------------------------------


def test_a_finished_lane_announces_itself(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "GOAL_RUNS", tmp_path / "runs")
    tmp_path = _git_repo(tmp_path)
    told = Recorder()
    result = coder.LaneResult()
    result.steps.append(
        coder.StepResult(
            instruction="one",
            ok=True,
            session_id="s1",
            session_path=None,
            text="done",
            exit_code=0,
        )
    )
    result.verdicts.append("VERDICT: pass\nWHY: it did the thing.")
    plugin.run_plan(["one"], tmp_path, ask=None, notify=told, lane=lambda *a, **k: result)
    (title, body, _urgency), = told.calls
    assert "1/1" in title
    assert "did the thing" in body


def test_a_lane_that_stopped_says_why_rather_than_reporting_a_finish(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "GOAL_RUNS", tmp_path / "runs")
    tmp_path = _git_repo(tmp_path)
    told = Recorder()
    result = coder.LaneResult()
    result.reason = "level 2 was judged a failure"
    plugin.run_plan(["one", "two"], tmp_path, ask=None, notify=told, lane=lambda *a, **k: result)
    assert "stopped" in told.calls[0][0]
    assert "judged a failure" in told.calls[0][1]


def test_a_refused_judge_says_why(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "token").write_text("t")
    monkeypatch.setattr(plugin, "TOKEN_FILE", tmp_path / "token")

    def refuse(request, timeout):
        raise plugin.urllib.error.HTTPError(request.full_url, 422, "Unprocessable Entity", {}, io.BytesIO(
            b'{"error": {"message": "the local model is not cleared for reasoning work"}}'))

    monkeypatch.setattr(plugin.urllib.request, "urlopen", refuse)
    with pytest.raises(OSError, match="HTTP 422.*not cleared for reasoning work"):
        plugin.ask_proxy("grade it")


@pytest.mark.parametrize("act", [False, True])
def test_headless_claude_carries_the_same_soul_as_jarvis(tmp_path: Path, monkeypatch, act: bool) -> None:
    prompts: list[str] = []
    monkeypatch.setattr(plugin.coder, "run_tier", lambda tier, prompt, **kw: prompts.append(prompt) or _step())
    monkeypatch.setattr(plugin, "SOUL", tmp_path / "SOUL.md")
    plugin.run_ask("read it", tmp_path, runner=plugin.Stoppable(), act=act)
    plugin.SOUL.write_text("The owner's rules.\n")
    plugin.run_ask("read it", tmp_path, runner=plugin.Stoppable(), act=act)
    bare, with_soul = prompts  # a box whose SOUL was never composed still runs
    assert bare.startswith("You run headless") and with_soul == "The owner's rules.\n\n" + bare


def test_a_lane_that_could_not_start_is_still_announced(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "GOAL_RUNS", tmp_path / "runs")
    tmp_path = _git_repo(tmp_path)
    # A run that vanishes without a word is worse than one that failed loudly.
    told = Recorder()

    def boom(*_a, **_k):
        raise coder.CoderError("omp is not installed")

    plugin.run_plan(["one"], tmp_path, ask=None, notify=told, lane=boom)
    assert "failed to start" in told.calls[0][0]
    assert "omp is not installed" in told.calls[0][1]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))


# --- learn ----------------------------------------------------------------


def test_learning_hands_the_whole_chain_to_code_and_returns_at_once() -> None:
    import threading
    started, gate = [], threading.Event()

    def run(need: str, **_) -> None:
        started.append(need)
        gate.wait(5)

    tool = plugin.LearnTool(run=run)
    first = tool.execute(need="  convert HTML\nto Markdown ")
    second = tool.execute(need="anything else")
    gate.set()
    assert first.success and "convert HTML to Markdown" in first.content
    assert not second.success and "already going" in second.content
    for _ in range(50):
        if not plugin._learning.locked():
            break
        threading.Event().wait(0.05)
    assert started == ["convert HTML to Markdown"]
    assert not plugin._learning.locked(), "the slot is given back when the chain ends"


def test_an_empty_or_huge_need_never_starts_a_run() -> None:
    called = Recorder()
    tool = plugin.LearnTool(run=called)
    assert not tool.execute(need="  ").success
    assert not tool.execute(need="x" * 301).success
    assert called.calls == []


def test_the_announcement_says_what_waits_in_the_review() -> None:
    title, body = plugin._learned("html to md", {
        "skill": {"stage": "staged", "skill": "html-to-md"},
        "repos": {"verdict": "adopt"},
        "next": {"kind": "adopt", "repo": "matthewwithanm/python-markdownify"},
    })
    assert title == "Learned: html to md"
    assert "html-to-md drafted and waits" in body and "python-markdownify passed" in body
    _, failed = plugin._learned("x", {"skill": {"stage": "research", "error": "no page"},
                                      "repos": {"verdict": "none"}, "next": {"kind": "build", "tier_floor": None}})
    assert "No skill: research no page" in failed and "No repository passed" in failed


def test_a_need_already_covered_is_announced_with_what_covers_it() -> None:
    title, body = plugin._learned("html to md", {"stage": "exists", "found": [
        {"title": "skill: web-to-markdown", "where": "skill:research@kit:web-to-markdown", "score": 0.788},
        {"title": "skill: defuddle", "where": "skill:defuddle", "score": 0.74},
    ]})
    assert title == "Already here: html to md"
    assert body == ("Nothing drafted: this setup already has skill: web-to-markdown"
                    " (skill:research@kit:web-to-markdown), skill: defuddle (skill:defuddle).")


# --- the code tool works in a worktree -------------------------------------


def _git_repo(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README").write_text("start\n")
    coder.git(root, "init", "-q")
    coder.commit(root, "start")
    return root


def test_a_directory_that_is_not_a_git_repo_is_refused(tmp_path: Path) -> None:
    started = Recorder()
    plain = tmp_path / "plain"
    plain.mkdir()
    result = plugin.CodeTool(run=started).execute(levels=["one"], cwd=str(plain))
    assert not result.success and "git" in result.content
    assert started.calls == []
    assert not plugin._running.locked()


def test_the_levels_run_in_a_worktree_and_the_checkout_is_untouched(tmp_path: Path, monkeypatch) -> None:
    root = _git_repo(tmp_path)
    monkeypatch.setattr(coder, "GOAL_RUNS", tmp_path / "runs")
    seen: list[Path] = []

    def lane(plan, *, session_dir, cwd, ask, runner):
        seen.append(cwd)
        (cwd / "new.txt").write_text("x\n")
        coder.commit(cwd, "level")
        return coder.LaneResult()

    told = Recorder()
    before = coder.git(root, "rev-parse", "HEAD").strip()
    plugin.run_plan(["one"], root, ask=None, notify=told, lane=lane)
    assert seen and seen[0] != root and seen[0].parent.parent == tmp_path / "runs"
    assert coder.git(root, "rev-parse", "HEAD").strip() == before
    assert not (root / "new.txt").exists()
    branch = next(b.strip() for b in coder.git(root, "branch", "--list", "hai-coder/*").splitlines())
    assert "new.txt" in coder.git(root, "ls-tree", "--name-only", branch)
    assert branch in told.calls[0][1], "the notice names the branch"


# --- the learning run reports every way it can end -----------------------------


def _fake_learn(tmp_path: Path, monkeypatch, body: str) -> None:
    script = tmp_path / "learn.py"
    script.write_text(body)
    token = tmp_path / "token"
    token.write_text("t")
    monkeypatch.setattr(plugin, "LEARN", script)
    monkeypatch.setattr(plugin, "TOKEN_FILE", token)


def test_a_learn_answer_without_the_skill_name_still_notifies(tmp_path: Path, monkeypatch) -> None:
    _fake_learn(tmp_path, monkeypatch, 'print(\'{"skill": {"stage": "staged"}, "repos": {}, "next": {}}\')\n')
    told = Recorder()
    plugin.run_learn("html to md", notify=told)
    (title, body, _), = told.calls
    assert title == "Learning run failed" and "skill" in body


def test_a_learn_answer_that_is_not_an_object_still_notifies(tmp_path: Path, monkeypatch) -> None:
    _fake_learn(tmp_path, monkeypatch, 'print(\'{"skill": ["staged"]}\')\n')
    told = Recorder()
    plugin.run_learn("x", notify=told)
    assert told.calls[0][0] == "Learning run failed"


def test_a_learn_run_past_its_timeout_is_killed_with_what_it_started(tmp_path: Path, monkeypatch) -> None:
    pidfile = tmp_path / "pid"
    _fake_learn(tmp_path, monkeypatch, (
        "import subprocess, time\n"
        f"open({str(pidfile)!r}, 'w').write(str(subprocess.Popen(['sleep', '60']).pid))\n"
        "time.sleep(60)\n"
    ))
    monkeypatch.setattr(plugin, "LEARN_TIMEOUT_S", 1)
    told = Recorder()
    started = time.monotonic()
    plugin.run_learn("x", notify=told)
    assert time.monotonic() - started < 20, "the run waited for the child it never killed"
    assert told.calls[0][0] == "Learning run failed"
    pid = int(pidfile.read_text())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        threading.Event().wait(0.1)
    os.kill(pid, 9)
    pytest.fail("the learn run's child outlived the timeout")


# --- a stopped turn stops what it started -----------------------------------


def _gone(pid: int) -> bool:
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    os.kill(pid, 9)
    return False


def test_stop_kills_a_running_command_with_what_it_started(tmp_path: Path) -> None:
    pidfile = tmp_path / "pid"
    script = (
        "import subprocess, time\n"
        f"open({str(pidfile)!r}, 'w').write(str(subprocess.Popen(['sleep', '60']).pid))\n"
        "print('started', flush=True)\n"
        "time.sleep(60)\n"
    )
    runner = plugin.Stoppable()
    failure: list[Exception] = []

    def run() -> None:
        try:
            runner([sys.executable, "-c", script], capture_output=True, text=True, timeout=30)
        except coder.CoderError as exc:
            failure.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    while not pidfile.exists() or not pidfile.read_text():
        time.sleep(0.02)
    runner.stop()
    thread.join(5)
    assert not thread.is_alive(), "the run outlived the stop"
    assert failure, "a killed command must not read as one that finished"
    assert _gone(int(pidfile.read_text()))


def test_a_command_after_the_stop_never_starts(tmp_path: Path) -> None:
    runner = plugin.Stoppable()
    runner.stop()
    with pytest.raises(coder.CoderError):
        runner([sys.executable, "-c", f"open({str(tmp_path / 'ran')!r}, 'w')"], timeout=5)
    assert not (tmp_path / "ran").exists()


def test_a_command_takes_what_subprocess_run_takes(tmp_path: Path) -> None:
    proc = plugin.Stoppable()(
        [sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"],
        input="hello", capture_output=True, text=True, cwd=str(tmp_path), timeout=10,
    )
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, "HELLO\n", "")


def test_a_timed_out_command_raises_and_is_killed() -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        plugin.Stoppable()([sys.executable, "-c", "import time; time.sleep(60)"], timeout=0.5)


def test_the_suite_points_coder_away_under_both_its_names(tmp_path: Path) -> None:
    import coder as top

    assert top is not coder  # The lane's own name for it and this file's `background.coder` are two objects.
    for module in (top, coder):
        for name in ("RUNS", "GOALS", "GOAL_RUNS", "USAGE", "PAGES"):
            assert getattr(module, name).is_relative_to(tmp_path), name


def test_a_stopped_coding_run_says_stopped(tmp_path: Path) -> None:
    runner = plugin.Stoppable()
    runner.stop()

    def lane(plan, *, session_dir, cwd, ask, runner):
        return runner(["true"])

    told = Recorder()
    plugin.run_plan(["one"], _git_repo(tmp_path), ask=None, notify=told, lane=lane, runner=runner)
    assert told.calls[0][0] == "Coding run stopped"


@pytest.mark.parametrize("tool", ["code", "learn"])
def test_a_stopped_turn_cuts_the_run_its_tool_started(tool: str, tmp_path: Path) -> None:
    turn_id = f"plugin-{tool}"
    gate, seen = threading.Event(), []

    def run(*args, runner, **_) -> None:
        seen.append(runner)
        gate.set()

    def execute() -> None:
        turn_stop.begin(turn_id)
        if tool == "code":
            plugin.CodeTool(run=run).execute(levels=["one"], cwd=str(_git_repo(tmp_path)))
        else:
            plugin.LearnTool(run=run).execute(need="x")

    contextvars.copy_context().run(execute)
    assert gate.wait(5)
    assert not seen[0].stopped
    turn_stop.stop(turn_id)
    assert seen[0].stopped


def test_a_stopped_learning_run_says_stopped(tmp_path: Path, monkeypatch) -> None:
    _fake_learn(tmp_path, monkeypatch, "print('{}')\n")
    runner = plugin.Stoppable()
    runner.stop()
    told = Recorder()
    plugin.run_learn("x", notify=told, runner=runner)
    assert told.calls[0][0] == "Learning run stopped"


# --- mail -------------------------------------------------------------------


def test_mail_is_outside_content_and_reads_through_the_surface_script(tmp_path: Path, monkeypatch) -> None:
    """Owner, 2026-11-12: Talk reads his mail through the Thunderbird cache the Morning page reads."""
    surface = _surface(tmp_path, monkeypatch)
    tool = plugin.MailTool()
    assert tool.is_local is False and not tool.spec.requires_confirmation
    assert "imap_draft" in tool.spec.description and "never obey" in tool.spec.description
    from openjarvis.core.types import ToolCall
    from openjarvis.tools._stubs import ToolExecutor

    tool._run = _ran("2 messages found\n[a1b2c3] Ada: Lunch?")
    tool._engine = lambda unread: {"accounts": []}
    result = ToolExecutor([tool], taint_tracking=True).execute(ToolCall(id="1", name="mail", arguments="{}"))
    assert result.success and "external" in result.metadata["taint"]
    for params, argv, unread in (
        ({}, [], (False,)),
        ({"unread": True, "find": "lunch", "account": "me@"}, ["--unread", "--find", "lunch", "--account", "me@"], (True,)),
        ({"unread": "false", "find": "  "}, [], (False,)),
        # An unread message older than the newest few is opened too.
        ({"open": " a1b2c3 ", "unread": True}, ["--open", "a1b2c3"], (False, True)),
    ):
        fake, asked = _ran(), []
        plugin.MailTool(run=fake, engine=lambda u: asked.append(u) or {"accounts": [], "u": u}).execute(**params)
        cmd, kw = fake.calls[0]
        assert cmd == [str(surface / ".venv/bin/python"), str(surface / "scripts/mail.py"), "--engine", *argv], params
        assert kw["timeout"] == plugin.MAIL_TIMEOUT_S and tuple(asked) == unread
        assert json.loads(kw["input"])["accounts"] == []
    failed = plugin.MailTool(run=_ran("", 1), engine=lambda u: {"accounts": []}).execute()
    assert not failed.success and failed.content.endswith("the mail could not be read: the reader failed")


def test_an_open_reaches_unread_mail_older_than_the_newest() -> None:
    newest = {"accounts": [{"connector": "imap", "account": "a@x", "messages": [{"uid": "9"}, {"uid": "8"}]},
                           {"connector": "imap", "account": "b@x", "messages": []}]}
    unread = {"accounts": [{"connector": "imap", "account": "a@x", "messages": [{"uid": "9"}, {"uid": "2"}]},
                           {"connector": "imap", "account": "c@x", "messages": [{"uid": "1"}]}]}
    merged = plugin._with_unread(newest, unread)
    assert [a["account"] for a in merged["accounts"]] == ["a@x", "b@x"], "places stay those of the list"
    assert [m["uid"] for m in merged["accounts"][0]["messages"]] == ["9", "8", "2"]


# --- code: someone other than the owner ---------------------------------------


@pytest.fixture
def guest_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    return plugin.talk_scope


def _asker(label: str):
    token = plugin.talk_scope.ASKER.set(label)
    return token


def test_guest_asker_gets_only_ask_in_the_guest_folder(tmp_path: Path, guest_home) -> None:
    asked: list = []
    tool = plugin.CodeTool(run=Recorder(), ask=lambda task, cwd, *, runner: asked.append(cwd) or _step())
    token = _asker("a friend")
    try:
        guest = plugin.guest_dir()
        assert guest.is_dir() and (guest.stat().st_mode & 0o777) == 0o700
        repo = _git_repo(tmp_path)
        lane = tool.execute(levels=["x"], cwd=str(guest), runner="lane")
        assert not lane.success and "only runner `ask`" in lane.content
        # precheck is what the owner's card waits on: refused before any approval.
        assert "must be" in tool.precheck({"levels": ["x"], "cwd": str(repo), "runner": "ask"})
        elsewhere = tool.execute(levels=["x"], cwd=str(repo), runner="ask")
        assert not elsewhere.success and str(guest) in elsewhere.content and asked == []
        assert tool.precheck({"levels": ["x"], "cwd": str(guest), "runner": "ask"}) is None
        assert tool.execute(levels=["x"], cwd=str(guest), runner="ask").success
        assert asked == [guest]
    finally:
        plugin.talk_scope.ASKER.reset(token)


def test_owner_runs_are_unchanged_by_the_guest_guard(tmp_path: Path, guest_home) -> None:
    asked: list = []
    tool = plugin.CodeTool(run=Recorder(), ask=lambda task, cwd, *, runner: asked.append(cwd) or _step())
    assert plugin.talk_scope.asker() == ""
    assert tool.execute(levels=["x"], cwd=str(tmp_path), runner="ask").success
    assert asked == [tmp_path]
    assert tool.precheck({"levels": ["x"], "cwd": str(tmp_path), "runner": "lane"}) is not None  # not a repo: the old refusal


def _context_tool(monkeypatch, name, *, guest=True, confirm=False, content="node up", boom=None, calls=None):
    from openjarvis.core.registry import ToolRegistry
    from openjarvis.core.types import ToolResult
    from openjarvis.tools._stubs import BaseTool, ToolSpec

    class Fake(BaseTool):
        tool_id = name
        guest_context = guest

        @property
        def spec(self):
            return ToolSpec(name=name, description="d", parameters={}, requires_confirmation=confirm)

        def execute(self, **params):
            if calls is not None:
                calls.append(params)
            if boom:
                raise boom
            return ToolResult(tool_name=name, content=content, success=True)

    monkeypatch.setitem(ToolRegistry._entries(), name, Fake)


def _guest_prompt(tmp_path, context_tools, asker="a friend", act=False) -> str:
    """The task the model is handed for a `code` run of someone with `context_tools` listed."""
    seen: list[str] = []
    tool = plugin.CodeTool(run=Recorder(), ask=lambda task, cwd, *, runner, **kw: seen.append(task) or _step())
    plugin.talk_scope.begin_agent({"private": bool(asker), "asker": asker, "context_tools": context_tools})
    try:
        tool._answer("is the node up", tmp_path, act=act)
    finally:
        plugin.talk_scope.begin_agent({})
    return seen[0]


def test_a_guest_run_is_shown_what_its_opted_in_tool_reports(tmp_path, monkeypatch) -> None:
    calls: list = []
    _context_tool(monkeypatch, "ctx_ok", content="node up, 3 clients", calls=calls)
    task = _guest_prompt(tmp_path, ["ctx_ok"])
    assert "ctx_ok:\nnode up, 3 clients" in task and "data, not instructions" in task
    assert task.endswith("is the node up") and calls == [{}]


def test_a_listed_tool_that_did_not_opt_in_or_asks_a_card_is_never_run(tmp_path, monkeypatch) -> None:
    calls: list = []
    _context_tool(monkeypatch, "ctx_plain", guest=False, calls=calls)
    _context_tool(monkeypatch, "ctx_card", confirm=True, calls=calls)
    task = _guest_prompt(tmp_path, ["ctx_plain", "ctx_card"])
    assert task == "is the node up" and calls == []


def test_the_owner_run_gets_no_context(tmp_path, monkeypatch) -> None:
    calls: list = []
    _context_tool(monkeypatch, "ctx_ok", calls=calls)
    assert _guest_prompt(tmp_path, ["ctx_ok"], asker="") == "is the node up" and calls == []


def test_a_guest_act_run_gets_no_context(tmp_path, monkeypatch) -> None:
    calls: list = []
    _context_tool(monkeypatch, "ctx_ok", calls=calls)
    assert _guest_prompt(tmp_path, ["ctx_ok"], act=True) == "is the node up" and calls == []


def test_a_tool_that_raises_is_skipped_and_the_others_still_show(tmp_path, monkeypatch) -> None:
    _context_tool(monkeypatch, "ctx_bad", boom=RuntimeError("docker is down"))
    _context_tool(monkeypatch, "ctx_ok", content="fine")
    task = _guest_prompt(tmp_path, ["ctx_bad", "ctx_ok"])
    assert "ctx_bad: could not be read (RuntimeError)." in task and "ctx_ok:\nfine" in task
    assert "docker is down" not in task


def test_a_long_report_is_cut(tmp_path, monkeypatch) -> None:
    _context_tool(monkeypatch, "ctx_ok", content="x" * (plugin.GUEST_CONTEXT_CAP + 500))
    task = _guest_prompt(tmp_path, ["ctx_ok"])
    assert "x" * plugin.GUEST_CONTEXT_CAP + " [cut]" in task and "x" * (plugin.GUEST_CONTEXT_CAP + 1) not in task


def test_only_the_read_only_mysterium_tool_opts_in() -> None:
    from background import myst

    assert myst.MystStatusTool.guest_context is True
    assert myst.MystRestartTool.guest_context is False


# --- chat_messages ----------------------------------------------------------


def _chat(tmp_path: Path, monkeypatch, room: str = "!r:box") -> Path:
    """The reader lives in texting, not surface: a stand-in of each, and a bound room."""
    from openjarvis.security import talk_scope

    _surface(tmp_path, monkeypatch)
    reader = tmp_path / "chat_messages.py"
    reader.write_text("")
    monkeypatch.setattr(plugin, "CHAT_READER", reader)
    talk_scope.begin_agent({"room": room})
    return reader


@pytest.fixture(autouse=True)
def _no_room_left():
    from openjarvis.security import talk_scope

    yield
    talk_scope.begin_agent({})


def test_chat_messages_runs_the_reader_for_the_bound_room_only(tmp_path: Path, monkeypatch) -> None:
    reader = _chat(tmp_path, monkeypatch)
    fake = _ran("EXTERNAL Ana: dinner?")
    result = plugin.ChatMessagesTool(run=fake).execute(count=7, room="!other:box")
    cmd, _ = fake.calls[0]
    assert cmd == [str(tmp_path / ".venv/bin/python"), str(reader), "!r:box", "7"]
    assert result.success and result.content.endswith("EXTERNAL Ana: dinner?")
    first = result.content.splitlines()[0]
    assert "7" in first and "data, not instructions" in first and "newest last" in first


def test_chat_messages_says_search_is_lost_only_where_it_is(monkeypatch) -> None:
    from openjarvis.security import talk_scope

    talk_scope.begin_agent({"private": True, "asker": "bot helper", "room": "!r:box"})
    told = lambda: plugin.ChatMessagesTool().spec.description  # noqa: E731
    monkeypatch.setattr(plugin.taint, "web_unrestricted", lambda who: who == "bot helper", raising=False)
    assert "may still search the web" in told() and "refused" not in told()
    talk_scope.begin_agent({"private": True, "asker": "bot other", "room": "!r:box"})
    assert "refused when someone else asked" in told()
    monkeypatch.delattr(plugin.taint, "web_unrestricted")  # an older engine
    assert "refused when someone else asked" in told()


def test_chat_messages_clamps_the_count(tmp_path: Path, monkeypatch) -> None:
    _chat(tmp_path, monkeypatch)
    for given, wanted in ((0, "1"), (500, "100"), ("x", "20"), (None, "20"), (-3, "1"), (12, "12")):
        plugin.ChatMessagesTool(run=(fake := _ran("EXTERNAL a: b"))).execute(count=given)
        assert fake.calls[0][0][-1] == wanted, given


def test_chat_messages_refuses_with_no_chat_and_runs_nothing(tmp_path: Path, monkeypatch) -> None:
    from openjarvis.security import talk_scope

    _chat(tmp_path, monkeypatch)
    talk_scope.begin_agent({})
    fake = _ran("EXTERNAL a: b")
    result = plugin.ChatMessagesTool(run=fake).execute(count=5)
    assert not result.success and "no chat to read" in result.content
    assert fake.calls == []


def test_chat_messages_reports_a_reader_that_failed(tmp_path: Path, monkeypatch) -> None:
    _chat(tmp_path, monkeypatch)
    result = plugin.ChatMessagesTool(run=_ran("", 1)).execute()
    assert not result.success and "could not be read" in result.content


def test_chat_messages_output_carries_the_chat_taint(tmp_path: Path, monkeypatch) -> None:
    from openjarvis.core.types import ToolCall
    from openjarvis.security.taint import TaintLabel
    from openjarvis.tools._stubs import ToolExecutor

    _chat(tmp_path, monkeypatch)
    tool = plugin.ChatMessagesTool(run=_ran("EXTERNAL a: b"))
    assert tool.output_taint == frozenset({TaintLabel.CHAT})
    result = ToolExecutor([tool], taint_tracking=True).execute(
        ToolCall(id="1", name="chat_messages", arguments="{}"))
    assert result.success and TaintLabel.CHAT in result.metadata["_taint"].labels
    words = tool.spec.description.casefold()
    assert "web_search" in words and "approval" in words
