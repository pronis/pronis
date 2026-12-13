"""migrate_pronis.py on a throwaway HOME laid out like a running box, with a fake systemctl (never the real one)."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

import migrate_pronis as mp

SCRIPT = Path(mp.__file__)
SUFFIXES = (".config", ".local/state", ".local/share", ".cache")


class Units:
    """A fake `systemctl --user`: which units are active, what was called, and which refuse to stop."""

    def __init__(self, active=(), stubborn=()):
        self.active, self.stubborn, self.calls, self.failing = set(active), set(stubborn), [], set()

    def __call__(self, verb, *args):
        unit = args[-1]
        self.calls.append((verb, unit))
        if verb == "is-active":
            return 0 if unit in self.active else 3
        if verb == "stop":
            if unit not in self.stubborn:
                self.active.discard(unit)
            return 0
        if verb == "start":
            if unit in self.failing:
                return 1
            self.active.add(unit)
            return 0
        raise AssertionError(verb)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A box that ran install.sh before the rename: the four folders under the hai name with real-shaped content."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(var, raising=False)
    for suffix in SUFFIXES:
        (home / suffix / "hai").mkdir(parents=True)
    (home / ".config/hai/tokens").mkdir()
    (home / ".config/hai/tokens/gateway").write_text("secret\n")
    anneal = home / ".local/state/hai/anneal"
    anneal.mkdir()
    db = sqlite3.connect(anneal / "memory.db")
    db.execute("pragma journal_mode=wal")
    db.execute("create table episodes (id integer primary key, body text)")
    db.execute("insert into episodes (body) values ('kept')")
    db.commit()
    assert (anneal / "memory.db-wal").exists()  # the connection stays open: the -wal file is live content
    share = home / ".local/share/hai"
    (share / "root").symlink_to(home / "GitHub" / "hai-os")
    venv = share / "wheels" / "venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "tool").write_text(f"#!{venv / 'python'}\n")
    (share / "models").mkdir()
    (share / "models" / "m.gguf").write_bytes(b"\0" * 64)
    (home / ".cache/hai/x").write_text("c")
    yield home
    db.close()


def tree(home: Path) -> dict:
    """Every path under the four parents (links as their target), the shape a second run must leave alone."""
    out = {}
    for suffix in SUFFIXES:
        base = home / suffix
        for path in sorted(base.rglob("*")) if base.exists() else []:
            if path.is_symlink():
                out[str(path.relative_to(home))] = os.readlink(path)
            elif path.is_file():
                out[str(path.relative_to(home))] = path.read_bytes()
    return out


def test_every_folder_moves_and_every_old_path_still_resolves(home):
    units = Units(active={mp.UNITS[0], mp.UNITS[-1]})
    assert mp.pending(home) == ["~/.config/hai", "~/.local/state/hai", "~/.local/share/hai", "~/.cache/hai"]
    lines = mp.run(home, systemctl=units)
    assert len(lines) == 4 and all("moved to pronis" in line for line in lines)
    for suffix in SUFFIXES:
        old, new = home / suffix / "hai", home / suffix / "pronis"
        assert old.is_symlink() and os.readlink(old) == "pronis" and new.is_dir() and not new.is_symlink()
    assert (home / ".config/hai/tokens/gateway").read_text() == "secret\n"
    assert (home / ".local/share/hai/wheels/venv/bin/tool").read_text().startswith(
        f"#!{home}/.local/share/hai/wheels/venv/bin/python")
    assert (home / ".local/share/hai/root").resolve() == (home / "GitHub" / "hai-os").resolve()  # an absolute link inside
    assert (home / ".local/share/pronis/root").is_symlink()
    for name in ("memory.db", "memory.db-wal"):
        assert (home / ".local/state/hai/anneal" / name).read_bytes() == (home / ".local/state/pronis/anneal" / name).read_bytes()
    db = sqlite3.connect(home / ".local/state/hai/anneal/memory.db")
    assert db.execute("select body from episodes").fetchall() == [("kept",)]
    db.close()
    assert (home / ".local/state/pronis/migrated-1").is_file()
    assert mp.pending(home) == []


def test_the_units_it_stopped_are_stopped_first_in_order_and_started_again(home):
    units = Units(active={mp.UNITS[0], mp.UNITS[-1], "hai-git-sync.timer"})
    mp.run(home, systemctl=units)
    verbs = [c for c in units.calls if c[0] in ("stop", "start")]
    assert verbs == [("stop", mp.UNITS[0]), ("stop", mp.UNITS[-1]), ("start", mp.UNITS[-1]), ("start", mp.UNITS[0])]
    assert "hai-git-sync.timer" in units.active and ("stop", "hai-git-sync.timer") not in units.calls
    assert not (home / ".local/state/.pronis-migration-stopped").exists()


def test_a_second_run_changes_nothing(home):
    mp.run(home, systemctl=Units(active={mp.UNITS[0]}))
    before = tree(home)
    units = Units(active={mp.UNITS[0]})
    assert mp.run(home, systemctl=units) == [] and tree(home) == before
    assert units.calls == []  # the marker: not even a systemctl call


def test_a_fresh_box_ends_like_a_moved_one(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".config/hai").mkdir(parents=True)  # what install.sh made before the step
    monkeypatch.setenv("HOME", str(home))
    assert mp.pending(home) == ["~/.config/hai"]
    mp.run(home, systemctl=Units())
    for suffix in SUFFIXES:
        assert os.readlink(home / suffix / "hai") == "pronis" and (home / suffix / "pronis").is_dir()
    assert (home / ".local/state/pronis/migrated-1").is_file() and mp.pending(home) == []


def test_two_real_folders_are_reported_and_never_merged(home):
    (home / ".cache/pronis").mkdir()
    (home / ".cache/pronis/theirs").write_text("t")
    lines = mp.run(home, systemctl=Units())
    assert any(".cache/hai: left as it is" in line and "merge them by hand" in line for line in lines)
    assert (home / ".cache/hai/x").read_text() == "c" and sorted(p.name for p in (home / ".cache/pronis").iterdir()) == ["theirs"]
    assert (home / ".config/pronis").is_dir()  # the others moved
    assert not (home / ".local/state/pronis/migrated-1").exists()  # not done: run it again once merged
    assert mp.pending(home) == []  # nothing the run could still move


def test_a_sync_before_setup_writes_into_the_boxs_own_folder_and_setup_still_moves_it(home):
    # Without the link, code that knows only `pronis` makes an empty folder the move then refuses to merge.
    assert len(mp.bridge(home)) == 4 and mp.bridge(home) == []
    (home / ".local/state/pronis/new.json").write_text("{}")
    assert (home / ".local/state/hai/new.json").is_file()
    assert len(mp.pending(home)) == 4
    mp.run(home, systemctl=Units())
    for suffix in SUFFIXES:
        assert os.readlink(home / suffix / "hai") == "pronis" and not (home / suffix / "pronis").is_symlink()
    assert (home / ".local/state/pronis/new.json").is_file() and (home / ".config/pronis/tokens/gateway").is_file()
    assert (home / ".local/state/pronis/migrated-1").is_file() and mp.bridge(home) == []


def test_a_stopped_service_whose_old_file_is_gone_starts_under_its_new_name_once_linked(home):
    units, gateway = home / ".config/systemd/user", mp.UNITS[0]
    units.mkdir(parents=True)
    (units / gateway).symlink_to(home / "checkout/units" / gateway)  # the pull removed the file
    manager = Units(active={gateway})
    lines = mp.run(home, systemctl=manager)
    assert any("once setup has linked it" in line for line in lines) and not any("failed" in line for line in lines)
    assert manager.active == set()
    new = home / "checkout/units/pronis-gateway.service"
    new.parent.mkdir(parents=True)
    new.write_text("")
    (units / new.name).symlink_to(new)  # boot/install.sh
    (units / gateway).unlink()  # rename_box
    assert mp.run(home, systemctl=manager) == []
    assert manager.active == {"pronis-gateway.service"} and (home / ".local/state/pronis/migrated-1").is_file()


def test_a_unit_that_will_not_stop_changes_nothing_and_says_why(home):
    before = tree(home)
    units = Units(active={mp.UNITS[0], mp.UNITS[1]}, stubborn={mp.UNITS[1]})
    lines = mp.run(home, systemctl=units)
    assert any(mp.UNITS[1] in line and "still running" in line and "nothing moved" in line for line in lines)
    assert tree(home) == before and not any(p.is_symlink() for p in (home / ".config/hai", home / ".cache/hai"))
    assert mp.UNITS[0] in units.active  # what it did stop is back
    assert not (home / ".local/state/pronis").exists() and len(mp.pending(home)) == 4


STEPS = ["stop", *(f"move {{}}/{s}/hai" for s in SUFFIXES), "start"]


@pytest.mark.parametrize("n", range(6))
def test_a_run_killed_after_each_step_is_finished_by_the_next(home, n):
    steps = [s.format(home) for s in STEPS]
    units = Units(active={mp.UNITS[0], mp.UNITS[-1]})

    def kill(step):
        if step == steps[n]:
            raise KeyboardInterrupt(step)

    with pytest.raises(KeyboardInterrupt):
        mp.run(home, systemctl=units, after=kill)
    mp.run(home, systemctl=units)
    for suffix in SUFFIXES:
        assert os.readlink(home / suffix / "hai") == "pronis"
    assert (home / ".local/state/hai/anneal/memory.db").is_file()
    assert (home / ".local/state/pronis/migrated-1").is_file()
    assert {mp.UNITS[0], mp.UNITS[-1]} <= units.active and not (home / ".local/state/.pronis-migration-stopped").exists()
    assert (home / ".config/pronis/tokens/gateway").read_text() == "secret\n"


def test_a_run_killed_between_rename_and_link_is_finished(home):
    os.rename(home / ".config/hai", home / ".config/pronis")  # the instant between the two calls
    assert mp.pending(home) == ["~/.local/state/hai", "~/.local/share/hai", "~/.cache/hai"]
    mp.run(home, systemctl=Units())
    assert os.readlink(home / ".config/hai") == "pronis" and (home / ".config/pronis/tokens/gateway").is_file()


def test_a_unit_that_will_not_start_keeps_the_marker_unwritten_and_is_retried(home):
    units = Units(active={mp.UNITS[0]})
    units.failing = {mp.UNITS[0]}
    lines = mp.run(home, systemctl=units)
    assert any("failed to start" in line for line in lines)
    assert not (home / ".local/state/pronis/migrated-1").exists()
    units.failing.clear()
    assert mp.run(home, systemctl=units) == []
    assert mp.UNITS[0] in units.active and (home / ".local/state/pronis/migrated-1").is_file()


def test_a_dry_run_changes_nothing_and_names_the_plan(home):
    before, units = tree(home), Units(active={mp.UNITS[0]})
    lines = mp.run(home, dry_run=True, systemctl=units)
    assert f"would stop {mp.UNITS[0]}" in lines and any("would move to pronis" in line for line in lines)
    assert tree(home) == before and not (home / ".config/pronis").exists()
    assert all(verb == "is-active" for verb, _ in units.calls)


def test_nothing_relies_on_the_links_the_move_leaves(home):
    mp.run(home, systemctl=Units())
    for suffix in SUFFIXES:
        (home / suffix / "hai").unlink()
    assert mp.pending(home) == [] and mp.run(home, systemctl=Units()) == []
    # Marker gone and links gone: the run recreates the links without touching the data.
    (home / ".local/state/pronis/migrated-1").unlink()
    assert mp.pending(home) == []
    mp.run(home, systemctl=Units())
    assert os.readlink(home / ".config/hai") == "pronis" and (home / ".config/pronis/tokens/gateway").is_file()


def test_the_command_runs_against_the_home_it_is_given(home, tmp_path):
    fake = tmp_path / "bin" / "systemctl"  # every unit inactive; the box's own systemctl is never asked
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\nexit 3\n")
    fake.chmod(0o755)
    env = {**os.environ, "HOME": str(home), "PATH": f"{fake.parent}:{os.environ['PATH']}"}
    out = subprocess.run([sys.executable, str(SCRIPT), "--dry-run"], env=env, capture_output=True, text=True, check=False)
    assert out.returncode == 0 and "would move to pronis" in out.stdout
    assert not (home / ".config/pronis").exists()
    assert subprocess.run([sys.executable, str(SCRIPT), "--bogus"], env=env, check=False, capture_output=True).returncode == 2
