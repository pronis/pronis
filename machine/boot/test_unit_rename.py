"""The root's units carry the pronis name and still answer to the old one, on a box in either state.

A box that has not run setup since the rename links each unit by its old name into the checkout, where the
old name is now a link to the renamed file; a box that has links the new name and keeps the old one as an
alias (machine/boot/install.sh). systemd loads a link that leaves its unit folder under the link's own name,
so in the first state only old names exist: until R7 (docs/plans/2026-12-04-pronis-rename.md) one unit
names another only by its old name. systemd's own `--test` mode loads the real units in both states.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
UNITS = ROOT / "machine" / "boot" / "units"
SYSTEMD = Path("/usr/lib/systemd/systemd")
NEW_NAME = re.compile(r"\bpronis[-.][\w@.-]*?\.(?:service|socket|timer|target)\b")


def _files() -> list[Path]:
    files = sorted(p for p in UNITS.iterdir() if p.is_file() and not p.is_symlink())
    assert len(files) > 20, "the units folder looks empty; the rest asserts nothing"
    return files


def _old(name: str) -> str:
    return "hai" + name.removeprefix("pronis")


def test_each_unit_has_the_new_name_an_alias_and_a_link_at_the_old_one() -> None:
    for unit in _files():
        assert unit.name.startswith("pronis"), unit.name
        aliases = [line.removeprefix("Alias=").split() for line in unit.read_text().splitlines()
                   if line.startswith("Alias=")]
        assert aliases == [[_old(unit.name)]], unit.name
        link = UNITS / _old(unit.name)
        assert link.is_symlink() and os.readlink(link) == unit.name, link.name
    links = [p for p in UNITS.iterdir() if p.is_symlink()]
    assert sorted(os.readlink(p) for p in links) == sorted(p.name for p in _files())


def test_no_unit_names_another_by_its_new_name_until_every_box_has_it() -> None:
    for unit in _files():
        named = [m for line in unit.read_text().splitlines() if not line.startswith("Alias=")
                 for m in NEW_NAME.findall(line)]
        assert named == [], f"{unit.name} names {named}: a box that has not run setup has no such unit"


def _install(tmp_path: Path) -> Path:
    """machine/boot/install.sh into a throwaway home, with a systemctl that does nothing."""
    home, fakebin = tmp_path / "home", tmp_path / "bin"
    home.mkdir()
    fakebin.mkdir()
    (fakebin / "systemctl").write_text("#!/bin/sh\nexit 0\n")
    (fakebin / "systemctl").chmod(0o755)
    env = {**os.environ, "HOME": str(home), "PATH": f"{fakebin}:{os.environ['PATH']}"}
    env.pop("XDG_CONFIG_HOME", None)
    env.pop("XDG_DATA_HOME", None)
    done = subprocess.run(["sh", str(ROOT / "machine/boot/install.sh")], env=env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return home / ".config/systemd/user"


def _load(units: Path, names: list[str]) -> str:
    """What systemd's manager makes of `units`, loading every name in `names` through one target."""
    (units / "zz-rename-check.target").write_text("[Unit]\nWants=" + " ".join(names) + "\n")
    done = subprocess.run([str(SYSTEMD), "--test", "--user", "--no-pager", "--unit=zz-rename-check.target"],
                          env={**os.environ, "SYSTEMD_UNIT_PATH": f"{units}:", "SYSTEMD_LOG_LEVEL": "info"},
                          capture_output=True, text=True, timeout=60)
    out = done.stdout + done.stderr
    assert "→ Unit zz-rename-check.target:" in out, out[-2000:]
    return out


def _blocks(out: str) -> dict[str, str]:
    """Each loaded unit's dump, by the name it was loaded under."""
    parts = re.split(r"\n\t→ Unit ([^\n:]+):\n", out)
    return dict(zip(parts[1::2], parts[2::2]))


def _not_loaded(out: str) -> list[str]:
    return re.findall(r"^((?:hai|pronis)[^:\s]*): Failed to load configuration", out, re.M)


@pytest.mark.skipif(not SYSTEMD.is_file(), reason="no systemd manager binary to load units with")
def test_a_box_that_has_not_run_setup_loads_every_unit_by_its_old_name(tmp_path: Path) -> None:
    units = tmp_path / "units"
    (units / "hai.target.wants").mkdir(parents=True)
    old = [_old(p.name) for p in _files()]
    for name in old:  # what the box's links were before the rename: absolute, into the checkout
        (units / name).symlink_to(UNITS / name)
    (units / "hai.target.wants/hai-gateway.service").symlink_to(UNITS / "hai-gateway.service")
    out = _load(units, old)
    assert _not_loaded(out) == []
    blocks = _blocks(out)
    assert set(old) <= set(blocks), sorted(set(old) - set(blocks))
    assert "Wants: hai-gateway.service" in blocks["hai.target"]


@pytest.mark.skipif(not SYSTEMD.is_file(), reason="no systemd manager binary to load units with")
def test_a_box_that_ran_setup_loads_each_unit_once_under_both_names(tmp_path: Path) -> None:
    units = _install(tmp_path)
    (units / "hai.target.wants").mkdir()
    # A link enabled before the rename stays under the old target's name, into the old file name.
    (units / "hai.target.wants/hai-gateway.service").symlink_to(UNITS / "hai-gateway.service")
    for unit in _files():
        assert os.readlink(units / _old(unit.name)) == unit.name, "the old name must be a relative alias"
    names = [p.name for p in _files()]
    out = _load(units, names + [_old(n) for n in names])
    assert _not_loaded(out) == []
    blocks = _blocks(out)
    for name in names:
        assert name in blocks, name
        assert f"Alias: {_old(name)}" in blocks[name], name
        assert _old(name) not in blocks, f"{_old(name)} was loaded as a second unit"
    assert "Wants: pronis-gateway.service" in blocks["pronis.target"]


def test_the_installer_skips_the_old_name_links_and_links_aliases_relative(tmp_path: Path) -> None:
    units = _install(tmp_path)
    for unit in _files():
        assert os.readlink(units / unit.name) == str(unit.resolve()), unit.name
        assert os.readlink(units / _old(unit.name)) == unit.name, unit.name
