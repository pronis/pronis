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

sys.path.insert(0, str(ROOT))
from machine.install.migrate_pronis import LEGACY_NAME  # noqa: E402


def _run(tmp_path: Path, *args: str) -> Path:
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
        ["sh", str(INSTALL), *args], env=env, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    return home


def test_the_notification_name_is_claimed_for_this_box(tmp_path: Path) -> None:
    home = _run(tmp_path)
    claim = home / ".local/share/dbus-1/services/org.freedesktop.Notifications.service"
    assert claim.is_file(), "the bus would activate dunst or plasma instead"
    text = claim.read_text()
    assert "Name=org.freedesktop.Notifications" in text
    assert "SystemdService=pronis-surface.service" in text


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
    assert path == str(ROOT / "surface/.venv/bin/pronis-surface"), path
    assert "%h" not in path and "$HOME" not in path


def test_every_unit_in_the_repo_reaches_the_managers_directory(tmp_path: Path) -> None:
    home = _run(tmp_path)
    installed = {p.name for p in (home / ".config/systemd/user").iterdir()}
    # `units/*` is a glob, so a dotted sibling (`.claude/`) is not a unit and
    # never reaches the manager; the comparison has to skip it the same way.
    units = {p.name for p in (ROOT / "machine/boot/units").iterdir() if not p.name.startswith(".")}
    assert units, "the units directory is empty; the rest of this asserts nothing"
    assert installed == units



SLEEP_UNITS = ("pronis-llama-server.service", "pronis-llama-embed.service")
PROXIES = ("pronis-llama-proxy.service", "pronis-llama-embed-proxy.service")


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
    conf = tmp_path / "home/.config/systemd/user/pronis-llama-server.service.d/sleep.conf"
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
    socket = (units / "pronis-whisper.socket").read_text()
    proxy = (units / "pronis-whisper-proxy.service").read_text()
    worker = (units / "pronis-whisper.service").read_text()
    assert "ListenStream=127.0.0.1:18714" in socket and "WantedBy=pronis.target" in socket
    assert "Requires=pronis-whisper.service" in proxy and "After=pronis-whisper.service" in proxy
    assert "systemd-socket-proxyd --exit-idle-time=300 127.0.0.1:18715" in proxy
    assert "StopWhenUnneeded=yes" in worker and "Type=exec" in worker
    assert "voice/.venv/bin/pronis-whisper serve-transcribe" in worker
    assert "wait-healthy.sh http://127.0.0.1:18715/health" in worker
    # The proxy idles out first and takes the worker with it; a worker gone first would strand
    # a live proxy with no backend.
    proxy_idle = int(re.search(r"--exit-idle-time=(\d+)", proxy)[1])
    worker_idle = int(re.search(r"PRONIS_WHISPER_IDLE_S=(\d+)", worker)[1])
    assert worker_idle > proxy_idle


def test_an_alias_line_links_the_unit_under_its_second_name(tmp_path: Path) -> None:
    boot = tmp_path / "tree/machine/boot"
    (boot / "units").mkdir(parents=True)
    (boot / "install.sh").write_text(INSTALL.read_text())
    unit = boot / "units/pronis-x.service"
    unit.write_text("[Service]\nExecStart=/bin/true\n[Install]\nAlias=other-x.service other-y.service\n")
    (boot / "units/pronis-plain.service").write_text("[Service]\nExecStart=/bin/true\n")
    (boot / "units/pronis-llama-server.service").write_text("[Service]\nExecStart=/bin/true\n")
    home = tmp_path / "home"
    home.mkdir()
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    (fakebin / "systemctl").write_text("#!/bin/sh\nexit 0\n")
    (fakebin / "systemctl").chmod(0o755)
    env = {**os.environ, "HOME": str(home), "PATH": f"{fakebin}:{os.environ['PATH']}"}
    env.pop("XDG_CONFIG_HOME", None)
    env.pop("XDG_DATA_HOME", None)
    done = subprocess.run(["sh", str(boot / "install.sh")], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    dest = home / ".config/systemd/user"
    assert os.readlink(dest / "pronis-x.service") == str(unit.resolve())
    for name in ("other-x.service", "other-y.service"):
        # Relative: an alias link leaving the folder would have systemd load the file as a second unit.
        assert os.readlink(dest / name) == "pronis-x.service", name
    assert sorted(p.name for p in dest.iterdir() if p.is_symlink()) == [
        "other-x.service", "other-y.service", "pronis-llama-server.service", "pronis-plain.service", "pronis-x.service"]


def test_install_keeps_scheduler_and_observer_masks_and_local_units(tmp_path):
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    for unit in ("pronis-scheduler.timer", "pronis-observe.service"):
        (units / unit).symlink_to("/dev/null")
    for unit in ("pronis-scheduler.service", "pronis-observe.timer"):
        (units / unit).write_text("local")
    _run(tmp_path)
    for unit in ("pronis-scheduler.timer", "pronis-observe.service"):
        assert os.readlink(units / unit) == "/dev/null"
    for unit in ("pronis-scheduler.service", "pronis-observe.timer"):
        assert (units / unit).read_text() == "local"
    assert not (units / "pronis.target.wants/pronis-observe.timer").exists()


def test_only_first_setup_connects_the_observer_to_the_target(tmp_path):
    home = _run(tmp_path, "--new-box")
    timer = home / ".config/systemd/user/pronis.target.wants/pronis-observe.timer"
    assert timer.resolve() == ROOT / "machine/boot/units/pronis-observe.timer"
    state = home / ".local/state/pronis/observe-timer"
    assert state.read_text().strip() == "trial"
    timer.unlink()
    (tmp_path / "bin/systemctl").unlink()
    (tmp_path / "bin").rmdir()
    _run(tmp_path)
    assert not timer.exists() and state.read_text().strip() == "trial"


def test_full_setup_decides_before_it_writes_box_state(tmp_path):
    script = (ROOT / "machine/install/install.sh").read_text()
    assert "--is-new" in script and script.index("--is-new") < script.index(" --bridge\n")
    assert 'run "sh $ROOT/machine/boot/install.sh$OBSERVER_SETUP"' in script
    # Setup runs on system Python before an engine venv is available.
    # A copy outside the checkout: on a box whose scheduler has run, the real script sits
    # beside jobs_status.json and jobs.local.toml, which it rightly reads as an old box.
    copy = tmp_path / "checkout"
    for rel in ("background/observe_timer.py", "machine/install/migrate_pronis.py", "machine/box_paths.py"):
        (copy / rel).parent.mkdir(parents=True, exist_ok=True)
        (copy / rel).write_bytes((ROOT / rel).read_bytes())
    is_new = [sys.executable, "-ES", str(copy / "background/observe_timer.py"), "--is-new"]
    check = [sys.executable, "-ES", str(ROOT / "background/observe_timer.py"), "--is-new"]
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"}
    assert subprocess.run(is_new, env=env).returncode == 0
    previous = tmp_path / ".local/state/pronis"
    previous.mkdir(parents=True)
    (previous / "setup-head").touch()
    assert subprocess.run(is_new, env=env).returncode != 0
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    env["HOME"] = str(fresh)
    assert subprocess.run(is_new, env=env).returncode == 0
    units = fresh / ".config/systemd/user"
    units.mkdir(parents=True)
    for unit in ("pronis-scheduler.timer", "pronis-scheduler.service", "pronis-observe.timer", "pronis-observe.service"):
        (units / unit).symlink_to(ROOT / "machine/boot/units" / unit)
    assert subprocess.run([*check[:-1], "--new-box"], env=env).returncode == 0
    assert (fresh / ".local/state/pronis/observe-timer").read_text().strip() == "trial"


def test_relocated_scheduler_links_are_repaired_but_custom_links_survive(tmp_path):
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    old = tmp_path / "old checkout"
    link = tmp_path / "home/.local/share/pronis/root"
    link.parent.mkdir(parents=True)
    link.symlink_to(old)  # the timer is dangling; the service file still exists
    shipped = old / "machine/boot/units"
    shipped.mkdir(parents=True)
    (shipped / "pronis-scheduler.service").touch()
    for unit in ("pronis-scheduler.service", "pronis-scheduler.timer", "pronis-observe.timer"):
        (units / unit).symlink_to(shipped / unit)
    custom = tmp_path / "custom/machine/boot/units/pronis-observe.service"
    (units / custom.name).symlink_to(custom)
    _run(tmp_path)
    for unit in ("pronis-scheduler.service", "pronis-scheduler.timer", "pronis-observe.timer"):
        assert (units / unit).resolve() == ROOT / "machine/boot/units" / unit
    assert (units / custom.name).readlink() == custom


def test_old_target_proves_the_previous_checkout_after_sync_moved_root(tmp_path):
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    old = tmp_path / "gone/machine/boot/units"
    for unit in ("pronis.target", "pronis-scheduler.timer"):
        (units / unit).symlink_to(old / unit)
    link = tmp_path / "home/.local/share/pronis/root"
    link.parent.mkdir(parents=True)
    link.symlink_to(ROOT)
    _run(tmp_path)
    assert (units / "pronis-scheduler.timer").resolve() == ROOT / "machine/boot/units/pronis-scheduler.timer"


def test_private_legacy_schedules_survive_setup_without_a_parallel_unit(tmp_path):
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    private = tmp_path / "private/machine/boot/units"
    private.mkdir(parents=True)
    links = {f"{LEGACY_NAME}-scheduler.service": private / f"{LEGACY_NAME}-scheduler.service",
             f"{LEGACY_NAME}-scheduler.timer": private / "pronis-scheduler.timer",
             f"{LEGACY_NAME}-observe.service": private / f"{LEGACY_NAME}-observe.service",
             f"{LEGACY_NAME}-observe.timer": Path("../custom.timer")}
    (private / f"{LEGACY_NAME}-scheduler.service").touch()
    for name, target in links.items():
        (units / name).symlink_to(target)
    _run(tmp_path)
    for name, target in links.items():
        assert (units / name).readlink() == target
        assert not os.path.lexists(units / name.replace(f"{LEGACY_NAME}-", "pronis-"))


def test_legacy_links_from_the_previous_install_still_become_relative_aliases(tmp_path):
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    old = tmp_path / "gone/machine/boot/units"
    (units / "pronis.target").symlink_to(old / "pronis.target")
    (units / f"{LEGACY_NAME}-scheduler.timer").symlink_to(old / f"{LEGACY_NAME}-scheduler.timer")
    (units / f"{LEGACY_NAME}-scheduler.service").symlink_to(old / "pronis-scheduler.service")
    _run(tmp_path)
    for kind in ("timer", "service"):
        name = f"pronis-scheduler.{kind}"
        assert os.readlink(units / f"{LEGACY_NAME}-scheduler.{kind}") == name
        assert (units / name).resolve() == ROOT / "machine/boot/units" / name
