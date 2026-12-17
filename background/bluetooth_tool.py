"""The `bluetooth` tool: list, connect and disconnect the devices this box has paired.

Devices are found by the name BlueZ already holds for each pairing, so nothing about
the owner's speaker or headset lives here: "connect my Fairbuds XL" matches the paired
device called "Fairbuds XL" on his box, and a friend's box matches its own. Pairing a
new device stays a hand step (it needs the device put in pairing mode in person).

`bluetoothctl` is the client BlueZ ships, so this adds no dependency; it talks to the
system bus, which the gateway's user unit reaches.
"""

from __future__ import annotations

import re
import subprocess
from typing import Any, Callable

from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

ACTIONS = ("list", "connect", "disconnect")
#: A headset answers a connect in 2 to 6 s; one that is off or out of range fails at ~5 s.
CONNECT_TIMEOUT_S = 20
LIST_TIMEOUT_S = 10
_DEVICE = re.compile(r"^Device ((?:[0-9A-F]{2}:){5}[0-9A-F]{2}) (.+)$", re.MULTILINE)
_MAC = re.compile(r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def match(query: str, devices: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The paired devices `query` names: an address or exact name wins, else every device
    where each query word starts one of its name's words ("fairbud xl" is "Fairbuds XL",
    not "Fairbuds")."""
    if _MAC.match(query.strip()):
        return [d for d in devices if d[0] == query.strip().upper()]
    wanted = _words(query)
    if not wanted:
        return []
    exact = [d for d in devices if _words(d[1]) == wanted]
    if exact:
        return exact
    return [d for d in devices if all(any(n.startswith(w) for n in _words(d[1])) for w in wanted)]


@ToolRegistry.register("bluetooth")
class BluetoothTool(BaseTool):
    """Connect the owner's paired Bluetooth devices by name, from a chat."""

    tool_id = "bluetooth"
    group = "This computer"

    def __init__(self, *, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
        self._run = run

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="bluetooth",
            description=(
                "The Bluetooth devices paired with this computer (speakers, headsets, earbuds,"
                " keyboards). Call it for \"connect my speaker\", \"switch to my headset\","
                " \"disconnect the earbuds\", \"what is connected\". `list` names every paired"
                " device and whether it is connected; `connect` or `disconnect` takes `device`,"
                " a name as the list shows it or part of one. A name that matches two devices"
                " connects neither and lists both: ask which. It cannot pair a new device:"
                " that is done once by hand in the system's Bluetooth settings."
            ),
            parameters={"type": "object", "properties": {
                "action": {"type": "string", "enum": list(ACTIONS),
                           "description": "list, connect or disconnect. Default list."},
                "device": {"type": "string",
                           "description": "For connect and disconnect: the device's name, or part of it."},
            }},
            category="system",
            timeout_seconds=CONNECT_TIMEOUT_S + LIST_TIMEOUT_S,
        )

    def _ctl(self, *args: str, timeout: float = LIST_TIMEOUT_S) -> subprocess.CompletedProcess:
        return self._run(["bluetoothctl", *args], capture_output=True, text=True, timeout=timeout)

    def _devices(self, which: str) -> list[tuple[str, str]]:
        return _DEVICE.findall(self._ctl("devices", which).stdout)

    def execute(self, **params: Any) -> ToolResult:
        action = str(params.get("action") or "list").strip().lower()
        if action not in ACTIONS:
            return _fail(f"action must be one of {', '.join(ACTIONS)}")
        try:
            paired = self._devices("Paired")
            if not paired:
                return _fail("no Bluetooth device is paired with this computer (or Bluetooth is off"
                             " or absent); pair one by hand in the system's Bluetooth settings")
            connected = {mac for mac, _ in self._devices("Connected")}
            if action == "list":
                lines = [f"- {name} ({'connected' if mac in connected else 'not connected'})"
                         for mac, name in paired]
                return ToolResult(tool_name="bluetooth", success=True,
                                  content="Paired Bluetooth devices:\n" + "\n".join(lines))
            query = str(params.get("device") or "").strip()[:100]
            if not query:
                return _fail(f"{action} needs `device`: one of " + ", ".join(n for _, n in paired))
            found = match(query, paired)
            if not found:
                return _fail(f"no paired device matches {query!r}; paired: " + ", ".join(n for _, n in paired))
            if len(found) > 1:
                return _fail(f"{query!r} matches {len(found)} devices, nothing was done: "
                             + ", ".join(n for _, n in found) + ". Ask the owner which.")
            ((mac, name),) = found
            if (mac in connected) == (action == "connect"):
                state = "connected" if action == "connect" else "not connected"
                return ToolResult(tool_name="bluetooth", success=True, content=f"{name} was already {state}.")
            if action == "connect":
                self._ctl("power", "on")
            done = self._ctl(action, mac, timeout=CONNECT_TIMEOUT_S)
            # bluetoothctl exits 0 on some failures, so the device's own state is the answer.
            now = mac in {m for m, _ in self._devices("Connected")}
        except FileNotFoundError:
            return _fail("bluetoothctl is not installed on this computer (package bluez)")
        except subprocess.TimeoutExpired:
            return _fail(f"Bluetooth did not answer within {CONNECT_TIMEOUT_S} s; is the device on and near?")
        if now == (action == "connect"):
            return ToolResult(tool_name="bluetooth", success=True,
                              content=f"{name} is {'connected' if now else 'disconnected'}.")
        reason = (done.stdout + done.stderr).strip().splitlines()
        return _fail(f"{name} did not {action}: {reason[-1] if reason else 'no reason given'}."
                     + (" Is it switched on, near, and not held by another device?" if action == "connect" else ""))


def _fail(message: str) -> ToolResult:
    return ToolResult(tool_name="bluetooth", content=message, success=False)
