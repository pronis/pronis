"""One private local decision per isolated process. Nothing from the socket goes to GTK."""

import json
import os
import subprocess
import sys
from pathlib import Path


class Unavailable(Exception):
    pass


def ask(live, kind, **data):
    env = {k: os.environ[k] for k in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "LANG",
           "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if k in os.environ}
    if not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        raise Unavailable
    env.update(HOME=str(Path.home()), PATH="/usr/bin:/bin")
    raw = json.dumps(dict(kind=kind, **data)).encode()
    if not live():
        return None
    with subprocess.Popen(["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve())],
                          env=env, cwd="/", stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as child:
        try:
            while live():
                try:
                    output, _ = child.communicate(raw, timeout=.25)
                except subprocess.TimeoutExpired:
                    raw = None
                    continue
                if child.returncode or len(output) > 32768:
                    raise Unavailable
                return json.loads(output)
        finally:
            if child.poll() is None:
                child.kill()
    return None


def present(window, request):
    Gtk, Adw, GLib, Pango = window.toolkit()
    loop = GLib.MainLoop()
    result = None

    def finish(value):
        nonlocal result
        result = value
        loop.quit()

    desktop = window.Desktop(Gtk, Adw, GLib, Pango)
    if request["kind"] == "pick":
        item = window.assistant.Location(**request["item"])
        desktop.picker = window.Picker(desktop, request["name"], item, finish)
        # A standalone Adw.Dialog unmaps without emitting the embedded “closed” signal.
        desktop.picker.dialog.connect("unmap", lambda *_: finish(desktop.picker.selection))
        desktop.picker.dialog.present(None)
    else:
        desktop.window.set_default_size(520, 560)
        desktop.window.connect("close-request", lambda *_: finish(None))
        desktop.page(request["title"], request["body"])
        for row in request["rows"]:
            desktop.row("Check these details", window.assistant.Location(**row))
        for note in request["notes"]:
            desktop.text(note)
        if request["kind"] == "card":
            desktop.content.append(desktop.label(request["document"], "monospace"))
        if request["kind"] == "confirm":
            desktop.button("cancel", "Cancel", lambda: finish(None))
        desktop.button(request["name"], request["label"], lambda: finish(True), True)
        desktop.window.present()
    loop.run()
    desktop.window.destroy()
    return result


if __name__ == "__main__":
    os.umask(0o077)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from pronis_recovery import window
    print(json.dumps(present(window, json.load(sys.stdin))))
