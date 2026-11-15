"""The `bluetooth` tool against a fake `bluetoothctl` whose output is copied from BlueZ 5.85."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from background import plugin  # noqa: E402,F401 - the plugin is what registers the tool
from background.bluetooth_tool import BluetoothTool, match  # noqa: E402
from openjarvis.core.registry import ToolRegistry  # noqa: E402

PAIRED = [("00:00:5E:00:53:01", "Fairbuds XL"), ("00:00:5E:00:53:02", "ARMOR PLUS"),
          ("00:00:5E:00:53:03", "Fairbuds"), ("00:00:5E:00:53:04", "Mpow Swift")]


class FakeCtl:
    """bluetoothctl as BlueZ answers it; `refuse` leaves a connect failing with exit 0, as it does."""

    def __init__(self, connected=(), refuse=False):
        self.connected = set(connected)
        self.refuse = refuse
        self.calls: list[list[str]] = []

    def __call__(self, argv, **kwargs):
        assert argv[0] == "bluetoothctl"
        args = argv[1:]
        self.calls.append(args)
        out = ""
        if args[:1] == ["devices"]:
            rows = PAIRED if args[1] == "Paired" else [d for d in PAIRED if d[0] in self.connected]
            out = "".join(f"Device {mac} {name}\n" for mac, name in rows)
        elif args[0] == "connect":
            if self.refuse:
                out = f"Attempting to connect to {args[1]}\nFailed to connect: org.bluez.Error.Failed br-connection-page-timeout\n"
            else:
                self.connected.add(args[1])
                out = "Connection successful\n"
        elif args[0] == "disconnect":
            self.connected.discard(args[1])
            out = "Successful disconnected\n"
        return subprocess.CompletedProcess(argv, 0, out, "")


def test_the_plugin_registers_it():
    assert ToolRegistry.get("bluetooth") is BluetoothTool


def test_a_name_matches_by_word_prefix_and_never_a_longer_name_s_sibling():
    assert PAIRED  # the population every match below runs over
    assert match("fairbud xl", PAIRED) == [PAIRED[0]]
    assert match("Fairbuds", PAIRED) == [PAIRED[2]]  # exact beats the prefix hit on Fairbuds XL
    assert match("armor plus", PAIRED) == [PAIRED[1]]
    assert match("armor", PAIRED) == [PAIRED[1]]
    assert match("00:00:5e:00:53:02", PAIRED) == [PAIRED[1]]
    assert match("fair", PAIRED) == [PAIRED[0], PAIRED[2]]
    assert match("bose", PAIRED) == [] and match("  ", PAIRED) == []


def test_list_says_which_are_connected():
    result = BluetoothTool(run=FakeCtl(connected={"00:00:5E:00:53:02"})).execute()
    assert result.success
    assert result.content.splitlines() == [
        "Paired Bluetooth devices:", "- Fairbuds XL (not connected)", "- ARMOR PLUS (connected)",
        "- Fairbuds (not connected)", "- Mpow Swift (not connected)"]


def test_connect_powers_on_connects_and_checks_the_device_s_own_state():
    ctl = FakeCtl()
    result = BluetoothTool(run=ctl).execute(action="connect", device="fairbud xl")
    assert result.success and result.content == "Fairbuds XL is connected."
    assert ["power", "on"] in ctl.calls and ["connect", "00:00:5E:00:53:01"] in ctl.calls


def test_a_connect_bluez_refused_with_exit_0_is_a_failure_with_its_reason():
    result = BluetoothTool(run=FakeCtl(refuse=True)).execute(action="connect", device="armor plus")
    assert not result.success
    assert "ARMOR PLUS did not connect: Failed to connect: org.bluez.Error.Failed br-connection-page-timeout" in result.content


def test_an_ambiguous_name_connects_nothing():
    ctl = FakeCtl()
    result = BluetoothTool(run=ctl).execute(action="connect", device="fair")
    assert not result.success and "Fairbuds XL, Fairbuds" in result.content
    assert not any(c[0] == "connect" for c in ctl.calls)


def test_disconnect_and_already_states():
    ctl = FakeCtl(connected={"00:00:5E:00:53:01"})
    tool = BluetoothTool(run=ctl)
    assert tool.execute(action="connect", device="fairbuds xl").content == "Fairbuds XL was already connected."
    assert tool.execute(action="disconnect", device="fairbuds xl").content == "Fairbuds XL is disconnected."


def test_no_bluetoothctl_and_bad_arguments_are_said():
    def missing(argv, **kw):
        raise FileNotFoundError(argv[0])
    assert "not installed" in BluetoothTool(run=missing).execute().content
    assert not BluetoothTool(run=FakeCtl()).execute(action="pair").success
    assert "needs `device`" in BluetoothTool(run=FakeCtl()).execute(action="connect").content
