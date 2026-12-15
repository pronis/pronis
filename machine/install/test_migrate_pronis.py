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
        if verb == "restart":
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


# ---- the second pass: per-service folders, the shared folder, the window class (F9a, F9b) ----

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

TEMPLATE = Path(mp.__file__).resolve().parents[1] / "sync" / "pronis.stignore"
SERVICE = {".local/state/hai-surface": "sessions.db", ".local/state/hai-senses": "queue.db",
           ".local/state/hai-texting": "key-backup.json", ".local/state/hai-os": "dream-state.json",
           ".local/share/hai-texting": "matrix.db", ".local/share/hai-window": "cookies.sqlite",
           ".cache/hai-voice": "kws.onnx", ".cache/hai-window": "cache.bin", ".cache/hai-gate": "gst.bin",
           ".cache/hai-micromamba": "micromamba"}


class Syncthing:
    """A fake REST client: the folders it lists and every call made, in order."""

    def __init__(self, path, paused=False, fail_patch=False):
        self.folders = [{"id": "abcd-1", "path": str(path), "paused": paused}]
        self.calls, self.fail_patch = [], fail_patch

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "PATCH" and self.fail_patch and body == {"paused": True}:
            raise OSError("refused")
        return self.folders if method == "GET" else None


@pytest.fixture
def box(home, tmp_path):
    """A box that finished the first pass, still holding every per-service folder, a real `.hai-shared` and a KWin rule."""
    mp.run(home, systemctl=Units())
    for rel, name in SERVICE.items():
        (home / rel).mkdir(parents=True)
        (home / rel / name).write_bytes(rel.encode() * 4)
    (home / ".local/state/pronis/surface").mkdir()
    (home / ".local/state/pronis/surface/model.json").write_text("{}")
    root = home.parent / "checkout"
    (root / "machine/sync").mkdir(parents=True)
    (root / "machine/sync/pronis.stignore").write_text(TEMPLATE.read_text())
    (root / ".stignore").write_text("!/.hai-shared/**\n")  # the root is a Syncthing folder
    (root / ".hai-shared/boxes").mkdir(parents=True)
    (root / ".hai-shared/boxes/h.json").write_text("{}")
    (home / ".local/share/pronis/root").unlink()
    (home / ".local/share/pronis/root").symlink_to(root)
    (home / ".config").mkdir(exist_ok=True)
    (home / ".config/kwinrulesrc").write_text("[hai-window-default-activity]\nactivity=abc\nwmclass=hai-window\n"
                                              "wmclassmatch=1\n\n[hai-polybar]\nwmclass=polybar\n")
    return home


def root_of(box):
    return box.parent / "checkout"


def run2(box, **kw):
    kw.setdefault("systemctl", Units())
    kw.setdefault("client", Syncthing(root_of(box)))
    kw.setdefault("instances", lambda: [])
    kw.setdefault("reload", lambda: None)
    return mp.run2(box, root_of(box), **kw)


def snapshot(home: Path, root: Path) -> dict:
    out = {}
    for base in (home / ".local", home / ".cache", root):
        for path in sorted(base.rglob("*")):
            key = str(path)
            out[key] = os.readlink(path) if path.is_symlink() else (path.read_bytes() if path.is_file() else None)
    return out


def test_every_service_folder_moves_and_its_old_name_links_to_it(box):
    lines = run2(box)
    for rel, name in SERVICE.items():
        old = box / rel
        assert old.is_symlink() and not os.path.isabs(os.readlink(old)), rel
        assert (old / name).read_bytes() == rel.encode() * 4
    assert (box / ".local/state/pronis/surface/sessions.db").is_file()
    assert (box / ".local/state/pronis/dream/dream-state.json").is_file()
    assert (box / ".local/share/pronis/texting/matrix.db").is_file() and (box / ".local/share/pronis/window").is_dir()
    assert (box / ".cache/pronis/micromamba/micromamba").is_file() and (box / ".cache/pronis/voice/kws.onnx").is_file()
    assert (box / ".local/state/pronis/surface/model.json").read_text() == "{}"  # the folder it landed in kept its file
    assert mp._marker2(box).exists() and any("hai-surface" in line for line in lines)


def test_a_second_run_changes_nothing_and_says_nothing(box):
    run2(box)
    before = snapshot(box, root_of(box))
    assert run2(box) == [] and snapshot(box, root_of(box)) == before


def test_a_same_name_entry_is_reported_and_left_and_the_rest_moves(box):
    (box / ".local/state/pronis/surface/sessions.db").write_bytes(b"new side")
    lines = run2(box)
    old = box / ".local/state/hai-surface"
    assert old.is_dir() and not old.is_symlink() and (old / "sessions.db").read_bytes() != b"new side"
    assert (box / ".local/state/pronis/surface/sessions.db").read_bytes() == b"new side"
    assert any("sessions.db" in line and "both sides" in line for line in lines)
    assert not mp._marker2(box).exists()  # reported again by the next run, until merged by hand
    assert "wmclass=hai-window" in (box / ".config/kwinrulesrc").read_text()  # the class waits for the marker


def test_a_cache_file_on_both_sides_keeps_the_new_copy_and_the_move_finishes(box):
    """The gate wrote ~/.cache/pronis/gate/gst-registry.bin before setup ran: a cache copy is not the person's to merge."""
    (box / ".cache/pronis/voice").mkdir(parents=True)
    (box / ".cache/pronis/voice/kws.onnx").write_bytes(b"new side")
    lines = run2(box)
    assert os.path.islink(box / ".cache/hai-voice") and (box / ".cache/pronis/voice/kws.onnx").read_bytes() == b"new side"
    assert not any("both sides" in line for line in lines) and mp._marker2(box).exists()


def test_units_that_hold_the_folders_stop_in_order_and_start_in_reverse_bridges_included(box):
    active = {"pronis-surface.service", "pronis-window.service", "pronis-tuwunel.service", "pronis-cinny.service",
              "pronis-bridge@whatsapp.service", "pronis-senses.service", "pronis-gateway.service"}
    units = Units(active=active)
    run2(box, systemctl=units, instances=lambda: ["pronis-bridge@whatsapp.service", "pronis-bridge@signal.service"])
    stops = [u for verb, u in units.calls if verb == "stop"]
    starts = [u for verb, u in units.calls if verb == "start"]
    assert stops == ["pronis-window.service", "pronis-surface.service", "pronis-senses.service",
                     "pronis-bridge@whatsapp.service", "pronis-cinny.service", "pronis-tuwunel.service"]
    assert starts == stops[::-1]
    assert "pronis-gateway.service" not in stops and not mp._journal2(box).exists()


def test_a_unit_that_will_not_stop_changes_nothing_and_is_named(box):
    units = Units(active={"pronis-surface.service"}, stubborn={"pronis-surface.service"})
    lines = run2(box, systemctl=units)
    assert any("pronis-surface.service is still running" in line for line in lines)
    assert not (box / ".local/state/hai-surface").is_symlink() and not mp._marker2(box).exists()


@pytest.mark.parametrize("step", ["stop", "move", "pause", "shared moved", "start"])
def test_a_run_killed_after_a_step_is_finished_by_the_next(box, step):
    class Killed(Exception):
        pass

    def kill(name):
        if name.startswith(step):
            raise Killed

    units, client = Units(active={"pronis-surface.service", "pronis-tuwunel.service"}), Syncthing(root_of(box))
    with pytest.raises(Killed):
        run2(box, systemctl=units, client=client, after=kill)
    run2(box, systemctl=units, client=client)
    assert mp._marker2(box).exists() and not mp._journal2(box).exists() and not mp._journal2(box, "paused").exists()
    assert {"pronis-surface.service", "pronis-tuwunel.service"} <= units.active
    assert (root_of(box) / ".pronis-shared/boxes/h.json").is_file() and (root_of(box) / ".hai-shared").is_symlink()
    assert (box / ".local/state/hai-surface").is_symlink() and not client.folders[0]["paused"]
    assert run2(box) == []


def test_the_shared_folder_is_paused_moved_linked_and_unpaused_with_its_ignore_file(box):
    client = Syncthing(root_of(box))
    lines = run2(box, client=client)
    patches = [c for c in client.calls if c[0] == "PATCH"]
    assert [c[1:] for c in patches] == [("/rest/config/folders/abcd-1", {"paused": True}),
                                        ("/rest/config/folders/abcd-1", {"paused": False})]
    assert (root_of(box) / ".pronis-shared/boxes/h.json").is_file()
    assert os.readlink(root_of(box) / ".hai-shared") == ".pronis-shared"
    ignore = (root_of(box) / ".stignore").read_text()
    rules = [x for x in ignore.splitlines() if x.startswith("!")]
    assert "!/.pronis-shared/**" in rules and not [x for x in rules if ".hai-shared" in x]
    assert any(".stignore" in line for line in lines) and any("moved to .pronis-shared" in line for line in lines)
    assert not client.folders[0]["paused"] and not mp._journal2(box, "paused").exists()


def test_a_checkout_without_an_ignore_file_gets_none(box):
    """Another person's box or CI does not sync the root: the move leaves no untracked `.stignore` behind."""
    (root_of(box) / ".stignore").unlink()
    run2(box, client=Syncthing(root_of(box)))
    assert (root_of(box) / ".pronis-shared/boxes/h.json").is_file() and not (root_of(box) / ".stignore").exists()


def test_the_folder_is_found_through_a_link_to_the_checkout(box, tmp_path):
    link = tmp_path / "via-link"
    link.symlink_to(root_of(box))
    client = Syncthing(link)
    run2(box, client=client)
    assert [c for c in client.calls if c[0] == "PATCH"]


def test_a_folder_the_owner_paused_stays_paused(box):
    client = Syncthing(root_of(box), paused=True)
    run2(box, client=client)
    assert not [c for c in client.calls if c[0] == "PATCH"] and (root_of(box) / ".pronis-shared").is_dir()


def test_without_syncthing_the_folder_moves_anyway_and_the_line_says_so(box):
    def down(*_):
        raise mp.Down("Syncthing is not running")

    lines = run2(box, client=down)
    assert (root_of(box) / ".pronis-shared").is_dir() and (root_of(box) / ".stignore").is_file()
    assert any("not running" in line and "without pausing" in line for line in lines)
    assert mp._marker2(box).exists()


def test_a_box_with_no_syncthing_folder_for_this_path_moves_anyway(box, tmp_path):
    client = Syncthing(tmp_path / "elsewhere")
    lines = run2(box, client=client)
    assert (root_of(box) / ".pronis-shared").is_dir() and any("no Syncthing folder" in line for line in lines)


def test_a_syncthing_that_cannot_pause_the_folder_stops_the_move(box):
    client = Syncthing(root_of(box), fail_patch=True)
    lines = run2(box, client=client)
    assert (root_of(box) / ".hai-shared").is_dir() and not (root_of(box) / ".hai-shared").is_symlink()
    assert not (root_of(box) / ".pronis-shared").exists() and not mp._marker2(box).exists()
    assert any("could not be paused" in line for line in lines)


def test_a_failed_unpause_keeps_the_marker_unwritten_and_the_next_run_retries(box):
    client = Syncthing(root_of(box))
    real_call = client.__call__

    class Flaky(Syncthing):
        def __call__(self, method, path, body=None):
            if body == {"paused": False} and not getattr(self, "tried", False):
                self.tried = True
                raise OSError("busy")
            return Syncthing.__call__(self, method, path, body)

    flaky = Flaky(root_of(box))
    run2(box, client=flaky)
    assert not mp._marker2(box).exists() and mp._journal2(box, "paused").exists()
    run2(box, client=flaky)
    assert mp._marker2(box).exists() and not mp._journal2(box, "paused").exists()


def test_a_pair_of_real_shared_folders_is_reported_and_never_merged(box):
    (root_of(box) / ".pronis-shared").mkdir()
    lines = run2(box)
    assert any("merge them by hand" in line for line in lines) and (root_of(box) / ".hai-shared/boxes/h.json").is_file()
    assert not mp._marker2(box).exists()


def test_the_window_restarts_after_the_marker_so_its_class_matches_the_rewritten_rule(box):
    """It was started with the other units, before the marker: still running, it kept hai-window."""
    units = Units(active={"pronis-window.service"})
    run2(box, systemctl=units)
    assert mp._marker2(box).exists() and units.calls[-1] == ("restart", "pronis-window.service")
    assert units.calls.index(("start", "pronis-window.service")) < units.calls.index(("restart", "pronis-window.service"))


def test_the_window_class_rule_changes_one_line_and_kwin_is_asked_to_reload(box):
    before = (box / ".config/kwinrulesrc").read_text()
    reloads = []
    lines = run2(box, reload=lambda: reloads.append(1))
    assert (box / ".config/kwinrulesrc").read_text() == before.replace("wmclass=hai-window", "wmclass=pronis")
    assert reloads == [1] and any("kwinrulesrc" in line for line in lines)


def test_a_box_without_a_window_rule_or_a_shared_folder_still_finishes(box):
    (box / ".config/kwinrulesrc").unlink()
    import shutil
    shutil.rmtree(root_of(box) / ".hai-shared")
    assert run2(box) and mp._marker2(box).exists() and not (root_of(box) / ".pronis-shared").exists()


def test_the_second_pass_waits_for_the_first(home, tmp_path):
    assert "once the folder rename" in mp.run2(home, tmp_path)[0] and not mp._marker2(home).exists()


def test_folders_nothing_reads_are_reported_never_moved(box):
    for rel in mp.UNREAD:
        (box / rel).parent.mkdir(parents=True, exist_ok=True)
        (box / rel).mkdir() if not rel.endswith(".log") else (box / rel).write_text("x")
    lines = run2(box)
    for rel in mp.UNREAD:
        assert (box / rel).exists() and not (box / rel).is_symlink() and any(rel in line for line in lines), rel


def test_a_dry_run_changes_nothing_and_names_the_plan(box):
    before = (snapshot(box, root_of(box)), (box / ".config/kwinrulesrc").read_text())
    lines = run2(box, dry_run=True, systemctl=Units(active={"pronis-surface.service"}))
    assert (snapshot(box, root_of(box)), (box / ".config/kwinrulesrc").read_text()) == before
    text = "\n".join(lines)
    for needle in ("would stop pronis-surface.service", "hai-surface: would move", ".hai-shared: would be moved",
                   "kwinrulesrc: would change the window class", "would start pronis-surface.service"):
        assert needle in text, needle


def test_the_setup_card_names_each_change_and_what_the_other_box_must_do(box):
    lines = mp.pending(box, root_of(box))
    assert "~/.local/state/hai-surface" in lines and "~/.cache/hai-micromamba" in lines
    assert any(line.startswith(".hai-shared") and "other box" in line and "share nothing new" in line for line in lines)
    assert any("kwinrulesrc" in line for line in lines)
    run2(box)
    assert mp.pending(box, root_of(box)) == []


def test_the_ignore_file_names_the_folder_the_box_has(tmp_path):
    from machine import box_paths

    (tmp_path / "machine/sync").mkdir(parents=True)
    (tmp_path / "machine/sync/pronis.stignore").write_text(TEMPLATE.read_text())
    (tmp_path / ".hai-shared").mkdir()
    rules = [x for x in box_paths.stignore(tmp_path).splitlines() if x.startswith("!")]
    assert "!/.hai-shared/**" in rules and not [x for x in rules if ".pronis-shared" in x]
    (tmp_path / ".hai-shared").rmdir()
    (tmp_path / ".pronis-shared").mkdir()
    (tmp_path / ".hai-shared").symlink_to(".pronis-shared")
    assert box_paths.stignore(tmp_path) == TEMPLATE.read_text()


class _Api(BaseHTTPRequestHandler):
    seen: list = []

    def do_GET(self):
        _Api.seen.append((self.path, self.headers.get("X-API-Key")))
        body = b'[{"id": "f", "path": "/x", "paused": false}]'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_PATCH = do_GET

    def log_message(self, *args):
        pass


def test_the_client_reads_address_and_key_from_config_xml_and_sends_the_key_only_as_a_header(home):
    server = HTTPServer(("127.0.0.1", 0), _Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cfg = home / ".local/state/syncthing/config.xml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(f'<configuration><gui enabled="true" tls="false"><address>127.0.0.1:{server.server_port}</address>'
                   "<apikey>sk-test-not-a-secret</apikey></gui></configuration>")
    try:
        call = mp.syncthing_client(home)
        assert call("GET", "/rest/config/folders", None)[0]["id"] == "f"
        assert _Api.seen == [("/rest/config/folders", "sk-test-not-a-secret")]
    finally:
        server.shutdown()
        server.server_close()
    with pytest.raises(mp.Down):  # the port now refuses
        mp.syncthing_client(home)("GET", "/rest/config/folders", None)


def test_a_box_with_no_syncthing_settings_raises_down(home):
    with pytest.raises(mp.Down):
        mp.syncthing_client(home)


def test_the_instances_are_read_from_systemctl_output():
    out = "pronis-bridge@whatsapp.service loaded active running Matrix bridge whatsapp\n\n"
    assert mp._instances(lambda: out) == ["pronis-bridge@whatsapp.service"]


def test_the_texting_settings_files_name_the_new_folder_after_the_move_and_a_second_run_leaves_them(box):
    old = f"{box}/.local/share/hai-texting/"
    bridge = box / ".local/share/hai-texting/bridges/whatsapp"
    bridge.mkdir(parents=True)
    (bridge / "config.yaml").write_text(f'token: t0k\nuri: "file:{old}bridges/whatsapp/bridge.db?_txlock=immediate"\n')
    (bridge / "config.yaml").chmod(0o600)
    other = box / ".local/share/hai-texting/bridges/signal"
    other.mkdir()
    (other / "config.yaml").write_text("uri: file:/elsewhere/bridge.db\n")
    toml = box / ".config/pronis/tuwunel/tuwunel.toml"
    toml.parent.mkdir(parents=True)
    toml.write_text(f'database_path = "{old}tuwunel/db"\n')
    lines = run2(box)
    new = f"{box}/.local/share/pronis/texting/"
    moved = box / ".local/share/pronis/texting/bridges/whatsapp/config.yaml"
    assert f'file:{new}bridges/whatsapp/bridge.db?_txlock=immediate' in moved.read_text()
    assert "t0k" in moved.read_text() and (moved.stat().st_mode & 0o777) == 0o600
    assert toml.read_text() == f'database_path = "{new}tuwunel/db"\n'
    assert (box / ".local/share/pronis/texting/bridges/signal/config.yaml").read_text() == "uri: file:/elsewhere/bridge.db\n"
    assert any("2 texting settings file(s)" in line for line in lines) and not any("t0k" in line for line in lines)
    assert mp._texting_paths(box) == []


# ---- Syncthing's folder path: off the old checkout link, onto the checkout itself ----

class Folders:
    """A fake REST client over a real-shaped folder list; PATCH applies its body, as Syncthing does."""

    def __init__(self, *folders, fail_patch=False):
        self.folders, self.calls, self.fail_patch = [dict(f) for f in folders], [], fail_patch

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET":
            return self.folders
        if self.fail_patch:
            raise OSError("refused")
        next(f for f in self.folders if path.endswith("/" + f["id"])).update(body)


def _linked_checkout(tmp_path):
    root = tmp_path / "GitHub/pronis"
    root.mkdir(parents=True)
    (tmp_path / "GitHub/hai-os").symlink_to("pronis")
    return root


def test_a_folder_reached_through_the_old_link_points_at_the_checkout_keeping_its_id(tmp_path):
    root = _linked_checkout(tmp_path)
    other = {"id": "models", "label": "models", "path": str(tmp_path / "models"), "paused": False}
    client = Folders({"id": "hai-os", "label": "hai-os", "path": str(tmp_path / "GitHub/hai-os"), "paused": False}, other)
    lines = mp.syncthing_root_path(tmp_path, root, client=client)
    assert client.folders[0] == {"id": "hai-os", "label": "pronis", "path": str(root), "paused": False}
    assert client.folders[1] == other
    assert len(lines) == 1 and "now at" in lines[0] and "hai-os" in lines[0]
    client.calls.clear()
    assert mp.syncthing_root_path(tmp_path, root, client=client) == []
    assert [c for c in client.calls if c[0] == "PATCH"] == []


def test_a_home_relative_path_stays_home_relative_and_a_chosen_label_is_kept(tmp_path):
    root = _linked_checkout(tmp_path)
    client = Folders({"id": "x1", "label": "My code", "path": "~/GitHub/hai-os/", "paused": True})
    mp.syncthing_root_path(tmp_path, root, client=client)
    assert client.folders[0] == {"id": "x1", "label": "My code", "path": "~/GitHub/pronis", "paused": True}


def test_a_dry_run_names_the_change_and_makes_none(tmp_path):
    root = _linked_checkout(tmp_path)
    client = Folders({"id": "hai-os", "label": "hai-os", "path": str(tmp_path / "GitHub/hai-os"), "paused": False})
    lines = mp.syncthing_root_path(tmp_path, root, client=client, dry_run=True)
    assert lines and "would point at" in lines[0] and client.calls == [("GET", "/rest/config/folders", None)]


def test_without_syncthing_or_when_it_refuses_nothing_changes_and_setup_says_so(tmp_path):
    root = _linked_checkout(tmp_path)

    def down(*_):
        raise mp.Down("Syncthing is not running")

    assert mp.syncthing_root_path(tmp_path, root, client=down) == []
    client = Folders({"id": "hai-os", "label": "hai-os", "path": str(tmp_path / "GitHub/hai-os"), "paused": False},
                     fail_patch=True)
    lines = mp.syncthing_root_path(tmp_path, root, client=client)
    assert client.folders[0]["path"] == str(tmp_path / "GitHub/hai-os") and "run setup again" in lines[0]


def test_setup_runs_the_syncthing_path_step_after_both_passes():
    source = Path(mp.__file__).read_text()
    main = source[source.index("def main("):]
    assert main.index("run2(") < main.index("syncthing_root_path(")
