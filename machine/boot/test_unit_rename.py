"""The root's units carry the pronis name only: no old link, no Alias, no unit naming another by an old name.

systemd's own `--test` mode loads the real units after setup (machine/boot/install.sh).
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


def _files() -> list[Path]:
    files = sorted(p for p in UNITS.iterdir() if p.is_file() and not p.is_symlink())
    assert len(files) > 20, "the units folder looks empty; the rest asserts nothing"
    return files


def test_each_unit_has_the_pronis_name_and_no_alias_or_old_link() -> None:
    assert not [p for p in UNITS.iterdir() if p.is_symlink()], "a tracked link is an old name"
    for unit in _files():
        assert unit.name.startswith("pronis"), unit.name
        assert not [line for line in unit.read_text().splitlines() if line.startswith("Alias=")], unit.name


def test_units_name_each_other_by_the_pronis_name_only() -> None:
    old = re.compile(r"\bhai[-.][\w@.-]*?\.(?:service|socket|timer|target)\b")
    for unit in _files():
        assert old.findall(unit.read_text()) == [], unit.name


def _install(tmp_path: Path, old_links: tuple[str, ...] = ()) -> Path:
    """machine/boot/install.sh into a throwaway home, with a systemctl that does nothing.

    `old_links` are the unit links a box from before the rename holds: absolute, to files the pull removed."""
    home, fakebin = tmp_path / "home", tmp_path / "bin"
    home.mkdir()
    for name in old_links:
        link = home / ".config/systemd/user" / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(UNITS / name)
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
    assert re.search(r"(?:→|->) Unit zz-rename-check.target:", out), out[-2000:]
    return out


def _blocks(out: str) -> dict[str, str]:
    """Each loaded unit's dump, by the name it was loaded under."""
    parts = re.split(r"\n\t(?:→|->) Unit ([^\n:]+):\n", out)
    return dict(zip(parts[1::2], parts[2::2]))


def _not_loaded(out: str) -> list[str]:
    return re.findall(r"^(pronis[^:\s]*): Failed to load configuration", out, re.M)


@pytest.mark.skipif(not SYSTEMD.is_file(), reason="no systemd manager binary to load units with")
def test_after_setup_systemd_loads_every_unit(tmp_path: Path) -> None:
    units = _install(tmp_path)
    names = [p.name for p in _files()]
    out = _load(units, names)
    assert _not_loaded(out) == []
    blocks = _blocks(out)
    for name in names:
        assert name in blocks, name
    assert "Wants: pronis-gateway.service" in blocks["pronis.target"]


def test_the_installer_links_each_unit_into_the_user_folder_and_no_old_name(tmp_path: Path) -> None:
    units = _install(tmp_path)
    for unit in _files():
        assert os.readlink(units / unit.name) == str(unit.resolve()), unit.name
    assert not [p for p in units.iterdir() if p.name.startswith("hai")]


@pytest.mark.skipif(not SYSTEMD.is_file(), reason="no systemd manager binary to load units with")
def test_a_box_still_on_the_old_names_gets_each_unit_once_not_twice(tmp_path: Path) -> None:
    # A service running as hai-gateway is taken for pronis-gateway only when the old name is an alias of it at the
    # daemon-reload; a dangling or absolute old link leaves it running beside the new one, on the same port.
    olds = {"hai" + p.name.removeprefix("pronis"): p.name for p in _files()}
    units = _install(tmp_path, tuple(olds))
    assert {old: os.readlink(units / old) for old in olds} == olds
    out = _load(units, list(olds))
    assert _not_loaded(out) == []
    blocks = _blocks(out)
    assert set(olds.values()) <= set(blocks)
    assert not set(olds) & set(blocks), "an old name loaded as a unit of its own"


SYSTEMCTL = Path("/usr/bin/systemctl")


def _systemctl_offline(units: Path, args: list[str]) -> subprocess.CompletedProcess:
    """The real `systemctl --user`, editing only the links under `units` (no manager is asked)."""
    config = units.parents[1]
    env = {**os.environ, "SYSTEMD_OFFLINE": "1", "HOME": str(config.parent), "XDG_CONFIG_HOME": str(config)}
    return subprocess.run([str(SYSTEMCTL), "--user", *args], env=env, capture_output=True, text=True, timeout=60)


def _has_origin(args: list[str], **_: object) -> subprocess.CompletedProcess:
    """`git remote` on a box that syncs: what `pronis start` asks before it enables the sync timer."""
    return subprocess.CompletedProcess(args, 0, stdout="origin\n")


def _enables(monkeypatch: pytest.MonkeyPatch, units: Path) -> list[list[str]]:
    """Every enable or mask that setup (machine/install/install.sh) and `pronis start` (pronis_cli) run,
    without `--now`, which needs a running manager."""
    import pronis_cli

    monkeypatch.setenv("XDG_CONFIG_HOME", str(units.parents[1]))
    calls = [c[2:] for c in pronis_cli.start_commands(ROOT, run=_has_origin)]
    setup = (ROOT / "machine/install/install.sh").read_text()
    calls += [line.split() for line in re.findall(r'run "systemctl --user ((?:enable|mask) [^"]+)"', setup)]
    assert len(calls) >= 4, calls
    return [[a for a in call if a != "--now"] for call in calls]


@pytest.mark.skipif(not SYSTEMCTL.is_file(), reason="no systemctl to enable units with")
def test_after_setup_every_unit_setup_and_start_enable_is_one_systemctl_accepts(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # systemctl refuses to enable an alias ("refusing to operate on linked unit file"); a mask of an alias
    # masks the name and leaves the unit it pointed at live.
    units = _install(tmp_path)
    for call in _enables(monkeypatch, units):
        assert all(not a.startswith("hai") for a in call), call
        done = _systemctl_offline(units, call)
        assert done.returncode == 0, (call, done.stderr)
