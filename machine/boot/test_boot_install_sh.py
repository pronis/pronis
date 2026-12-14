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
OLD_TARGET = "hai.target"
OLD_WINDOW = f"{Path(OLD_TARGET).stem}-window.service"


def _run(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    fakebin = tmp_path / "bin"
    fakebin.mkdir(exist_ok=True)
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


def _opt_in(tmp_path: Path) -> Path:
    marker = tmp_path / "home/.config/pronis/session-window"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    return marker


def test_ordinary_reinstall_keeps_direct_start_even_inside_gnome(tmp_path, monkeypatch):
    units = tmp_path / "home/.config/systemd/user"
    link = units / "pronis.target.wants/pronis-window.service"
    link.parent.mkdir(parents=True)
    link.symlink_to("../pronis-window.service")
    for desktop in ("Hyprland", "GNOME", "KDE", "X-Cinnamon", ""):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
        home = _run(tmp_path)
        assert link.is_symlink()
        assert "pronis-window.service" in (units / "pronis.target").read_text()
        assert "window_session.py" not in (units / "pronis-window.service").read_text()
        assert not (units / "pronis-window-session.service").is_symlink()
        assert not (units / "gnome-session.target.wants/pronis-window-gnome.service").is_symlink()
        assert not (home / ".config/autostart/pronis-window-session.desktop").exists()


def test_session_choice_persists_across_setup_and_can_be_reversed(tmp_path):
    home = _run(tmp_path)
    units = home / ".config/systemd/user"
    marker = _opt_in(tmp_path)
    for _ in range(2):
        _run(tmp_path)
        for name in ("pronis.target", "pronis-window.service", "pronis-window-session.service",
                     "pronis-window-gnome.service"):
            assert (units / name).samefile(INSTALL.parent / "session-units" / name)
    marker.unlink()
    _run(tmp_path)
    assert (units / "pronis.target").samefile(INSTALL.parent / "units/pronis.target")
    assert (units / "pronis-window.service").samefile(INSTALL.parent / "units/pronis-window.service")
    assert not (units / "pronis-window-session.service").is_symlink()
    assert not (units / "gnome-session.target.wants/pronis-window-gnome.service").is_symlink()
    assert not (home / ".config/autostart/pronis-window-session.desktop").exists()


def test_reinstall_keeps_the_window_mask(tmp_path: Path) -> None:
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    window = units / "pronis-window.service"
    window.symlink_to("/dev/null")
    _run(tmp_path)
    assert os.readlink(window) == "/dev/null"


def test_old_window_mask_also_blocks_the_new_name(tmp_path: Path) -> None:
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    old = units / OLD_WINDOW
    old.symlink_to("/dev/null")
    _run(tmp_path)
    assert os.readlink(old) == "/dev/null"
    assert os.readlink(units / "pronis-window.service") == "/dev/null"


def test_only_window_enable_links_are_retired(tmp_path: Path) -> None:
    _opt_in(tmp_path)
    units = tmp_path / "home/.config/systemd/user"
    links = []
    for target in ("pronis.target", OLD_TARGET, "default.target", "graphical-session.target"):
        folder = units / f"{target}.wants"
        folder.mkdir(parents=True)
        for name in ("pronis-window.service", OLD_WINDOW):
            link = folder / name
            link.symlink_to(f"../{name}")  # old name can already be dangling
            links.append(link)
    other = folder / "other.service"
    other.symlink_to("../other.service")
    _run(tmp_path)
    assert not any(link.is_symlink() for link in links)
    assert other.is_symlink()
    assert (units / "pronis-window.service").is_file()


def test_window_cleanup_leaves_files_masks_and_linked_folders_alone(tmp_path: Path) -> None:
    _opt_in(tmp_path)
    units = tmp_path / "home/.config/systemd/user"
    folder = units / "default.target.wants"
    folder.mkdir(parents=True)
    custom = folder / "pronis-window.service"
    custom.write_text("custom")
    mask = folder / OLD_WINDOW
    mask.symlink_to("/dev/null")
    outside = tmp_path / "outside"
    outside.mkdir()
    (units / "graphical-session.target.wants").symlink_to(outside)
    external = outside / "pronis-window.service"
    external.symlink_to("missing")
    _run(tmp_path)
    assert custom.read_text() == "custom"
    assert os.readlink(mask) == "/dev/null"
    assert external.is_symlink()


def test_empty_window_unit_is_also_a_mask(tmp_path: Path) -> None:
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    window = units / "pronis-window.service"
    window.touch()
    _run(tmp_path)
    assert not window.is_symlink() and window.stat().st_size == 0


def test_enabling_link_through_a_mask_does_not_survive_unmask(tmp_path: Path) -> None:
    _opt_in(tmp_path)
    units = tmp_path / "home/.config/systemd/user"
    folder = units / "default.target.wants"
    folder.mkdir(parents=True)
    (units / "pronis-window.service").symlink_to("/dev/null")
    link = folder / "pronis-window.service"
    link.symlink_to("../pronis-window.service")
    _run(tmp_path)
    assert not link.is_symlink()


def test_window_mask_survives_removal_of_the_old_alias_target(tmp_path: Path) -> None:
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    old = units / OLD_WINDOW
    old.symlink_to("/dev/null")
    window = units / "pronis-window.service"
    window.symlink_to(old.name)
    _run(tmp_path)
    old.unlink()
    _run(tmp_path)
    assert os.readlink(window) == "/dev/null"


def test_unreadable_window_dependency_is_not_removed(tmp_path: Path) -> None:
    _opt_in(tmp_path)
    folder = tmp_path / "home/.config/systemd/user/default.target.wants"
    folder.mkdir(parents=True)
    link = folder / "pronis-window.service"
    link.symlink_to("/dev/null")
    readlink = tmp_path / "bin/readlink"
    readlink.parent.mkdir()
    readlink.write_text("#!/bin/sh\nexit 1\n")
    readlink.chmod(0o755)
    _run(tmp_path)
    assert link.is_symlink()


def test_empty_legacy_mask_blocks_both_names(tmp_path: Path) -> None:
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    old = units / OLD_WINDOW
    old.touch()
    _run(tmp_path)
    assert not old.is_symlink() and old.stat().st_size == 0
    assert os.readlink(units / "pronis-window.service") == "/dev/null"


def test_canonical_mask_also_blocks_a_runnable_old_link(tmp_path: Path) -> None:
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    old = units / OLD_WINDOW
    old.symlink_to(INSTALL.parent / "units/pronis-window.service")
    (units / "pronis-window.service").symlink_to("/dev/null")
    _run(tmp_path)
    assert old.samefile("/dev/null")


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


def test_desktop_hook_registers_only_and_respects_user_override(tmp_path: Path) -> None:
    _opt_in(tmp_path)
    home = _run(tmp_path)
    hook = home / ".config/autostart/pronis-window-session.desktop"
    text = hook.read_text()
    assert "OnlyShowIn=KDE;X-Cinnamon;" in text
    units = home / ".config/systemd/user"
    hook_unit = units / "gnome-session.target.wants/pronis-window-gnome.service"
    assert hook_unit.resolve() == (INSTALL.parent / "session-units/pronis-window-gnome.service").resolve()
    unit = hook_unit.read_text()
    assert "PartOf=gnome-session.target" in unit and "window_session.py gnome" in unit
    assert "pronis.target" not in unit and "Wants=" not in unit and "Requires=" not in unit
    hypr = (INSTALL.parent / "window-session.hyprland.conf").read_text()
    assert hypr.strip() == "exec-once = /usr/bin/python3 -I ~/.local/share/pronis/root/machine/boot/window_session.py hyprland"
    assert f'Exec=/usr/bin/python3 -I "{home}/.local/share/pronis/root/machine/boot/window_session.py" register' in text
    assert "systemctl" not in text and "window.py" not in text
    hook.write_text("[Desktop Entry]\nHidden=true\n")
    _run(tmp_path)
    assert hook.read_text() == "[Desktop Entry]\nHidden=true\n"


def test_new_session_helpers_respect_existing_masks(tmp_path: Path) -> None:
    _opt_in(tmp_path)
    units = tmp_path / "home/.config/systemd/user"
    units.mkdir(parents=True)
    helpers = [units / name for name in ("pronis-window-session.service", "pronis-window-gnome.service")]
    for unit in helpers:
        unit.symlink_to("/dev/null")
    _run(tmp_path)
    assert all(unit.samefile("/dev/null") for unit in helpers)