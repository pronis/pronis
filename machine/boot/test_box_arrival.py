"""A box arrives at the box step in one of three states and ends with every unit loaded once under its pronis
name, its drop-ins applied (machine/install/rename_box.py, run the way install.sh runs it, after boot/install.sh).

The states are the shapes setup left: the 2026-12-02 box (units linked by their old names into the checkout,
drop-in folders and `hai.target.wants` under old names, a `~/.config/hai` folder), the 2026-12-08 box (new unit
names with old aliases, drop-ins still under old names) and a current box (nothing left to change).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "install"))

import rename_box
from test_unit_rename import SYSTEMD, UNITS, _blocks, _files, _load, _not_loaded, _old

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
    if state != "2026-12-02":
        _setup(home)
    else:
        # the box's setup run: the new links and aliases land beside the old absolute links (boot/install.sh
        # replaces the old absolute links by its relative aliases); the box step comes after
        _setup(home)
    reloads: list[int] = []
    rename_box.run(home, reload=lambda: reloads.append(1))
    again = rename_box.run(home, reload=lambda: reloads.append(2))
    assert again == [] and 2 not in reloads, again
    assert rename_box.pending(home) == []
    names = [p.name for p in _files()]
    for name in names:
        assert (units / name).is_symlink() and os.readlink(units / _old(name)) == name, name
    out = _load(units, names + [_old(n) for n in names])
    assert _not_loaded(out) == []
    blocks = _blocks(out)
    assert all(n in blocks and _old(n) not in blocks for n in names)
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
def test_a_box_step_killed_after_the_env_lines_and_before_the_folder_move_still_loads_its_dropin(tmp_path: Path) -> None:
    home, units = _box(tmp_path, "2026-12-02")
    _dropins(units, "2026-12-02")
    _setup(home)
    for path, text, _keys, _unit in rename_box._env_plan(home):  # the first half of run(), then the kill
        rename_box.write(path, text)
    assert (units / "hai-gateway.service.d/port.conf").read_text().count("PRONIS_RPC_PORT=7777") == 1
    names = [p.name for p in _files()]
    gateway = _blocks(_load(units, names + [_old(n) for n in names]))["pronis-gateway.service"]
    assert "PRONIS_RPC_PORT=7777" in gateway  # the old folder name still applies once the alias exists
    rename_box.run(home, reload=lambda: None)  # the next run finishes the move
    assert (units / "pronis-gateway.service.d/port.conf").exists()


def test_the_gateway_exports_the_omp_token_under_both_names_until_f7b() -> None:
    """surface's omp-hai-models.yml reads HAI_TOKEN and goes live by symlink before any unit restarts."""
    line = next(l for l in (UNITS / "pronis-gateway.service").read_text().splitlines() if l.startswith("ExecStart="))
    assert 'PRONIS_TOKEN="$(cat' in line and 'export HAI_TOKEN="$PRONIS_TOKEN"' in line
    assert line.index("PRONIS_TOKEN=") < line.index("export HAI_TOKEN") < line.index("exec ")


TEXTING = Path.home() / ".cache/worktrees/texting-rename-last/units"
BRIDGES = [f"hai-bridge@{app}.service" for app in ("signal", "slack", "telegram", "whatsapp")]
TEXTING_WANTED = [*BRIDGES, "hai-bridges-resume.service", "hai-cinny.service", "hai-cinny-other.service", "hai-tuwunel.service"]
CORE_WANTED = ["hai-llama-proxy.socket", "hai-night-light.service", "hai-senses-machine.service", "hai-whisper.socket",
               "pronis-whisper.socket"]


def _texting_units(tmp_path: Path, renamed: bool, units: Path) -> None:
    """The messages addon's units as the box links them: the checkout still shipping `hai-*` files, or its rename-last one."""
    shipped = tmp_path / "texting-units"
    shipped.mkdir()
    for unit in sorted(TEXTING.glob("pronis-*.service")):
        if renamed:
            shutil.copy(unit, shipped / unit.name)
            (shipped / ("hai-" + unit.name.removeprefix("pronis-"))).symlink_to(unit.name)
        else:  # before the rename: a plain `hai-` file with no pronis alias
            body = "".join(l for l in unit.read_text().splitlines(True) if not l.startswith("Alias="))
            (shipped / ("hai-" + unit.name.removeprefix("pronis-"))).write_text(body)
    for unit in sorted(p for p in shipped.iterdir() if p.name.startswith("hai-") or renamed):
        (units / unit.name).symlink_to(unit)


@pytest.mark.skipif(not SYSTEMD.is_file() or not TEXTING.is_dir(), reason="no systemd manager binary, or no texting rename-last checkout")
@pytest.mark.parametrize("renamed,applied", [(False, False), (True, False), (True, True)],
                         ids=["texting-ships-hai-units", "pronis-units-apply-failed", "pronis-units-apply-done"])
def test_every_bridge_tuwunel_and_cinny_is_wanted_and_loads_once_whichever_names_texting_ships(tmp_path: Path, renamed: bool, applied: bool, monkeypatch) -> None:
    """The laptop's layout: instance links in the units folder itself (absolute, to the template), beside the wants
    links. `applied` runs addons.apply's link step first, as install.sh does; without it that step failed or has not run."""
    home, units = _box(tmp_path, "2026-12-08")
    # `_load` appends systemd's default search path, which holds the real box's own user units
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    wants = units / "hai.target.wants"
    wants.mkdir()
    _texting_units(tmp_path, renamed, units)
    _setup(home)
    template = units / "hai-bridge@.service"
    assert template.is_symlink(), "the fixture links the bridge template"
    for b in BRIDGES:
        (units / b).symlink_to(template.resolve())
    if applied:
        from machine.addons import addons
        pairs = addons._alias_pairs({"units": [str(p) for p in (tmp_path / "texting-units").glob("pronis-*.service")]})
        assert pairs, "the shipped units declare their old names"
        for link, target in addons._alias_links(pairs, units).items():
            addons._set_link(link, target)
    for name in [*TEXTING_WANTED, *CORE_WANTED]:  # an instance's link points at its template, as `systemctl enable` makes it
        (wants / name).symlink_to(units / re.sub(r"@[^.]+", "@", name))
    rename_box.run(home, reload=lambda: None)
    rename_box.run(home, reload=lambda: None)
    kept = sorted(p.name for p in (units / "pronis.target.wants").iterdir())
    assert len(kept) == len(set(kept))
    # a texting still shipping `hai-` units keeps those links named as they are; one shipping pronis units has them renamed
    for name in TEXTING_WANTED:
        assert (("pronis-" + name.removeprefix("hai-")) if renamed else name) in kept, (name, kept)
    out = _load(units, ["pronis.target"])
    assert _not_loaded(out) == [], _not_loaded(out)
    blocks = _blocks(out)
    target = blocks["pronis.target"]
    for name in TEXTING_WANTED:
        loaded = [n for n in (name, "pronis-" + name.removeprefix("hai-")) if n in blocks]
        assert len(loaded) == 1, (name, loaded)  # once, under one name
        assert loaded[0] in target.split("Wants:", 1)[1], (name, "not wanted by pronis.target")
    assert "pronis-whisper.socket" in blocks and "hai-whisper.socket" not in blocks
