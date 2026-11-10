"""install.sh writes the D-Bus claim that decides who owns the desktop's
notification name. A fake `systemctl` on PATH keeps the test off the real
user manager.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "machine" / "boot" / "install.sh"


def _run(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    systemctl = fakebin / "systemctl"
    systemctl.write_text("#!/bin/sh\nexit 0\n")
    systemctl.chmod(0o755)
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["PATH"] = f"{fakebin}:{env['PATH']}"
    env.pop("XDG_CONFIG_HOME", None)
    env.pop("XDG_DATA_HOME", None)
    result = subprocess.run(
        ["sh", str(INSTALL)], env=env, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    return home


def test_the_notification_name_is_claimed_for_this_box(tmp_path: Path) -> None:
    home = _run(tmp_path)
    claim = home / ".local/share/dbus-1/services/org.freedesktop.Notifications.service"
    assert claim.is_file(), "the bus would activate dunst or plasma instead"
    text = claim.read_text()
    assert "Name=org.freedesktop.Notifications" in text
    assert "SystemdService=hai-surface.service" in text


def test_the_claim_names_this_boxs_own_home_since_a_service_file_has_no_percent_h(
    tmp_path: Path,
) -> None:
    home = _run(tmp_path)
    claim = home / ".local/share/dbus-1/services/org.freedesktop.Notifications.service"
    exec_line = next(l for l in claim.read_text().splitlines() if l.startswith("Exec="))
    path = exec_line.removeprefix("Exec=")
    # The checkout this script was run from, which on a real box is under $HOME
    # and in this test is the repo itself: a .service file has no %h, so the
    # Exec line has to carry a real path, and the right one is the binary's.
    assert path == str(ROOT / "hai-surface/.venv/bin/hai-surface"), path
    assert "%h" not in path and "$HOME" not in path


def test_every_unit_in_the_repo_reaches_the_managers_directory(tmp_path: Path) -> None:
    home = _run(tmp_path)
    installed = {p.name for p in (home / ".config/systemd/user").iterdir()}
    # `units/*` is a glob, so a dotted sibling (`.claude/`) is not a unit and
    # never reaches the manager; the comparison has to skip it the same way.
    units = {p.name for p in (ROOT / "machine/boot/units").iterdir() if not p.name.startswith(".")}
    assert units, "the units directory is empty; the rest of this asserts nothing"
    assert installed == units



SLEEP_UNITS = ("hai-llama-server.service", "hai-llama-embed.service")
PROXIES = ("hai-llama-proxy.service", "hai-llama-embed-proxy.service")


def _llama(tmp_path: Path, help_text: str) -> None:
    binary = tmp_path / "home/Documents/GitHub/llama.cpp/build-vulkan/bin/llama-server"
    binary.parent.mkdir(parents=True)
    binary.write_text(f"#!/bin/sh\necho '{help_text}'\n")
    binary.chmod(0o755)


def test_load_when_needed_is_on_by_default_where_the_build_knows_the_flag(tmp_path: Path) -> None:
    _llama(tmp_path, "--sleep-idle-seconds SECONDS  number of seconds of idleness")
    home = _run(tmp_path)
    for unit in SLEEP_UNITS:
        conf = home / f".config/systemd/user/{unit}.d/sleep.conf"
        assert '"LLAMA_SLEEP_ARGS=--sleep-idle-seconds 90"' in conf.read_text(), unit
    for name in PROXIES:
        proxy = home / f".config/systemd/user/{name}.d/sleep.conf"
        assert '"LLAMA_PROXY_ARGS=--exit-idle-time=60"' in proxy.read_text(), name


def test_a_box_that_already_sleeps_gets_the_proxy_idle_exit_too(tmp_path: Path) -> None:
    """A box installed before the proxy exited on idle keeps its server sleep.conf; the
    proxy's drop-in follows that choice so the upgrade does not need the cockpit."""
    _llama(tmp_path, "--sleep-idle-seconds SECONDS")
    conf = tmp_path / "home/.config/systemd/user/hai-llama-server.service.d/sleep.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text('[Service]\nEnvironment="LLAMA_SLEEP_ARGS=--sleep-idle-seconds 300"\n')
    home = _run(tmp_path)
    for name in PROXIES:
        proxy = home / f".config/systemd/user/{name}.d/sleep.conf"
        assert '"LLAMA_PROXY_ARGS=--exit-idle-time=60"' in proxy.read_text(), name


def test_an_older_build_gets_no_sleep_flag_so_its_backend_still_starts(tmp_path: Path) -> None:
    _llama(tmp_path, "--slots  expose slots monitoring endpoint")
    home = _run(tmp_path)
    assert not list((home / ".config/systemd/user").glob("*.d/sleep.conf"))


def test_the_owners_choice_survives_a_reinstall(tmp_path: Path) -> None:
    """The cockpit's "off" is an explicit empty drop-in, and a re-run never turns it on."""
    _llama(tmp_path, "--sleep-idle-seconds SECONDS")
    off = "[Service]\nEnvironment=LLAMA_SLEEP_ARGS=\n"
    for unit in SLEEP_UNITS:
        conf = tmp_path / f"home/.config/systemd/user/{unit}.d/sleep.conf"
        conf.parent.mkdir(parents=True)
        conf.write_text(off)
    home = _run(tmp_path)
    for unit in SLEEP_UNITS:
        assert (home / f".config/systemd/user/{unit}.d/sleep.conf").read_text() == off
    for name in PROXIES:
        assert not (home / f".config/systemd/user/{name}.d/sleep.conf").exists(), name

if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-q"]))


def test_the_bridge_template_runs_the_binary_the_bridge_runner_installs() -> None:
    unit = (ROOT / "machine/boot/units/hai-bridge@.service").read_text()
    # hai-texting's bridge_run.bridge_dir(): the directory enable writes the binary
    # and config into, one per network, named by the instance (%i).
    here = "%h/.local/share/hai-texting/bridges/%i"
    assert f"ConditionPathExists={here}/config.yaml" in unit
    assert f"WorkingDirectory={here}" in unit
    assert f"ExecStart={here}/mautrix-%i -c config.yaml" in unit
    assert "PartOf=hai.target" in unit and "WantedBy=hai.target" in unit
    readme = (ROOT / "machine/boot/README.md").read_text()
    assert "`hai-bridge@<net>.service`" in readme


def _bridge_wait(tmp_path: Path, nm_state: str) -> int:
    """Run the template's network wait against a fake nmcli printing `nm_state`."""
    unit = (ROOT / "machine/boot/units/hai-bridge@.service").read_text()
    pre = [l for l in unit.splitlines() if l.startswith("ExecStartPre=")]
    assert len(pre) == 1, pre
    prefix = "ExecStartPre=-/usr/bin/timeout 60 sh -c '"
    assert pre[0].startswith(prefix) and pre[0].endswith("'"), pre[0]
    # systemd unescapes $$ to $ before running the command.
    script = pre[0][len(prefix) : -1].replace("$$", "$")
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    (fake / "nmcli").write_text(f"#!/bin/sh\necho '{nm_state}'\n")
    (fake / "nmcli").chmod(0o755)
    env = {**os.environ, "PATH": f"{fake}:/usr/bin:/bin"}
    return subprocess.run(["timeout", "3", "sh", "-c", script], env=env).returncode


def test_the_bridge_waits_for_global_connectivity_not_a_local_link(tmp_path: Path) -> None:
    # 2026-10-16 cold boot: tailscale0 put NetworkManager at CONNECTED_LOCAL 3 s
    # before Wi-Fi, nm-online passed at once and mautrix-slack failed DNS at login.
    assert _bridge_wait(tmp_path, "connected (local only)") == 124
    assert _bridge_wait(tmp_path, "connected (site only)") == 124
    assert _bridge_wait(tmp_path, "connected") == 0


def test_every_socket_starts_a_proxy_not_the_server_behind_it() -> None:
    """A socket starts the service it names, else the one of its own name; a server there
    cannot take the socket and, StopWhenUnneeded, is stopped as soon as it starts."""
    units = ROOT / "machine/boot/units"
    sockets = sorted(units.glob("*.socket"))
    assert sockets
    for socket in sockets:
        named = re.search(r"^Service=(\S+)$", socket.read_text(), re.M)
        started = named[1] if named else socket.stem + ".service"
        assert "systemd-socket-proxyd" in (units / started).read_text(), socket.name


def test_the_whisper_chain_is_socket_then_proxy_then_a_stop_when_unneeded_worker() -> None:
    units = ROOT / "machine/boot/units"
    socket = (units / "hai-whisper.socket").read_text()
    proxy = (units / "hai-whisper-proxy.service").read_text()
    worker = (units / "hai-whisper.service").read_text()
    assert "ListenStream=127.0.0.1:18714" in socket and "WantedBy=hai.target" in socket
    assert "Requires=hai-whisper.service" in proxy and "After=hai-whisper.service" in proxy
    assert "systemd-socket-proxyd --exit-idle-time=300 127.0.0.1:18715" in proxy
    assert "StopWhenUnneeded=yes" in worker and "Type=exec" in worker
    assert "hai-voice/.venv/bin/hai-whisper serve-transcribe" in worker
    assert "wait-healthy.sh http://127.0.0.1:18715/health" in worker
    # The proxy idles out first and takes the worker with it; a worker gone first would strand
    # a live proxy with no backend.
    proxy_idle = int(re.search(r"--exit-idle-time=(\d+)", proxy)[1])
    worker_idle = int(re.search(r"HAI_WHISPER_IDLE_S=(\d+)", worker)[1])
    assert worker_idle > proxy_idle
