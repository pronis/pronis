"""The run monitor: counted triggers that stop a live agent (docs/coding-lane.md §4).

The agents here are real child processes (a python one-liner standing in for omp or
claude), because what is under test is that a trigger stops a process by its PID while
it is still running, which a canned CompletedProcess cannot show."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402
import run_monitor  # noqa: E402
from run_monitor import MonitorLimits, RunMonitor, Trigger  # noqa: E402

HAIKU = coder.Tier("haiku", "claude", "haiku", "small things")
LOCAL = "hai/hai-local"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A child we have not waited on lingers as a zombie; Popen.poll() reaped it already.
    return True


# --- the rule itself -------------------------------------------------------


def test_a_repeated_identical_call_fires_at_the_third() -> None:
    # Lane run 14's agent, its context just compacted, ran one grep twice, and the stop at the
    # second call reset 68 minutes of good work; a stuck agent makes the call a third time.
    mon = RunMonitor(MonitorLimits())
    assert mon.observe("grep", {"path": "a"}, ok=True) is None
    assert mon.observe("grep", {"path": "a"}, ok=True) is None
    assert mon.observe("grep", {"path": "a"}, ok=True) == Trigger("repeated_call", 'grep {"path": "a"}')


def test_how_many_identical_calls_in_a_row_stop_the_agent_is_a_setting() -> None:
    mon = RunMonitor(MonitorLimits(repeated_calls=2))
    assert mon.observe("read", {"path": "a"}, ok=True) is None
    assert mon.observe("read", {"path": "a"}, ok=True) == Trigger("repeated_call", 'read {"path": "a"}')


def test_a_different_call_between_two_repeats_starts_the_count_again() -> None:
    mon = RunMonitor(MonitorLimits())
    for path in ("a", "a", "b", "a", "a", "b"):
        assert mon.observe("read", {"path": path}, ok=True) is None


def test_two_calls_made_in_turn_stop_the_agent_at_the_fifth_pair() -> None:
    # A local agent wrote one line back and forth between two versions about 80 times each, so no
    # call ever repeated in a row and the worktree changed every time (2026-12-31).
    mon = RunMonitor(MonitorLimits())
    for path in ("a", "b") * 4 + ("a",):
        assert mon.observe("edit", {"path": path}, ok=True) is None
    fired = mon.observe("edit", {"path": "b"}, ok=True)
    assert fired == Trigger("repeated_call", 'two calls in turn, 5 times each: edit {"path": "a"} and edit {"path": "b"}')


@pytest.mark.parametrize("limits", [MonitorLimits(repeated_pairs=0), MonitorLimits(repeated_calls=0)])
def test_two_calls_in_turn_are_not_counted_when_the_rule_or_repeats_are_off(limits: MonitorLimits) -> None:
    mon = RunMonitor(limits)
    for path in ("a", "b") * 9:
        assert mon.observe("read", {"path": path}, ok=True) is None


def test_a_third_call_between_two_starts_the_pairs_again() -> None:
    mon = RunMonitor(MonitorLimits())
    for path in (("a", "b") * 4 + ("c",)) * 3:
        assert mon.observe("read", {"path": path}, ok=True) is None


def test_a_different_argument_is_not_a_repeat() -> None:
    mon = RunMonitor(MonitorLimits())
    assert mon.observe("read", {"path": "a"}, ok=True) is None
    assert mon.observe("read", {"path": "b"}, ok=True) is None


def test_the_nth_consecutive_failure_fires_and_a_success_resets_the_count() -> None:
    mon = RunMonitor(MonitorLimits(consecutive_failures=3))
    assert mon.observe("bash", {"c": "1"}, ok=False) is None
    assert mon.observe("bash", {"c": "2"}, ok=False) is None
    assert mon.observe("bash", {"c": "3"}, ok=True) is None
    assert mon.observe("bash", {"c": "4"}, ok=False) is None
    assert mon.observe("bash", {"c": "5"}, ok=False) is None
    assert mon.observe("bash", {"c": "6"}, ok=False) == Trigger("consecutive_failures", "3 on bash")


def test_the_call_past_the_step_budget_fires() -> None:
    mon = RunMonitor(MonitorLimits(step_budget=2))
    assert mon.observe("a", {}, ok=True) is None
    assert mon.observe("b", {}, ok=True) is None
    assert mon.observe("c", {}, ok=True) == Trigger("step_budget", "3 > 2")


def test_the_repeat_rule_can_be_turned_off() -> None:
    mon = RunMonitor(MonitorLimits(repeated_calls=0))
    assert mon.observe("read", {"path": "a"}, ok=True) is None
    assert mon.observe("read", {"path": "a"}, ok=True) is None


def test_tool_calls_that_change_no_file_stop_the_agent_at_the_limit() -> None:
    # Lane run 32's agent made 901 calls in 7 h 41 min and lane run 33's 326 in 3.5 h, every one a
    # read or a grep in a different form, so no repeat fired; the longest honest stretch without a
    # change in 120 past sessions was about 110 calls (2026-12-13).
    mon = RunMonitor(MonitorLimits(calls_without_change=3), changed=lambda: "same")
    assert mon.observe("bash", {"c": "1"}, ok=True) is None
    assert mon.observe("bash", {"c": "2"}, ok=True) is None
    assert mon.observe("bash", {"c": "3"}, ok=True) == Trigger("no_change", "3 tool calls in a row changed no file")


def test_a_call_that_changes_the_worktree_starts_the_count_again() -> None:
    states = iter(["a", "a", "b", "b", "b", "c"])
    mon = RunMonitor(MonitorLimits(calls_without_change=3), changed=lambda: next(states))
    for i in range(5):
        assert mon.observe("bash", {"c": str(i)}, ok=True) is None


def test_a_run_with_no_worktree_to_watch_is_never_stopped_for_changing_nothing() -> None:
    # A planner or a judge only reads; so does a run whose folder is not a git checkout.
    for mon in (RunMonitor(MonitorLimits(calls_without_change=2)),
                RunMonitor(MonitorLimits(calls_without_change=2), changed=lambda: None)):
        for i in range(5):
            assert mon.observe("bash", {"c": str(i)}, ok=True) is None


def test_the_worktree_state_moves_on_an_edit_a_new_file_or_a_commit_and_not_on_an_ignored_one(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / ".gitignore").write_text("build/\n")
    (tmp_path / "a.cpp").write_text("int a;\n")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base")
    state = run_monitor.worktree_state(tmp_path)
    seen = [state()]
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "out.o").write_text("x")
    assert state() == seen[-1]
    (tmp_path / "a.cpp").write_text("int a = 1;\n")
    seen.append(state())
    (tmp_path / "b.cpp").write_text("int b;\n")
    seen.append(state())
    (tmp_path / "b.cpp").write_text("int b = 2;\n")
    seen.append(state())
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "work")
    seen.append(state())
    assert None not in seen and len(set(seen)) == len(seen)
    assert run_monitor.worktree_state(tmp_path / "build")() is not None  # inside the checkout still counts
    plain = tmp_path.parent / (tmp_path.name + "-plain")
    plain.mkdir()
    assert run_monitor.worktree_state(plain)() is None


def test_the_worktree_state_runs_nothing_the_agents_checkout_configures(tmp_path: Path) -> None:
    # The checkout is the agent's to write, config included; host git over it runs after every tool call.
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "a.txt").write_text("one\n")
    git("add", ".")
    git("commit", "-qm", "base")
    ran = tmp_path.parent / (tmp_path.name + "-ran")
    hook = tmp_path.parent / (tmp_path.name + "-hook.sh")
    hook.write_text(f"#!/bin/sh\necho \"$0\" >> {ran}\n")
    hook.chmod(0o755)
    git("config", "core.fsmonitor", str(hook))
    git("config", "diff.external", str(hook))
    git("config", "diff.t.textconv", str(hook))
    (tmp_path / ".gitattributes").write_text("*.txt diff=t\n")
    (tmp_path / "a.txt").write_text("two\n")
    assert run_monitor.worktree_state(tmp_path)() is not None
    assert not ran.exists()


# --- the settings ------------------------------------------------------------


def test_the_shipped_catalogue_carries_its_monitor_settings() -> None:
    limits = coder.load_catalogue().monitor
    assert limits == MonitorLimits(consecutive_failures=5, step_budget=150, repeated_calls=3, repeated_pairs=5, calls_without_change=150)


def test_a_negative_count_of_calls_without_a_change_is_refused() -> None:
    with pytest.raises(ValueError, match="calls_without_change"):
        run_monitor.parse_limits({"calls_without_change": -1})


@pytest.mark.parametrize("setting", ["repeated_calls", "repeated_pairs"])
def test_one_identical_call_or_pair_is_refused_as_a_setting(setting: str) -> None:
    with pytest.raises(ValueError, match=setting):
        run_monitor.parse_limits({setting: 1})


def test_a_catalogue_without_a_monitor_table_gets_the_defaults(tmp_path: Path) -> None:
    text = coder.TIERS.read_text(encoding="utf-8")
    cut = text.index("[monitor]")
    end = text.index("[tiers.ctx-local]")
    path = tmp_path / "tiers.toml"
    path.write_text(text[:cut] + text[end:], encoding="utf-8")
    assert coder.load_catalogue(path).monitor == MonitorLimits()


def test_a_monitor_limit_below_one_is_refused(tmp_path: Path) -> None:
    text = coder.TIERS.read_text(encoding="utf-8").replace("step_budget = 150", "step_budget = 0")
    path = tmp_path / "tiers.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(coder.CoderError, match="monitor"):
        coder.load_catalogue(path)


# --- claude: stream-json on stdout --------------------------------------------


def tool_use(i: str, name: str, **args) -> dict:
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": args}]}}


def tool_result(i: str, *, error: bool = False) -> dict:
    part = {"type": "tool_result", "tool_use_id": i, "content": "x"}
    if error:
        part["is_error"] = True
    return {"type": "user", "message": {"content": [part]}}


def spawn_printing(rows: list[dict], procs: list):
    """A claude that prints `rows` one by one, then hangs as a stuck agent would."""
    script = (
        "import json,time\n"
        f"for r in json.loads({json.dumps(json.dumps(rows))}):\n"
        "    print(json.dumps(r), flush=True); time.sleep(0.4)\n"
        "time.sleep(60)\n"
    )

    def spawn(argv, **kwargs):
        proc = subprocess.Popen([sys.executable, "-c", script], **kwargs)
        procs.append(proc)
        return proc

    return spawn


def run_watched_claude(tmp_path: Path, rows: list[dict], limits: MonitorLimits):
    procs: list = []
    started = time.monotonic()
    step = coder.run_claude(
        HAIKU, "do it", session_dir=tmp_path / "s", cwd=tmp_path, max_time_s=30,
        monitor=RunMonitor(limits), spawn=spawn_printing(rows, procs),
    )
    return step, procs[0], time.monotonic() - started


def test_a_claude_that_repeats_one_call_is_stopped_at_the_third(tmp_path: Path) -> None:
    rows = [
        tool_use("t1", "Read", file_path="a"), tool_result("t1"),
        tool_use("t2", "Read", file_path="a"), tool_result("t2"),
        tool_use("t4", "Read", file_path="a"), tool_result("t4"),
        tool_use("t3", "Read", file_path="b"), tool_result("t3"),
    ]
    step, proc, took = run_watched_claude(tmp_path, rows, MonitorLimits())
    assert not step.ok
    assert step.trigger == {"kind": "repeated_call", "detail": 'Read {"file_path": "a"}'}
    assert "run monitor" in step.text and "repeated_call" in step.text
    assert proc.poll() is not None and took < 20, "the agent was not stopped while it ran"
    assert "t3" not in step.session_path.read_text(), "the stop came after the fourth call"


def test_a_claude_that_fails_three_times_in_a_row_is_stopped_at_the_third(tmp_path: Path) -> None:
    rows = []
    for n in range(1, 6):
        rows += [tool_use(f"t{n}", "Bash", command=str(n)), tool_result(f"t{n}", error=True)]
    step, proc, _ = run_watched_claude(tmp_path, rows, MonitorLimits(consecutive_failures=3))
    assert step.trigger == {"kind": "consecutive_failures", "detail": "3 on Bash"}
    assert not step.ok and proc.poll() is not None
    assert '"t4"' not in step.session_path.read_text()


def test_a_claude_past_its_step_budget_is_stopped(tmp_path: Path) -> None:
    rows = []
    for n in range(1, 6):
        rows += [tool_use(f"t{n}", "Read", file_path=str(n)), tool_result(f"t{n}")]
    step, proc, _ = run_watched_claude(tmp_path, rows, MonitorLimits(step_budget=2))
    assert step.trigger == {"kind": "step_budget", "detail": "3 > 2"}
    assert proc.poll() is not None


def test_a_claude_that_finishes_inside_its_limits_is_read_back_as_before(tmp_path: Path) -> None:
    rows = [tool_use("t1", "Read", file_path="a"), tool_result("t1"),
            {"type": "result", "subtype": "success", "is_error": False, "result": "all good",
             "total_cost_usd": 0.4, "num_turns": 2}]
    script = "import json\n" + "".join(f"print({json.dumps(json.dumps(r))})\n" for r in rows)

    def spawn(argv, **kwargs):
        return subprocess.Popen([sys.executable, "-c", script], **kwargs)

    step = coder.run_claude(HAIKU, "do it", session_dir=tmp_path, cwd=tmp_path, max_time_s=30,
                            monitor=RunMonitor(MonitorLimits()), spawn=spawn)
    assert step.ok and step.trigger is None and step.text == "all good"
    assert step.cost_usd == pytest.approx(0.4)


def test_a_claude_row_whose_message_is_text_is_read_past_not_fatal() -> None:
    # A lane cleanup step died on such a row: AttributeError, no bench row (2026-11-24).
    events = run_monitor.ClaudeEvents()
    assert events.feed({"type": "system", "message": "retrying"}) == []
    events.feed(tool_use("t1", "Read", file_path="a"))
    assert events.feed(tool_result("t1")) == [("Read", {"file_path": "a"}, True)]


# --- omp: the session JSONL it writes as it goes -------------------------------


def omp_start(i: str, name: str, **args) -> dict:
    return {"type": "custom", "customType": "tool_execution_start",
            "data": {"toolCallId": i, "toolName": name, "args": args}}


def omp_result(i: str, name: str, *, error: bool = False) -> dict:
    return {"type": "message", "message": {"role": "toolResult", "toolCallId": i, "toolName": name,
                                           "content": [{"type": "text", "text": "x"}], "isError": error}}


def run_watched_omp(tmp_path: Path, rows: list[dict], limits: MonitorLimits, monkeypatch, *, hang: bool = True):
    # run_step builds a bwrap argv from the owner's profile; the fake agent ignores it.
    step_dirs: list[Path] = []  # run_step gives each step a folder of its own inside `session_dir`
    monkeypatch.setattr(coder, "sandbox_argv", lambda *a, **k: step_dirs.append(k["session_dir"]) or ["bwrap"])
    monkeypatch.setattr(coder, "sandbox_profile", lambda root, model=coder.MODEL, edit="", window=0, omp_model=None, helper="", kind="", web=False: root)
    monkeypatch.setattr(coder, "bridged_ports", lambda root: ())
    session_dir = tmp_path / "s"
    script = (
        "import json,sys,time\n"
        f"rows=json.loads({json.dumps(json.dumps(rows))})\n"
        "f=open(sys.argv[1],'w')\n"
        "for r in rows:\n"
        "    f.write(json.dumps(r)+'\\n'); f.flush(); time.sleep(0.4)\n"
        + ("time.sleep(60)\n" if hang else "")
    )
    procs: list = []

    def spawn(argv, **kwargs):
        step_dirs[-1].mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen([sys.executable, "-c", script, str(step_dirs[-1] / "run.jsonl")], **kwargs)
        procs.append(proc)
        return proc

    step = coder.run_step("go", session_dir=session_dir, cwd=tmp_path, max_time_s=30,
                          monitor=RunMonitor(limits), spawn=spawn)
    return step, procs[0]


def test_an_omp_that_repeats_one_call_is_stopped_at_the_third(tmp_path: Path, monkeypatch) -> None:
    rows = [omp_start("a", "read", path="x"), omp_result("a", "read"),
            omp_start("b", "read", path="x"), omp_result("b", "read"),
            omp_start("d", "read", path="x"), omp_result("d", "read"),
            omp_start("c", "read", path="y"), omp_result("c", "read")]
    step, proc = run_watched_omp(tmp_path, rows, MonitorLimits(), monkeypatch)
    assert not step.ok
    assert step.trigger == {"kind": "repeated_call", "detail": 'read {"path": "x"}'}
    assert proc.poll() is not None
    assert '"c"' not in step.session_path.read_text()


def test_an_omp_that_fails_three_times_in_a_row_is_stopped_at_the_third(tmp_path: Path, monkeypatch) -> None:
    rows = []
    for n in "abcde":
        rows += [omp_start(n, "bash", command=n), omp_result(n, "bash", error=True)]
    step, proc = run_watched_omp(tmp_path, rows, MonitorLimits(consecutive_failures=3), monkeypatch)
    assert step.trigger == {"kind": "consecutive_failures", "detail": "3 on bash"}
    assert proc.poll() is not None


def dropped(message: str) -> dict:
    # The row omp 19.1.0 wrote when lane run 28's third attempt was cut (2026-12-11).
    return {"type": "message", "message": {"role": "assistant", "content": [{"type": "text", "text": "All the crit"}],
                                           "stopReason": "error", "errorMessage": message}}


OWNER_CUT = "503 service unavailable: the owner needs the box now; retry in a minute (owner_first)"


def run_resumed_omp(tmp_path: Path, runs: list[list[dict]], limits: MonitorLimits, monkeypatch, max_time_s: int = 30):
    """Each launch of omp appends the next of `runs` to the one session file; the last exits 0."""
    asked: list[dict] = []
    monkeypatch.setattr(coder, "sandbox_argv", lambda prompt, **k: asked.append({"prompt": prompt, **k}) or ["bwrap"])
    monkeypatch.setattr(coder, "sandbox_profile", lambda root, **k: root)
    monkeypatch.setattr(coder, "bridged_ports", lambda root: ())
    session_dir = tmp_path / "s"

    def spawn(argv, **kwargs):
        rows = runs[min(len(asked), len(runs)) - 1]
        cut = rows[-1]["message"].get("stopReason") == "error"
        script = (f"import sys; open(sys.argv[1],'a').write({''.join(json.dumps(r) + chr(10) for r in rows)!r});"
                  f" sys.exit({int(cut)})")
        return subprocess.Popen([sys.executable, "-c", script, str(asked[-1]["session_dir"] / "run.jsonl")], **kwargs)

    step = coder.run_step("go", session_dir=session_dir, cwd=tmp_path, max_time_s=max_time_s,
                          monitor=RunMonitor(limits), spawn=spawn)
    return step, asked


REPORT = {"type": "message", "message": {"role": "assistant", "stopReason": "stop",
                                         "content": [{"type": "text", "text": "all done"}]}}


def test_an_omp_whose_model_call_was_cut_goes_on_in_the_same_session(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "RESUME_WAIT_S", 0)
    step, asked = run_resumed_omp(tmp_path, [
        [omp_start("a", "read", path="x"), omp_result("a", "read"), dropped(OWNER_CUT)],
        [omp_start("b", "read", path="y"), omp_result("b", "read"), dropped("ECONNRESET: The socket connection was closed")],
        [REPORT]], MonitorLimits(step_budget=2), monkeypatch)
    # Two calls in all: a resume that counted the first again would pass the budget of 2.
    assert step.ok and step.text == "all done" and step.trigger is None
    assert [a["resume"] for a in asked] == ["", "/sessions/run.jsonl", "/sessions/run.jsonl"]
    assert asked[0]["prompt"] == "go" and asked[1]["prompt"] == coder.RESUME_PROMPT


def test_a_resumed_omp_is_still_held_to_its_budget(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "RESUME_WAIT_S", 0)
    step, _ = run_resumed_omp(tmp_path, [
        [omp_start("a", "read", path="x"), omp_result("a", "read"), dropped(OWNER_CUT)],
        [omp_start("b", "read", path="y"), omp_result("b", "read"), REPORT]], MonitorLimits(step_budget=1), monkeypatch)
    assert step.trigger == {"kind": "step_budget", "detail": "2 > 1"}


@pytest.mark.parametrize("message, launches", [
    (OWNER_CUT, 3),  # the box never came back: the first run, then two resumes that got nowhere
    # The model was unloaded under lane run 29's fourth attempt (2026-12-11): it may be put back.
    ('404 tiiny: "Qwen/Qwen3.6-35B-A3B" is not loaded. (type=invalid_request_error param=box_error)', 3),
    ("422 model_not_cleared: no model on this route is cleared for code", 1),
])
def test_a_call_that_keeps_failing_or_was_refused_ends_the_run(message: str, launches: int, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "RESUME_WAIT_S", 0)
    monkeypatch.setattr(coder, "RESUME_TRIES", 2)
    step, asked = run_resumed_omp(tmp_path, [[dropped(message)]], MonitorLimits(), monkeypatch)
    assert not step.ok and len(asked) == launches


def test_a_cut_omp_with_no_time_left_is_not_resumed(tmp_path: Path, monkeypatch) -> None:
    step, asked = run_resumed_omp(tmp_path, [[dropped(OWNER_CUT)]], MonitorLimits(), monkeypatch, max_time_s=30)
    assert not step.ok and len(asked) == 1  # the wait alone is 60 s


def run_clocked_omp(tmp_path: Path, monkeypatch, *, waited: list[float], last: dict, limit: int = 1):
    """omp runs `limit` seconds and ends on its own deadline with exit 0 (`last` closes its session),
    then, resumed, reports. `waited` is what the box's record says at each look."""
    asked: list[dict] = []
    monkeypatch.setattr(coder, "sandbox_argv", lambda prompt, **k: asked.append({"prompt": prompt, **k}) or ["bwrap"])
    monkeypatch.setattr(coder, "sandbox_profile", lambda root, **k: root)
    monkeypatch.setattr(coder, "bridged_ports", lambda root: ())
    monkeypatch.setattr(coder, "box_wait_s", lambda model, since, until: waited.pop(0) if len(waited) > 1 else waited[0])
    session_dir = tmp_path / "s"

    def spawn(argv, **kwargs):
        row, nap = (last, limit) if len(asked) == 1 else (REPORT, 0)
        script = (f"import sys,time; open(sys.argv[1],'a').write({json.dumps(row) + chr(10)!r}); time.sleep({nap})")
        return subprocess.Popen([sys.executable, "-c", script, str(asked[-1]["session_dir"] / "run.jsonl")], **kwargs)

    step = coder.run_step("go", session_dir=session_dir, cwd=tmp_path, max_time_s=limit,
                          monitor=RunMonitor(MonitorLimits()), spawn=spawn)
    return step, asked


# The row omp writes when its `--max-time` ends a run (lane runs 22 to 35), which then exits 0.
DEADLINE = {"type": "message", "message": {"role": "assistant", "content": [], "stopReason": "aborted",
                                           "errorMessage": "Deadline exceeded"}}


def test_time_the_box_gave_to_others_is_given_back_in_the_same_session(tmp_path: Path, monkeypatch) -> None:
    step, asked = run_clocked_omp(tmp_path, monkeypatch, waited=[500.0], last=DEADLINE)
    assert step.ok and step.text == "all done" and step.waited_s == 500.0
    assert [a["resume"] for a in asked] == ["", "/sessions/run.jsonl"]
    assert 490 <= asked[1]["max_time_s"] <= 500
    assert "8 more minutes" in asked[1]["prompt"]


def test_a_deadline_with_the_box_to_itself_ends_the_attempt(tmp_path: Path, monkeypatch) -> None:
    step, asked = run_clocked_omp(tmp_path, monkeypatch, waited=[0.0], last=DEADLINE)
    assert len(asked) == 1 and step.waited_s == 0.0


def test_an_omp_that_reported_as_its_time_ran_out_is_not_resumed(tmp_path: Path, monkeypatch) -> None:
    step, asked = run_clocked_omp(tmp_path, monkeypatch, waited=[500.0], last=REPORT)
    assert len(asked) == 1 and step.ok and step.text == "all done"


def test_waiting_for_the_box_is_not_running_out_of_time() -> None:
    step = coder.StepResult("x", True, "", None, "done", 0, seconds=30000.0, waited_s=9000.0)
    assert not coder._ran_out(step, 21600)
    assert coder._ran_out(coder.dataclasses.replace(step, waited_s=8000.0), 21600)


def test_an_omp_command_that_ran_and_exited_nonzero_is_not_a_tool_failure() -> None:
    # The fourth PBR lane agent was stopped 94 minutes in while debugging its own segfaulting
    # program: gdb, strace and the program itself exited nonzero five times running, and the
    # attempt's built program was reset away (2026-12-03). A command's exit code is what it
    # learned; a failure is the tool itself failing, like an edit that did not apply.
    events, monitor = run_monitor.OmpEvents(), RunMonitor(MonitorLimits(consecutive_failures=3))
    fired = []
    for n, code in zip("abcde", (139, 1, 2, 139, 127)):
        ran = omp_result(n, "bash", error=True)
        ran["message"]["details"] = {"exitCode": code, "wallTimeMs": 12.0}
        for row in (omp_start(n, "bash", command=n), ran):
            fired += [monitor.observe(tool, args, ok=ok) for tool, args, ok in events.feed(row)]
    assert len(fired) == 5 and fired == [None] * 5
    for n in "fgh":
        for row in (omp_start(n, "edit", path=n), omp_result(n, "edit", error=True)):
            fired += [monitor.observe(tool, args, ok=ok) for tool, args, ok in events.feed(row)]
    assert fired[-1] == Trigger("consecutive_failures", "3 on edit")


def test_an_omp_call_whose_arguments_the_log_lacks_is_never_a_repeat(tmp_path: Path, monkeypatch) -> None:
    """The September omp wrote no `args` on the start row. Two calls of one tool with
    unknown arguments are not known to be identical, so they must not be stopped as such."""
    rows = []
    for n in "ab":
        rows += [{"type": "custom", "customType": "tool_execution_start",
                  "data": {"toolCallId": n, "toolName": "edit"}}, omp_result(n, "edit")]
    rows += [{"type": "custom", "customType": "session_exit", "data": {"reason": "dispose", "kind": "normal"}}]
    step, proc = run_watched_omp(tmp_path, rows, MonitorLimits(step_budget=10), monkeypatch, hang=False)
    assert step.trigger is None



@pytest.mark.parametrize("start_first", [True, False])
def test_omp_calls_differing_only_in_what_the_start_row_leaves_out_are_not_a_repeat(start_first: bool) -> None:
    """omp's start row carries a display subset of the arguments: a grep's was `{"path": ...}`
    without its pattern (seen in a real log), so three greps of one file read as one call
    repeated, and a correct Tiiny attempt was stopped (2026-11-13). The assistant's
    `toolCall` part carries them whole."""
    from run_monitor import OmpEvents, RunMonitor
    events, monitor = OmpEvents(), RunMonitor()
    calls = [{"type": "toolCall", "id": n, "name": "grep",
              "arguments": {"pattern": f"test_{n}", "path": "tests/test_server.py"}} for n in "abc"]
    starts = [omp_start(n, "grep", path="tests/test_server.py") for n in "abc"]
    message = {"type": "message", "message": {"role": "assistant", "content": calls}}
    rows = [*starts, message] if start_first else [message, *starts]
    fired = [monitor.observe(t, a, ok=ok) for row in [*rows, *(omp_result(n, "grep") for n in "abc")]
             for t, a, ok in events.feed(row)]
    assert len(fired) == 3
    assert fired == [None, None, None]

# --- the lane --------------------------------------------------------------------


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "README").write_text("start\n")
    coder.git(root, "init", "-q")
    coder.commit(root, "start")
    return root


def test_a_triggered_attempt_climbs_the_ladder_and_its_ledger_row_carries_the_trigger(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    tiers = {n: coder.Tier(n, "claude", n, "w") for n in ("haiku", "sonnet", "opus")}
    cat = coder.Catalogue(tiers, "opus", "haiku", "sonnet", ("haiku", "sonnet", "opus"), 0)
    trigger = {"kind": "repeated_call", "detail": "Read x"}

    def run(tier_name: str, prompt: str, *, read_only: bool = False, web: bool = False, **_: object) -> coder.StepResult:
        if read_only:
            return coder.StepResult(prompt, True, "j", None, "VERDICT: pass\nWHY: fine", 0, tier_name)
        if tier_name == "haiku":
            return coder.StepResult(prompt, False, "h", None, "stopped by the run monitor: repeated_call, Read x",
                                    -15, "haiku", trigger=trigger)
        (root / "b.txt").write_text(tier_name)
        return coder.StepResult(prompt, True, "s", None, "wrote b.txt", 0, tier_name)

    task = coder.TaskRecord("one", "haiku", "write b.txt")
    result = coder.OrchestraResult(base="x", tasks=[task])
    coder._run_task(task, 1, result, goal="g", cwd=root, catalogue=cat, check=None, run=run)

    assert task.status == "done"
    assert [a.tier for a in task.attempts] == ["haiku", "sonnet"]
    assert task.attempts[0].why.startswith("the run monitor stopped the agent: repeated_call, Read x")
    assert task.attempts[0].trigger == trigger and task.attempts[1].trigger is None
    rows = [json.loads(l) for l in (coder.USAGE / f"{os.uname().nodename}.jsonl").read_text().splitlines()]
    assert [r["tier"] for r in rows] == ["haiku", "sonnet"]
    assert rows[0]["trigger"] == trigger and rows[0]["verdict"] == "reject"
    assert rows[1]["trigger"] is None and rows[1]["verdict"] == "keep"


def test_stopping_a_run_kills_the_tool_processes_it_started(tmp_path: Path) -> None:
    pidfile = tmp_path / "grandchild.pid"
    script = (
        "import subprocess, sys, time\n"
        "g = subprocess.Popen(['sleep', '60'])\n"
        f"open({str(pidfile)!r}, 'w').write(str(g.pid))\n"
        "time.sleep(60)\n"
    )
    run_monitor.run_watched(
        subprocess.Popen, [sys.executable, "-c", script], monitor=RunMonitor(MonitorLimits()),
        events=run_monitor.ClaudeEvents(), log=lambda _out: run_monitor.Tail(lambda: None), timeout=1.5,
    )
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    os.kill(pid, 9)
    pytest.fail(f"the grandchild {pid} outlived its stopped run")


def test_stopping_a_run_kills_a_tool_that_ignores_sigterm_after_its_leader_exits(tmp_path: Path) -> None:
    # A lane run with the internet is pasta leading the sandbox's bwrap: pasta exits on SIGTERM,
    # bwrap ignores it, and the stopped agent kept calling a bridge that was gone for 7 minutes
    # (PBR lane run 4, 2026-12-03).
    pidfile = tmp_path / "stubborn.pid"
    stubborn = (f"import os, signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN);"
                f" open({str(pidfile)!r}, 'w').write(str(os.getpid())); time.sleep(60)")
    script = f"import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', {stubborn!r}])\ntime.sleep(60)\n"
    proc = subprocess.Popen([sys.executable, "-c", script], start_new_session=True)
    deadline = time.monotonic() + 5
    while not pidfile.exists() or not pidfile.read_text():
        assert time.monotonic() < deadline, "the stubborn child never started"
        time.sleep(0.05)
    run_monitor.stop(proc)
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    os.kill(pid, 9)
    pytest.fail(f"the child {pid} that ignores SIGTERM outlived its stopped run")
