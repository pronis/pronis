"""Counted triggers that stop a running agent (docs/coding-lane.md §4).

Ported from research's `RunMonitor`, with the same rule: the monitor counts what an
agent did, it never judges whether the work is good. Five counts, each a setting in
`tiers.toml [monitor]`: consecutive tool failures, identical calls made in a row, two calls made in turn, calls in
a row that changed no file in the agent's checkout, and a step budget. A count that trips stops the agent and hands the lane a `Trigger`.

The module also holds what feeds the monitor live: the two event shapes (omp's session
JSONL, claude's stream-json) and `run_watched`, which runs a process while following
its log and stops it by PID the moment a trigger fires. It imports nothing of the
lane, so `coder.py` can import it."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Trigger:
    kind: str
    detail: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "detail": self.detail}

    @property
    def why(self) -> str:
        return f"the run monitor stopped the agent: {self.kind}, {self.detail}"


@dataclass(frozen=True)
class MonitorLimits:
    """`tiers.toml [monitor]`. The defaults stop a stuck agent and leave a long honest
    one alone: omp has been seen making 317 tool calls in a single good run."""

    #: this many tool failures in a row stop the agent
    consecutive_failures: int = 5
    #: the call past this many tool calls stops the agent
    step_budget: int = 150
    #: this many calls in a row of the same tool with the same arguments stop the agent; 0 never
    repeated_calls: int = 3
    #: the same two calls made in turn this many times stop the agent; 0 never, as when `repeated_calls` is 0
    repeated_pairs: int = 5
    #: this many tool calls in a row that change no file in the checkout stop an editing agent; 0 never
    calls_without_change: int = 150
    #: an omp planner's own step budget: past it, what it read is written into a plan
    planner_step_budget: int = 30


class RunMonitor:
    def __init__(self, limits: MonitorLimits | None = None, changed: Callable[[], str | None] | None = None) -> None:
        """`changed` is `worktree_state` of an editing agent's checkout; a run that only reads has none."""
        self.limits = limits or MonitorLimits()
        self._changed = changed if self.limits.calls_without_change else None
        self._failures = 0
        self._steps = 0
        self._last: tuple[str, str] | None = None
        self._repeats = 0
        self._before_last: tuple[str, str] | None = None
        self._in_turn = 0
        self._state = changed() if self._changed else None
        self._unchanged = 0

    def observe(self, tool: str, arguments: dict, *, ok: bool) -> Trigger | None:
        """Called once per finished tool call. Returns the trigger that fired, if any."""
        self._steps += 1
        call = (tool, json.dumps(arguments, sort_keys=True))
        self._repeats = self._repeats + 1 if call == self._last else 1
        self._in_turn = self._in_turn + 1 if call == self._before_last and call != self._last else 0
        self._before_last, self._last = self._last, call
        self._failures = 0 if ok else self._failures + 1
        if self._changed is not None:
            state = self._changed()
            self._unchanged = 0 if state is None or state != self._state else self._unchanged + 1
            self._state = state
        if self._steps > self.limits.step_budget:
            return Trigger("step_budget", f"{self._steps} > {self.limits.step_budget}")
        if self._failures >= self.limits.consecutive_failures:
            return Trigger("consecutive_failures", f"{self._failures} on {tool}")
        if self.limits.repeated_calls and self._repeats >= self.limits.repeated_calls:
            return Trigger("repeated_call", f"{tool} {call[1]}")
        pairs = self.limits.repeated_pairs if self.limits.repeated_calls else 0
        if pairs and self._in_turn >= 2 * (pairs - 1):
            other = " ".join(self._before_last or ())
            return Trigger("repeated_call", f"two calls in turn, {pairs} times each: {other} and {tool} {call[1]}")
        if self._unchanged and self._unchanged >= self.limits.calls_without_change:
            return Trigger("no_change", f"{self._unchanged} tool calls in a row changed no file")
        return None


def worktree_state(repo: Path) -> Callable[[], str | None]:
    """A fingerprint of the git checkout around `repo`: its HEAD, its diff against HEAD and its
    untracked, not ignored files with their sizes and times. A build under an ignored folder
    leaves it as it was. None outside a git checkout, which the monitor never counts."""

    def git(*args: str) -> bytes | None:
        try:
            # The checkout is the agent's: no fsmonitor, hook, external diff or textconv of its config may run.
            done = subprocess.run(["git", "-C", str(repo), "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                                   *args], capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return done.stdout if done.returncode == 0 else None

    def state() -> str | None:
        top = git("rev-parse", "--show-toplevel")
        head = git("rev-parse", "HEAD")
        diff = git("diff", "HEAD", "--binary", "--no-ext-diff", "--no-textconv")
        untracked = git("ls-files", "-o", "--exclude-standard", "-z")
        if top is None or head is None or diff is None or untracked is None:
            return None
        root = Path(top.decode().strip())
        digest = hashlib.sha256(head + diff)
        for name in untracked.split(b"\0"):
            if name:
                with contextlib.suppress(OSError):
                    st = (root / name.decode(errors="surrogateescape")).stat()
                    digest.update(name + f":{st.st_size}:{st.st_mtime_ns}".encode())
        return digest.hexdigest()

    return state


# --- the two event shapes, confirmed on real runs (2026-10-22) -------------------


class ClaudeEvents:
    """`claude -p --output-format stream-json`: an `assistant` row carries `tool_use`
    parts (`id`, `name`, `input`); the `user` row after it carries a `tool_result` part
    (`tool_use_id`, and `is_error: true` on a failure, absent otherwise)."""

    def __init__(self) -> None:
        self._calls: dict[str, tuple[str, dict]] = {}

    def feed(self, row: dict) -> list[tuple[str, dict, bool]]:
        message = row.get("message")
        # Some rows carry `message` as plain text; only a dict holds tool parts.
        content = message.get("content") if isinstance(message, dict) else None
        done: list[tuple[str, dict, bool]] = []
        for part in content if isinstance(content, list) else ():
            if not isinstance(part, dict):
                continue
            if part.get("type") == "tool_use":
                self._calls[str(part.get("id"))] = (str(part.get("name")), part.get("input") or {})
            elif part.get("type") == "tool_result":
                name, args = self._calls.get(str(part.get("tool_use_id")), ("?", {}))
                done.append((name, args, not part.get("is_error")))
        return done


class OmpEvents:
    """omp's session JSONL: a `custom` row `tool_execution_start` (`data.toolCallId`,
    `toolName`, and `args` on current omp), a `toolCall` part in the assistant message
    (`id`, `name`, `arguments`), and a `message` row with `role: toolResult`
    (`toolCallId`, `toolName`, `isError`).

    Arguments come from the assistant's `toolCall` part, else the start row: the start
    row's `args` are a display subset (a grep's lacked its pattern), so calls differing
    only in what it leaves out would read as one repeated. The September omp wrote neither: a call whose arguments the log lacks is keyed by its
    id, so two of them are never mistaken for one repeated call."""

    def __init__(self) -> None:
        self._calls: dict[str, tuple[str, dict]] = {}

    def _note(self, call_id: str, name: str, args: object, *, whole: bool = False) -> None:
        old = self._calls.get(call_id)
        if isinstance(args, dict) and args and (whole or old is None or not old[1]):
            self._calls[call_id] = (name, args)
        elif old is None:
            self._calls[call_id] = (name, {})

    def feed(self, row: dict) -> list[tuple[str, dict, bool]]:
        if row.get("type") == "custom" and row.get("customType") == "tool_execution_start":
            data = row.get("data") or {}
            self._note(str(data.get("toolCallId")), str(data.get("toolName")), data.get("args"))
            return []
        message = row.get("message") if row.get("type") == "message" else None
        if not isinstance(message, dict):
            return []
        if message.get("role") == "assistant":
            for part in message.get("content") or ():
                if isinstance(part, dict) and part.get("type") == "toolCall":
                    self._note(str(part.get("id")), str(part.get("name")), part.get("arguments"), whole=True)
            return []
        if message.get("role") == "toolResult":
            call_id = str(message.get("toolCallId"))
            name, args = self._calls.get(call_id, (str(message.get("toolName")), {}))
            # A command that ran to an exit code worked as a tool: a crashing program under a
            # debugger, a grep with no match, a red build are what the agent is working through.
            ran = isinstance((message.get("details") or {}).get("exitCode"), int)
            return [(name, args or {"call": call_id}, ran or not message.get("isError"))]
        return []


# --- running a process while watching its log ----------------------------------------


class Tail:
    """New complete lines of a file that another process is still writing. `path` is a
    callable because omp's session file does not exist until it has started."""

    def __init__(self, path: Callable[[], Path | None]) -> None:
        self._path = path
        self._offset = 0
        self._partial = b""

    def new_lines(self) -> list[str]:
        path = self._path()
        if path is None or not path.exists():
            return []
        with path.open("rb") as handle:
            handle.seek(self._offset)
            chunk = handle.read()
        self._offset += len(chunk)
        *lines, self._partial = (self._partial + chunk).split(b"\n")
        return [line.decode(errors="replace") for line in lines if line.strip()]


@dataclass(frozen=True)
class Watched:
    stdout: str
    returncode: int
    trigger: Trigger | None = None
    timed_out: bool = False


POLL_S = 0.1
STOP_GRACE_S = 5.0


def _leads_group(proc: subprocess.Popen) -> bool:
    """Only a group the run leads is signalled whole: a child that shares ours would
    take this process down."""
    try:
        return os.getpgid(proc.pid) == proc.pid
    except ProcessLookupError:
        return False


def _signal(proc: subprocess.Popen, sig: int, group: bool) -> None:
    """Signal the run's process group, so the tools the agent started die with it."""
    if group:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, sig)
        return
    proc.send_signal(sig)


def stop(proc: subprocess.Popen) -> None:
    """Stop a run: SIGTERM, then SIGKILL after a grace period, to its whole group.

    The SIGKILL goes to the group even when the leader has exited: pasta, which leads a
    run with the internet, exits on SIGTERM, while the sandbox's bwrap ignores it and
    keeps the agent running."""
    group = _leads_group(proc)
    _signal(proc, signal.SIGTERM, group)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(STOP_GRACE_S)
    _signal(proc, signal.SIGKILL, group)
    proc.wait()


def run_watched(
    spawn: Callable[..., subprocess.Popen],
    argv: list[str],
    *,
    monitor: RunMonitor,
    events: ClaudeEvents | OmpEvents,
    log: Callable[[Path], Tail],
    timeout: float,
    stdin_text: str | None = None,
    **popen,
) -> Watched:
    """Run `argv`, feed each tool call in its log to `monitor`, and stop it on a trigger.

    stdout goes to a file, never a pipe: nobody reads a pipe while this loop sleeps, and
    omp's `--mode json` printed a whole session (text mode since 2026-12-12). `log(stdout_path)` says which file to
    follow, so claude follows its stdout and omp follows the session it is writing."""
    with tempfile.TemporaryDirectory(prefix="pronis-watch-") as tmp:
        out, stdin_file = Path(tmp) / "stdout", Path(tmp) / "stdin"
        stdin_file.write_text(stdin_text or "", encoding="utf-8")
        tail = log(out)
        with out.open("wb") as sink, stdin_file.open("rb") as source:
            proc = spawn(argv, stdin=source if stdin_text is not None else subprocess.DEVNULL,
                         stdout=sink, stderr=subprocess.DEVNULL, start_new_session=True, **popen)
            deadline = time.monotonic() + timeout
            trigger: Trigger | None = None
            timed_out = False
            while True:
                exited = proc.poll() is not None
                trigger = _drain(tail, events, monitor)
                if trigger or exited:
                    break
                if time.monotonic() > deadline:
                    timed_out = True
                    break
                time.sleep(POLL_S)
            if proc.poll() is None:
                stop(proc)
        return Watched(out.read_bytes().decode(errors="replace"), proc.returncode, trigger, timed_out)


def _drain(tail: Tail, events: ClaudeEvents | OmpEvents, monitor: RunMonitor) -> Trigger | None:
    for line in tail.new_lines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        for tool, args, ok in events.feed(row) if isinstance(row, dict) else ():
            fired = monitor.observe(tool, args, ok=ok)
            if fired:
                return fired
    return None


def parse_limits(raw: dict) -> MonitorLimits:
    default = MonitorLimits()
    limits = MonitorLimits(
        consecutive_failures=int(raw.get("consecutive_failures", default.consecutive_failures)),
        step_budget=int(raw.get("step_budget", default.step_budget)),
        repeated_calls=int(raw.get("repeated_calls", default.repeated_calls)),
        repeated_pairs=int(raw.get("repeated_pairs", default.repeated_pairs)),
        calls_without_change=int(raw.get("calls_without_change", default.calls_without_change)),
        planner_step_budget=int(raw.get("planner_step_budget", default.planner_step_budget)),
    )
    if min(limits.consecutive_failures, limits.step_budget, limits.planner_step_budget) < 1:
        raise ValueError("[monitor] consecutive_failures, step_budget and planner_step_budget are 1 or more")
    if limits.repeated_calls == 1 or limits.repeated_calls < 0:
        raise ValueError("[monitor] repeated_calls is 2 or more, or 0 for never: at 1 every call would stop the agent")
    if limits.repeated_pairs == 1 or limits.repeated_pairs < 0:
        raise ValueError("[monitor] repeated_pairs is 2 or more, or 0 for never: at 1 any two calls would stop the agent")
    if limits.calls_without_change < 0:
        raise ValueError("[monitor] calls_without_change is 1 or more, or 0 for never")
    return limits
