"""Engine tools for the Mysterium node the owner runs in Docker: `myst_status` and `myst_restart`.

Imported by ``background.plugin``, so loading that plugin registers both.

The node is a container other people's sessions run through, so it needs looking after
from chat: `myst_status` reads the container, the clients connected and its log, the last half
hour's or the one around a given time (read only), and
`myst_restart` restarts it and reports the state afterwards. A restart is always-ask
(``approval_policy.ALWAYS_ASK``): a card waits for the owner on every call, whoever
asked. People he trusts may be given both tools in ``jarvis.toml``; the restart still
parks its card for him. The container's name is ``PRONIS_MYST_CONTAINER`` (default `myst`),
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
import sys
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

Run = Callable[..., "subprocess.CompletedProcess[str]"]

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_SERVICE = re.compile(r"Service status.*?Type:(\S+)\s+Status:([^\s}]+)")
_LEVEL = re.compile(r"\b(ERR|WRN)\b")
_PING = re.compile(r"keepalive ping with SessionID=(\w+)")
LOG_WINDOW = "30m"
#: Minutes read on each side of the time a caller asks about.
AROUND_MIN = 15
#: The node logs several lines a second and a client pings every few seconds, so a log silent
#: this long is a node that was stopped or frozen.
SILENT_S = 60
#: A client pings at least this often while its session is up (40 s was the longest wait in two
#: hours of two sessions, 2026-12-11).
CLIENT_S = 120
#: The node publishes each service's status in its first minutes, then only on a change, so a
#: node up for an hour has none in `LOG_WINDOW`: the start-up window is read for them too.
STARTUP_S = 300
_AVAILABLE_TTL_S = 30.0
_RESTART_WAIT_S = 30.0


def container() -> str:
    return pronis_env("PRONIS_MYST_CONTAINER", "").strip() or "myst"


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


def _ask_node(run: Run, name: str, path: str, field: str) -> Any:
    """One field of what the node itself reports (tequilapi, inside the container), or None."""
    done = run(["docker", "exec", name, "wget", "-qO-", f"http://127.0.0.1:4050/node/{path}"], 15)
    try:
        return json.loads(done.stdout)[field] if done.returncode == 0 else None
    except (ValueError, KeyError, TypeError):
        return None


def figures(run: Run) -> dict[str, Any]:
    """The node's state as numbers, for a check of Desktop senses (`--json`, docs/desktop-senses.md).
    What the node does not say is left out. Raises when Docker itself does not answer: that says
    nothing about the node."""
    name = container()
    done = run(["docker", "inspect", "-f", "{{.State.Running}}", name], 10)
    if done.returncode != 0 and "no such" not in done.stderr.lower():
        raise OSError(f"Docker does not answer: {_clean(done.stderr).strip()[:200]}")
    if done.stdout.strip() != "true":
        return {"running": False}
    status = _ask_node(run, name, "monitoring-status", "status")
    found = {
        "running": True,
        "quality": _ask_node(run, name, "provider/quality", "quality"),
        "online_pct": _ask_node(run, name, "provider/activity-stats", "online_percent"),
        # "pending" is a node still waiting for its turn, not one that failed.
        "monitoring": {"success": True, "passed": True, "failed": False}.get(status),
    }
    return {key: value for key, value in found.items() if value is not None}


def _quality(run: Run, name: str) -> str:
    score = _ask_node(run, name, "provider/quality", "quality")
    if not isinstance(score, (int, float)) or isinstance(score, bool):
        return "Quality score: could not be read"
    if score < 0.5:
        band = "under 0.5, the network sends it little or no traffic"
    elif score < 1.8:
        band = "0.5 or more, business clients may use it, not yet every consumer"
    else:
        band = "1.8 or more, every kind of consumer may use it"
    return f"Quality score: {score:g} of 3 ({band})"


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
    if _running(info):
        ver = run(["docker", "exec", name, "myst", "version"], 15)
        found = re.search(r"Version:\s*(\S+)", ver.stdout or "") if ver.returncode == 0 else None
        lines.append(f"Node version: {found.group(1) if found else 'could not be read'}")
        lines.append(_quality(run, name))
    live = _pings(_log(run, "--since", f"{CLIENT_S}s") or [])
    lines.append(f"Client sessions connected now: {len(live) or 'none'}")
    latest: dict[str, str] = {}
    started = _startup_window(state.get("StartedAt") or "")
    kept = True
    if started:
        boot = run(["docker", "logs", "--since", started[0], "--until", started[1], name], 20)
        kept = boot.returncode != 0 or bool(boot.stdout or boot.stderr)
        if boot.returncode == 0:
            for line in _clean((boot.stdout or "") + (boot.stderr or "")).splitlines():
                if (m := _SERVICE.search(line)):
                    latest[m.group(1)] = m.group(2)
    done = run(["docker", "logs", "--since", LOG_WINDOW, name], 20)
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
    elif kept:
        lines.append("Service status: no service status line since the node started.")
    else:  # docker keeps a few hours of a log this busy
        lines.append("Service status: not known, the log of the node's start is no longer kept.")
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


def _log(run: Run, *window: str) -> list[tuple[datetime, str]] | None:
    """The container's log lines in `window` with their local times, None when unreadable."""
    done = run(["docker", "logs", "--timestamps", *window, container()], 20)
    if done.returncode != 0:
        return None
    out = []
    for line in _clean((done.stdout or "") + (done.stderr or "")).splitlines():
        stamp, _, text = line.partition(" ")
        try:
            out.append((datetime.fromisoformat(stamp[:19] + "+00:00").astimezone(), text))
        except ValueError:
            continue  # the rest of a line the node wrote over several
    return sorted(out, key=lambda x: x[0])  # stdout and stderr were joined, not interleaved


def _pings(log: list[tuple[datetime, str]]) -> dict[str, list[datetime]]:
    """Each client session's keepalive times."""
    out: dict[str, list[datetime]] = {}
    for when, text in log:
        if (m := _PING.search(text)):
            out.setdefault(m.group(1), []).append(when)
    return out


def _longest(times: list[datetime]) -> tuple[float, datetime, datetime]:
    """(seconds, from, to) of the longest wait between two of `times`."""
    return max((((b - a).total_seconds(), a, b) for a, b in zip(times, times[1:])),
               default=(0.0, times[0], times[0]))


def parse_at(at: str) -> datetime:
    """A local time from `HH:MM` (its latest occurrence) or `YYYY-MM-DD HH:MM`; ValueError else."""
    now = datetime.now().astimezone()
    if re.fullmatch(r"\d{1,2}:\d{2}", at):
        when = datetime.strptime(f"{now:%Y-%m-%d} {at}", "%Y-%m-%d %H:%M").astimezone()
        return when if when <= now else when - timedelta(days=1)
    return datetime.strptime(at.replace("T", " ")[:16], "%Y-%m-%d %H:%M").astimezone()


def around_text(run: Run, when: datetime) -> str:
    """What the node's log says happened around `when`, read by code so no model has to."""
    start, end = when - timedelta(minutes=AROUND_MIN), when + timedelta(minutes=AROUND_MIN)
    head = f"Around {when:%Y-%m-%d %H:%M}, read {start:%H:%M} to {end:%H:%M}, this computer's time:"
    log = _log(run, "--since", str(int(start.timestamp())), "--until", str(int(end.timestamp())))
    if not log:
        why = "the log could not be read" if log is None else "the log holds no line for that time"
        info = _inspect(run) or {}
        up = _startup_window((info.get("State") or {}).get("StartedAt") or "")
        if _running(info) and up and int(up[0]) < start.timestamp():
            since = datetime.fromtimestamp(int(up[0])).astimezone()
            if log is not None and not _log(run, "--until", str(int(start.timestamp()))):
                why = "the log of that time is no longer kept, Docker keeps only its latest hours"
            return (f"{head}\n  Interruption on this computer: unknown, {why}. A freeze, lost clients"
                    " and errors at that time were not checked. Known: the container was not restarted,"
                    f" the node has been up since {since:%Y-%m-%d %H:%M}.")
        return f"{head}\n  Interruption on this computer: unknown, {why}."
    silent, a, b = _longest([t for t, _ in log])
    out = [head]
    if silent > SILENT_S:
        out.append(f"  Interruption on this computer: yes, the node wrote nothing from {a:%H:%M:%S} to {b:%H:%M:%S}.")
    else:
        out.append("  Interruption on this computer: none seen, the node kept running"
                   f" (longest silence in its log: {silent:.0f} s).")
    if (log[0][0] - start).total_seconds() > SILENT_S:
        out.append(f"  Before {log[0][0]:%H:%M:%S}: unknown, the log holds nothing from then.")
    sessions = _pings(log)
    out.append(f"  Client sessions seen: {len(sessions) or 'none'}")
    for who, times in sessions.items():
        out.append(f"    {who}: connected {times[0]:%H:%M:%S} to {times[-1]:%H:%M:%S},"
                   f" longest wait between two signs of life {_longest(times)[0]:.0f} s")
    lost = None
    drops = []
    for t, text in log:
        if "NATS: disconnected" in text:
            lost = t
        elif "NATS: reconnected" in text and lost:
            drops.append(f"lost at {lost:%H:%M:%S}, back at {t:%H:%M:%S}")
            lost = None
    if lost:
        drops.append(f"lost at {lost:%H:%M:%S}, not back by {end:%H:%M}")
    out.append("  Link to Mysterium's message servers (a drop can show the node offline on their"
               " dashboard while clients stay connected): " + ("; ".join(drops) or "never lost"))
    errors = [(t, text) for t, text in log if re.search(r"\bERR\b", text)]
    out.append(f"  Errors (ERR): {len(errors) or 'none'}")
    out += [f"    {t:%H:%M:%S} {text.strip()[:300]}" for t, text in errors[-5:]]
    return "\n".join(out)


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
    """The Mysterium node's container state, its clients, and what its log says."""

    tool_id = "myst_status"
    group = "This computer/Mysterium"
    guest_context = True  # read only and wallet-free, so a guest's `@claude` run is shown it

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="myst_status",
            description=(
                "The state of this computer's Mysterium node (a Docker container) now. Mysterium is"
                " a decentralised VPN: the node lets other people's traffic out through this"
                " internet connection and is paid for it. Reports whether it is running, since"
                " when, its restart count and image, the latest status of each of its services,"
                " its version, its quality score, how many client sessions are connected, and"
                " the errors and warnings in its log over the last 30 minutes. Read only."
                " The quality score (0 to 3, from Mysterium's quality service) decides how much"
                " traffic the network sends: from 0.5 business clients may use the node, from"
                " 1.8 every kind of consumer. It averages four measures: the share of"
                " connections that succeed (last 2 weeks), measured bandwidth (48 hours),"
                " latency (7 days) and uptime (24 hours), so after an outage it climbs back over"
                " days, and a restart never raises it. Asked about a past moment (why was it"
                " interrupted at 8:49), give that time as `at`: the answer then also says"
                " whether the node was interrupted around it."
            ),
            parameters={"type": "object", "properties": {"at": {
                "type": "string",
                "description": "Optional. A past local time, `HH:MM` (today) or `YYYY-MM-DD HH:MM`."}}},
            category="system",
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            at = str(params.get("at") or "").strip()
            try:
                when = parse_at(at) if at else None
            except ValueError:
                return _fail(self.tool_id, f"`at` was {at!r}; give a time as HH:MM or YYYY-MM-DD HH:MM")
            text = status_text(self._run)
            if when:
                text = f"{around_text(self._run, when)}\n\nNow:\n{text}"
            return ToolResult(tool_name=self.tool_id, content=text, success=True)
        except (OSError, subprocess.SubprocessError) as exc:
            return _fail(self.tool_id, f"the node's state could not be read: {exc}")


@ToolRegistry.register("myst_restart")
class MystRestartTool(_MystTool):
    """Restart the node's container, wait until it runs, and report its state."""

    tool_id = "myst_restart"
    group = "This computer/Mysterium"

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
                " it with no arguments, only after `myst_status` shows the node stopped or a service"
                " not Running. A restart never raises a low quality score: it costs uptime."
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


def main(argv: list[str]) -> int:
    if argv != ["--json"]:
        print("usage: myst.py --json", file=sys.stderr)
        return 2
    try:
        print(json.dumps(figures(_real_run)))
    except (OSError, subprocess.SubprocessError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
