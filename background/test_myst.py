"""The Mysterium tools, against a fake `docker` runner: no test calls the real one."""

from __future__ import annotations

import json
import subprocess
import sys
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
    def __init__(self, *, running=True, exists=True, log=LOG, restart_code=0, up_after=0):
        self.running, self.exists, self.log, self.restart_code = running, exists, log, restart_code
        self.up_after, self.calls, self.inspects = up_after, [], 0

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
        if cmd[1] == "restart":
            return _done(self.restart_code, "", "boom" if self.restart_code else "")
        raise AssertionError(cmd)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    myst._available_cache.clear()
    monkeypatch.delenv("HAI_MYST_CONTAINER", raising=False)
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
    monkeypatch.setenv("HAI_MYST_CONTAINER", "other")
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
