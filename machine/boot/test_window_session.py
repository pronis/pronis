"""Offline checks: no login, manager, display server or real window."""
import os
from pathlib import Path

import pytest

BOOT = Path(__file__).parent
GNOME = dict(XDG_CURRENT_DESKTOP="ubuntu:GNOME", XDG_SESSION_TYPE="wayland", XDG_SESSION_ID="12",
             WAYLAND_DISPLAY="wayland-test", DISPLAY=":42", XAUTHORITY="/run/example/authority")
LOGIN = dict(Id="12", User=str(os.getuid()), Type="wayland", Remote="no", Class="user", State="active")


def test_only_session_values_cross_into_the_supervised_window():
    import window_session as ws

    assert ws.capture(dict(GNOME, PATH="bad", PYTHONPATH="bad"), LOGIN) == dict(GNOME, GDK_BACKEND="x11")
    for key in ("XAUTHORITY", "DISPLAY", "WAYLAND_DISPLAY", "XDG_SESSION_ID"):
        assert ws.capture(dict(GNOME, **{key: ""}), LOGIN) is None
    for bad in [dict(Remote="yes"), dict(Id="13"), dict(User="other"), dict(Class="greeter"),
                dict(State="closing"), dict(Type="tty")]:
        assert ws.capture(GNOME, dict(LOGIN, **bad)) is None


def test_hyprland_and_compatibility_sessions():
    import window_session as ws

    hypr = dict(GNOME, XDG_CURRENT_DESKTOP="Hyprland", HYPRLAND_INSTANCE_SIGNATURE="instance")
    del hypr["DISPLAY"], hypr["XAUTHORITY"]
    assert ws.capture(hypr, dict(LOGIN, State="online")) == dict(hypr, GDK_BACKEND="wayland")
    assert ws.capture(dict(hypr, HYPRLAND_INSTANCE_SIGNATURE=""), LOGIN) is None
    assert ws.capture(dict(GNOME, XDG_CURRENT_DESKTOP="KDE"), LOGIN)
    x11 = dict(GNOME, XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="X-Cinnamon")
    del x11["WAYLAND_DISPLAY"]
    assert ws.capture(x11, dict(LOGIN, Type="x11")) == x11
    assert not ws.capture(dict(x11, XDG_CURRENT_DESKTOP="GNOME"), dict(LOGIN, Type="x11"))


def test_only_first_live_registration_wins_and_crashes_leave_no_owner(tmp_path):
    import window_session as ws

    with ws.claim(tmp_path, GNOME) as first:
        assert first and ws.owner(tmp_path) == first
        with ws.claim(tmp_path, dict(GNOME, XDG_SESSION_ID="13")) as second:
            assert second is None
            assert ws.owner(tmp_path) == first
    assert ws.owner(tmp_path) is None
    with ws.claim(tmp_path, dict(GNOME, XDG_SESSION_ID="13")) as next_login:
        assert next_login != first and ws.owner(tmp_path) == next_login
        assert next_login["env"]["XDG_SESSION_ID"] == "13"


def test_broker_gates_both_orders_and_stops_before_handoff():
    import window_session as ws

    calls = []
    def control(action):
        calls.append(action)
        return True

    broker = ws.Broker(control)
    broker.update(None, True)
    broker.update("first", False)
    assert calls == []
    broker.update("first", True)
    broker.update("first", True)  # let systemd handle crashes and start limits
    assert calls == ["start"]
    broker.update("second", True)
    assert calls == ["start", "stop", "start"]
    broker.update(None, True)
    assert calls[-1] == "stop"
    broker.update("third", True)
    broker.update("third", False)
    assert calls[-2:] == ["start", "stop"]


def test_failed_stop_blocks_handoff():
    import window_session as ws

    calls = []
    def control(action):
        calls.append(action)
        return action != "stop"

    broker = ws.Broker(control)
    broker.update("a", True)
    broker.update("b", True)
    broker.update("b", True)
    assert calls == ["start", "stop", "stop"]


def test_runtime_and_legacy_masks_and_unavailable_manager_block_launch():
    import window_session as ws

    states = {name: {"ActiveState": "active", "LoadState": "loaded"} for name in ws.PREREQUISITES}
    states[ws.WINDOW] = {"LoadState": "loaded", "ActiveState": "inactive", "UnitFileState": "linked"}
    states[ws.OLD] = {"LoadState": "not-found"}
    assert ws.ready(states)
    for unit in (ws.OLD, ws.WINDOW):
        for partial in ({"LoadState": "loaded"}, {"LoadState": "loaded", "UnitFileState": ""},
                        {"LoadState": "loaded", "UnitFileState": "bad"}):
            assert not ws.ready({**states, unit: partial})
    for unit in ws.PREREQUISITES:
        assert not ws.ready({**states, unit: dict(states[unit], ActiveState="activating")})
    for name in (ws.OLD, ws.WINDOW):
        for mask in ({"LoadState": "masked"}, {"UnitFileState": "masked-runtime"}):
            assert not ws.ready({**states, name: {**states[name], **mask}})
        assert not ws.ready({k: v for k, v in states.items() if k != name})
    assert not ws.ready({})


def test_read_only_probes_parse_missing_legacy_and_login(monkeypatch):
    import window_session as ws

    def output(args):
        if args[0] == "loginctl":
            assert args[1:3] == ["show-session", "12"]
            return "\n".join(f"{k}={v}" for k, v in LOGIN.items())
        assert args[:3] == ["systemctl", "--user", "show"]
        return "\n\n".join(f"Id={name}\nActiveState=active\nLoadState=loaded\nUnitFileState=linked" for name in
                             (*ws.PREREQUISITES, ws.WINDOW)) + "\n\nId=hai-window.service\nLoadState=not-found\n"

    monkeypatch.setattr(ws, "output", output)
    assert ws.ready(ws.states())
    assert ws.login("12") == LOGIN
    assert ws.login("--all") == {}
    monkeypatch.setattr(ws, "output", lambda args: "")
    assert not ws.ready(ws.states())


def test_launch_rechecks_lease_and_removes_stale_manager_display(tmp_path, monkeypatch):
    import window_session as ws

    monkeypatch.setattr(ws, "login", lambda sid: LOGIN)
    monkeypatch.setattr(ws, "ready", lambda states: states == "up")
    monkeypatch.setattr(ws, "states", lambda: "up")
    manager = dict(HYPRLAND_INSTANCE_SIGNATURE="old", WAYLAND_DISPLAY="wrong", NOTIFY_SOCKET="keep",
                   WATCHDOG_USEC="30000000", XDG_SESSION_DESKTOP="old", GDK_BACKEND="wayland")
    with ws.claim(tmp_path, ws.capture(GNOME, LOGIN)) as lease:
        assert ws.launch_env(tmp_path, manager) is None
        (tmp_path / "selected").write_text(lease["id"])
        assert ws.launch_env(tmp_path, manager) == dict(GNOME, GDK_BACKEND="x11", NOTIFY_SOCKET="keep",
                                                        WATCHDOG_USEC="30000000")
        monkeypatch.setattr(ws, "states", lambda: "down")
        assert ws.launch_env(tmp_path, manager) is None
        monkeypatch.setattr(ws, "states", lambda: "up")
        monkeypatch.setattr(ws, "login", lambda sid: dict(LOGIN, State="closing"))
        assert ws.launch_env(tmp_path, manager) is None
    assert ws.launch_env(tmp_path, manager) is None


def test_broker_selects_only_after_stop_and_does_not_retry_failed_window(tmp_path, monkeypatch):
    import window_session as ws

    calls = []
    selected = tmp_path / "selected"
    def control(action):
        calls.append((action, selected.read_text() if selected.exists() else None))
        return True

    broker = ws.Broker(control)
    state = {ws.WINDOW: {"ActiveState": "inactive"}}
    monkeypatch.setattr(ws, "states", lambda: state)
    monkeypatch.setattr(ws, "ready", lambda states: True)
    assert ws.tick(tmp_path, broker) == "waiting for desktop"
    with ws.claim(tmp_path, GNOME) as first:
        ws.tick(tmp_path, broker)
        state[ws.WINDOW]["ActiveState"] = "failed"
        ws.tick(tmp_path, broker)
        assert calls == [("start", first["id"])]
    with ws.claim(tmp_path, GNOME) as second:
        ws.tick(tmp_path, broker)
        assert calls[1:] == [("stop", None), ("start", second["id"])]
        state[ws.OLD] = {"LoadState": "masked"}
        assert ws.tick(tmp_path, broker) == "window masked"
        assert calls[-1] == ("stop", None)
    assert not selected.exists()


def test_hook_uses_own_session_and_releases_on_logout(tmp_path, monkeypatch):
    import window_session as ws

    seen = []
    def lookup(sid):
        seen.append(sid)
        return dict(LOGIN, State="closing" if len(seen) > 2 else "active")

    monkeypatch.setattr(ws, "login", lookup)
    observed = []
    monkeypatch.setattr(ws.time, "sleep", lambda seconds: observed.append(ws.owner(tmp_path)))
    ws.register(tmp_path, GNOME)
    assert observed and all(item["env"]["DISPLAY"] == ":42" for item in observed)
    assert ws.owner(tmp_path) is None
    assert set(seen) == {"12"}


def test_window_has_no_pull_dependencies_or_direct_enablement():
    units = BOOT / "session-units"
    target = (units / "pronis.target").read_text()
    window = (units / "pronis-window.service").read_text()
    assert "pronis-window.service" not in target
    assert "pronis-window-session.service" in target
    assert not any(line.startswith(("Wants=", "Requires=", "WantedBy=", "BindsTo=")) for line in window.splitlines())
    for key in ("After", "Requisite"):
        names = next(line for line in window.splitlines() if line.startswith(key + "=")).split("=")[1].split()
        assert set(names) == {"pronis.target", "pronis-window-session.service", "pronis-cockpit.service"}
    for setting in ("Restart=on-failure", "WatchdogSec=30", "NotifyAccess=main", "WatchdogSignal=SIGKILL",
                    "PartOf=pronis.target", "window_session.py launch"):
        assert setting in window
    broker = (units / "pronis-window-session.service").read_text()
    assert "PartOf=pronis.target" in broker and "window_session.py broker" in broker
    assert "graphical-session.target" not in window + broker + target


def test_launch_execs_window_in_place_and_no_lease_exits_cleanly(tmp_path, monkeypatch):
    import window_session as ws

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(ws, "launch_env", lambda folder, manager: None)
    calls = []
    monkeypatch.setattr(os, "execve", lambda *args: calls.append(args))
    ws.main("launch")
    assert not calls
    monkeypatch.setattr(ws, "launch_env", lambda folder, manager: GNOME)
    ws.main("launch")
    assert calls == [("/usr/bin/python3", ["/usr/bin/python3", "window.py"], GNOME)]


def test_coordinator_controls_only_the_window_and_reports_idle(tmp_path, monkeypatch):
    import window_session as ws

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    calls = []
    def fake_run(args, **kw):
        calls.append(args)
        return ws.subprocess.CompletedProcess(args, 0, stdout="")

    monkeypatch.setattr(ws.subprocess, "run", fake_run)
    def end_tick(seconds):
        raise InterruptedError

    monkeypatch.setattr(ws.time, "sleep", end_tick)
    with pytest.raises(InterruptedError):
        ws.main("broker")
    assert ["systemd-notify", "--status=waiting for desktop"] in calls
    for action in ("start", "stop"):
        assert ws.control(action)
        assert calls[-1] == ["systemctl", "--user", "--job-mode=fail", action, "pronis-window.service"]


def test_rejected_start_retries_but_confirmed_manual_stop_does_not(tmp_path, monkeypatch):
    import window_session as ws

    calls = []
    def control(action):
        calls.append(action)
        return len(calls) > 1

    broker = ws.Broker(control)
    monkeypatch.setattr(ws, "states", lambda: {ws.WINDOW: {"ActiveState": "inactive"}})
    monkeypatch.setattr(ws, "ready", lambda states: True)
    with ws.claim(tmp_path, GNOME) as lease:
        ws.tick(tmp_path, broker)
        assert broker.current is None
        ws.tick(tmp_path, broker)  # accepted, but launch guard declined
        ws.tick(tmp_path, broker)
        assert calls == ["start", "start", "start"]
        (tmp_path / "admitted").write_text(lease["id"])
        ws.tick(tmp_path, broker)  # exited after successful admission
        ws.tick(tmp_path, ws.Broker(control))  # coordinator restart
        assert calls == ["start", "start", "start"]


def test_coordinator_restart_reaps_stale_selection(tmp_path, monkeypatch):
    import window_session as ws

    calls = []
    (tmp_path / "selected").write_text("dead-login")
    ws.tick(tmp_path, ws.Broker(lambda action: calls.append(action) or True))
    assert calls == ["stop"]
    assert not (tmp_path / "selected").exists()


def test_admission_is_written_only_for_a_verified_launch(tmp_path, monkeypatch):
    import window_session as ws

    monkeypatch.setattr(ws, "states", lambda: {})
    monkeypatch.setattr(ws, "ready", lambda states: True)
    monkeypatch.setattr(ws, "login", lambda sid: LOGIN)
    with ws.claim(tmp_path, ws.capture(GNOME, LOGIN)) as lease:
        assert not ws.launch_env(tmp_path, {})
        assert not (tmp_path / "admitted").exists()
        (tmp_path / "selected").write_text(lease["id"])
        assert ws.launch_env(tmp_path, {})
        assert (tmp_path / "admitted").read_text() == lease["id"]


def test_transient_logind_loss_suspends_without_handing_off(tmp_path, monkeypatch):
    import window_session as ws

    kde = dict(GNOME, XDG_CURRENT_DESKTOP="KDE")
    readings = iter([LOGIN, {}, LOGIN, dict(LOGIN, State="closing")])
    monkeypatch.setattr(ws, "login", lambda sid: next(readings))
    seen = []
    def observe(seconds):
        seen.append(ws.owner(tmp_path))
        with ws.claim(tmp_path, GNOME) as other:
            assert other is None

    monkeypatch.setattr(ws.time, "sleep", observe)
    ws.register(tmp_path, kde)
    assert len(seen) == 3 and seen[0] and seen[1] is None and seen[2] == seen[0]
    assert not ws.owner(tmp_path)


def test_gnome_without_session_id_requires_matching_live_compositor(tmp_path, monkeypatch):
    import window_session as ws

    env = dict(GNOME, XDG_SESSION_ID="", XDG_RUNTIME_DIR=str(tmp_path))
    pid = 273
    responses = {"busctl": f"u {pid}", "systemctl": "active"}
    monkeypatch.setattr(ws, "output", lambda cmd: responses[cmd[0]])
    assert ws.compositor_data(env, "gnome", pid) == dict(
        {k: v for k, v in GNOME.items() if k != "XDG_SESSION_ID"}, GDK_BACKEND="x11")
    assert not ws.compositor_data(env, "gnome", pid + 1)
    assert not ws.compositor_data(dict(env, DISPLAY=""), "gnome", pid)
    assert not ws.compositor_data(dict(env, XAUTHORITY="relative"), "gnome", pid)
    responses["systemctl"] = "inactive"
    assert not ws.compositor_data(env, "gnome", pid)


def test_standalone_hyprland_matches_exact_instance_and_wayland_pid(monkeypatch):
    import window_session as ws

    env = dict(XDG_CURRENT_DESKTOP="Hyprland", XDG_SESSION_TYPE="wayland", HYPRLAND_INSTANCE_SIGNATURE="instance",
               WAYLAND_DISPLAY="explicit", XDG_SESSION_ID="tty-login")
    monkeypatch.setattr(ws, "output", lambda cmd: '[{"instance":"instance","pid":124,"wl_socket":"explicit"}]')
    assert ws.compositor_data(env, "hyprland", 124)["GDK_BACKEND"] == "wayland"
    assert not ws.compositor_data(dict(env, HYPRLAND_INSTANCE_SIGNATURE="another"), "hyprland", 124)
    assert not ws.compositor_data(dict(env, WAYLAND_DISPLAY="another"), "hyprland", 124)
    assert not ws.compositor_data(env, "hyprland", 125)


def test_only_supplied_wayland_socket_and_same_user_peer(tmp_path, monkeypatch):
    import window_session as ws

    calls = []
    class Peer:
        def settimeout(self, seconds): pass
        def connect(self, address): calls.append(address)
        def getsockopt(self, *args): return ws.struct.pack("3i", 505, uid, 20)
        def close(self): pass

    uid = os.getuid()
    monkeypatch.setattr(ws.socket, "socket", lambda *args: Peer())
    env = dict(WAYLAND_DISPLAY="exact", XDG_RUNTIME_DIR=str(tmp_path))
    assert ws.wayland_pid(env) == 505
    uid += 1
    assert not ws.wayland_pid(env)
    for value in ("", "../wrong", "a/b"):
        assert not ws.wayland_pid(dict(env, WAYLAND_DISPLAY=value))
    assert calls == [str(tmp_path / "exact")] * 2


def test_compositor_lease_survives_focus_change_and_rechecks_at_launch(tmp_path, monkeypatch):
    import window_session as ws

    env = dict(GNOME, XDG_SESSION_ID="", XDG_RUNTIME_DIR=str(tmp_path))
    monkeypatch.setattr(ws, "wayland_pid", lambda e: 117)
    monkeypatch.setattr(ws, "output", lambda cmd: "u 117" if cmd[0] == "busctl" else "active")
    monkeypatch.setattr(ws, "states", lambda: {})
    monkeypatch.setattr(ws, "ready", lambda states: True)
    monkeypatch.setattr(ws, "login", lambda sid: pytest.fail("must not need logind"))
    observed = []
    def lifetime(pid, seconds):
        lease = ws.owner(tmp_path)
        assert lease and pid == lease["pid"] == 117
        (tmp_path / "selected").write_text(lease["id"])
        monkeypatch.setattr(ws, "x11_matches", lambda data, pid: True)
        launch = ws.launch_env(tmp_path, env)
        assert launch["GDK_BACKEND"] == "x11" and "XDG_SESSION_ID" not in launch
        monkeypatch.setattr(ws, "x11_matches", lambda data, pid: False)
        assert ws.launch_env(tmp_path, env) is None
        monkeypatch.setattr(ws, "wayland_pid", lambda e: 999)
        assert ws.launch_env(tmp_path, env) is None
        observed.append(pid)
        return False

    from contextlib import nullcontext
    monkeypatch.setattr(ws, "lifetime", lambda pid: nullcontext(lambda seconds: lifetime(pid, seconds)))
    ws.register_compositor(tmp_path, env, "gnome")
    assert observed == [117] and not ws.owner(tmp_path)


def test_x11_probe_uses_registration_not_manager_and_fails_closed(monkeypatch):
    import window_session as ws

    def run(args, **kw):
        assert kw["env"]["DISPLAY"] == GNOME["DISPLAY"] and kw["env"]["XAUTHORITY"] == GNOME["XAUTHORITY"]
        assert kw["timeout"] < 10 and args[-1] == "x11-peer"
        return ws.subprocess.CompletedProcess(args, 0, stdout="77\n")

    monkeypatch.setattr(ws.subprocess, "run", run)
    assert ws.x11_matches(GNOME, 77)
    assert not ws.x11_matches(GNOME, 78)


def test_xcb_peer_closes_connection_on_rejected_display(monkeypatch):
    import window_session as ws

    closed = []
    class Xcb:
        def xcb_connect(self, name, screen): return 42
        def xcb_connection_has_error(self, handle): return 1
        def xcb_disconnect(self, handle): closed.append(handle)

    assert ws.xcb_peer(Xcb()) is None
    assert closed == [42]


def test_explicit_compositor_hooks_never_use_logind(tmp_path, monkeypatch):
    import window_session as ws

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    calls = []
    monkeypatch.setattr(ws, "register_compositor", lambda folder, env, backend: calls.append(backend))
    monkeypatch.setattr(ws, "login", lambda sid: pytest.fail("unexpected logind lookup"))
    for backend in ("gnome", "hyprland"):
        ws.main(backend)
    assert calls == ["gnome", "hyprland"]


def test_live_upgrade_reconciles_only_helpers_of_running_targets(monkeypatch, tmp_path):
    import window_session as ws

    calls = []
    active = set()
    masked = set()
    def fake(args, **kw):
        unit = args[-1]
        if "show" in args:
            state = "active" if unit in active else "inactive"
            load = "masked" if unit in masked else "loaded"
            return ws.subprocess.CompletedProcess(args, 0, stdout=f"ActiveState={state}\nLoadState={load}\nUnitFileState=linked")
        assert args[:-1] == ["systemctl", "--user", "--job-mode=fail", "start"]
        calls.append(unit)
        return ws.subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(ws.subprocess, "run", fake)
    ws.main("upgrade")
    assert calls == []
    active.add("pronis.target")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    ws.main("upgrade")
    assert calls == []  # never start a helper on a direct-start installation
    dest = tmp_path / "systemd/user"
    dest.mkdir(parents=True)
    (dest / "pronis.target").symlink_to(BOOT / "session-units/pronis.target")
    ws.main("upgrade")
    assert calls == [ws.SESSION]
    active.update([ws.SESSION, "gnome-session.target"])
    ws.main("upgrade")
    assert calls == [ws.SESSION, "pronis-window-gnome.service"]
    masked.add("pronis-window-gnome.service")
    ws.main("upgrade")
    assert len(calls) == 2
    setup = (BOOT.parent / "install/install.sh").read_text()
    assert setup.index("window_session.py upgrade") < setup.index("git_sync.py --restart-only")
    broker = (BOOT / "session-units/pronis-window-session.service").read_text()
    assert "Requisite=pronis.target" in broker and "After=pronis.target" in broker


@pytest.mark.parametrize("failure", ["nonzero", "timeout", "unavailable"])
def test_optional_start_failure_warns_and_continues_setup(tmp_path, monkeypatch, capsys, failure):
    import window_session as ws

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    dest = tmp_path / "systemd/user"
    dest.mkdir(parents=True)
    (dest / "pronis.target").symlink_to(BOOT / "session-units/pronis.target")
    calls = []

    def snapshot(args):
        state = "active" if args[-1].endswith(".target") else "inactive"
        return f"ActiveState={state}\nLoadState=loaded\nUnitFileState=linked"

    def start(args, *, check, timeout):
        calls.append(args[-1])
        if len(calls) == 1:
            if failure == "timeout":
                raise ws.subprocess.TimeoutExpired(args, timeout)
            if failure == "unavailable":
                raise FileNotFoundError("systemctl")
            assert check
            raise ws.subprocess.CalledProcessError(1, args)
        return ws.subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(ws, "output", snapshot)
    monkeypatch.setattr(ws.subprocess, "run", start)
    ws.main("upgrade")
    assert calls == ["pronis-window-gnome.service", ws.SESSION]
    warning = capsys.readouterr().err
    assert "WARNING" in warning and calls[0] in warning and calls[1] not in warning


def test_new_composition_can_readmit_same_desktop_without_releasing_lease(tmp_path, monkeypatch):
    import window_session as ws

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    folder = tmp_path / "pronis-window"
    folder.mkdir(mode=0o700)
    with ws.claim(folder, GNOME) as lease:
        assert lease
        for name in ("selected", "admitted"):
            (folder / name).write_text(lease["id"])
        ws.main("disarm")
        assert ws.owner(folder) == lease
        assert not any((folder / name).exists() for name in ("selected", "admitted"))
    unit = (BOOT / "session-units/pronis-window-session.service").read_text()
    assert "ExecStopPost=" in unit and "window_session.py disarm" in unit


def test_never_retry_start_limited_window(tmp_path, monkeypatch):
    import window_session as ws

    calls = []
    broker = ws.Broker(lambda action: calls.append(action) or False)
    monkeypatch.setattr(ws, "states", lambda: {ws.WINDOW: {"ActiveState": "failed", "Result": "start-limit-hit"}})
    monkeypatch.setattr(ws, "ready", lambda states: True)
    with ws.claim(tmp_path, GNOME):
        ws.tick(tmp_path, broker)
        ws.tick(tmp_path, broker)
    assert not calls


def test_linux_peer_and_process_lifetime_are_kernel_observations():
    import window_session as ws

    left, right = ws.socket.socketpair()
    with left, right:
        assert ws.peer_pid(left) == os.getpid()
    with ws.subprocess.Popen(["/usr/bin/sleep", "5"]) as child:
        try:
            with ws.lifetime(child.pid) as alive:
                assert alive(0)
                child.terminate()
                child.wait(timeout=2)
                assert not alive(0)
        finally:
            if child.poll() is None:
                child.terminate()


def test_restart_declining_same_lease_does_not_inherit_admission(tmp_path, monkeypatch):
    import window_session as ws

    monkeypatch.setattr(ws, "states", lambda: {ws.WINDOW: {"ActiveState": "inactive"}})
    monkeypatch.setattr(ws, "ready", lambda states: True)
    monkeypatch.setattr(ws, "login", lambda sid: LOGIN)
    calls = []
    broker = ws.Broker(lambda action: calls.append(action) or True)
    with ws.claim(tmp_path, GNOME):
        ws.tick(tmp_path, broker)
        assert ws.launch_env(tmp_path, {})
        monkeypatch.setattr(ws, "login", lambda sid: {})
        assert ws.launch_env(tmp_path, {}) is None
        ws.tick(tmp_path, broker)
        assert calls == ["start", "start"]


def test_only_confirmed_logind_removal_releases_missing_session(tmp_path, monkeypatch):
    import window_session as ws

    kde = dict(GNOME, XDG_CURRENT_DESKTOP="KDE")
    replies = iter(["", "not json", '[{"wrong":"12"}]', '[{"session":"12"}]', '[{"session":"13"}]'])
    probes = []
    def fake(args):
        if "show-session" in args:
            probes.append(1)
            if len(probes) == 1:
                return "\n".join(f"{key}={value}" for key, value in LOGIN.items())
            assert len(probes) <= 6, "vanished session still holds the election"
            return ""
        assert args == ["loginctl", "list-sessions", "--json=short"]
        return next(replies)

    monkeypatch.setattr(ws, "output", fake)
    monkeypatch.setattr(ws.time, "sleep", lambda seconds: None)
    ws.register(tmp_path, kde)
    assert len(probes) == 6
    with ws.claim(tmp_path, GNOME) as successor:
        assert successor


def test_waiting_compatibility_login_retries_without_claiming_unverified(tmp_path, monkeypatch):
    from contextlib import contextmanager
    import window_session as ws

    kde = dict(GNOME, XDG_CURRENT_DESKTOP="KDE")
    readings = iter([LOGIN, {}, LOGIN, dict(LOGIN, State="closing")])
    seen = []
    def lookup(sid):
        seen.append(next(readings))
        return seen[-1]

    attempts = []
    @contextmanager
    def claim(folder, data):
        attempts.append(len(seen))
        yield None if len(attempts) == 1 else {"id": "second"}

    monkeypatch.setattr(ws, "claim", claim)
    monkeypatch.setattr(ws, "login", lookup)
    monkeypatch.setattr(ws.time, "sleep", lambda seconds: None)
    ws.register(tmp_path, kde)
    assert attempts == [1, 3]


def test_waiting_hyprland_retries_only_on_the_original_live_peer(tmp_path, monkeypatch):
    from contextlib import contextmanager, nullcontext
    import window_session as ws

    env = dict(XDG_CURRENT_DESKTOP="Hyprland", XDG_SESSION_TYPE="wayland", HYPRLAND_INSTANCE_SIGNATURE="instance",
               WAYLAND_DISPLAY="explicit")
    replies = iter([env, None, env])
    attempts, waits = [], []
    def alive(seconds):
        waits.append(seconds)
        return seconds == 1 and len(waits) < 4

    @contextmanager
    def claim(folder, data, **identity):
        attempts.append((data, identity["pid"]))
        yield None if len(attempts) == 1 else {"id": "second"}

    monkeypatch.setattr(ws, "claim", claim)
    monkeypatch.setattr(ws, "lifetime", lambda pid: nullcontext(alive))
    monkeypatch.setattr(ws, "wayland_pid", lambda e: 123)
    monkeypatch.setattr(ws, "compositor_data", lambda *args: next(replies))
    ws.register_compositor(tmp_path, env, "hyprland")
    assert attempts == [(env, 123), (env, 123)]
    assert waits == [1, 1, 30]