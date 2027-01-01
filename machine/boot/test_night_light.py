"""night_light.py starts with the box, before anyone logs in, so it must never be what
starts Plasma's activity manager: started without a display it crashes, D-Bus keeps the
failed start pending for 120 s, and the desktop that logs in meanwhile stays black."""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

PYTHON = "/usr/bin/python3"  # the unit's python: the engine venv has no gi
SCRIPT = Path(__file__).with_name("night_light.py")

pytestmark = pytest.mark.skipif(
    not shutil.which("dbus-daemon") or not os.access(PYTHON, os.X_OK)
    or subprocess.run([PYTHON, "-c", "from gi.repository import Gio"], capture_output=True, check=False).returncode != 0,
    reason="needs dbus-daemon and the system python's gi")

FAKE_PLASMA = '''
import sys
from gi.repository import Gio, GLib
XML = """<node>
<interface name="org.kde.ActivityManager.Activities">
<method name="CurrentActivity"><arg type="s" direction="out"/></method>
<method name="ActivityName"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
</interface>
<interface name="org.kde.KWin.NightLight"><method name="inhibit"><arg type="u" direction="out"/></method></interface>
</node>"""
ANSWERS = {"CurrentActivity": ("(s)", ("id-1",)), "ActivityName": ("(s)", ("vlc",)), "inhibit": ("(u)", (7,))}
def call(_bus, _sender, _path, _iface, method, _args, invocation):
    if method == "inhibit":
        open(sys.argv[1], "w").close()
    invocation.return_value(GLib.Variant(*ANSWERS[method]))
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
activities, night_light = Gio.DBusNodeInfo.new_for_xml(XML).interfaces
bus.register_object("/ActivityManager/Activities", activities, call, None, None)
bus.register_object("/org/kde/KWin/NightLight", night_light, call, None, None)
for name in ("org.kde.KWin", "org.kde.ActivityManager"):
    Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)
GLib.MainLoop().run()
'''


def wait_for(path: Path, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end and not path.exists():
        time.sleep(0.05)
    return path.exists()


def test_waits_for_plasma_instead_of_starting_it(tmp_path):
    services, started, inhibited = tmp_path / "services", tmp_path / "started", tmp_path / "inhibited"
    services.mkdir()
    (services / "am.service").write_text(
        f"[D-BUS Service]\nName=org.kde.ActivityManager\nExec=/usr/bin/touch {started}\n")
    (tmp_path / "bus.conf").write_text(
        f"<busconfig><type>session</type><listen>unix:path={tmp_path}/bus</listen>"
        f"<servicedir>{services}</servicedir><policy context='default'><allow send_destination='*'/>"
        "<allow eavesdrop='true'/><allow own='*'/></policy></busconfig>")
    (tmp_path / "night-light.json").write_text(json.dumps({"off_in_activities": ["vlc"]}))
    (tmp_path / "plasma.py").write_text(FAKE_PLASMA)
    env = os.environ | {"DBUS_SESSION_BUS_ADDRESS": f"unix:path={tmp_path}/bus",
                        "PRONIS_NIGHT_LIGHT_FILE": str(tmp_path / "night-light.json")}
    procs = [subprocess.Popen(["dbus-daemon", "--nofork", f"--config-file={tmp_path}/bus.conf"])]
    try:
        assert wait_for(tmp_path / "bus", 5)
        night_light = subprocess.Popen([PYTHON, str(SCRIPT)], env=env)
        procs.append(night_light)
        assert not wait_for(started, 1), "night_light.py started the activity manager"
        assert night_light.poll() is None

        procs.append(subprocess.Popen([PYTHON, str(tmp_path / "plasma.py"), str(inhibited)], env=env))
        assert wait_for(inhibited, 5), "night light was not suspended once Plasma was up"
    finally:
        for proc in reversed(procs):
            proc.terminate()
            proc.wait(5)
