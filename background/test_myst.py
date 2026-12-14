"""The Mysterium tools, against a fake `docker` runner: no test calls the real one."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from background import myst

ADDR = "0x" + "ab12" * 10
LOG = "\n".join([
    '\x1b[32mINF\x1b[0m Published topic="Service status" event={ID:aaa Type:wireguard Status:Running}',
    'Published topic="Service status" event={ID:bbb Type:wireguard Status:NotRunning}',
    'Published topic="Service status" event={ID:ccc Type:data_transfer Status:Running}',
    f"ERR payout failed for {ADDR}",
    "WRN slow peer",
    "Found cached outbound IP 10.0.0.1",
])


def _done(code: int = 0, out: str = "", err: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, out, err)


def _info(running: bool = True) -> str:
    return json.dumps([{
        "State": {"Running": running, "Status": "running" if running else "exited", "StartedAt": "2026-11-26T08:00:00Z"},
        "RestartCount": 2, "Config": {"Image": "mysteriumnetwork/myst:latest"},
    }])


class Docker:
    def __init__(self, *, running=True, exists=True, log=LOG, restart_code=0, up_after=0, kernel="", kernel_code=0):
        self.running, self.exists, self.log, self.restart_code = running, exists, log, restart_code
        self.up_after, self.calls, self.inspects = up_after, [], 0
        self.kernel, self.kernel_code = kernel, kernel_code

    def __call__(self, cmd, timeout):
        self.calls.append(cmd)
        assert isinstance(cmd, list)
        if cmd[1] == "inspect":
            self.inspects += 1
            if not self.exists:
                return _done(1, "", "No such object")
            return _done(0, _info(self.running and self.inspects > self.up_after))
        if cmd[1] == "logs":
            return _done(0, self.log)
        if cmd[0] == "journalctl":
            return _done(self.kernel_code, self.kernel)
        if cmd[1] == "exec":
            return _done(0, "Mysterium Node\n  Version: 1.42.0\n")
        if cmd[1] == "restart":
            return _done(self.restart_code, "", "boom" if self.restart_code else "")
        raise AssertionError(cmd)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    myst._available_cache.clear()
    monkeypatch.delenv("PRONIS_MYST_CONTAINER", raising=False)
    monkeypatch.setattr(myst.shutil, "which", lambda name: "/usr/bin/docker")


def test_running_status_is_parsed_and_labelled() -> None:
    out = myst.MystStatusTool(run=Docker()).execute().content
    assert "Running: yes" in out and "Restart count: 2" in out
    assert "Started at: 2026-11-26T08:00:00Z" in out and "Image: mysteriumnetwork/myst:latest" in out
    # The latest line per service wins: wireguard went NotRunning after Running.
    assert "wireguard: NotRunning" in out and "data_transfer: Running" in out
    assert "Errors (ERR) in the last 30m: 1" in out and "Warnings (WRN) in the last 30m: 1" in out
    assert "Found cached outbound IP in the log: yes" in out
    assert "\x1b" not in out


BLOCKED = ("Dec 14 07:50:03 box kernel: [UFW BLOCK] IN=myst1 OUT=enx0 MAC= SRC=10.182.1.2 DST=203.0.113.5"
           " LEN=60 PROTO=TCP SPT=47488 DPT=443 SYN URGP=0")
OTHER = "Dec 14 07:50:04 box kernel: [UFW BLOCK] IN=enx0 OUT= MAC=aa SRC=192.168.1.9 DST=192.168.1.6 PROTO=UDP"


def test_version_and_firewall_refusals_are_reported() -> None:
    out = myst.MystStatusTool(run=Docker(kernel="\n".join([BLOCKED, OTHER, BLOCKED]))).execute().content
    assert "Node version: 1.42.0" in out
    # Only the node's own forwarded traffic counts, not the LAN's blocks.
    assert "refused by this computer's firewall in the last 30m: 2 logged" in out
    assert "never to the home network" in out


def test_firewall_quiet_or_unreadable_is_said_outright() -> None:
    assert "firewall in the last 30m: none." in myst.MystStatusTool(run=Docker(kernel=OTHER)).execute().content
    assert "firewall: not checked" in myst.MystStatusTool(run=Docker(kernel_code=1)).execute().content


def test_addresses_are_redacted() -> None:
    out = myst.MystStatusTool(run=Docker()).execute().content
    assert ADDR not in out and "payout failed for 0x…" in out


def test_clean_log_states_every_negative() -> None:
    out = myst.MystStatusTool(run=Docker(log="INF hello")).execute().content
    assert "No errors in the last 30m." in out and "Errors (ERR) in the last 30m: none" in out
    assert "no service status line" in out and "cached outbound IP in the log: no" in out


def test_stopped_and_missing_container() -> None:
    assert "Running: no" in myst.MystStatusTool(run=Docker(running=False)).execute().content
    assert "not found" in myst.MystStatusTool(run=Docker(exists=False)).execute().content


def test_container_name_is_read_per_call(monkeypatch) -> None:
    docker = Docker()
    monkeypatch.setenv("PRONIS_MYST_CONTAINER", "other")
    myst.MystStatusTool(run=docker).execute()
    assert docker.calls[0] == ["docker", "inspect", "other"]


def test_available_needs_docker_and_the_container(monkeypatch) -> None:
    assert myst.MystStatusTool(run=Docker()).available() is True
    myst._available_cache.clear()
    assert myst.MystStatusTool(run=Docker(exists=False)).available() is False
    myst._available_cache.clear()
    monkeypatch.setattr(myst.shutil, "which", lambda name: None)
    docker = Docker()
    assert myst.MystRestartTool(run=docker).available() is False
    assert docker.calls == []


def test_available_is_cached() -> None:
    docker = Docker()
    tool = myst.MystStatusTool(run=docker)
    tool.available(); tool.available()
    assert docker.inspects == 1


def test_restart_waits_until_running() -> None:
    docker = Docker(up_after=3)
    tool = myst.MystRestartTool(run=docker, wait_s=10, sleep=lambda s: None)
    result = tool.execute()
    assert result.success and result.content.startswith("Restarted.") and "Running: yes" in result.content
    assert ["docker", "restart", "-t", "20", "myst"] in docker.calls


def test_restart_times_out_and_failure_is_reported() -> None:
    result = myst.MystRestartTool(run=Docker(running=False), wait_s=0, sleep=lambda s: None).execute()
    assert not result.success and "not running after 0 seconds" in result.content
    failed = myst.MystRestartTool(run=Docker(restart_code=1)).execute()
    assert not failed.success and "boom" in failed.content


def test_only_the_restart_asks_the_owner() -> None:
    assert myst.MystRestartTool().spec.requires_confirmation is True
    assert myst.MystStatusTool().spec.requires_confirmation is False


def test_service_status_comes_from_the_start_up_window_when_the_last_30m_has_none() -> None:
    # Real format (myst 1.39.9): a ProviderID field sits before Type, published at start only.
    boot = (f'DBG Published topic="Service status" event={{ID:42088dfc ProviderID:{ADDR} '
            'Type:wireguard Status:Running}')

    class Quiet(Docker):
        def __call__(self, cmd, timeout):
            if cmd[1] == "logs":
                self.calls.append(cmd)
                return _done(0, boot if "--until" in cmd else "INF all quiet")
            return super().__call__(cmd, timeout)

    docker = Quiet()
    out = myst.MystStatusTool(run=docker).execute().content
    assert "wireguard: Running" in out and ADDR not in out
    (window,) = [c for c in docker.calls if "--until" in c]
    since = window[window.index("--since") + 1]
    assert since == "1795680000"  # 2026-11-26T08:00:00Z
    assert int(window[window.index("--until") + 1]) - int(since) == myst.STARTUP_S


def _stamp(hms: str, text: str) -> str:
    return f"2026-12-11T{hms}.100000000Z {text}"


def _ping(hms: str, session: str) -> str:
    return _stamp(hms, f"DBG Received p2p keepalive ping with SessionID={session}-4b9e-48af from {ADDR}")


SESSIONS = [_ping(f"07:{m:02d}:{s:02d}", who) for m in range(34, 64 - 4) for s in (0, 30)
            for who in ("8f78d0c0", "5310b8de")]


class Logs(Docker):
    """Answers `docker logs --timestamps` with `lines`, anything else as `Docker` does."""

    def __init__(self, lines):
        super().__init__()
        self.lines = lines

    def __call__(self, cmd, timeout):
        if "--timestamps" in cmd:
            self.calls.append(cmd)
            return _done(0, "", "\n".join(self.lines))
        return super().__call__(cmd, timeout)


@pytest.fixture
def brussels(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Brussels")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_a_time_gets_what_the_log_says_around_it(brussels) -> None:
    # 2026-12-11: "why was the node interrupted at 8:49" had no answer: the tool only knew now.
    lines = sorted([*SESSIONS, _stamp("07:36:18", "WRN NATS: disconnected error=EOF"),
                    _stamp("07:36:21", "WRN NATS: reconnected")])
    docker = Logs(lines)
    out = myst.MystStatusTool(run=docker).execute(at="2026-12-11 08:49").content
    assert "08:34 to 09:04" in out
    assert "Interruption on this computer: none seen" in out
    assert "Client sessions seen: 2" in out and "8f78d0c0" in out
    assert "lost at 08:36:18, back at 08:36:21" in out
    assert ADDR not in out
    call = next(c for c in docker.calls if "--timestamps" in c and "--until" in c)
    assert call[call.index("--since") + 1] == "1796974440"  # 08:34 in Brussels


def test_a_silence_in_the_log_is_an_interruption(brussels) -> None:
    lines = [x for x in SESSIONS if not "2026-12-11T07:45" <= x[:16] <= "2026-12-11T07:50"]
    out = myst.MystStatusTool(run=Logs(lines)).execute(at="2026-12-11 08:49").content
    assert "Interruption on this computer: yes" in out and "08:44:30 to 08:51:00" in out


def test_no_log_for_that_time_is_unknown_never_fine(brussels) -> None:
    out = myst.MystStatusTool(run=Logs([])).execute(at="2026-12-11 08:49").content
    # The fake node started on 2026-11-26: up ever since, so it was not stopped then.
    assert "not restarted, the node has been up since 2026-11-26 09:00" in out and "unknown" in out
    assert "none seen" not in out
    early = myst.MystStatusTool(run=Logs([])).execute(at="2026-11-20 08:49").content
    assert "Interruption on this computer: unknown" in early


def test_a_log_docker_dropped_says_nothing_was_checked(brussels) -> None:
    # 2026-12-11: asked at 14:00 about 8:49, the log began at 12:01, and "holds no line for that
    # time" was retold as "no freeze detected".
    out = myst.MystStatusTool(run=Logs([])).execute(at="2026-12-11 08:49").content
    assert "Interruption on this computer: unknown" in out
    assert "no longer kept" in out and "were not checked" in out


def test_a_log_that_starts_inside_the_window_says_what_it_misses(brussels) -> None:
    late = [x for x in SESSIONS if x[11:16] >= "07:45"]
    out = myst.MystStatusTool(run=Logs(late)).execute(at="2026-12-11 08:49").content
    assert "Before 08:45:00: unknown" in out


def test_a_start_no_longer_in_the_log_is_not_a_node_without_services() -> None:
    out = myst.MystStatusTool(run=Docker(log="")).execute().content
    assert "no longer kept" in out and "no service status line" not in out


def test_a_bad_time_is_refused_with_the_form_to_use() -> None:
    result = myst.MystStatusTool(run=Docker()).execute(at="this morning")
    assert not result.success and "HH:MM" in result.content


def test_the_clients_connected_now_are_counted() -> None:
    out = myst.MystStatusTool(run=Logs(SESSIONS)).execute().content
    assert "Client sessions connected now: 2" in out
    assert "Client sessions connected now: none" in myst.MystStatusTool(run=Logs([])).execute().content


def test_the_last_half_hour_is_read_whole() -> None:
    # The node writes over 100 lines a minute: a 400-line tail was its last 3 minutes.
    docker = Docker()
    myst.MystStatusTool(run=docker).execute()
    assert not any("--tail" in c for c in docker.calls)
