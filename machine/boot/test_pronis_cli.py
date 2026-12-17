"""Tests drive fakes in-process (RULES.md: a sandboxed child can't reach a
server started outside it) — no real systemctl, no real socket.
"""

from __future__ import annotations

import types
import urllib.error
from pathlib import Path


import pronis_cli


def _fake_run(returncode_stdout: dict[str, str]):
    class _Result:
        def __init__(self, stdout: str) -> None:
            self.stdout = stdout

    def run(cmd, **kwargs):
        unit = cmd[-1]
        return _Result(returncode_stdout.get(unit, "inactive"))

    return run


def _fake_urlopen(outcome):
    """*outcome* is "ok", "http_error", or "unreachable"."""

    def urlopen(url, timeout=None):
        if outcome == "ok":
            class _Ctx:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

            return _Ctx()
        if outcome == "http_error":
            raise urllib.error.HTTPError(url, 401, "unauthorized", {}, None)
        raise ConnectionRefusedError("no one home")

    return urlopen


def test_systemctl_state_reads_stdout():
    run = _fake_run({"pronis-gateway.service": "active"})
    assert pronis_cli.systemctl_state("pronis-gateway.service", run=run) == "active"


def test_systemctl_state_never_loaded_unit_reports_inactive():
    run = _fake_run({})
    assert pronis_cli.systemctl_state("pronis-gateway.service", run=run) == "inactive"


def test_systemctl_state_empty_stdout_falls_back_to_unknown():
    run = lambda cmd, **kwargs: type("R", (), {"stdout": ""})()  # noqa: E731
    assert pronis_cli.systemctl_state("pronis-gateway.service", run=run) == "unknown"


def test_probe_health_ok():
    assert pronis_cli.probe_health("http://x/health", urlopen=_fake_urlopen("ok")) == "ok"


def test_probe_health_http_error_still_counts_as_ok():
    # a 401 proves the process answered — that's all a status probe needs.
    assert pronis_cli.probe_health("http://x/healthz", urlopen=_fake_urlopen("http_error")) == "ok"


def test_probe_health_unreachable():
    assert (
        pronis_cli.probe_health("http://x/health", urlopen=_fake_urlopen("unreachable"))
        == "unreachable"
    )


def test_check_service_healthy():
    svc = pronis_cli.ServiceCheck("gateway", "pronis-gateway.service", "http://127.0.0.1:8000/health")
    run = _fake_run({"pronis-gateway.service": "active"})
    row = pronis_cli.check_service(svc, run=run, urlopen=_fake_urlopen("ok"))
    assert row == {"name": "gateway", "state": "active", "detail": "ok", "ok": True}


def test_check_service_process_up_but_wedged():
    # active per systemd, but the health probe can't reach it — still degraded.
    svc = pronis_cli.ServiceCheck("gateway", "pronis-gateway.service", "http://127.0.0.1:8000/health")
    run = _fake_run({"pronis-gateway.service": "active"})
    row = pronis_cli.check_service(svc, run=run, urlopen=_fake_urlopen("unreachable"))
    assert row["ok"] is False
    assert row["detail"] == "unreachable"


def test_check_service_failed_unit():
    svc = pronis_cli.ServiceCheck("gateway", "pronis-gateway.service", "http://127.0.0.1:8000/health")
    run = _fake_run({"pronis-gateway.service": "failed"})
    row = pronis_cli.check_service(svc, run=run, urlopen=_fake_urlopen("ok"))
    assert row["ok"] is False
    assert row["state"] == "failed"


def test_check_service_without_health_url_only_checks_state():
    svc = pronis_cli.ServiceCheck("senses: watchdog", "pronis-senses-watchdog.service")
    run = _fake_run({"pronis-senses-watchdog.service": "active"})
    row = pronis_cli.check_service(svc, run=run, urlopen=_fake_urlopen("unreachable"))
    assert row == {"name": "senses: watchdog", "state": "active", "detail": "-", "ok": True}


def test_check_service_no_unit_is_visible_not_silent():
    svc = pronis_cli.ServiceCheck("voice", None, gap="no daemon exists")
    row = pronis_cli.check_service(svc)
    assert row["state"] == "n/a"
    assert row["detail"] == "no daemon exists"
    assert row["ok"] is False


def test_render_flags_ok_and_degraded_rows():
    rows = [
        {"name": "gateway", "state": "active", "detail": "ok", "ok": True},
        {"name": "context proxy", "state": "failed", "detail": "unreachable", "ok": False},
        {"name": "voice", "state": "n/a", "detail": "no daemon exists", "ok": False},
    ]
    out = pronis_cli.render(rows)
    lines = out.splitlines()
    assert lines[0].startswith("OK ")
    assert lines[1].startswith("!! ")
    # a gap is shown with its own flag, distinct from a real failure.
    assert lines[2].startswith("-- ")


def test_main_exits_zero_when_all_services_healthy(monkeypatch):
    def fake_collect(**kwargs):
        return [
            {"name": "gateway", "state": "active", "detail": "ok", "ok": True},
            {"name": "voice", "state": "n/a", "detail": "no daemon exists", "ok": False},
        ]

    monkeypatch.setattr(pronis_cli, "collect", fake_collect)
    monkeypatch.setattr(pronis_cli, "scientist_suggestion", lambda: None)
    assert pronis_cli.main([]) == 0


def test_main_exits_nonzero_when_a_real_service_is_down(monkeypatch):
    def fake_collect(**kwargs):
        return [
            {"name": "gateway", "state": "failed", "detail": "unreachable", "ok": False},
        ]

    monkeypatch.setattr(pronis_cli, "collect", fake_collect)
    monkeypatch.setattr(pronis_cli, "scientist_suggestion", lambda: None)
    assert pronis_cli.main([]) == 1


def test_scientist_suggestion_shown_once_then_writes_marker(tmp_path):
    marker = tmp_path / "pronis" / "scientist-suggested"
    assert not marker.exists()

    first = pronis_cli.scientist_suggestion(marker=marker)
    assert first is not None
    assert "pronis-scientist" in first
    assert marker.exists()


def test_scientist_suggestion_silent_once_marker_exists(tmp_path):
    marker = tmp_path / "pronis" / "scientist-suggested"
    marker.parent.mkdir(parents=True)
    marker.write_text("suggested\n")

    assert pronis_cli.scientist_suggestion(marker=marker) is None


def test_main_prints_suggestion_when_scientist_suggestion_has_one(monkeypatch, capsys):
    monkeypatch.setattr(
        pronis_cli,
        "collect",
        lambda **kwargs: [{"name": "gateway", "state": "active", "detail": "ok", "ok": True}],
    )
    monkeypatch.setattr(pronis_cli, "scientist_suggestion", lambda: "pronis: run `pronis-scientist`")
    pronis_cli.main([])
    assert "pronis-scientist" in capsys.readouterr().out


def test_main_stays_quiet_when_scientist_suggestion_returns_none(monkeypatch, capsys):
    monkeypatch.setattr(
        pronis_cli,
        "collect",
        lambda **kwargs: [{"name": "gateway", "state": "active", "detail": "ok", "ok": True}],
    )
    monkeypatch.setattr(pronis_cli, "scientist_suggestion", lambda: None)
    pronis_cli.main([])
    assert "pronis-scientist" not in capsys.readouterr().out


def test_every_registered_unit_check_covers_all_real_services():
    # Every service the task named appears somewhere — real unit or documented gap.
    names = {svc.name for svc in pronis_cli.SERVICES}
    assert names == {
        "llama-server",
        "llama-embed",
        "context proxy",
        "gateway",
        "surface gateway",
        "senses daemon",
        "cockpit page",
        "window",
        "senses: machine",
        "activitywatch sync",
        "scheduler",
        "mcp servers",
    }


# ---------------------------------------------------------------------------
# start


def _fake_run_start(*, remote_ok: bool, systemctl_returncode: int = 0, systemctl_stderr: str = "", remotes: str = "origin\n"):
    """Records every command pronis_cli hands to `run`, so a test can assert what
    ran (and what did not) without a real git or systemctl on the machine."""
    calls: list[list[str]] = []

    class _Result:
        def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] == "git":
            return _Result(0 if remote_ok else 1, stdout=remotes if remote_ok else "", stderr="" if remote_ok else "fatal: not a git repository\n")
        return _Result(systemctl_returncode, stdout="", stderr=systemctl_stderr)

    return run, calls


def test_has_sync_remote_true_when_git_succeeds():
    run, _ = _fake_run_start(remote_ok=True)
    assert pronis_cli.has_sync_remote(Path("/fake/root"), run=run) is True


def test_has_sync_remote_false_when_git_fails():
    run, _ = _fake_run_start(remote_ok=False)
    assert pronis_cli.has_sync_remote(Path("/fake/root"), run=run) is False


def test_start_commands_with_remote_names_both_units():
    run, _ = _fake_run_start(remote_ok=True)
    assert pronis_cli.start_commands(Path("/fake/root"), run=run) == [
        ["systemctl", "--user", "enable", "--now", "pronis.target"],
        ["systemctl", "--user", "enable", "--now", "pronis-git-sync.timer"],
    ]


def test_start_commands_without_remote_names_only_target():
    run, _ = _fake_run_start(remote_ok=False)
    assert pronis_cli.start_commands(Path("/fake/root"), run=run) == [
        ["systemctl", "--user", "enable", "--now", "pronis.target"],
    ]


def test_start_dry_run_executes_nothing(capsys):
    run, calls = _fake_run_start(remote_ok=True)
    code = pronis_cli.cmd_start(dry_run=True, root=Path("/fake/root"), run=run)
    assert code == 0
    out = capsys.readouterr().out
    assert "would:" in out
    assert "pronis.target" in out
    assert "pronis-git-sync.timer" in out
    # only the read-only remote query ran — no systemctl call was executed.
    assert all(c[0] == "git" for c in calls)


def test_start_with_sync_remote_enables_both_units(monkeypatch):
    run, calls = _fake_run_start(remote_ok=True)
    monkeypatch.setattr(pronis_cli, "wait_healthy", lambda **kwargs: (True, []))
    code = pronis_cli.cmd_start(dry_run=False, root=Path("/fake/root"), run=run)
    assert code == 0
    systemctl_calls = [c for c in calls if c[0] == "systemctl"]
    assert systemctl_calls == [
        ["systemctl", "--user", "enable", "--now", "pronis.target"],
        ["systemctl", "--user", "enable", "--now", "pronis-git-sync.timer"],
    ]


def test_start_without_sync_remote_enables_only_target(monkeypatch):
    run, calls = _fake_run_start(remote_ok=False)
    monkeypatch.setattr(pronis_cli, "wait_healthy", lambda **kwargs: (True, []))
    code = pronis_cli.cmd_start(dry_run=False, root=Path("/fake/root"), run=run)
    assert code == 0
    systemctl_calls = [c for c in calls if c[0] == "systemctl"]
    assert systemctl_calls == [["systemctl", "--user", "enable", "--now", "pronis.target"]]


def test_start_failing_systemctl_exits_nonzero_and_prints_stderr(capsys):
    run, _ = _fake_run_start(
        remote_ok=False,
        systemctl_returncode=5,
        systemctl_stderr="Failed to enable unit: Unit pronis.target not found.\n",
    )
    code = pronis_cli.cmd_start(dry_run=False, root=Path("/fake/root"), run=run)
    assert code == 5
    assert "Unit pronis.target not found" in capsys.readouterr().err


def test_start_prints_status_table_after_starting(monkeypatch, capsys):
    run, _ = _fake_run_start(remote_ok=False)
    rows = [{"name": "gateway", "state": "active", "detail": "ok", "ok": True}]
    monkeypatch.setattr(pronis_cli, "wait_healthy", lambda **kwargs: (True, rows))
    code = pronis_cli.cmd_start(dry_run=False, root=Path("/fake/root"), run=run)
    assert code == 0
    assert "gateway" in capsys.readouterr().out


def test_start_reports_degraded_service_after_waiting(monkeypatch, capsys):
    run, _ = _fake_run_start(remote_ok=False)
    rows = [{"name": "gateway", "state": "failed", "detail": "unreachable", "ok": False}]
    monkeypatch.setattr(pronis_cli, "wait_healthy", lambda **kwargs: (False, rows))
    code = pronis_cli.cmd_start(dry_run=False, root=Path("/fake/root"), run=run)
    assert code == 1
    out = capsys.readouterr().out
    assert "gateway" in out
    assert "gave up waiting" in out


def test_wait_healthy_returns_true_once_all_rows_are_ok(monkeypatch):
    calls = {"n": 0}

    def fake_collect(**kwargs):
        calls["n"] += 1
        ok = calls["n"] >= 2
        return [{"name": "gateway", "state": "active", "detail": "ok" if ok else "unreachable", "ok": ok}]

    monkeypatch.setattr(pronis_cli, "collect", fake_collect)
    sleeps: list[float] = []
    ok, rows = pronis_cli.wait_healthy(sleep=sleeps.append, attempts=5, interval=0.01)
    assert ok is True
    assert calls["n"] == 2
    assert sleeps == [0.01]
    assert rows[0]["ok"] is True


def test_wait_healthy_gives_up_after_bounded_attempts(monkeypatch):
    monkeypatch.setattr(
        pronis_cli,
        "collect",
        lambda **kwargs: [{"name": "gateway", "state": "failed", "detail": "unreachable", "ok": False}],
    )
    sleeps: list[float] = []
    ok, rows = pronis_cli.wait_healthy(sleep=sleeps.append, attempts=3, interval=0.01)
    assert ok is False
    assert len(sleeps) == 2  # bounded: attempts - 1, never an unbounded poll
    assert rows[0]["ok"] is False


def test_wait_healthy_does_not_wait_on_the_activity_sync(monkeypatch):
    """a friend's `up` waited out every attempt on pronis-aw-sync, which sits in
    "activating" (Restart=on-failure, 60 s) while ActivityWatch is down, and
    ended in "gave up waiting" with everything else already up."""
    rows = [
        {"name": "gateway", "state": "active", "detail": "ok", "ok": True},
        {"name": "activitywatch sync", "state": "activating", "detail": "-", "ok": False},
    ]
    monkeypatch.setattr(pronis_cli, "collect", lambda **kwargs: rows)
    sleeps: list[float] = []
    ok, _ = pronis_cli.wait_healthy(sleep=sleeps.append, attempts=5, interval=0.01)
    assert ok is True
    assert sleeps == []
    assert pronis_cli.degraded(rows)  # still reported, never hidden


def test_wait_healthy_still_waits_on_the_window(monkeypatch):
    rows = [{"name": "window", "state": "activating", "detail": "-", "ok": False}]
    monkeypatch.setattr(pronis_cli, "collect", lambda **kwargs: rows)
    ok, _ = pronis_cli.wait_healthy(sleep=lambda s: None, attempts=3, interval=0.01)
    assert ok is False


def test_main_routes_start_and_passes_dry_run(monkeypatch):
    seen = {}

    def fake_cmd_start(*, dry_run):
        seen["dry_run"] = dry_run
        return 0

    monkeypatch.setattr(pronis_cli, "cmd_start", fake_cmd_start)
    assert pronis_cli.main(["start", "--dry-run"]) == 0
    assert seen["dry_run"] is True


# ---------------------------------------------------------------------------
# live_terminal_sessions — what `stop` reports before closing the terminals


def _fake_run_tmux(stdout: str = "", returncode: int = 0, socket: str = "cockpit"):
    """A tmux whose server runs on `socket` only; every other socket has none."""
    class _Result:
        def __init__(self, stdout: str, returncode: int) -> None:
            self.stdout = stdout
            self.returncode = returncode

    def run(cmd, **kwargs):
        assert cmd[0] == "tmux", f"unexpected command: {cmd}"
        return _Result(stdout, returncode) if cmd[2] == socket else _Result("", 1)

    return run


def test_live_terminal_sessions_counts_what_tmux_lists():
    run = _fake_run_tmux("claude-1: 1 windows\nclaude-2: 1 windows\n")
    assert pronis_cli.live_terminal_sessions(run=run) == 2


def test_live_terminal_sessions_counts_the_server_an_older_surface_started():
    """Before setup's switch (plan F5) the cockpit's tmux still runs on socket `hai`."""
    run = _fake_run_tmux("hai-claude-1: 1 windows\nhai-claude-2: 1 windows\n", socket="hai")
    assert pronis_cli.live_terminal_sessions(run=run) == 2


def test_live_terminal_sessions_is_zero_with_no_server():
    # `tmux list-sessions` against a dead socket exits non-zero; that is "none
    # open", never an error worth failing a stop over.
    assert pronis_cli.live_terminal_sessions(run=_fake_run_tmux("", returncode=1)) == 0


def test_live_terminal_sessions_ignores_blank_lines():
    assert pronis_cli.live_terminal_sessions(run=_fake_run_tmux("hai-claude-1: 1 windows\n\n")) == 1


# ---------------------------------------------------------------------------
# STOP_ORDER — must actually be the reverse of what the units' After= says


def test_stop_order_is_reverse_of_the_units_after_chain():
    order = list(pronis_cli.STOP_ORDER)

    def stops_before(a, b):
        return order.index(a) < order.index(b)

    # pronis-cockpit After=pronis-surface, pronis-window After=pronis-cockpit
    assert stops_before("pronis-window.service", "pronis-cockpit.service")
    assert stops_before("pronis-cockpit.service", "pronis-surface.service")
    # pronis-surface After=pronis-gateway
    assert stops_before("pronis-surface.service", "pronis-gateway.service")
    # pronis-gateway After=pronis-llama-server, pronis-context
    assert stops_before("pronis-gateway.service", "pronis-context.service")
    assert stops_before("pronis-gateway.service", "pronis-llama-server.service")
    # pronis-context After=pronis-llama-server
    assert stops_before("pronis-context.service", "pronis-llama-server.service")
    # the senses adapters After=pronis-senses (three of them are the senses-sources addon's units, a no-op when not linked)
    for adapter in (
        "pronis-senses-activitywatch.service",
        "pronis-senses-watchdog.service",
        "pronis-senses-machine.service",
        "pronis-senses-dbus-notify.service",
    ):
        assert stops_before(adapter, "pronis-senses.service")


def test_every_activation_socket_is_stopped_and_never_probed():
    """A socket left listening after `down`, or a status row that connects to
    one, starts its backend again: `down`'s own status table did exactly that
    to the embedder (2026-10-07, 58 ms after the stop)."""
    units = Path(__file__).parent / "units"
    sockets = sorted(units.glob("pronis*.socket"))
    assert sockets, "no socket units found to check"
    for socket in sockets:
        assert socket.name in pronis_cli.STOP_ORDER, f"{socket.name} stays listening after down"
        for line in socket.read_text().splitlines():
            if line.startswith("ListenStream="):
                port = line.rsplit(":", 1)[-1]
                probed = [s.name for s in pronis_cli.SERVICES if f":{port}/" in (s.health_url or "")]
                assert not probed, f"{probed} would start {socket.name}'s backend"


#: PartOf=pronis.target units `down` is allowed to leave running; none today,
#: and a name added here needs the reason beside it.
LEFT_RUNNING: frozenset[str] = frozenset()


def test_every_unit_partof_the_target_is_stopped_or_explicitly_left():
    """`down` stops all of pronis.target (owner, 2026-10-24). A unit that is
    PartOf it but missing from STOP_ORDER keeps running after `down`."""
    units = Path(__file__).parent / "units"
    partof = sorted(
        u.name for u in units.glob("pronis*")
        if u.is_file() and "PartOf=pronis.target" in u.read_text().splitlines()
    )
    assert len(partof) >= 15, f"unit scan found only {partof}"
    stopped = set(pronis_cli.STOP_ORDER)
    # a template unit is stopped by its glob: pronis-bridge@.service -> pronis-bridge@*.service
    missing = [
        u for u in partof
        if u not in stopped and u.replace("@.", "@*.") not in stopped and u not in LEFT_RUNNING
    ]
    assert not missing, f"stay running after down: {missing}"
    assert "pronis-git-sync.timer" not in partof  # deliberately outside the target


def test_star_import_resolves_every_name_in___all__():
    ns: dict = {}
    exec("from pronis_cli import *", ns)
    assert "STOP_ORDER" in ns
    assert "surface_tmux_at_risk" not in pronis_cli.__all__


# ---------------------------------------------------------------------------
# stop_commands


def test_down_leaves_unadopted_observer_names_to_the_owner(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for phase in ("legacy", "waiting", "blocked"):
        monkeypatch.setattr(pronis_cli.observe_timer, "phase", lambda p=phase: p)
        units = [c[-1] for c in pronis_cli.stop_commands() if c[0] == "systemctl"]
        assert "pronis-observe.timer" not in units and "pronis-observe.service" not in units
        assert "pronis-scheduler.timer" in units and units[-1] == "pronis.target"


def test_stop_commands_is_every_unit_in_reverse_order(monkeypatch):
    monkeypatch.setattr(pronis_cli.observe_timer, "phase", lambda: "trial")
    commands = pronis_cli.stop_commands()
    units = [c[-1] for c in commands if c[0] == "systemctl"]
    assert units, "stop issues no systemctl calls at all"
    assert units == [*pronis_cli.STOP_ORDER, "pronis.target"]


def test_stop_commands_stops_the_target_after_every_ordered_unit():
    """A box's own unit, made PartOf the target by a drop-in (pod-meetings on the
    owner's box), is in no STOP_ORDER: only stopping the target itself reaches it, and
    only once the ordered units are already down, so their order still holds."""
    commands = pronis_cli.stop_commands()
    target = commands.index(["systemctl", "--user", "stop", "pronis.target"])
    last_ordered = commands.index(["systemctl", "--user", "stop", pronis_cli.STOP_ORDER[-1]])
    assert last_ordered < target < len(commands) - 2


def test_stop_commands_takes_the_surface_down_with_the_rest():
    """The terminals are part of the composition (owner, 2026-09-22): `down`
    is not allowed to quietly leave pronis-surface running to spare them."""
    units = [c[-1] for c in pronis_cli.stop_commands() if c[0] == "systemctl"]
    assert "pronis-surface.service" in units


def test_stop_commands_leaves_the_git_sync_timer_running():
    """`down` takes the interface down, not the checkouts' link to the git server:
    pronis-git-sync.timer is deliberately not PartOf=pronis.target, and a box with
    the composition stopped is the one furthest behind (owner, 2026-09-22)."""
    for cmd in pronis_cli.stop_commands():
        assert "pronis-git-sync.timer" not in cmd
        assert "pronis-git-sync.service" not in cmd


def test_stop_commands_kills_the_tmux_server_last():
    """After pronis-surface is already stopped — it rewrites sessions-<hostname>.json as
    sessions come and go, so a server killed while it is still watching is
    recorded as empty and there is nothing left for `up` to restore."""
    commands = pronis_cli.stop_commands()
    # Either socket's server, the plain one and the one an older surface started (plan F5).
    assert commands[-2:] == [["tmux", "-L", "cockpit", "kill-server"], ["tmux", "-L", "hai", "kill-server"]]
    surface = commands.index(["systemctl", "--user", "stop", "pronis-surface.service"])
    assert surface < len(commands) - 2


# ---------------------------------------------------------------------------
# cmd_stop


def _fake_run_stop(
    *, systemctl_returncode: int = 0, systemctl_stderr: str = "", still_active: set[str] | None = None
):
    """Records every systemctl call; `is-active` answers from *still_active*
    so a test can simulate a stop that didn't actually take."""
    still_active = still_active or set()
    calls: list[list[str]] = []

    class _Result:
        def __init__(self, stdout: str = "", returncode: int = 0, stderr: str = "") -> None:
            self.stdout = stdout
            self.returncode = returncode
            self.stderr = stderr

    def run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] == "systemctl" and len(cmd) > 2 and cmd[2] == "is-active":
            unit = cmd[-1]
            return _Result(stdout="active\n" if unit in still_active else "inactive\n")
        if cmd[0] == "systemctl" and len(cmd) > 2 and cmd[2] == "stop":
            return _Result(returncode=systemctl_returncode, stderr=systemctl_stderr)
        return _Result()

    return run, calls


def test_stop_dry_run_executes_nothing(monkeypatch, capsys):
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 0)
    run, calls = _fake_run_stop()
    code = pronis_cli.cmd_stop(dry_run=True, run=run)
    assert code == 0
    assert "would:" in capsys.readouterr().out
    assert [c for c in calls if c[:3] == ["systemctl", "--user", "stop"]] == []


def test_stop_stops_units_in_reverse_order(monkeypatch):
    monkeypatch.setattr(pronis_cli.observe_timer, "phase", lambda: "verified")
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 0)
    monkeypatch.setattr(pronis_cli, "collect", lambda **kwargs: [])
    run, calls = _fake_run_stop()
    code = pronis_cli.cmd_stop(dry_run=False, run=run)
    assert code == 0
    stop_calls = [c[-1] for c in calls if c[:3] == ["systemctl", "--user", "stop"]]
    assert stop_calls == [*pronis_cli.STOP_ORDER, "pronis.target"]


def test_stop_failing_systemctl_exits_nonzero_and_prints_stderr(monkeypatch, capsys):
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 0)
    run, _ = _fake_run_stop(systemctl_returncode=5, systemctl_stderr="Failed to stop unit.\n")
    code = pronis_cli.cmd_stop(dry_run=False, run=run)
    assert code == 5
    assert "Failed to stop unit" in capsys.readouterr().err


def test_stop_prints_status_table_after_stopping(monkeypatch, capsys):
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 0)
    monkeypatch.setattr(
        pronis_cli,
        "collect",
        lambda **kwargs: [{"name": "gateway", "state": "inactive", "detail": "-", "ok": False}],
    )
    run, _ = _fake_run_stop()
    code = pronis_cli.cmd_stop(dry_run=False, run=run)
    assert code == 0
    assert "gateway" in capsys.readouterr().out


def test_stop_exits_nonzero_when_a_unit_is_still_active_after_stop(monkeypatch, capsys):
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 0)
    monkeypatch.setattr(pronis_cli, "collect", lambda **kwargs: [])
    run, _ = _fake_run_stop(still_active={"pronis-gateway.service"})
    code = pronis_cli.cmd_stop(dry_run=False, run=run)
    assert code == 1
    assert "pronis-gateway.service" in capsys.readouterr().out


def test_stop_closes_the_terminals_and_says_how_many(monkeypatch, capsys):
    """The inverse of what this check used to assert. Leaving pronis-surface up to
    spare the terminals was the agent's design; the owner's is that they go
    down with everything else (2026-09-22), announced rather than silent."""
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 6)
    monkeypatch.setattr(pronis_cli, "collect", lambda **kwargs: [])
    run, calls = _fake_run_stop()
    code = pronis_cli.cmd_stop(dry_run=False, run=run)
    assert code == 0
    stop_calls = [c[-1] for c in calls if c[:3] == ["systemctl", "--user", "stop"]]
    assert "pronis-surface.service" in stop_calls
    assert ["tmux", "-L", "cockpit", "kill-server"] in calls and ["tmux", "-L", "hai", "kill-server"] in calls
    assert "closing 6 cockpit terminal sessions" in capsys.readouterr().out


def test_stop_singular_wording_for_one_session(monkeypatch, capsys):
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 1)
    monkeypatch.setattr(pronis_cli, "collect", lambda **kwargs: [])
    run, _ = _fake_run_stop()
    pronis_cli.cmd_stop(dry_run=False, run=run)
    assert "closing 1 cockpit terminal session " in capsys.readouterr().out


def test_stop_treats_a_unit_that_was_never_installed_as_already_stopped(monkeypatch, capsys):
    """Measured on this box: pronis-llama-embed.service has no symlink, so every
    `pronis_cli down` exited non-zero on systemd's "Unit ... not loaded" — a unit
    that does not exist is already in the state stop is asking for."""
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 0)
    monkeypatch.setattr(pronis_cli, "collect", lambda **kwargs: [])
    run, _ = _fake_run_stop(
        systemctl_returncode=5,
        systemctl_stderr="Failed to stop pronis-llama-embed.service: Unit pronis-llama-embed.service not loaded.\n",
    )
    code = pronis_cli.cmd_stop(dry_run=False, run=run)
    assert code == 0
    # Still printed: benign never means hidden.
    assert "not loaded" in capsys.readouterr().err


def test_stop_treats_either_socket_with_no_server_as_already_stopped(monkeypatch, capsys):
    """After setup's switch (plan F5) only one socket has a server; tmux leaves the other's file,
    which a `kill-server` is refused on, and a missing one is no such file."""
    monkeypatch.setattr(pronis_cli, "live_terminal_sessions", lambda **kwargs: 0)
    monkeypatch.setattr(pronis_cli, "collect", lambda **kwargs: [])
    stopped, _ = _fake_run_stop()

    def run(cmd, **kwargs):
        if cmd[-1] == "kill-server":
            why = {"hai": "Connection refused", "cockpit": "No such file or directory"}[cmd[2]]
            return types.SimpleNamespace(stdout="", returncode=1,
                                         stderr=f"error connecting to /tmp/tmux-1000/{cmd[2]} ({why})\n")
        return stopped(cmd, **kwargs)

    assert pronis_cli.cmd_stop(dry_run=False, run=run) == 0


# ---------------------------------------------------------------------------
# cmd_restart — down then up, never a raw `systemctl restart pronis-surface`


def test_cmd_restart_stops_then_starts(monkeypatch):
    order = []
    monkeypatch.setattr(pronis_cli, "cmd_stop", lambda **kwargs: order.append("stop") or 0)
    monkeypatch.setattr(pronis_cli, "cmd_start", lambda **kwargs: order.append("start") or 0)
    assert pronis_cli.cmd_restart(dry_run=False) == 0
    assert order == ["stop", "start"]


def test_cmd_restart_final_exit_code_is_starts(monkeypatch):
    monkeypatch.setattr(pronis_cli, "cmd_stop", lambda **kwargs: 1)
    monkeypatch.setattr(pronis_cli, "cmd_start", lambda **kwargs: 0)
    assert pronis_cli.cmd_restart(dry_run=False) == 0


# ---------------------------------------------------------------------------
# main — stop/restart routing and the up/down aliases


def test_main_routes_stop_and_passes_dry_run(monkeypatch):
    seen = {}

    def fake_cmd_stop(*, dry_run):
        seen["dry_run"] = dry_run
        return 0

    monkeypatch.setattr(pronis_cli, "cmd_stop", fake_cmd_stop)
    assert pronis_cli.main(["stop", "--dry-run"]) == 0
    assert seen["dry_run"] is True


def test_main_routes_restart(monkeypatch):
    seen = {}

    def fake_cmd_restart(*, dry_run):
        seen["dry_run"] = dry_run
        return 0

    monkeypatch.setattr(pronis_cli, "cmd_restart", fake_cmd_restart)
    assert pronis_cli.main(["restart"]) == 0
    assert seen["dry_run"] is False


def test_main_up_alias_routes_to_start(monkeypatch):
    seen = {}

    def fake_cmd_start(*, dry_run):
        seen["hit"] = True
        return 0

    monkeypatch.setattr(pronis_cli, "cmd_start", fake_cmd_start)
    assert pronis_cli.main(["up"]) == 0
    assert seen.get("hit") is True


def test_main_down_alias_routes_to_stop(monkeypatch):
    seen = {}

    def fake_cmd_stop(*, dry_run):
        seen["hit"] = True
        return 0

    monkeypatch.setattr(pronis_cli, "cmd_stop", fake_cmd_stop)
    assert pronis_cli.main(["down"]) == 0
    assert seen.get("hit") is True


def test_trust_unlock_unsafe_writes_the_flag_and_lock_removes_it(tmp_path, monkeypatch, capsys):
    flag = tmp_path / "pronis" / "unsafe-unlocked"
    monkeypatch.setenv("PRONIS_UNSAFE_UNLOCK_FILE", str(flag))
    assert pronis_cli.main(["trust", "unlock-unsafe"]) == 0
    assert flag.exists()
    assert pronis_cli.main(["trust", "lock-unsafe"]) == 0
    assert not flag.exists()
    assert pronis_cli.cmd_trust(None) == 2
    assert "usage: pronis trust" in capsys.readouterr().err


def test_trust_claude_acts_turns_on_and_off_and_says_when_the_dial_keeps_it_off(tmp_path, monkeypatch, capsys):
    flag = tmp_path / "pronis" / "claude-acts"
    monkeypatch.setenv("PRONIS_CLAUDE_ACTS_FILE", str(flag))
    monkeypatch.setenv("PRONIS_UNSAFE_UNLOCK_FILE", str(tmp_path / "absent"))
    assert pronis_cli.main(["trust", "claude-acts"]) == 0
    assert flag.exists()
    assert "only while the trust dial is on unsafe" in capsys.readouterr().out
    assert pronis_cli.main(["trust", "claude-reads"]) == 0
    assert not flag.exists()


def test_update_takes_the_code_updates_without_running_the_installer(monkeypatch):
    """`pronis update` is the setup card's Update: git_sync's pull and restarts, never install.sh (D.192)."""
    seen = []
    monkeypatch.setattr(pronis_cli.os, "execv", lambda path, argv: seen.append((path, argv)))
    pronis_cli.main(["update", "--dry-run"])
    path, argv = seen[0]
    assert path == pronis_cli.sys.executable and argv[0] == path and argv[2:] == ["--update", "--dry-run"]
    assert Path(argv[1]) == Path(pronis_cli.__file__).resolve().parents[1] / "sync" / "git_sync.py"
    assert Path(argv[1]).is_file()


def test_setup_runs_the_installer_that_run_setup_runs(monkeypatch):
    seen = []
    monkeypatch.setattr(pronis_cli.os, "execv", lambda path, argv: seen.append((path, argv)))
    pronis_cli.main(["setup", "--dry-run"])
    path, argv = seen[0]
    assert path == "/bin/sh" and argv[0] == "sh" and argv[2:] == ["--dry-run"]
    assert Path(argv[1]) == Path(pronis_cli.__file__).resolve().parents[1] / "install" / "install.sh"
    assert Path(argv[1]).is_file()


def test_run_by_its_shebang_it_reruns_itself_under_the_engine_venv(tmp_path: Path) -> None:
    # A fresh VM (2026-12-08): the docs' `machine/boot/pronis_cli.py status` ran the system python3,
    # which has no openjarvis, and died with ModuleNotFoundError on every box.
    import shutil
    import subprocess

    system = shutil.which("python3", path="/usr/bin:/bin")
    assert system, "no system python3 to run the script the way its shebang does"
    script = tmp_path / "machine" / "boot" / "pronis_cli.py"
    script.parent.mkdir(parents=True)
    shutil.copy(Path(pronis_cli.__file__), script)
    engine = tmp_path / "engine" / ".venv" / "bin" / "python"
    engine.parent.mkdir(parents=True)
    engine.write_text('#!/bin/sh\necho "engine ran $*"\n')
    engine.chmod(0o755)
    done = subprocess.run([system, "-I", str(script), "status"], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == f"engine ran {script} status"


def _fake_systemctl(units: dict[str, tuple[str, str]]):
    """*units* maps a unit to (is-active output, `show` output), as a fresh box's systemd answers."""

    def run(cmd, **kwargs):
        active, show = units.get(cmd[-1], ("active", "UnitFileState=enabled\nExecMainStatus=0"))
        return type("R", (), {"stdout": show if "show" in cmd else active, "returncode": 0})()

    return run


def test_a_headless_guest_is_not_degraded_by_a_window_turned_off_or_activitywatch_not_installed():
    """A fresh server-image guest (VM run, 2026-12-08): the window unit masked by the
    install, aw-sync exiting 127 for want of ActivityWatch. Both rows said `!!` and
    `pronis_cli status` exited 1 on a box with nothing wrong."""
    run = _fake_systemctl({
        "pronis-window.service": ("inactive", "UnitFileState=masked\nExecMainStatus=0"),
        "pronis-aw-sync.service": ("failed", "UnitFileState=enabled\nExecMainStatus=127"),
    })
    rows = {row["name"]: row for row in pronis_cli.collect(run=run, urlopen=_fake_urlopen("ok"))}
    assert rows["window"]["state"] == "off"
    assert rows["window"]["detail"] == "turned off on this box"
    assert rows["activitywatch sync"]["state"] == "off"
    assert rows["activitywatch sync"]["detail"] == "ActivityWatch is not installed on this box"
    assert "--  window" in pronis_cli.render(list(rows.values()))
    assert not pronis_cli.degraded(list(rows.values()))


def test_a_core_unit_whose_program_is_missing_still_degrades_the_box():
    """Exit 127 on the gateway is a broken install (its venv gone), never a choice."""
    run = _fake_systemctl({"pronis-gateway.service": ("failed", "UnitFileState=enabled\nExecMainStatus=127")})
    rows = pronis_cli.collect(run=run, urlopen=_fake_urlopen("ok"))
    gateway = next(row for row in rows if row["name"] == "gateway")
    assert gateway["state"] == "failed"
    assert pronis_cli.degraded(rows)


def test_status_offers_the_observer_choice_but_only_the_explicit_command_adopts(tmp_path, monkeypatch, capsys):
    from background import observe_timer

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(pronis_cli, "collect", lambda: [])
    monkeypatch.setattr(pronis_cli, "scientist_suggestion", lambda: None)
    calls = []
    monkeypatch.setattr(observe_timer, "adopt", lambda manifest: calls.append(manifest) or 0)
    assert pronis_cli.main(["status"]) == 0
    assert "pronis observe-timer" in capsys.readouterr().out
    assert pronis_cli.main(["observe-timer", "--dry-run"]) == 0
    assert not calls
    assert pronis_cli.main(["observe-timer"]) == 0
    assert calls == [pronis_cli.DEFAULT_ROOT / "background/jobs.toml"]


def test_status_distinguishes_current_units_and_job_from_prior_verification(tmp_path, monkeypatch, capsys):
    from background import observe_timer

    monkeypatch.setenv("HOME", str(tmp_path))
    manifest = tmp_path / "background/jobs.toml"
    manifest.parent.mkdir()
    manifest.write_text((pronis_cli.DEFAULT_ROOT / "background/jobs.toml").read_text())
    monkeypatch.setattr(pronis_cli, "DEFAULT_ROOT", tmp_path)
    monkeypatch.setattr(pronis_cli, "collect", lambda: [])
    monkeypatch.setattr(pronis_cli, "scientist_suggestion", lambda: None)
    observe_timer._record("verified")
    timer = {"UnitFileState": "disabled", "ActiveState": "inactive", "LoadState": "loaded"}
    service = {"Result": "exit-code", "ActiveState": "failed", "LoadState": "loaded", "UnitFileState": "linked"}
    props = {observe_timer.TIMER: timer, observe_timer.SERVICE: service}
    monkeypatch.setattr(observe_timer, "_show", props.__getitem__)
    pronis_cli.main(["status"])
    line = capsys.readouterr().out
    assert "disabled" in line and "inactive" in line and "exit-code" in line and "off" in line
    timer.update(UnitFileState="enabled", ActiveState="active")
    service.update(Result="success", ActiveState="inactive")
    assert pronis_cli.main(["status"]) == 0
    line = capsys.readouterr().out
    assert "enabled" in line and "active" in line and "success" in line and "verified" in line
    for setting in ("enabled = false", 'entrypoint = "private.py"'):
        manifest.with_name("jobs.local.toml").write_text(f"[jobs.observe]\n{setting}\n")
        pronis_cli.main(["status"])
        line = capsys.readouterr().out
        assert "off" in line and "success" not in line
    manifest.with_name("jobs.local.toml").unlink()
    service.update(UnitFileState="masked", LoadState="masked")
    pronis_cli.main(["status"])
    line = capsys.readouterr().out
    assert "masked" in line and "off" in line
