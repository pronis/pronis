"""Engine tools for the Mysterium node the owner runs in Docker: `myst_status` and `myst_restart`.

Imported by ``background.plugin``, so loading that plugin registers both.

The node is a container other people's sessions run through, so it needs looking after
from chat: `myst_status` reads the container and its recent log (read only), and
`myst_restart` restarts it and reports the state afterwards. A restart is always-ask
(``approval_policy.ALWAYS_ASK``): a card waits for the owner on every call, whoever
asked. People he trusts may be given both tools in ``jarvis.toml``; the restart still
parks its card for him. The container's name is ``HAI_MYST_CONTAINER`` (default `myst`),
read per call. Both tools are hidden from the model while ``docker`` or the container
is missing (`BaseTool.available`).

Wallet and identity addresses are redacted from everything returned: the model's answer
goes to chat.
"""

from __future__ import annotations

import json
from openjarvis.core.pronis import env as pronis_env
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

Run = Callable[..., "subprocess.CompletedProcess[str]"]

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_SERVICE = re.compile(r"Service status.*?Type:(\S+)\s+Status:([^\s}]+)")
_LEVEL = re.compile(r"\b(ERR|WRN)\b")
LOG_WINDOW = "30m"
#: The node publishes each service's status in its first minutes, then only on a change, so a
#: node up for an hour has none in `LOG_WINDOW`: the start-up window is read for them too.
STARTUP_S = 300
_AVAILABLE_TTL_S = 30.0
_RESTART_WAIT_S = 30.0


def container() -> str:
    return pronis_env("HAI_MYST_CONTAINER", "").strip() or "myst"


def _real_run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _clean(text: str) -> str:
    return _ADDRESS.sub("0x…", _ANSI.sub("", text))


def _inspect(run: Run, timeout: float = 10) -> dict[str, Any] | None:
    """The container's `docker inspect` record, or None when it does not exist."""
    done = run(["docker", "inspect", container()], timeout)
    if done.returncode != 0:
        return None
    try:
        return json.loads(done.stdout)[0]
    except (ValueError, IndexError):
        return None


def _running(info: dict[str, Any] | None) -> bool:
    return bool(info and (info.get("State") or {}).get("Running"))


def status_text(run: Run) -> str:
    """The labelled report both tools return; each negative is stated outright."""
    name = container()
    info = _inspect(run)
    if info is None:
        return f"Container {name}: not found. Docker has no container by that name, so nothing is running."
    state = info.get("State") or {}
    lines = [
        f"Container: {name}",
        f"Running: {'yes' if _running(info) else 'no'}",
        f"Status: {state.get('Status') or 'unknown'}",
        f"Started at: {state.get('StartedAt') or 'unknown'}",
        f"Restart count: {info.get('RestartCount', 'unknown')}",
        f"Image: {(info.get('Config') or {}).get('Image') or 'unknown'}",
    ]
    latest: dict[str, str] = {}
    started = _startup_window(state.get("StartedAt") or "")
    if started:
        boot = run(["docker", "logs", "--since", started[0], "--until", started[1], name], 20)
        if boot.returncode == 0:
            for line in _clean((boot.stdout or "") + (boot.stderr or "")).splitlines():
                if (m := _SERVICE.search(line)):
                    latest[m.group(1)] = m.group(2)
    done = run(["docker", "logs", "--since", LOG_WINDOW, "--tail", "400", name], 20)
    if done.returncode != 0:
        lines.append(f"Log: could not be read ({_clean(done.stderr).strip()[:200] or 'docker logs failed'}).")
        return "\n".join(lines)
    # docker writes the container's stderr to ours; the node logs to both.
    log = _clean((done.stdout or "") + (done.stderr or "")).splitlines()
    for line in log:
        if (m := _SERVICE.search(line)):
            latest[m.group(1)] = m.group(2)
    if latest:
        lines.append("Service status, latest per service since the node started:")
        lines += [f"  {kind}: {status}" for kind, status in sorted(latest.items())]
    else:
        lines.append("Service status: no service status line since the node started.")
    errors = [x for x in log if re.search(r"\bERR\b", x)]
    warnings = [x for x in log if re.search(r"\bWRN\b", x)]
    lines.append(f"Errors (ERR) in the last {LOG_WINDOW}: {len(errors) or 'none'}")
    lines.append(f"Warnings (WRN) in the last {LOG_WINDOW}: {len(warnings) or 'none'}")
    if errors:
        lines.append("Last errors:")
        lines += [f"  {x.strip()[:300]}" for x in errors[-5:]]
    else:
        lines.append(f"No errors in the last {LOG_WINDOW}.")
    cached = any("Found cached outbound IP" in x for x in log)
    lines.append(f"Found cached outbound IP in the log: {'yes' if cached else 'no'}")
    return "\n".join(lines)


def _startup_window(started_at: str) -> tuple[str, str] | None:
    """(since, until) as Unix seconds for docker logs: the node's first `STARTUP_S` seconds."""
    try:
        # docker writes nanoseconds, which fromisoformat refuses; seconds are enough here.
        start = datetime.fromisoformat(started_at[:19] + "+00:00").timestamp()
    except ValueError:
        return None
    return str(int(start)), str(int(start) + STARTUP_S)


def _fail(tool_id: str, message: str) -> ToolResult:
    return ToolResult(tool_name=tool_id, content=message, success=False)


_available_cache: dict[str, tuple[float, bool]] = {}


def _available(run: Run | None) -> bool:
    """Docker is installed and the container exists; asked on every model call, so cached."""
    name = container()
    now = time.monotonic()
    hit = _available_cache.get(name)
    if hit and now - hit[0] < _AVAILABLE_TTL_S:
        return hit[1]
    ok = False
    if shutil.which("docker"):
        try:
            ok = _inspect(run or _real_run, timeout=3) is not None
        except (OSError, subprocess.SubprocessError):
            ok = False
    _available_cache[name] = (now, ok)
    return ok


class _MystTool(BaseTool):
    def __init__(self, *, run: Run | None = None) -> None:
        self._run: Run = run or _real_run

    def available(self) -> bool:
        return _available(self._run)


@ToolRegistry.register("myst_status")
class MystStatusTool(_MystTool):
    """The Mysterium node's container state and what its log says in the last 30 minutes."""

    tool_id = "myst_status"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="myst_status",
            description=(
                "The state of the Mysterium node (a Docker container) now: whether it is"
                " running, since when, its restart count and image, the latest status of each"
                " of its services, and the errors and warnings in its log over the last 30"
                " minutes. Read only. Call it with no arguments."
            ),
            parameters={"type": "object", "properties": {}},
            category="system",
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            return ToolResult(tool_name=self.tool_id, content=status_text(self._run), success=True)
        except (OSError, subprocess.SubprocessError) as exc:
            return _fail(self.tool_id, f"the node's state could not be read: {exc}")


@ToolRegistry.register("myst_restart")
class MystRestartTool(_MystTool):
    """Restart the node's container, wait until it runs, and report its state."""

    tool_id = "myst_restart"

    def __init__(self, *, run: Run | None = None, wait_s: float = _RESTART_WAIT_S,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        super().__init__(run=run)
        self._wait_s = wait_s
        self._sleep = sleep

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="myst_restart",
            description=(
                "Restart the Mysterium node's Docker container, wait up to 30 seconds for it to"
                " run again, and return its state. Other people's sessions run through the node"
                " and drop while it restarts, so the owner is asked to approve every call. Call"
                " it with no arguments, only after `myst_status` shows a problem."
            ),
            parameters={"type": "object", "properties": {}},
            category="system",
            requires_confirmation=True,
            timeout_seconds=90,
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            done = self._run(["docker", "restart", "-t", "20", container()], 60)
            if done.returncode != 0:
                return _fail(self.tool_id, f"docker restart failed: {_clean(done.stderr).strip()[:300] or 'no reason given'}")
            deadline = time.monotonic() + self._wait_s
            while not _running(_inspect(self._run)):
                if time.monotonic() >= deadline:
                    return _fail(self.tool_id, f"restarted, but the container is not running after {self._wait_s:.0f} seconds.\n" + status_text(self._run))
                self._sleep(1)
            return ToolResult(tool_name=self.tool_id, content="Restarted.\n" + status_text(self._run), success=True)
        except (OSError, subprocess.SubprocessError) as exc:
            return _fail(self.tool_id, f"the restart failed: {exc}")


__all__ = ["MystRestartTool", "MystStatusTool"]
