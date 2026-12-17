"""`addons.apply` carries a unit an addon renamed (hai-* to pronis-*) on a box that skipped the releases between.

A box holds ABSOLUTE links named hai-* in ~/.config/systemd/user, which systemd loads as a second unit beside
the new name: one WhatsApp bridge or one Tuwunel would then run twice on one session. The fake `systemctl`
here tracks which names are active and which unit each name loads (a relative link to another name is an
alias, an absolute link is a unit of its own) and fails the call that would leave two active names on one unit.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import addons

BRIDGES = ("signal", "slack", "telegram", "whatsapp")
TEMPLATE = "bridge@"
#: stem -> (new file name, is a template); the five units texting ships, as the laptop has them.
SHIPPED = ("bridge@", "bridges-resume", "cinny", "cinny-other", "tuwunel")
SYSTEMD = Path("/usr/lib/systemd/systemd")

FAKE = r'''#!{python}
import fnmatch, json, os, sys
home = os.environ["HOME"]
base = os.path.join(home, ".config/systemd/user")
box = os.environ["FAKE_BOX"]
state = os.path.join(box, "active.json")
active = set(json.load(open(state)))
args = [a for a in sys.argv[1:] if a != "--user"]
cmd, rest = args[0], [a for a in args[1:] if not a.startswith("--")]
with open(os.path.join(box, "calls"), "a") as f:
    f.write(" ".join(args) + "\n")


def ident(name):
    """The unit a name loads: a relative link to a sibling name is an alias; anything else is its own unit."""
    p = os.path.join(base, name)
    if os.path.islink(p):
        t = os.readlink(p)
        if "/" not in t and "@." in t and "@." not in name:  # an instance alias of a template
            return t.replace("@.", "@" + name.partition("@")[2].removesuffix(".service") + ".", 1)
        if "/" not in t:
            return ident(t)
        return name  # an absolute link is a unit of its own, under the link's name
    head, at, tail = name.partition("@")
    if at and tail != ".service":
        tpl = ident(head + "@.service")
        return tpl.replace("@.", "@" + tail.removesuffix(".service") + ".", 1)
    return name


def check():
    ids = {}
    for n in sorted(active):
        ids.setdefault(ident(n), []).append(n)
    for unit, names in ids.items():
        if len(names) > 1:
            open(os.path.join(box, "violations"), "a").write(f"{unit} active as {names} after {args}\n")
            sys.exit(9)


def save():
    check()
    json.dump(sorted(active), open(state, "w"))


if cmd in os.environ.get("FAKE_CRASH_ON", "").split():
    sys.exit(1)
if cmd == "is-active":
    sys.exit(0 if rest[0] in active else 3)
if cmd == "list-units":
    print("\n".join(sorted(n for n in active if any(fnmatch.fnmatch(n, p) for p in rest))))
elif cmd == "stop":
    if rest[0] in os.environ.get("FAKE_STOP_FAILS", "").split():
        sys.exit(1)
    active -= {n for n in active if ident(n) == ident(rest[0])}
    save()
elif cmd == "start":
    if set(rest) & set(os.environ.get("FAKE_START_FAILS", "").split()):
        print("Unit not found.", file=sys.stderr)
        sys.exit(5)
    active.update(rest)
    save()
elif cmd == "link":
    src = rest[0]
    dst = os.path.join(base, os.path.basename(src))
    if os.path.lexists(dst):
        if os.path.realpath(dst) != os.path.realpath(src) or not os.path.islink(dst):
            print("File exists", file=sys.stderr)
            sys.exit(1)
        os.unlink(dst)
    os.symlink(src, dst)
sys.exit(0)
'''


class Box:
    def __init__(self, tmp: Path, monkeypatch):
        self.tmp, self.home = tmp, tmp / "home"
        self.base = self.home / ".config/systemd/user"
        self.root = tmp / "root"
        self.wants = self.base / "hai.target.wants"
        self.wants.mkdir(parents=True)
        (self.root / "texting/units").mkdir(parents=True)
        (self.tmp / "bin").mkdir()
        self.fake = self.tmp / "bin/systemctl"
        self.fake.write_text(FAKE.replace("{python}", sys.executable))
        self.fake.chmod(0o755)
        (self.tmp / "fake").mkdir()
        self.set_active(set())
        monkeypatch.setenv("HOME", str(self.home))
        monkeypatch.setenv("PATH", f"{self.tmp / 'bin'}:{os.environ['PATH']}")
        monkeypatch.setenv("FAKE_BOX", str(self.tmp / "fake"))
        monkeypatch.setattr(addons, "sync_files", lambda contrib: False)
        self.units = []
        for stem in SHIPPED:
            new = f"pronis-{stem}.service" if "@" not in stem else f"pronis-{stem}.service"
            if stem.endswith("@"):
                new = "pronis-bridge@.service"
            path = self.root / "texting/units" / new
            path.write_text("[Service]\nExecStart=/bin/true\n[Install]\nWantedBy=pronis.target\n")
            self.units.append(str(path))
        self.contrib = {"units": self.units, "addons": [], "missing": [], "broken": {}}

    def old_install(self, off=()):
        """The box before the rename: absolute links named hai-*, each also in the target's wants folder."""
        old_dir = self.root / "texting-old"
        old_dir.mkdir(exist_ok=True)
        names = [f"hai-{s}.service" for s in SHIPPED if "@" not in s]
        names.append("hai-bridge@.service")
        for n in names:
            (old_dir / n).write_text("[Service]\nExecStart=/bin/true\n")
            (self.base / n).symlink_to(old_dir / n)
        tpl = self.base / "hai-bridge@.service"
        for n in [*(n for n in names if "@" not in n), *(f"hai-bridge@{b}.service" for b in BRIDGES)]:
            (self.wants / n).symlink_to(tpl if "@" in n else self.base / n)
        for b in BRIDGES:  # the owner's laptop holds each instance in the unit folder itself too (2026-12-11)
            (self.base / f"hai-bridge@{b}.service").symlink_to(old_dir / "hai-bridge@.service")
        self.set_active({n for n in [*names, *(f"hai-bridge@{b}.service" for b in BRIDGES)]
                         if "@." not in n and n not in off and not any(o in n for o in off)})

    def set_active(self, names):
        (self.tmp / "fake/active.json").write_text(json.dumps(sorted(names)))

    def active(self):
        return set(json.loads((self.tmp / "fake/active.json").read_text()))

    def calls(self):
        f = self.tmp / "fake/calls"
        return f.read_text().splitlines() if f.exists() else []

    def violations(self):
        f = self.tmp / "fake/violations"
        return f.read_text() if f.exists() else ""

    def apply(self):
        return addons.apply(self.contrib, {}, self.root)


@pytest.fixture
def box(tmp_path, monkeypatch):
    return Box(tmp_path, monkeypatch)


NEW_ACTIVE = {"pronis-tuwunel.service", "pronis-cinny.service", "pronis-cinny-other.service",
              "pronis-bridges-resume.service", *(f"pronis-bridge@{b}.service" for b in BRIDGES)}


def link(box, name):
    return os.readlink(box.base / name)


def test_a_running_box_moves_to_the_new_names_and_never_runs_both(box):
    box.old_install()
    before = box.active()
    assert before and not any(n.startswith("pronis-") for n in before)
    assert box.apply() == []
    assert box.violations() == ""
    assert box.active() == NEW_ACTIVE
    for stem in SHIPPED:
        old = f"hai-{stem}.service"
        assert link(box, old) == old.replace("hai-", "pronis-", 1)  # relative: the same unit, not a second one
    assert link(box, "hai-bridge@.service") == "pronis-bridge@.service"
    assert (box.base / "pronis-tuwunel.service").resolve() == (box.root / "texting/units/pronis-tuwunel.service").resolve()
    for b in BRIDGES:
        for name in (f"hai-bridge@{b}.service", f"pronis-bridge@{b}.service"):
            assert link(box, f"hai.target.wants/{name}") == "../pronis-bridge@.service"
    calls = box.calls()
    # every stop comes before the first link or start, bridges before the Tuwunel they follow
    stops = [i for i, c in enumerate(calls) if c.startswith("stop")]
    first_new = min(i for i, c in enumerate(calls) if c.startswith(("link", "start")))
    assert stops and max(stops) < first_new
    assert calls.index("stop hai-tuwunel.service") > calls.index("stop hai-bridge@whatsapp.service")
    assert calls.index("start pronis-tuwunel.service") < calls.index("start pronis-bridge@whatsapp.service")


def test_a_box_an_older_root_left_running_both_is_put_right(box):
    """The owner's laptop on 2026-12-11: the root could not move, so the older one linked the renamed units by
    absolute path beside the old ones and started them; the template was linked, no instance was."""
    box.old_install()
    for unit in box.units:
        (box.base / Path(unit).name).symlink_to(unit)
    both = {n for n in NEW_ACTIVE if "@" not in n}
    box.set_active(box.active() | both)
    assert box.apply() == []
    assert box.violations() == ""
    assert box.active() == NEW_ACTIVE
    for stem in SHIPPED:
        assert link(box, f"hai-{stem}.service") == f"pronis-{stem}.service"
    n = len(box.calls())
    assert box.apply() == []
    assert not [c for c in box.calls()[n:] if c.startswith(("stop", "start"))]


def test_a_rerun_changes_nothing(box):
    box.old_install()
    box.apply()
    snapshot = ({p.name: os.readlink(p) for p in [*box.base.glob("*"), *box.wants.glob("*")] if p.is_symlink()},
                box.active())
    n = len(box.calls())
    assert box.apply() == []
    assert ({p.name: os.readlink(p) for p in [*box.base.glob("*"), *box.wants.glob("*")] if p.is_symlink()},
            box.active()) == snapshot
    assert not [c for c in box.calls()[n:] if c.startswith(("stop", "start"))]
    assert box.violations() == ""


def test_what_was_off_stays_off(box):
    box.old_install(off=("cinny-other", "bridge@slack", "hai-bridge@telegram"))
    box.set_active(box.active() - {"hai-bridge@slack.service"})
    assert box.apply() == []
    assert box.active() == NEW_ACTIVE - {"pronis-cinny-other.service", "pronis-bridge@slack.service",
                                         "pronis-bridge@telegram.service"}
    assert box.violations() == ""
    # still enabled under both names: the owner's switch is the running state, not the link
    assert (box.wants / "pronis-bridge@slack.service").is_symlink()


def test_a_stop_that_fails_leaves_the_old_running_and_starts_nothing(box, monkeypatch):
    box.old_install()
    before = box.active()
    monkeypatch.setenv("FAKE_STOP_FAILS", "hai-tuwunel.service")
    problems = box.apply()
    assert problems and "hai-tuwunel.service is still running" in problems[0]
    assert box.violations() == ""
    assert box.active() == before  # what had been stopped runs again under its old name
    assert not any(n.startswith("pronis-") for n in box.active())
    assert not any(c.startswith("start pronis-") or c.startswith("link") for c in box.calls())
    assert not (box.base / "pronis-tuwunel.service").exists()
    assert os.path.isabs(link(box, "hai-tuwunel.service"))  # left as it was
    # the next run, with the stop working again, finishes the move
    monkeypatch.delenv("FAKE_STOP_FAILS")
    assert box.apply() == [] and box.active() == NEW_ACTIVE and box.violations() == ""


@pytest.mark.parametrize("crash", ["link", "daemon-reload"])
def test_a_run_killed_halfway_is_finished_by_the_next(box, monkeypatch, crash):
    box.old_install()
    monkeypatch.setenv("FAKE_CRASH_ON", crash)
    with pytest.raises(subprocess.CalledProcessError):
        box.apply()
    assert box.active() == set()  # stopped, not started: nothing runs twice, nothing runs
    monkeypatch.delenv("FAKE_CRASH_ON")
    assert box.apply() == []
    assert box.active() == NEW_ACTIVE
    assert box.violations() == ""
    assert not list(box.home.rglob(".addons-units-stopped"))


def test_a_fresh_box_links_the_new_names_and_stops_nothing(box):
    assert box.apply() == []
    assert not [c for c in box.calls() if c.startswith(("stop", "start"))]
    assert (box.base / "pronis-tuwunel.service").is_symlink()
    assert not [p for p in box.base.glob("hai-*")]  # no old name is made where there was none
    assert box.active() == set() and box.violations() == ""


def test_the_old_template_file_gone_is_repointed_not_left_dangling(box):
    box.old_install()
    shutil.rmtree(box.root / "texting-old")  # the pull deleted what the old links named
    assert box.apply() == []
    for b in BRIDGES:
        assert (box.wants / f"hai-bridge@{b}.service").resolve() == (
            box.root / "texting/units/pronis-bridge@.service").resolve()
        # absolute, it would be a second bridge on the same session beside the pronis- one
        assert link(box, f"hai-bridge@{b}.service") == "pronis-bridge@.service"
    assert box.active() == NEW_ACTIVE and box.violations() == ""


def test_a_manifest_still_on_the_old_names_behaves_as_before(box):
    """new root, old units (the pin has not moved): no new name, so no pair, no stop, no link rename."""
    old = box.root / "texting/units/hai-tuwunel.service"
    old.write_text("[Service]\nExecStart=/bin/true\n")
    box.contrib = {"units": [str(old)], "addons": [], "missing": [], "broken": {}}
    box.set_active({"hai-tuwunel.service"})
    assert box.apply() == []
    assert box.active() == {"hai-tuwunel.service"}
    assert not [c for c in box.calls() if c.startswith(("stop", "start"))]
    assert (box.base / "hai-tuwunel.service").resolve() == old.resolve()


def test_a_unit_whose_old_link_is_gone_is_still_stopped_first(box):
    """A stop that failed leaves the unit running while setup goes on and removes its dangling link."""
    box.old_install()
    for p in [*box.base.glob("hai-*"), *box.wants.glob("hai-*")]:
        if not p.is_dir():
            p.unlink()
    assert box.apply() == []
    assert box.active() == NEW_ACTIVE and box.violations() == ""


def test_setup_then_leaves_no_old_name_behind(box):
    """The whole crossing: the addons' units move, then rename_box removes every old link, instances included."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "install"))
    import rename_box
    box.old_install()
    (box.base / "pronis.target").write_text("[Unit]\n")
    assert box.apply() == []
    rename_box.run(box.home, reload=lambda: None)
    assert not [p for p in [*box.base.glob("*"), *box.base.glob("*.wants/*")] if p.name.startswith("hai")]
    assert {p.name for p in (box.base / "pronis.target.wants").iterdir()} == NEW_ACTIVE
    assert box.active() == NEW_ACTIVE and box.violations() == ""


@pytest.mark.skipif(not SYSTEMD.exists(), reason="no systemd to load units")
@pytest.mark.parametrize("pulled", [False, True])
def test_systemd_loads_each_unit_once(box, tmp_path, pulled):
    """systemd itself, run in test mode against the result: the old names resolve to the new units."""
    box.old_install()
    if pulled:
        shutil.rmtree(box.root / "texting-old")
    box.apply()
    target = ["hai-" + s + ".service" for s in SHIPPED if "@" not in s] + [f"hai-bridge@{b}.service" for b in BRIDGES]
    (box.base / "hai.target").write_text("[Unit]\nWants=" + " ".join(target) + " " + " ".join(
        n.replace("hai-", "pronis-", 1) for n in target) + "\n")
    run = tmp_path / "run"
    run.mkdir(mode=0o700)
    env = {**os.environ, "HOME": str(box.home), "XDG_CONFIG_HOME": str(box.home / ".config"),
           "XDG_RUNTIME_DIR": str(run)}
    done = subprocess.run([str(SYSTEMD), "--user", "--test", "--unit=hai.target"], env=env, capture_output=True,
                          text=True, timeout=60)
    # The arrow is `->` outside a UTF-8 locale.
    loaded = {line.split("Unit ", 1)[1].rstrip(":") for line in done.stdout.splitlines()
              if line.strip().startswith(("→ Unit ", "-> Unit ")) and line.split("Unit ", 1)[1].startswith(("hai-", "pronis-"))}
    assert loaded == set(NEW_ACTIVE), (done.returncode, done.stderr[-2000:], done.stdout[:500])


def test_a_held_unit_no_addon_ships_any_more_is_dropped_not_failed_forever(box, monkeypatch):
    """The laptop on 2026-12-13: the move journal of 2026-12-11 still held pronis-cinny-other, which texting
    no longer ships; its start failed on every setup run ("failed to start, run setup again") and the journal
    was never cleared, so the move it guards never finished either."""
    retired = "pronis-cinny-other.service"
    box.contrib["units"] = [u for u in box.units if Path(u).name != retired]
    journal = addons._held_path()
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(json.dumps([retired, "pronis-tuwunel.service", "pronis-bridge@whatsapp.service"]))
    monkeypatch.setenv("FAKE_START_FAILS", retired)
    assert box.apply() == []
    assert box.active() == {"pronis-tuwunel.service", "pronis-bridge@whatsapp.service"}
    assert not journal.exists()
