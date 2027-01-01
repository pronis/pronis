#!/usr/bin/env python3
"""Night light off in chosen Plasma activities, on everywhere else.

Plasma has no per-activity night light. KWin offers `NightLight.inhibit()`, which
suspends it until `uninhibit(cookie)` or until the caller leaves the bus, so this holds
the inhibit while the current activity is one the owner listed and drops it on the
switch away. Stopping the service gives night light back.

The list is the box's own: `~/.config/pronis/night-light.json`, `{"off_in_activities":
["vlc"]}` (activity names as Plasma shows them), read on every switch. The unit does
not start without that file, so this is off on every box that has not asked for it.

Runs on the system python, like `surface/window/`: it needs gi for a D-Bus
connection that outlives one call, and the engine venv has none.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from machine.pronis_env import env as pronis_env, home as pronis_home  # noqa: E402

CONFIG = os.path.expanduser(pronis_env("PRONIS_NIGHT_LIGHT_FILE") or str(pronis_home("config") / "night-light.json"))
ACTIVITIES = ("org.kde.ActivityManager", "/ActivityManager/Activities", "org.kde.ActivityManager.Activities")
NIGHT_LIGHT = ("org.kde.KWin", "/org/kde/KWin/NightLight", "org.kde.KWin.NightLight")


def off_in() -> set[str]:
    """The activity names night light is suspended in. A file that cannot be read
    leaves night light alone (an empty set) and says so in the journal."""
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            names = json.load(fh).get("off_in_activities")
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, AttributeError) as exc:
        print(f"night-light: cannot read {CONFIG}: {exc}", file=sys.stderr)
        return set()
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        print(f"night-light: {CONFIG}: off_in_activities must be a list of names", file=sys.stderr)
        return set()
    return set(names)


class Holder:
    def __init__(self, bus):
        self.bus = bus
        self.cookie = None

    def call(self, target, method, args=None, reply=None):
        # NO_AUTO_START: this runs from boot, before login. Starting the activity manager
        # without a display crashes it, and the start D-Bus then keeps pending for 120 s
        # leaves the desktop black.
        out = self.bus.call_sync(*target, method, args, GLib.VariantType(reply) if reply else None,
                                 Gio.DBusCallFlags.NO_AUTO_START, -1, None)
        return out.unpack() if reply else None

    def apply(self, activity_id: str) -> None:
        name = self.call(ACTIVITIES, "ActivityName", GLib.Variant("(s)", (activity_id,)), "(s)")[0]
        want = name in off_in()
        # shortcut: a KWin restart drops the inhibit unseen; it comes back on the next switch.
        if want and self.cookie is None:
            self.cookie = self.call(NIGHT_LIGHT, "inhibit", None, "(u)")[0]
        elif not want and self.cookie is not None:
            self.call(NIGHT_LIGHT, "uninhibit", GLib.Variant("(u)", (self.cookie,)))
            self.cookie = None
        print(f"night-light: activity {name!r}: {'suspended' if want else 'normal'}", flush=True)


def main() -> int:
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    holder = Holder(bus)
    bus.signal_subscribe(ACTIVITIES[0], ACTIVITIES[2], "CurrentActivityChanged", ACTIVITIES[1],
                         None, Gio.DBusSignalFlags.NONE,
                         lambda *a: holder.apply(a[5].unpack()[0]))
    loop = GLib.MainLoop()
    status = 0

    def plasma_up(*_):
        nonlocal status
        try:
            holder.apply(holder.call(ACTIVITIES, "CurrentActivity", None, "(s)")[0])
        except GLib.Error as exc:
            print(f"night-light: {exc.message}", file=sys.stderr)
            status = 1  # systemd starts it again
            loop.quit()

    Gio.bus_watch_name_on_connection(bus, ACTIVITIES[0], Gio.BusNameWatcherFlags.NONE, plasma_up, None)
    loop.run()
    return status


if __name__ == "__main__":
    sys.exit(main())
