"""One desktop owns a lease. Only the composition may act on it."""
from __future__ import annotations

import fcntl
import json
import os
import re
import select
import socket
import struct
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

FIELDS = ("XDG_SESSION_ID", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "WAYLAND_DISPLAY",
          "DISPLAY", "XAUTHORITY", "HYPRLAND_INSTANCE_SIGNATURE", "GDK_BACKEND", "XDG_SESSION_DESKTOP")


def capture(env, login):
    """Accept only this user's local graphical login. Online includes a switched-away owner."""
    sid = env.get("XDG_SESSION_ID", "")
    kind = env.get("XDG_SESSION_TYPE")
    if not (re.fullmatch(r"[a-zA-Z0-9]+", sid) and login.get("Id") == sid
            and login.get("User") == str(os.getuid()) and login.get("Remote") == "no"
            and login.get("Class") in ("user", "user-early") and login.get("Type") == kind
            and login.get("State") in ("active", "online")):
        return None
    return display_data(env)


def display_data(env):
    kind = env.get("XDG_SESSION_TYPE")
    desktop = set(env.get("XDG_CURRENT_DESKTOP", "").lower().split(":"))
    data = {k: env[k] for k in FIELDS if env.get(k)}
    if kind == "wayland" and not data.get("WAYLAND_DISPLAY"):
        return None
    if "hyprland" in desktop and kind == "wayland":
        data["GDK_BACKEND"] = "wayland"
        return data if data.get("HYPRLAND_INSTANCE_SIGNATURE") else None
    data.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
    if desktop & {"kde", "x-cinnamon", "cinnamon"}:
        if kind == "wayland" or (kind == "x11" and data.get("DISPLAY")):
            return data
    if kind == "wayland" and "gnome" in desktop:
        if re.fullmatch(r":[0-9]+(?:[.][0-9]+)?", data.get("DISPLAY", "")) and os.path.isabs(data.get("XAUTHORITY", "")):
            data["GDK_BACKEND"] = "x11"
            return data
    return None


def peer_pid(sock):
    pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return pid if uid == os.getuid() and pid > 0 else None


def wayland_pid(env):
    display = env.get("WAYLAND_DISPLAY", "")
    if not display or display in (".", "..") or ("/" in display and not os.path.isabs(display)):
        return None
    try:
        with closing(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)) as sock:
            sock.settimeout(2)
            sock.connect(os.path.join(env["XDG_RUNTIME_DIR"], display))
            return peer_pid(sock)
    except (OSError, KeyError, ValueError):
        return None


def compositor_data(env, backend, pid):
    """The manager's display variables are hints, not proof of ownership."""
    data = display_data(env)
    if not data or data.get("XDG_SESSION_TYPE") != "wayland" or pid <= 0:
        return None
    data.pop("XDG_SESSION_ID", None)  # may refer to another login in the shared manager
    if backend == "gnome" and "gnome" in data["XDG_CURRENT_DESKTOP"].lower().split(":"):
        active = output(["systemctl", "--user", "is-active", "gnome-session.target"])
        if active.strip() != "active" or data.get("GDK_BACKEND") != "x11":
            return None
        # Query the bus itself: do not activate the shell by addressing it.
        reply = output(["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                        "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", "org.gnome.Shell"])
        if reply.split() == ["u", str(pid)]:
            return data
    if backend == "hyprland" and data.get("HYPRLAND_INSTANCE_SIGNATURE"):
        try:
            instances = json.loads(output(["hyprctl", "-j", "instances"]))
        except ValueError:
            return None
        if isinstance(instances, list) and any(isinstance(i, dict) and i.get("pid") == pid
                and i.get("instance") == data["HYPRLAND_INSTANCE_SIGNATURE"]
                and i.get("wl_socket") == data["WAYLAND_DISPLAY"] for i in instances):
            return data
    return None


@contextmanager
def claim(folder, data, **identity):
    # The election lock serializes publishers. Lock the record itself before
    # publishing: an unlocked record left by SIGKILL is never a live lease.
    with (folder / "election").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
            return
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as record:
            (folder / "suspended").unlink(missing_ok=True)
            lease = {"id": os.urandom(16).hex(), "env": data, **identity}
            json.dump(lease, record)
            record.flush()
            fcntl.flock(record, fcntl.LOCK_EX)
            os.replace(record.name, folder / "owner")
            yield lease


def owner(folder):
    try:
        with (folder / "owner").open() as record:
            try:
                fcntl.flock(record, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                lease = json.load(record)
                pause = folder / "suspended"
                if pause.exists() and pause.read_text() == lease["id"]:
                    return None
                return lease
    except (FileNotFoundError, ValueError):
        pass
    return None


class Broker:
    """Act on eligibility edges only; never compete with Restart= or undo a manual stop."""

    def __init__(self, control):
        self.control = control
        self.current = None

    def update(self, identity, ready, selected=None):
        wanted = identity if ready else None
        if self.current == wanted:
            return
        if selected is not None:
            selected.unlink(missing_ok=True)
            selected.with_name("admitted").unlink(missing_ok=True)
        if self.current and not self.control("stop"):
            return
        self.current = None
        if wanted:
            if selected is not None:
                selected.write_text(wanted)
            if self.control("start"):
                self.current = wanted
            elif selected is not None:
                selected.unlink(missing_ok=True)


def window_units(name: str) -> tuple[str, str]:
    """Use the same current and pre-rename unit names as the installer."""
    return f"pronis-{name}", f"hai-{name}"


WINDOW, OLD = window_units("window.service")
SESSION = "pronis-window-session.service"
PREREQUISITES = ("pronis.target", "pronis-cockpit.service", SESSION)


def masked(state):
    return state.get("LoadState") == "masked" or state.get("UnitFileState", "").startswith("masked")


def ready(states):
    allowed = {"linked", "linked-runtime", "enabled", "enabled-runtime", "disabled", "static", "alias", "indirect"}
    for name in (WINDOW, OLD):
        info = states.get(name, {})
        if name == OLD and info.get("LoadState") == "not-found" and not masked(info):
            continue
        if info.get("LoadState") != "loaded" or info.get("UnitFileState") not in allowed:
            return False
    return all(states.get(k, {}).get("ActiveState") == "active" for k in PREREQUISITES)


def output(args):
    try:
        # `show` can return nonzero for an absent old name; require complete properties below.
        result = subprocess.run(args, text=True, capture_output=True, timeout=4)
        if result.returncode and args[:3] != ["systemctl", "--user", "show"]:
            return ""
        return result.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def properties(text):
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def idle_reason(run, systemctl="systemctl", timeout: float = 5):
    """Only a live coordinator can explain an intentionally inactive window."""
    try:
        result = run([systemctl, "--user", "show", "-p", "ActiveState,StatusText", SESSION],
                     capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    info = properties(result.stdout)
    if not result.returncode and info.get("ActiveState") == "active":
        if info.get("StatusText") in ("waiting for desktop", "window masked"):
            return info["StatusText"]
    return None


def states():
    text = output(["systemctl", "--user", "show", "-p", "Id,Names,LoadState,UnitFileState,ActiveState,Result",
                   *PREREQUISITES, WINDOW, OLD])
    result = {}
    for block in text.strip().split("\n\n"):
        info = properties(block)
        for name in info.get("Names", "").split() + [info.get("Id")]:
            if name:
                result[name] = info
    return result


def login(sid):
    if not re.fullmatch(r"[a-zA-Z0-9]+", sid):
        return {}
    keys = ("Id", "User", "Class", "Remote", "Type", "State", "Desktop")
    info = properties(output(["loginctl", "show-session", sid, *("--property=" + k for k in keys)]))
    if all(info.get(k) for k in keys if k != "Desktop"):
        return info
    # A missing show-session reply alone is not evidence of logout. Confirm
    # absence with a successful, well-formed inventory, never select from it.
    try:
        rows = json.loads(output(["loginctl", "list-sessions", "--json=short"]))
    except ValueError:
        return {}
    if isinstance(rows, list) and all(isinstance(row, dict) and isinstance(row.get("session"), str)
                                      and row["session"] and row["session"] != sid for row in rows):
        return {"State": "closing"}
    return {}


def xcb_peer(xcb):
    connection = xcb.xcb_connect(None, None)
    if not connection:
        return None
    try:
        if not xcb.xcb_connection_has_error(connection):
            fd = xcb.xcb_get_file_descriptor(connection)
            with socket.fromfd(fd, socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                return peer_pid(sock)
    finally:
        xcb.xcb_disconnect(connection)
    return None


def x11_matches(data, pid):
    # XCB resolves DISPLAY using the login's own authority path. Run out of
    # process so an unresponsive X server cannot hang the supervised launcher.
    try:
        proc = subprocess.run([sys.executable, "-I", __file__, "x11-peer"], env=data,
                              capture_output=True, text=True, timeout=4)
        return proc.returncode == 0 and proc.stdout.strip() == str(pid)
    except (OSError, subprocess.TimeoutExpired):
        return False


def launch_env(folder, manager):
    # Admission belongs to this invocation, not to all restarts of its lease.
    (folder / "admitted").unlink(missing_ok=True)
    lease = owner(folder)
    if not lease:
        return None
    session = lease["env"]
    if "backend" in lease:
        pid = lease["pid"]
        if wayland_pid({**session, "XDG_RUNTIME_DIR": str(folder.parent)}) != pid:
            return None
        data = compositor_data(session, lease["backend"], pid)
        if data and lease["backend"] == "gnome" and not x11_matches(data, pid):
            return None
    else:
        data = capture(session, login(session["XDG_SESSION_ID"]))
    if not data or not ready(states()):
        return None
    try:
        selected = (folder / "selected").read_text()
    except FileNotFoundError:
        return None
    if selected != lease["id"] or owner(folder) != lease:
        return None
    (folder / "admitted").write_text(selected)
    # Keep NOTIFY_SOCKET, WATCHDOG_* and the service's own settings. Never
    # complete a partial login with display variables from another session.
    return {**{k: v for k, v in manager.items() if k not in FIELDS}, **data}


def tick(folder, broker):
    lease = owner(folder)
    selected = folder / "selected"
    if broker.current is None and selected.exists():
        broker.current = selected.read_text() or None
    if not lease:
        broker.update(None, False, selected)
        return "waiting for desktop" if not broker.current else "window stop failed"
    info = states()
    blocked = any(masked(info.get(name, {})) for name in (OLD, WINDOW))
    eligible = not blocked and ready(info)
    if eligible and info[WINDOW].get("Result") == "start-limit-hit":
        return "window start limit reached"
    # Type=exec confirms the wrapper, not its final launch guard. Retry an
    # unadmitted clean exit, never an admitted manual stop or failed unit.
    if eligible and broker.current == lease["id"] and info[WINDOW].get("ActiveState") == "inactive":
        admitted = folder / "admitted"
        if not admitted.exists() or admitted.read_text() != broker.current:
            broker.current = None
    broker.update(lease["id"], eligible, selected)
    if blocked:
        return "window masked"
    return "desktop registered" if eligible else "waiting for composition"


@contextmanager
def lifetime(pid):
    # Pin a process, not a reusable numeric PID or whichever seat has focus.
    fd = os.pidfd_open(pid)
    try:
        poll = select.poll()
        poll.register(fd, select.POLLIN)
        yield lambda seconds: not poll.poll(seconds * 1000)
    finally:
        os.close(fd)


def register_compositor(folder, env, backend):
    pid = wayland_pid(env)
    if not pid:
        raise SystemExit("No verified compositor peer")
    with lifetime(pid) as alive:
        while True:
            data = compositor_data(env, backend, pid)
            peer = wayland_pid(env)
            if peer is not None and peer != pid:
                raise SystemExit("Display no longer belongs to the pinned compositor")
            if not data or not peer:
                # No election attempt while identity is unavailable. An exec-once
                # hook has no supervisor to retry it, so wait on the same pidfd.
                if not alive(1):
                    return
                continue
            with claim(folder, data, backend=backend, pid=pid) as lease:
                if lease:
                    while alive(30):
                        pass
                    return
            if not alive(1):
                return


def register(folder, env):
    sid = env.get("XDG_SESSION_ID", "")
    data = capture(env, login(sid))
    if not data:
        raise SystemExit("No verified local graphical login; window not registered")
    while True:
        with claim(folder, data) as lease:
            if lease:
                while True:
                    time.sleep(3)
                    info = login(sid)
                    pause = folder / "suspended"
                    if not info:
                        if not pause.exists():
                            pause.write_text(lease["id"])
                        continue
                    if capture(env, info) != data:
                        return
                    pause.unlink(missing_ok=True)
        while True:
            time.sleep(1)
            info = login(sid)
            if info:
                if capture(env, info) != data:
                    return
                break


def control(action):
    try:
        result = subprocess.run(["systemctl", "--user", "--job-mode=fail", action, WINDOW], timeout=100)
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        return False


def reconcile_upgrade():
    # Setup also runs unattended, possibly with a different desktop environment.
    # Only reconcile the graph actually installed for this account.
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    try:
        if not (config / "systemd/user/pronis.target").samefile(Path(__file__).parent / "session-units/pronis.target"):
            return
    except OSError:
        return
    # daemon-reload does not enqueue new Wants on an already-active target.
    # Both helpers also Requisite their own target to close the check/start race.
    def snapshot(unit):
        return properties(output(["systemctl", "--user", "show", "-p", "ActiveState,LoadState,UnitFileState", unit]))

    for target, helper in (("gnome-session.target", "pronis-window-gnome.service"), ("pronis.target", SESSION)):
        if snapshot(target).get("ActiveState") != "active":
            continue
        state = snapshot(helper)
        if (state.get("ActiveState") == "inactive" and state.get("LoadState") == "loaded"
                and state.get("UnitFileState") in ("linked", "static", "enabled", "enabled-runtime")):
            # Logout or down can race this start. Don't block unrelated setup
            # work or the setup-head stamp; the target retries on its next start.
            try:
                subprocess.run(["systemctl", "--user", "--job-mode=fail", "start", helper], timeout=15, check=True)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f"WARNING: could not confirm startup of {helper}: {exc}", file=sys.stderr)


def main(mode):
    if mode == "upgrade":
        reconcile_upgrade()
        return
    if mode == "x11-peer":
        import ctypes

        xcb = ctypes.CDLL("libxcb.so.1")
        xcb.xcb_connect.restype = ctypes.c_void_p
        xcb.xcb_connect.argtypes = [ctypes.c_char_p, ctypes.c_void_p]
        for call in (xcb.xcb_connection_has_error, xcb.xcb_get_file_descriptor, xcb.xcb_disconnect):
            call.argtypes = [ctypes.c_void_p]
        xcb.xcb_disconnect.restype = None
        print(xcb_peer(xcb))
        return
    folder = Path(os.environ["XDG_RUNTIME_DIR"]) / "pronis-window"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise SystemExit("Expected a private window runtime directory")
    if mode == "disarm":
        for name in ("selected", "admitted"):
            (folder / name).unlink(missing_ok=True)
    elif mode in ("gnome", "hyprland"):
        register_compositor(folder, os.environ, mode)
    elif mode == "register":
        # Old generated desktop entries may still include GNOME. Never let
        # those bypass the compositor check or compete with the GNOME unit.
        if set(os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")) & {"kde", "cinnamon", "x-cinnamon"}:
            register(folder, os.environ)
    elif mode == "launch":
        env = launch_env(folder, os.environ)
        if env:
            os.execve("/usr/bin/python3", ["/usr/bin/python3", "window.py"], env)
    elif mode == "broker":
        broker = Broker(control)
        previous = None
        while True:
            status = tick(folder, broker)
            if status != previous:
                subprocess.run(["systemd-notify", "--status=" + status], timeout=5, check=True)
                previous = status
            time.sleep(2)
    else:
        raise SystemExit("expected gnome, hyprland, register, broker or launch")


if __name__ == "__main__":
    main(sys.argv[1])
