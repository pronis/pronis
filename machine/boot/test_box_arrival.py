"""A box arrives at the box step in one of three states and ends with every unit loaded once under its pronis
name, its drop-ins applied (machine/install/rename_box.py, run the way install.sh runs it, after boot/install.sh).

The states are the shapes setup left: the 2026-12-02 box (units linked by their old names into the checkout,
drop-in folders and `hai.target.wants` under old names, a `~/.config/hai` folder), the 2026-12-08 box (new unit
names with old aliases, drop-ins still under old names) and a current box (nothing left to change).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "install"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import rename_box
from test_unit_rename import SYSTEMD, UNITS, _blocks, _files, _load, _not_loaded


def _old(name: str) -> str:
    return "hai" + name.removeprefix("pronis")

KEY = "sk-arrival-not-a-secret"


def _box(tmp_path: Path, state: str) -> tuple[Path, Path]:
    home = tmp_path / "home"
    units = home / ".config/systemd/user"
    units.mkdir(parents=True)
    cfg = home / ".config" / ("pronis" if state == "current" else "hai")
    cfg.mkdir(parents=True)
    (cfg / "surface.env").write_text(f"# box\nHAI_LLAMA_KEY={KEY}\n" if state != "current" else f"PRONIS_LLAMA_KEY={KEY}\n")
    (cfg / "sharing.json").write_text('{"pages": ["skills/hai-dev", "skills/write"]}\n' if state != "current"
                                      else '{"pages": ["skills/dev", "skills/write"]}\n')
    if state == "2026-12-02":
        for unit in _files():
            (units / _old(unit.name)).symlink_to(UNITS / _old(unit.name))
    return home, units


def _setup(home: Path) -> None:
    """boot/install.sh, the step install.sh runs before this one, with a systemctl that does nothing."""
    fakebin = home.parent / "bin"
    fakebin.mkdir(exist_ok=True)
    (fakebin / "systemctl").write_text("#!/bin/sh\nexit 0\n")
    (fakebin / "systemctl").chmod(0o755)
    env = {**os.environ, "HOME": str(home), "PATH": f"{fakebin}:{os.environ['PATH']}"}
    env.pop("XDG_CONFIG_HOME", None)
    env.pop("XDG_DATA_HOME", None)
    done = subprocess.run(["sh", str(UNITS.parents[1] / "boot/install.sh")], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def _dropins(units: Path, state: str) -> None:
    folder = "pronis-gateway.service.d" if state == "current" else "hai-gateway.service.d"
    (units / folder).mkdir()
    var = "PRONIS_RPC_PORT" if state == "current" else "HAI_RPC_PORT"
    (units / folder / "port.conf").write_text(f"[Service]\nEnvironment={var}=7777\n")
    wants = units / ("pronis.target.wants" if state == "current" else "hai.target.wants")
    wants.mkdir()
    (wants / "pronis-gateway.service" if state == "current" else wants / "hai-gateway.service").symlink_to(
        UNITS / ("pronis-gateway.service" if state == "current" else "hai-gateway.service"))


@pytest.mark.skipif(not SYSTEMD.is_file(), reason="no systemd manager binary to load units with")
@pytest.mark.parametrize("state", ["2026-12-02", "2026-12-08", "current"])
def test_every_unit_loads_once_under_its_pronis_name_with_its_dropins(tmp_path: Path, state: str) -> None:
    home, units = _box(tmp_path, state)
    if state != "2026-12-02":
        (home / ".config/systemd/user").mkdir(exist_ok=True)
    _dropins(units, state)
    data = {home / ".local/state/hai-surface/live.db": b"\x00db\xff" * 50,
            home / ".local/share/hai-texting/matrix.db": b"open database bytes\n" * 20}
    for path, body in data.items():
        path.parent.mkdir(parents=True)
        path.write_bytes(body)
    _setup(home)
    if state == "2026-12-08":  # the aliases the 2026-12-08 setup made beside the new links
        for unit in _files():
            (units / _old(unit.name)).symlink_to(unit.name)
    reloads: list[int] = []
    rename_box.run(home, reload=lambda: reloads.append(1))
    again = rename_box.run(home, reload=lambda: reloads.append(2))
    assert again == [] and 2 not in reloads, again
    assert rename_box.pending(home) == []
    names = [p.name for p in _files()]
    for name in names:
        assert (units / name).is_symlink() and not os.path.lexists(units / _old(name)), name
    assert not [p for p in units.iterdir() if p.name.startswith("hai")], list(units.iterdir())
    out = _load(units, names)
    assert _not_loaded(out) == []
    blocks = _blocks(out)
    assert all(n in blocks for n in names)
    gateway = blocks["pronis-gateway.service"]
    assert "pronis-gateway.service.d/port.conf" in gateway or "port.conf" in gateway, gateway[-800:]
    assert "PRONIS_RPC_PORT=7777" in gateway and "HAI_RPC_PORT" not in gateway
    assert "Wants: pronis-gateway.service" in blocks["pronis.target"]
    cfg = home / ".config" / ("pronis" if state == "current" else "hai")
    assert f"PRONIS_LLAMA_KEY={KEY}" in (cfg / "surface.env").read_text()
    assert '"skills/dev"' in (cfg / "sharing.json").read_text()
    # per-service data folders keep their names in F7a: live databases, moved only with the service stopped
    assert all(p.read_bytes() == body for p, body in data.items())
    assert not (home / ".local/state/pronis-surface").exists() and not (home / ".local/share/pronis-texting").exists()


def test_a_reinstall_after_the_folders_moved_keeps_the_owners_off_switch(tmp_path: Path) -> None:
    """boot/install.sh runs on every setup, after the box step has moved `hai-llama-server.service.d`."""
    from test_boot_install_sh import _llama, _run

    _llama(tmp_path, "--sleep-idle-seconds SECONDS")
    off = "[Service]\nEnvironment=LLAMA_SLEEP_ARGS=\n"
    for unit in ("llama-server", "llama-embed"):
        conf = tmp_path / f"home/.config/systemd/user/pronis-{unit}.service.d/sleep.conf"
        conf.parent.mkdir(parents=True)
        conf.write_text(off)
    units = _run(tmp_path) / ".config/systemd/user"
    assert (units / "pronis-llama-server.service.d/sleep.conf").read_text() == off
    assert not list(units.glob("hai-*.service.d/sleep.conf")), list(units.glob("hai-*.d/*"))
    assert not (units / "pronis-llama-proxy.service.d/sleep.conf").exists()


@pytest.mark.skipif(not SYSTEMD.is_file(), reason="no systemd manager binary to load units with")
def test_a_box_step_killed_after_the_env_lines_and_before_the_folder_move_is_finished_by_the_next(tmp_path: Path) -> None:
    home, units = _box(tmp_path, "2026-12-02")
    _dropins(units, "2026-12-02")
    _setup(home)
    for path, text, _keys, _unit in rename_box._env_plan(home):  # the first half of run(), then the kill
        rename_box.write(path, text)
    assert (units / "hai-gateway.service.d/port.conf").read_text().count("PRONIS_RPC_PORT=7777") == 1
    rename_box.run(home, reload=lambda: None)  # the next run finishes the move
    gateway = _blocks(_load(units, [p.name for p in _files()]))["pronis-gateway.service"]
    assert "PRONIS_RPC_PORT=7777" in gateway


def _old_folders_box(tmp_path: Path) -> tuple[Path, Path]:
    """A box that finished the first pass but still holds every per-service folder and a real `.hai-shared`."""
    home, root = tmp_path / "home", tmp_path / "checkout"
    for rel, name in OLD_FOLDERS.items():
        (home / rel).mkdir(parents=True)
        (home / rel / name).write_text(rel)
    (home / ".local/state/pronis").mkdir(parents=True, exist_ok=True)
    (home / ".local/state/pronis/migrated-1").write_text("1\n")
    (root / "machine/sync").mkdir(parents=True)
    (root / "machine/sync/pronis.stignore").write_text((UNITS.parents[1] / "sync/pronis.stignore").read_text())
    (root / ".stignore").write_text("!/.hai-shared/**\n")  # the root is a Syncthing folder
    (root / ".hai-shared/boxes").mkdir(parents=True)
    (root / ".hai-shared/boxes/h.json").write_text("{}")
    return home, root


OLD_FOLDERS = {".local/state/hai-surface": "sessions.db", ".local/state/hai-senses": "queue.db",
               ".local/state/hai-os/dream-review": "r.md", ".local/share/hai-texting": "matrix.db",
               ".cache/hai-voice": "kws.onnx", ".cache/hai-micromamba": "micromamba"}


class _Systemctl:
    def __call__(self, verb, *args):
        return 3 if verb == "is-active" else 0


def _migrate(home: Path, root: Path, after=lambda step: None) -> list[str]:
    import migrate_pronis

    return migrate_pronis.run2(home, root, systemctl=_Systemctl(), instances=lambda: [], client=lambda *a, **k: [],
                               reload=lambda: None, after=after)


def test_a_box_with_the_old_service_folders_ends_with_every_reader_on_the_moved_files(tmp_path: Path, monkeypatch) -> None:
    home, root = _old_folders_box(tmp_path)
    assert _migrate(home, root)
    from machine import box_paths

    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    picks = {("state", "surface", "hai-surface", "sessions.db"): ".local/state/pronis/surface/sessions.db",
             ("state", "senses", "hai-senses", "queue.db"): ".local/state/pronis/senses/queue.db",
             ("state", "dream", "hai-os", "dream-review/r.md"): ".local/state/pronis/dream/dream-review/r.md",
             ("share", "texting", "hai-texting", "matrix.db"): ".local/share/pronis/texting/matrix.db",
             ("cache", "voice", "hai-voice", "kws.onnx"): ".cache/pronis/voice/kws.onnx",
             ("cache", "micromamba", "hai-micromamba", "micromamba"): ".cache/pronis/micromamba/micromamba"}
    for (kind, new, old, rel), want in picks.items():
        got = box_paths.service(kind, new, old, *rel.split("/"))
        assert got == home / want and got.is_file(), want
        assert (home / want.replace("pronis/", "").replace(new + "/", old + "/", 1)).is_file()  # the old name still opens it
    assert box_paths.shared_name(root) == ".pronis-shared"
    assert (root / ".pronis-shared/boxes/h.json").is_file() and os.readlink(root / ".hai-shared") == ".pronis-shared"
    assert (root / ".stignore").read_text().count(".pronis-shared") and "!/.hai-shared" not in (root / ".stignore").read_text()
    assert (home / ".local/state/pronis/migrated-2").is_file()
    assert _migrate(home, root) == []  # a second run changes nothing


def test_a_migration_killed_after_the_stop_step_is_finished_by_the_next_run(tmp_path: Path) -> None:
    home, root = _old_folders_box(tmp_path)

    def kill(step: str) -> None:
        if step == "stop":
            raise KeyboardInterrupt(step)

    with pytest.raises(KeyboardInterrupt):
        _migrate(home, root, kill)
    assert not (home / ".local/state/pronis/migrated-2").exists()
    _migrate(home, root)
    assert (home / ".local/state/pronis/migrated-2").is_file()
    assert os.readlink(home / ".local/state/hai-surface")
    assert (home / ".local/state/pronis/surface/sessions.db").is_file() and (root / ".pronis-shared/boxes/h.json").is_file()
