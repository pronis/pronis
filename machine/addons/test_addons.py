"""addons.py: schema, state file, enable/disable/switch rules, contributions, the four-guard seam."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import addons

SCRIPT = Path(addons.__file__)
REAL_CATALOGUE = SCRIPT.with_name("catalogue.toml")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for var in ("PRONIS_ADDONS_CATALOGUE", "PRONIS_ADDONS_LOCAL_CATALOGUE", "PRONIS_REPOS", "PRONIS_COMPANIONS_CATALOGUE", "XDG_CACHE_HOME"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path / "home"


@pytest.fixture(autouse=True)
def no_network_git(monkeypatch):
    """No test reaches a real git server: a clone or fetch of a network URL fails the test at once
    (an unattended clone against a server that wants credentials once opened password dialogs)."""
    real = subprocess.run
    network = ("http://", "https://", "ssh://", "git@", "git://")

    def guarded(argv, *a, **kw):
        if isinstance(argv, list) and argv[:1] == ["git"] and any(str(x).startswith(network) for x in argv):
            raise AssertionError(f"test would reach a git server: {argv}")
        if isinstance(argv, list) and "try-restart" in argv:
            raise AssertionError(f"test would restart this computer's own unit: {argv}")
        return real(argv, *a, **kw)

    monkeypatch.setattr(addons.subprocess, "run", guarded)


@pytest.fixture
def world(tmp_path):
    """(catalogue, repos root, state path); add addons with `add`."""
    root, state = tmp_path / "repos", tmp_path / "state" / "addons"
    root.mkdir()
    cat: dict = {}

    class W:
        catalogue, repos, state_path = cat, root, state

        @staticmethod
        def add(aid, extra="", default=False, manifest=True, **fields):
            cat[aid] = {"repo": f"https://x/{aid}.git", "commit": "", "dir": aid, "default": default}
            d = root / aid
            d.mkdir(exist_ok=True)
            if manifest:
                head = {"id": f'"{aid}"', "core_api": "1", "name": f'"{aid.title()}"', "slots": '["surface"]',
                        "tier": '"supported"'}
                head.update(fields)
                (d / "addon.toml").write_text("".join(f"{k} = {v}\n" for k, v in head.items()) + extra)
            return d

        @staticmethod
        def on(*ids):
            state.parent.mkdir(parents=True, exist_ok=True)
            state.write_text(" ".join(ids))

        def args(self):
            return self.catalogue, self.repos, self.state_path

    return W()


def contrib(w):
    return json.dumps(addons.contributions(*w.args()), indent=1, sort_keys=True)


def test_full_manifest_parses(world):
    d = world.add("full", provides='["matrix-client"]', extra="""
[requires]
addons = ["base"]
apps = ["syncthing"]
[[panels]]
id = "full-panel"
category = "world"
html = "cockpit/p.html"
js = "cockpit/p.js"
css = "cockpit/p.css"
[jobs]
file = "jobs.toml"
[engine]
plugins = ["full.plugin"]
pythonpath = ["src"]
tools = ["t1"]
[units]
files = ["units/full.service"]
[setup]
steps = "setup.py"
[install]
script = "bin/install.sh"
[sync]
script = "bin/sync.py"
[senses]
checks = ["full.checks"]
pythonpath = ["src"]
[[doctor]]
name = "full :1"
url = "http://127.0.0.1:1/v"
when_file = "full-choice"
when_words = ["own"]
[[overrides]]
kind = "panel"
id = "calendar"
""")
    for f in ("cockpit/p.html", "cockpit/p.js", "cockpit/p.css", "jobs.toml", "units/full.service", "setup.py", "bin/install.sh", "bin/sync.py"):
        (d / f).parent.mkdir(exist_ok=True)
        (d / f).write_text("")
    (d / "src").mkdir()
    m = addons.load_manifest("full", d)
    top = d.resolve()
    assert m == {
        "id": "full", "provides": ["matrix-client"], "name": "Full", "description": None, "slots": ["surface"], "tier": "supported",
        "requires": {"addons": ["base"], "apps": ["syncthing"]},
        "panels": [{"id": "full-panel", "category": "world", "html": f"{top}/cockpit/p.html",
                    "js": f"{top}/cockpit/p.js", "css": f"{top}/cockpit/p.css"}],
        "jobs_file": f"{top}/jobs.toml",
        "engine": {"plugins": ["full.plugin"], "pythonpath": [f"{top}/src"], "tools": ["t1"], "restart": False},
        "units": [f"{top}/units/full.service"], "setup_steps": f"{top}/setup.py",
        "install_script": f"{top}/bin/install.sh", "sync_script": f"{top}/bin/sync.py",
        "doctor": [{"name": "full :1", "url": "http://127.0.0.1:1/v", "note": "",
                    "when_file": "full-choice", "when_words": ["own"]}],
        "overrides": [{"kind": "panel", "id": "calendar"}], "surface": None,
        "senses": {"checks": ["full.checks"], "pythonpath": [f"{top}/src"]}, "image": None, "docs": None, "pages": [],
    }


@pytest.mark.parametrize("fields,extra,key", [
    ({"slots": '["nope"]'}, "", "slots"),
    ({"core_api": "2"}, "", "core_api"),
    ({"tier": '"x"'}, "", "tier"),
    ({"id": '"other"'}, "", "id"),
    ({"bogus": "1"}, "", "bogus"),
    ({}, "default = true\n", "default"),  # the catalogue alone says what ships on
    ({}, "[jobs]\nfile = \"../outside.toml\"\n", "jobs.file"),
    ({}, "[engine]\nplugins = [\"Bad-Name\"]\n", "engine.plugins"),
    ({}, "[engine]\nrestart = \"yes\"\n", "engine.restart"),
    ({}, "[units]\nfiles = [\"a.txt\"]\n", "units.files"),
    ({}, "[jobs]\nfile = \"missing.toml\"\n", "jobs.file"),
    ({}, "[jobs]\nfiles = \"x\"\n", "jobs.files"),
    ({}, "[install]\nscript = \"missing.sh\"\n", "install.script"),
    ({}, "[install]\nscript = \"../outside.toml\"\n", "install.script"),
    ({}, "[install]\nrun = \"x.sh\"\n", "run"),
    ({}, '[[panels]]\nid = "p"\ncategory = "x"\njs = "p.js"\nplace = "dock"\n', "panels.p.place"),
    ({}, '[[panels]]\nid = "p"\ncategory = "x"\nplace = "page"\n', "a page panel needs js"),
    ({}, '[[panels]]\nid = "p"\ncategory = ""\n', "a category"),
    ({}, '[[panels]]\nid = "p"\ncategory = "x"\ntitle = 3\n', "panels.p.title"),
    ({}, '[[doctor]]\nname = "n"\n', "doctor"),
    ({}, '[[doctor]]\nname = "n"\nurl = "u"\nwhen_file = "f"\n', "when_file"),
    ({}, '[[doctor]]\nname = "n"\nurl = "u"\nwhen_file = "../f"\nwhen_words = ["a"]\n', "when_file"),
    ({}, '[[doctor]]\nname = "n"\nurl = "u"\nport = 1\n', "port"),
    ({"image": '"missing.png"'}, "", "image"),
    ({"image": '"../outside.png"'}, "", "image"),
    ({"image": '"shot.gif"'}, "", "image"),
    ({"image": '"big.png"'}, "", "image"),
])
def test_invalid_manifest_names_the_key(world, fields, extra, key):
    d = world.add("bad", extra=extra, **fields)
    (d.parent / "outside.toml").write_text("")
    (d.parent / "outside.png").write_bytes(b"x")
    (d / "shot.gif").write_bytes(b"x")
    (d / "big.png").write_bytes(b"x" * (addons.IMAGE_MAX + 1))
    with pytest.raises(addons.ManifestError) as e:
        addons.load_manifest("bad", d)
    assert key in str(e.value) and "addon.toml" in str(e.value)


SURF = '[surface]\nhandlers = ["modx.handlers", "modx.more"]\n'


def surface_addon(world, extra=SURF, aid="srf"):
    d = world.add(aid, extra=extra)
    (d / "src").mkdir(exist_ok=True)
    return d


def test_surface_contributed_with_absolute_pythonpath(world):
    d = surface_addon(world, SURF + 'pythonpath = ["src", "."]\n')
    world.add("plain")
    world.on("plain", "srf")
    c = addons.contributions(*world.args())
    top = str(d.resolve())
    assert c["surface"] == [{"addon": "srf", "pythonpath": [f"{top}/src", top],
                             "handlers": ["modx.handlers", "modx.more"]}]


def test_surface_pythonpath_defaults_to_the_addon_dir(world):
    d = surface_addon(world)
    assert addons.load_manifest("srf", d)["surface"]["pythonpath"] == [str(d.resolve())]


def test_surface_empty_with_no_addon_enabled(world):
    surface_addon(world)
    world.on()
    assert addons.contributions(*world.args())["surface"] == []


@pytest.mark.parametrize("extra,key", [
    ('[surface]\nhandlers = ["Bad-Name"]\n', "surface.handlers"),
    ('[surface]\nhandlers = ["a..b", "A"]\n', "surface.handlers"),
    ('[surface]\nhandlers = []\n', "surface.handlers"),
    ('[surface]\n', "surface.handlers"),
    ('[senses]\nchecks = ["Bad-Name"]\n', "senses.checks"),
    ('[senses]\nchecks = []\n', "senses.checks"),
    ('[senses]\npythonpath = ["."]\n', "senses.checks"),
    ('[senses]\nchecks = ["a"]\npythonpath = ["gone"]\n', "senses.pythonpath"),
    ('[senses]\nchecks = ["a"]\nevery = 5\n', "senses"),
    ('[surface]\nhandlers = ["ok"]\nbogus = 1\n', "surface.bogus"),
    ('[surface]\nhandlers = ["ok"]\npythonpath = ["nope"]\n', "surface.pythonpath"),
    ('[surface]\nhandlers = ["ok"]\npythonpath = [".."]\n', "surface.pythonpath"),
])
def test_invalid_surface_names_the_key(world, extra, key):
    d = surface_addon(world, extra)
    with pytest.raises(addons.ManifestError) as e:
        addons.load_manifest("srf", d)
    assert key in str(e.value) and "addon.toml" in str(e.value)


def test_core_api_message_names_both_numbers(world):
    d = world.add("old", core_api="7")
    with pytest.raises(addons.ManifestError, match=r"addon says 7, this core is 1"):
        addons.load_manifest("old", d)


def test_unknown_id_refused(world):
    with pytest.raises(addons.Refused, match="unknown addon 'nope'"):
        addons.enable("nope", *world.args(), [])
    with pytest.raises(addons.Refused, match="unknown addon 'nope'"):
        addons.disable("nope", *world.args())


def test_state_defaults_empty_and_corrupt(world):
    world.add("a", default=True)
    world.add("b")
    assert addons.enabled(world.catalogue, world.state_path) == ["a"]  # fresh box
    world.on()
    assert addons.enabled(world.catalogue, world.state_path) == []  # empty file means none
    world.on("a", "Bad_Id")
    with pytest.raises(addons.StateError, match="Bad_Id"):
        addons.enabled(world.catalogue, world.state_path)


def test_round_trip_through_file(world):
    world.add("a", default=True)
    world.add("b")
    assert addons.enable("b", *world.args(), []) == ["a", "b"]
    assert world.state_path.read_text() == "a b\n"
    assert addons.disable("a", *world.args()) == ["b"]
    assert world.state_path.read_text() == "b\n"
    assert not list(world.state_path.parent.glob("*.tmp"))


def test_the_manifest_is_read_from_addon_toml_only(world):
    d = world.add("both", name='"New"')
    assert addons.load_manifest("both", d)["name"] == "New"
    (d / "addon.toml").rename(d / "other.toml")
    assert addons.manifest_file(d) is None and addons.load_manifest("both", d) is None


def test_enable_refuses_missing_manifest_and_invalid(world):
    world.add("gone", manifest=False)
    world.add("bad", slots='["nope"]')
    with pytest.raises(addons.Refused, match="no addon.toml"):
        addons.enable("gone", *world.args(), [])
    with pytest.raises(addons.ManifestError, match="slots"):
        addons.enable("bad", *world.args(), [])
    assert not world.state_path.exists()


def test_requires_refused_and_disable_refused(world):
    world.add("base")
    world.add("top", extra='[requires]\naddons = ["base"]\napps = ["syncthing"]\n')
    with pytest.raises(addons.Refused, match="requires addon.*: base"):
        addons.enable("top", *world.args(), ["syncthing"])
    addons.enable("base", *world.args(), [])
    addons.enable("top", *world.args(), ["syncthing"])
    with pytest.raises(addons.Refused, match="top requires base"):
        addons.disable("base", *world.args())
    assert addons.enabled(world.catalogue, world.state_path) == ["base", "top"]


def companion_world(world, monkeypatch, installed=False):
    """An addon `needy` requiring the companion `big` (1.7 GB), with the companion's probe file present or not."""
    probe = world.repos.parent / "big-engine"
    cats = world.repos.parent / "companions.json"
    cats.write_text(json.dumps([{"id": "big", "label": "Big", "why": "", "version": "1.7 GB", "detect": [str(probe)]},
                                {"id": "other", "label": "Other", "why": "", "version": "2.0.1", "detect": [str(probe) + "x"]}]))
    monkeypatch.setenv("PRONIS_COMPANIONS_CATALOGUE", str(cats))
    world.add("needy", extra='[requires]\napps = ["big"]\n')
    if installed:
        probe.write_text("")
    return probe


def test_enable_ticks_the_required_app_instead_of_refusing(world, monkeypatch, home):
    companion_world(world, monkeypatch)
    stored = addons._companions().path()
    addons.enable("needy", *world.args(), addons.ticked_apps())
    assert stored.read_text() == "big\n"  # through companions' own choose: one writer, one file
    assert addons.enabled(world.catalogue, world.state_path) == ["needy"]


def test_enable_keeps_the_apps_already_ticked_and_ticks_nothing_when_all_are(world, monkeypatch, home):
    companion_world(world, monkeypatch)
    addons._companions().choose("other")
    addons.enable("needy", *world.args(), addons.ticked_apps())
    assert addons.ticked_apps() == ["other", "big"]
    before = (addons._companions().path()).stat().st_mtime_ns
    addons.disable("needy", *world.args())
    addons.enable("needy", *world.args(), addons.ticked_apps())
    assert (addons._companions().path()).stat().st_mtime_ns == before


def test_a_refused_enable_ticks_nothing(world, monkeypatch, home):
    companion_world(world, monkeypatch)
    world.add("both", extra='[requires]\naddons = ["missing"]\napps = ["big"]\n')
    with pytest.raises(addons.Refused, match="requires addon"):
        addons.enable("both", *world.args(), [])
    assert not (addons._companions().path()).exists()


def test_an_app_the_companions_table_lacks_is_a_refusal_not_a_crash(world, monkeypatch, home):
    companion_world(world, monkeypatch)
    world.add("odd", extra='[requires]\napps = ["nope"]\n')
    with pytest.raises(addons.Refused, match="unknown app 'nope'"):
        addons.enable("odd", *world.args(), [])
    assert addons.enabled(world.catalogue, world.state_path) == []


def test_an_app_only_sudo_installs_refuses_the_enable_with_its_command(world, monkeypatch, home):
    """The switch cannot run sudo, and the addon's install fails without the app (Messages without Tailscale):
    the refusal says the command to run, ticks nothing, and the enable goes through once the app is there."""
    probe = world.repos.parent / "vpn-bin"
    cats = world.repos.parent / "companions.json"
    cats.write_text(json.dumps([{"id": "vpn", "label": "Vpn", "why": "", "version": "1", "detect": [str(probe)],
                                 "command": "curl -fsSL https://vpn.example/install.sh | sh\nsudo vpn up"}]))
    monkeypatch.setenv("PRONIS_COMPANIONS_CATALOGUE", str(cats))
    world.add("chat", extra='[requires]\napps = ["vpn"]\n')
    with pytest.raises(addons.Refused) as refused:
        addons.enable("chat", *world.args(), [])
    assert "needs Vpn, which needs sudo" in str(refused.value)
    assert "curl -fsSL https://vpn.example/install.sh | sh; then sudo vpn up" in str(refused.value)
    assert addons.enabled(world.catalogue, world.state_path) == [] and not (addons._companions().path()).exists()
    probe.write_text("")
    addons.enable("chat", *world.args(), ["vpn"])
    assert addons.enabled(world.catalogue, world.state_path) == ["chat"]


def test_switch_ticks_the_new_addons_app(world, monkeypatch, home):
    companion_world(world, monkeypatch)
    world.add("old")
    addons.enable("old", *world.args(), [])
    addons.switch("old", "needy", *world.args(), addons.ticked_apps())
    assert addons.ticked_apps() == ["big"]


@pytest.mark.parametrize("sizes, want", [
    (["1.7 GB"], "1.7 GB"),
    (["1.7 GB", "300 MB"], "2 GB"),
    (["800 mb", "100 MB"], "900 MB"),
    (["0.14.1", "18.18.1"], None),  # a pin is not a size
    ([], None),
])
def test_download_sums_the_sizes_and_ignores_pins(sizes, want):
    assert addons.download(sizes) == want


def test_a_row_says_what_enabling_downloads_until_the_app_is_installed(world, monkeypatch):
    probe = companion_world(world, monkeypatch)
    row = next(r for r in addons.rows(*world.args()) if r["id"] == "needy")
    assert row["download"] == "1.7 GB" and row["missing_apps"] == ["big"]
    probe.write_text("")
    row = next(r for r in addons.rows(*world.args()) if r["id"] == "needy")
    assert row["download"] is None and row["missing_apps"] == []


def test_a_row_without_requirements_has_no_download(world, monkeypatch):
    companion_world(world, monkeypatch)
    world.add("plain")
    row = next(r for r in addons.rows(*world.args()) if r["id"] == "plain")
    assert row["download"] is None and row["missing_apps"] == []


def test_the_real_voice_addon_requires_the_voice_companion_and_names_its_size():
    voice = next(r for r in addons._companions().TABLE if r["id"] == "voice")
    assert addons.download([voice["version"]]) == "1.7 GB"


def test_override_and_panel_conflicts_refused(world, tmp_path):
    ov = '[[overrides]]\nkind = "panel"\nid = "calendar"\n'
    world.add("a", extra=ov)
    world.add("b", extra=ov)
    addons.enable("a", *world.args(), [])
    with pytest.raises(addons.Refused, match="override panel 'calendar' is already claimed by a"):
        addons.enable("b", *world.args(), [])
    for n in ("c", "d"):
        d = world.add(n, extra='[[panels]]\nid = "same"\ncategory = "x"\njs = "p.js"\n')
        (d / "p.js").write_text("")
    addons.enable("c", *world.args(), [])
    with pytest.raises(addons.Refused, match="panel id 'same' collides with a panel of c"):
        addons.enable("d", *world.args(), [])


def test_provides_clash_refused(world):
    world.add("ma", provides='["matrix-client"]')
    world.add("mb", provides='["matrix-client"]')
    addons.enable("ma", *world.args(), [])
    with pytest.raises(addons.Refused, match="capability 'matrix-client' is already provided by ma"):
        addons.enable("mb", *world.args(), [])


def test_switch_round_trip_and_atomic_refusal(world):
    world.add("ma", provides='["matrix-client"]')
    world.add("mb", provides='["matrix-client"]')
    world.add("bad", provides='["matrix-client"]', slots='["nope"]')
    world.add("needy", extra='[requires]\naddons = ["ma"]\n')
    addons.enable("ma", *world.args(), [])
    assert addons.switch("ma", "mb", *world.args(), []) == ["mb"]  # mb clashes with ma only until ma leaves
    assert world.state_path.read_text() == "mb\n"
    assert addons.contributions(*world.args())["provides"] == {"matrix-client": "mb"}
    assert addons.switch("mb", "ma", *world.args(), []) == ["ma"]
    before = world.state_path.read_bytes()
    with pytest.raises(addons.ManifestError):
        addons.switch("ma", "bad", *world.args(), [])
    with pytest.raises(addons.Refused, match="unknown"):
        addons.switch("ma", "nope", *world.args(), [])
    with pytest.raises(addons.Refused, match="not enabled"):
        addons.switch("mb", "ma", *world.args(), [])
    assert world.state_path.read_bytes() == before  # every refused switch left the file byte-identical
    addons.enable("needy", *world.args(), [])
    before = world.state_path.read_bytes()
    with pytest.raises(addons.Refused, match="needy requires ma"):
        addons.switch("ma", "mb", *world.args(), [])
    assert world.state_path.read_bytes() == before


def test_guard4_contributions_byte_stable(world):
    world.add("base", default=True)
    d = world.add("extra", provides='["cap"]', extra='[jobs]\nfile = "jobs.toml"\n[engine]\ntools = ["t"]\n')
    (d / "jobs.toml").write_text("")
    before = contrib(world)
    addons.enable("extra", *world.args(), [])
    during = json.loads(contrib(world))
    assert during["addons"] == ["base", "extra"] and during["provides"] == {"cap": "extra"}
    assert during["jobs_files"] == [str(d.resolve() / "jobs.toml")] and during["engine"]["tools"] == ["t"]
    addons.disable("extra", *world.args())
    assert contrib(world) == before


def test_guard4_byte_stable_with_surface(world):
    world.add("base", default=True)
    surface_addon(world)
    before = contrib(world)
    addons.enable("srf", *world.args(), [])
    assert json.loads(contrib(world))["surface"][0]["addon"] == "srf"
    addons.disable("srf", *world.args())
    assert contrib(world) == before


def test_cli_end_to_end(world, tmp_path, home):
    d = world.add("cli", extra='[[panels]]\nid = "cli"\ncategory = "x"\njs = "p.js"\n')
    (d / "p.js").write_text("")
    cat = tmp_path / "cat.toml"
    cat.write_text('[addons.cli]\nrepo = "https://x/cli.git"\ncommit = ""\ndir = "cli"\ndefault = false\n')
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "PRONIS_ADDONS_CATALOGUE": str(cat), "PRONIS_REPOS": str(world.repos)}
    (home / ".config/pronis").mkdir(parents=True, exist_ok=True)  # a box that has run setup

    def run(*a):
        return subprocess.run([sys.executable, str(SCRIPT), *a], capture_output=True, text=True, env=env)

    r = run()
    assert r.returncode == 0 and json.loads(r.stdout)["addons"] == [
        {"id": "cli", "image": None, "art": None, "stability": None, "unpublished": False, "warning": None, "name": "Cli", "description": None, "default": False, "enabled": False, "new": True, "installed": True,
         "slots": ["surface"], "tier": "supported", "error": None, "docs": False,
         "adds": {"panels": [{"id": "cli", "category": "x"}], "jobs": [], "units": [], "tools": [], "restart": False},
         "requires": {"addons": [], "apps": []}, "missing_apps": [], "brings": [], "needs": [], "suggests": [], "includes": [], "uses": [], "download": None,
         "about": {"size": 125, "created": None, "updated": None, "version": None}}]
    assert run("enable", "nope").returncode == 2
    before = run("contributions").stdout
    assert run("enable", "cli").returncode == 0
    assert (home / ".config/pronis/addons").read_text() == "cli\n"
    after = run("contributions").stdout
    assert json.loads(after)["panels"][0]["addon"] == "cli" and after != before, "enabling grows contributions"
    assert run("disable", "cli").returncode == 0
    assert run("contributions").stdout == before, "disabling returns contributions byte for byte"
    (home / ".config/pronis/addons").write_text("BAD")
    assert run().returncode == 1


def test_dreaming_says_it_needs_an_engine_restart_and_names_its_jobs():
    # context starts anneal only as the engine starts, so the Marketplace offers the restart (surface marketplace.js).
    adds = addons._adds(addons.load_manifest("dreaming", REAL_CATALOGUE.parents[2] / "background/dreaming"))
    assert adds["restart"] is True and {j["id"] for j in adds["jobs"]} == {"dream-tick", "dream-wrap"}


def test_guard2_every_catalogue_entry_validates():
    cat = addons.load_catalogue(REAL_CATALOGUE)
    root = addons.repos_root()
    checked = 0
    for aid, row in cat.items():
        if addons.checkout(row, root).is_dir():
            m = addons.load_manifest(aid, addons.addon_dir(row, root))
            assert m is not None, f"{aid}: checkout has no manifest"
            checked += 1
    if not checked:
        pytest.skip(f"catalogue has {len(cat)} entries and none is checked out under {root}: nothing to validate yet")


@pytest.fixture
def remote(tmp_path):
    """A local repo standing in for the addon's own one: (url, pinned commit, later commit)."""
    src = tmp_path / "src"
    src.mkdir()
    git = lambda *a: subprocess.run(["git", "-C", str(src), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                    check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q", "-b", "main")
    (src / "addon.toml").write_text('id = "far"\ncore_api = 1\nname = "Far"\ndescription = "Lives elsewhere."\n'
                                        'slots = ["surface"]\ntier = "supported"\n')
    git("add", "."), git("commit", "-q", "-m", "one")
    pinned = git("rev-parse", "HEAD")
    (src / "later.txt").write_text("x")
    git("add", "."), git("commit", "-q", "-m", "two")
    return str(src), pinned, git("rev-parse", "HEAD")


def far(world, remote, commit=None):
    world.catalogue["far"] = {"repo": remote[0], "commit": remote[1] if commit is None else commit,
                              "dir": "far", "default": False}


def test_enable_clones_a_missing_checkout_at_the_pin(world, remote):
    far(world, remote)
    assert addons.enable("far", *world.args(), []) == ["far"]
    dest = world.repos / "far"
    head = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    assert head == remote[1] and not (dest / "later.txt").exists()
    assert subprocess.run(["git", "-C", str(dest), "remote"], capture_output=True, text=True).stdout.split() == ["origin"]
    assert addons.rows(*world.args())[0]["description"] == "Lives elsewhere."


def test_a_bare_repo_name_resolves_on_the_boxs_own_git_server(world, remote, tmp_path, monkeypatch):
    """The catalogue names supported addons by repo name; PRONIS_GIT_BASE wins, else the root's origin remote."""
    src = Path(remote[0])
    base = tmp_path / "server"
    base.mkdir()
    src.rename(base / "far.git")
    world.catalogue["far"] = {"repo": "far", "commit": remote[1], "dir": "far", "default": False}
    monkeypatch.setenv("PRONIS_GIT_BASE", str(base))
    assert addons.clone("far", world.catalogue, world.repos) is True
    monkeypatch.delenv("PRONIS_GIT_BASE")
    _REAL_RUN(["git", "init", "-q", str(world.repos)], check=True)
    _REAL_RUN(["git", "-C", str(world.repos), "remote", "add", "origin", f"{base}/root.git"], check=True)
    assert addons.repo_url("far", world.repos) == f"{base}/far.git"
    assert addons.repo_url("https://elsewhere/x.git", world.repos) == "https://elsewhere/x.git"
    subprocess.run(["git", "-C", str(world.repos), "remote", "remove", "origin"], check=True)
    with pytest.raises(addons.CloneFailed, match="no PRONIS_GIT_BASE and no git remote"):
        addons.repo_url("far", world.repos)


_REAL_RUN = subprocess.run  # taken before no_network_git patches it: adding a remote reaches no server


def _github_origin(world):
    _REAL_RUN(["git", "init", "-q", str(world.repos)], check=True)
    _REAL_RUN(["git", "-C", str(world.repos), "remote", "add", "origin", "https://github.com/pronis/pronis.git"], check=True)


def test_an_addon_clone_is_named_origin_beside_a_github_root(world, remote):
    _github_origin(world)
    far(world, remote)
    assert addons.clone("far", world.catalogue, world.repos) is True
    dest = world.repos / "far"
    assert subprocess.run(["git", "-C", str(dest), "remote"], capture_output=True, text=True).stdout.split() == ["origin"]


def test_a_private_addon_refused_for_want_of_a_login_prints_the_steps_and_the_install_goes_on(
        world, tmp_path, monkeypatch, capsys):
    """GitHub answers a stranger 401 for a private repo; install.sh runs `addons.py clone` and must not fail on it."""
    import http.server
    import threading

    class Refuse(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="github"')
            self.end_headers()

        def log_message(self, *args):
            pass

    monkeypatch.setattr(addons.subprocess, "run", _REAL_RUN)  # a loopback server of this test, not a real one
    _github_origin(world)
    server = http.server.HTTPServer(("127.0.0.1", 0), Refuse)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        world.catalogue["far"] = {"repo": f"http://127.0.0.1:{server.server_port}/pronis/texting.git", "commit": "",
                                  "dir": "far", "default": False}
        with pytest.raises(addons.LoginNeeded) as seen:
            addons.clone("far", world.catalogue, world.repos)
        # install.sh's entry point: the refusal is reported, not raised, and the other addons are still cloned.
        monkeypatch.setattr(addons, "load_catalogue", lambda *a: world.catalogue)
        monkeypatch.setattr(addons, "repos_root", lambda: world.repos)
        monkeypatch.setattr(addons, "state_path", lambda: world.state_path)
        world.on("far")
        capsys.readouterr()
        assert addons.main(["clone"]) == 0
        said = capsys.readouterr()
    finally:
        server.shutdown()
    assert "gh auth login" in str(seen.value) and "gh auth setup-git" in str(seen.value)
    assert not (world.repos / "far").exists()
    assert isinstance(seen.value, addons.CloneFailed)
    assert json.loads(said.out) == {"cloned": [], "no_login": ["far"]}
    assert "gh auth login" in said.err


def write_rows(tmp_path, body):
    path = tmp_path / "catalogue.toml"
    path.write_text("[addons.x]\nrepo = \"x\"\ncommit = \"\"\ndir = \"x\"\ndefault = false\n" + body)
    return path


def test_a_row_may_name_the_subfolder_of_a_core_repo_that_holds_the_manifest(tmp_path):
    assert addons.load_catalogue(write_rows(tmp_path, 'path = "addons/x"\n'))["x"]["path"] == "addons/x"
    assert "path" not in addons.load_catalogue(write_rows(tmp_path, ""))["x"]


@pytest.mark.parametrize("bad", ['path = "/abs"', 'path = "../up"', 'path = "a/../b"', 'path = ""', "path = 3"])
def test_a_row_path_must_be_a_plain_relative_subfolder(tmp_path, bad):
    with pytest.raises(addons.ManifestError, match="path must"):
        addons.load_catalogue(write_rows(tmp_path, bad + "\n"))


def test_a_row_with_a_path_follows_its_repo_so_it_carries_no_pin(tmp_path):
    path = tmp_path / "catalogue.toml"
    path.write_text('[addons.x]\nrepo = "x"\ncommit = "abc"\ndir = "x"\ndefault = false\npath = "addons/x"\n')
    with pytest.raises(addons.ManifestError, match="no pin"):
        addons.load_catalogue(path)


def test_an_addon_in_a_subfolder_contributes_from_there_and_its_inputs_name_the_repo_checkout(world):
    d = world.add("sub", extra='[surface]\nhandlers = ["sub.handlers"]\n[[panels]]\nid = "p"\ncategory = "c"\njs = "p.js"\n')
    inner = world.repos / "sub/addons/sub"
    inner.mkdir(parents=True)
    (d / "addon.toml").rename(inner / "addon.toml")
    (inner / "p.js").write_text("")
    world.catalogue["sub"]["path"] = "addons/sub"
    world.on("sub")
    contrib = addons.contributions(*world.args())
    assert [p["js"] for p in contrib["panels"]] == [str(inner / "p.js")]
    assert addons.unit_inputs(contrib, *world.args())["pronis-surface"][-1] == str(d / ".git/HEAD")


@pytest.mark.parametrize("folder", ["surface", "."])
def test_an_addon_inside_a_core_checkout_leaves_its_commits_to_git_sync(world, folder):
    """Morning lives in the surface repo: its branch file moved on every surface commit, a test-only one
    included, and the card asked for a restart that changed nothing (2026-12-08). Backup lives in the
    composition root, where every docs commit restarted the cockpit (54 times in a week, 2026-12-28)."""
    d = world.add("sub", extra='[surface]\nhandlers = ["sub.handlers"]\n')
    host = world.repos / folder
    inner = host / "addons/sub"
    inner.mkdir(parents=True)
    (d / "addon.toml").rename(inner / "addon.toml")
    (host / ".git").mkdir()
    (host / ".git/HEAD").write_text("ref: refs/heads/main\n")
    world.catalogue["sub"].update(repo="core", dir=folder, path="addons/sub")
    world.on("sub")
    contrib = addons.contributions(*world.args())
    assert [e["addon"] for e in contrib["surface"]] == ["sub"]
    assert addons.unit_inputs(contrib, *world.args())["pronis-surface"] == [str(world.state_path)]


def test_the_real_catalogue_names_repos_on_the_boxs_server():
    """A full URL would send every box to one server; the owner's repos are not on a public host."""
    rows = addons.load_catalogue(REAL_CATALOGUE)
    assert rows and all("/" not in r["repo"] for r in rows.values())


def test_the_public_organisation_maps_names_private_addons_included(world, monkeypatch):
    monkeypatch.setenv("PRONIS_GIT_BASE", "https://github.com/pronis")
    assert addons.repo_url("research", world.repos) == "https://github.com/pronis/research.git"
    assert addons.repo_url("money", world.repos) == "https://github.com/pronis/money.git"


def test_clone_never_touches_an_existing_checkout(world, remote):
    far(world, remote)
    addons.enable("far", *world.args(), [])
    (world.repos / "far/mine.txt").write_text("local")
    assert addons.clone("far", world.catalogue, world.repos) is False
    assert (world.repos / "far/mine.txt").read_text() == "local"


def test_failed_clone_and_failed_pin_leave_state_and_disk_untouched(world, remote, tmp_path):
    world.catalogue["far"] = {"repo": str(tmp_path / "nowhere"), "commit": "", "dir": "far", "default": False}
    with pytest.raises(addons.Refused, match="clone failed"):
        addons.enable("far", *world.args(), [])
    far(world, remote, commit="0" * 40)
    with pytest.raises(addons.Refused, match="checkout failed"):
        addons.enable("far", *world.args(), [])
    assert not (world.repos / "far").exists() and not world.state_path.exists()


def test_invalid_manifest_after_clone_removes_the_clone(world, remote):
    far(world, remote)
    world.catalogue["far"]["dir"] = "far"
    # the cloned manifest says id "far": catalogue key differs, so the manifest check fails
    world.catalogue["other"] = world.catalogue.pop("far")
    with pytest.raises(addons.ManifestError):
        addons.enable("other", *world.args(), [])
    assert not (world.repos / "far").exists() and not world.state_path.exists()


def test_switch_clones_the_target(world, remote):
    world.add("old")
    world.on("old")
    far(world, remote)
    assert addons.switch("old", "far", *world.args(), []) == ["far"]
    assert (world.repos / "far/addon.toml").is_file()


def test_clone_subcommand_clones_every_enabled_missing_addon(world, remote, tmp_path, home, capsys):
    far(world, remote)
    world.on("far")
    cat = tmp_path / "cat.toml"
    cat.write_text(f'[addons.far]\nrepo = "{remote[0]}"\ncommit = "{remote[1]}"\ndir = "far"\ndefault = false\n')
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "PRONIS_ADDONS_CATALOGUE": str(cat), "PRONIS_REPOS": str(world.repos)}
    state = home / ".config/pronis/addons"
    state.parent.mkdir(parents=True)
    state.write_text("far\n")
    run = lambda: subprocess.run([sys.executable, str(SCRIPT), "clone"], capture_output=True, text=True, env=env)
    assert json.loads(run().stdout) == {"cloned": ["far"]}
    assert json.loads(run().stdout) == {"cloned": []}


@pytest.mark.parametrize("value", ['""', '"' + "x" * 201 + '"', "3"])
def test_description_is_validated(world, value):
    world.add("d", description=value)
    with pytest.raises(addons.ManifestError, match="description"):
        addons.load_manifest("d", world.repos / "d")


def test_install_hooks_are_contributed_in_addon_order(world, capsys):
    for aid in ("zeta", "alpha"):
        d = world.add(aid, default=True, extra='[install]\nscript = "hook.sh"\n')
        (d / "hook.sh").write_text("")
    world.add("quiet", default=True)
    got = addons.contributions(*world.args())["install_scripts"]
    assert got == [str(world.repos.resolve() / a / "hook.sh") for a in ("alpha", "zeta")]


@pytest.mark.parametrize("kind", ["install-scripts", "sync-scripts"])
def test_no_scripts_prints_nothing(kind, tmp_path):
    """git_sync runs each line as a script: a blank line once ran python on the home folder every tick."""
    cat = tmp_path / "cat.toml"
    cat.write_text("")
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "PRONIS_ADDONS_CATALOGUE": str(cat), "PRONIS_REPOS": str(tmp_path)}
    ran = subprocess.run([sys.executable, str(SCRIPT), kind], capture_output=True, text=True, env=env)
    assert (ran.returncode, ran.stdout) == (0, "")


REPO_ROOT = SCRIPT.parents[2]


@pytest.mark.parametrize("aid", ["money", "research", "hands"])
def test_guard4_real_addon_enable_then_disable_is_byte_stable(aid, tmp_path):
    """The shipped manifests, read from the real checkouts: turning one on then off leaves no trace."""
    cat = addons.load_catalogue(REAL_CATALOGUE)
    assert aid in cat, "the catalogue lists it"
    # enable() clones a missing checkout from the box's git server: a test never does, so a tree
    # without the real checkout (a worktree) skips instead of reaching the network.
    if not (REPO_ROOT / cat[aid]["dir"]).is_dir():
        pytest.skip(f"no {cat[aid]['dir']} checkout beside this tree; enable would clone it")
    state = tmp_path / "state" / "addons"
    state.parent.mkdir()
    state.write_text("")  # a box that keeps exactly its list, here none
    args = (cat, REPO_ROOT, state)
    before = json.dumps(addons.contributions(*args), indent=1, sort_keys=True)
    addons.enable(aid, *args, [])
    assert aid in addons.contributions(*args)["addons"]
    addons.disable(aid, *args)
    assert json.dumps(addons.contributions(*args), indent=1, sort_keys=True) == before


def test_a_fresh_box_gets_research_and_the_morning_brief_with_research_s_engine_entries(tmp_path):
    """Owner-confirmed defaults: research and the morning brief on, desktop control and money off (2026-12-01), Shared memory on (2026-12-26), from the real manifests."""
    cat = addons.load_catalogue(REAL_CATALOGUE)
    absent = [r["dir"] for r in cat.values() if r["default"] and not addons.addon_dir(r, REPO_ROOT).is_dir()]
    if absent:
        pytest.skip(f"no {absent} checkout beside this tree")
    got = addons.contributions(cat, REPO_ROOT, tmp_path / "no-state-file")
    assert got["addons"] == ["memory", "morning", "research"]
    assert got["engine"]["plugins"] == ["research.plugin"]
    assert got["engine"]["tools"] == ["research", "research_private", "vault_find", "vault_read"]
    assert [Path(p).parent.resolve().name for p in got["engine"]["pythonpath"]] == [(addons.checkout({"dir": "research"}, REPO_ROOT)).resolve().name]


def seen(world):
    return world.state_path.with_name("addons-seen")


def test_a_box_adopts_the_addon_whose_former_core_job_it_turned_on_until_it_has_seen_the_row(world):
    world.add("base", default=True)
    world.add("events")
    world.add("other")
    world.catalogue["events"]["adopts"] = ["ev-job", "news-job"]
    world.catalogue["other"]["adopts"] = ["off-job"]
    local = world.repos / "background/jobs.local.toml"
    local.parent.mkdir()
    local.write_text('[jobs.news-job]\nenabled = true\n[jobs.off-job]\nenabled = false\n[jobs.core-job]\nenabled = true\n')
    assert addons.adopt(*world.args(), seen(world)) == ["events"]
    assert world.state_path.read_text().split() == ["base", "events"]
    assert addons.adopt(*world.args(), seen(world)) == [], "already on"
    seen(world).write_text("base events other\n")  # what news() records after adopt
    addons.disable("events", *world.args())
    assert addons.adopt(*world.args(), seen(world)) == [] and addons.enabled(world.catalogue, world.state_path) == ["base"]


def test_a_box_that_chose_its_addons_earlier_still_adopts_a_later_one(world):
    """The state file exists (an earlier extraction), but this row is new to the box."""
    world.add("old", default=True)
    world.add("later")
    world.catalogue["later"]["adopts"] = ["later-job"]
    world.on("old")
    seen(world).write_text("old\n")
    local = world.repos / "background/jobs.local.toml"
    local.parent.mkdir()
    local.write_text("[jobs.later-job]\nenabled = true\n")
    assert addons.adopt(*world.args(), seen(world)) == ["later"]
    assert addons.enabled(world.catalogue, world.state_path) == ["later", "old"]


def test_a_box_keeps_an_addon_whose_core_job_ran_by_default_unless_it_switched_every_job_off(world):
    """`adopts` needs the job on in the local file; a job that was on by default there never appears."""
    world.add("brief")
    world.catalogue["brief"]["adopts_unless_off"] = ["b-job", "c-job"]
    world.on("other")
    assert addons.adopt(*world.args(), seen(world)) == ["brief"], "no local file: the job ran, so the addon stays"
    world.on("other")
    local = world.repos / "background/jobs.local.toml"
    local.parent.mkdir()
    local.write_text("[jobs.b-job]\nenabled = false\n")
    assert addons.adopt(*world.args(), seen(world)) == ["brief"], "one job still runs"
    world.on("other")
    local.write_text("[jobs.b-job]\nenabled = false\n[jobs.c-job]\nenabled = false\n")
    assert addons.adopt(*world.args(), seen(world)) == [], "the owner turned it all off"
    world.on("other")
    local.write_text("")
    seen(world).write_text("brief\n")
    assert addons.adopt(*world.args(), seen(world)) == [], "the owner has seen the row"


def test_an_adopts_all_row_is_kept_by_every_box_that_has_not_seen_it(world):
    world.add("other")
    world.add("watch")
    world.catalogue["watch"]["adopts_all"] = True
    world.on("other")
    assert addons.adopt(*world.args(), seen(world)) == ["watch"]
    seen(world).write_text("watch\n")
    addons.disable("watch", *world.args())
    assert addons.adopt(*world.args(), seen(world)) == []


@pytest.mark.parametrize("bad", ['adopts_unless_off = "x"', "adopts_unless_off = []", 'adopts_all = "yes"'])
def test_the_adoption_keys_are_validated(tmp_path, bad):
    with pytest.raises(addons.ManifestError, match="adopts_(unless_off|all) must"):
        addons.load_catalogue(write_rows(tmp_path, bad + "\n"))


def test_adopt_leaves_a_box_without_a_local_jobs_file_on_the_defaults(world):
    world.add("events")
    world.catalogue["events"]["adopts"] = ["ev-job"]
    assert addons.adopt(*world.args(), seen(world)) == [] and not world.state_path.exists()


def voice_world(world, monkeypatch, installed):
    """A catalogue row that adopts the companion `voice`, with the companion's probe file present or not."""
    world.add("voice")
    world.catalogue["voice"].update(name="Voice", from_core=True, adopts_apps=["voice"])
    probe = world.repos.parent / "voice-engine"
    cats = world.repos.parent / "companions.json"
    cats.write_text(json.dumps([{"id": "voice", "label": "Voice", "why": "", "version": "", "detect": [str(probe)]}]))
    monkeypatch.setenv("PRONIS_COMPANIONS_CATALOGUE", str(cats))
    if installed:
        probe.write_text("")


def test_a_box_with_the_voice_companion_adopts_voice_and_is_told_it_stays_on(world, monkeypatch):
    world.add("hands", default=True)
    voice_world(world, monkeypatch, installed=True)
    world.on("hands")  # a state file from an earlier extraction
    seen(world).write_text("hands\n")
    assert addons.adopt(*world.args(), seen(world)) == ["voice"]
    assert addons.enabled(world.catalogue, world.state_path) == ["hands", "voice"]
    assert addons.news(world.catalogue, world.state_path, seen(world)) == [
        "Voice is now an addon. It stays on here; the Marketplace switches it off."]


def test_voice_the_box_has_seen_and_switched_off_is_not_adopted_again(world, monkeypatch):
    world.add("hands", default=True)
    voice_world(world, monkeypatch, installed=True)
    world.on("hands")
    seen(world).write_text("hands voice\n")
    assert addons.adopt(*world.args(), seen(world)) == []
    assert addons.enabled(world.catalogue, world.state_path) == ["hands"]


def test_a_box_without_the_voice_companion_does_not_adopt_voice(world, monkeypatch):
    world.add("hands", default=True)
    voice_world(world, monkeypatch, installed=False)
    world.on("hands")
    seen(world).write_text("hands\n")
    assert addons.adopt(*world.args(), seen(world)) == []
    assert addons.news(world.catalogue, world.state_path, seen(world)) == [
        "Voice is now an addon, and it is off on this box until you switch it on in the Marketplace."]


def config_world(world, text):
    world.add("chat")
    world.catalogue["chat"].update(name="Chat", from_core=True, adopts_config={"chat-choice": ["own", "friend"]})
    world.add("hands", default=True)
    world.on("hands")
    seen(world).write_text("hands\n")
    if text is not None:
        (world.state_path.parent / "chat-choice").write_text(text)


@pytest.mark.parametrize("text, adopted", [("own\n", ["chat"]), ("friend", ["chat"]), ("off\n", []), ("", []), (None, [])])
def test_a_config_file_holding_an_adopting_word_adopts_the_addon(world, text, adopted):
    config_world(world, text)
    assert addons.adopt(*world.args(), seen(world)) == adopted


@pytest.mark.parametrize("text, adopted", [("own\n", ["messages"]), ("friend\n", ["messages"]), ("off\n", []), (None, [])])
def test_the_real_messages_row_is_adopted_by_an_own_or_friend_box_only(world, text, adopted):
    row = addons.load_catalogue(REAL_CATALOGUE)["messages"]
    assert row["from_core"] and not row["default"] and row["adopts_config"] == {"messages": ["own", "friend"]}
    assert row["adopts"] == ["bridges-update"] and row["repo"] == "texting"
    world.add("messages")
    world.catalogue["messages"].update(from_core=True, adopts_config=row["adopts_config"])
    world.add("hands", default=True)
    world.on("hands")
    seen(world).write_text("hands\n")
    if text is not None:
        (world.state_path.parent / "messages").write_text(text)
    assert addons.adopt(*world.args(), seen(world)) == adopted


def test_a_config_adopted_addon_the_box_has_seen_is_not_adopted_again(world):
    config_world(world, "own\n")
    seen(world).write_text("hands chat\n")
    assert addons.adopt(*world.args(), seen(world)) == []


def test_the_real_catalogue_adopts_only_apps_the_companions_table_has():
    cat = addons.load_catalogue(REAL_CATALOGUE)
    apps = [a for row in cat.values() for a in row["adopts_apps"]]
    assert apps == ["voice"], "the voice row is the one adopting a companion"
    assert set(apps) <= {r["id"] for r in addons._companions().TABLE}


def test_the_real_catalogue_adopts_only_job_ids_its_addon_no_longer_leaves_in_core():
    import tomllib
    cat = addons.load_catalogue(REAL_CATALOGUE)
    core = tomllib.loads((SCRIPT.parents[2] / "background/jobs.toml").read_text())["jobs"]
    adopted = [j for row in cat.values() for j in row["adopts"]]
    assert adopted, "no catalogue row adopts anything; the check proves nothing"
    assert not set(adopted) & set(core), "an adopted job is still core: the box would run it twice"


def test_the_real_morning_row_is_kept_by_an_existing_box_unless_it_switched_the_brief_off(world):
    """The owner's state file lists his addons and not `morning`; its job ran by default, so it never
    shows in jobs.local.toml, and the catalogue's default alone would leave his box without it."""
    cat = addons.load_catalogue(REAL_CATALOGUE)
    assert cat["morning"]["default"] and cat["morning"]["from_core"] and cat["morning"]["path"] == "addons/morning"
    world.catalogue.update({k: {**cat[k], "dir": k} for k in ("morning",)})
    world.on("hands", "voice")
    assert addons.adopt(*world.args(), seen(world)) == ["morning"]
    world.on("hands", "voice")
    local = world.repos / "background/jobs.local.toml"
    local.parent.mkdir()
    local.write_text("[jobs.morning-brief]\nenabled = false\n")
    assert addons.adopt(*world.args(), seen(world)) == []


def test_the_real_adopts_unless_off_jobs_are_in_the_addons_jobs_file_and_not_in_core():
    import tomllib
    cat = addons.load_catalogue(REAL_CATALOGUE)
    core = tomllib.loads((SCRIPT.parents[2] / "background/jobs.toml").read_text())["jobs"]
    checked = 0
    for aid, row in cat.items():
        manifest = addons.load_manifest(aid, addons.addon_dir(row, SCRIPT.parents[2]))
        if not row["adopts_unless_off"] or manifest is None:
            continue
        theirs = tomllib.loads(Path(manifest["jobs_file"]).read_text())["jobs"]
        assert set(row["adopts_unless_off"]) <= set(theirs), aid
        assert not set(row["adopts_unless_off"]) & set(core), f"{aid}: the job is still core, it would run twice"
        checked += 1
    if not checked:
        pytest.skip("no addon with adopts_unless_off is checked out beside this tree")


def test_inputs_name_the_enabled_set_the_env_file_and_each_handler_addons_checkout(world):
    world.add("events", extra='[surface]\nhandlers = ["events.handlers"]\n')
    world.add("panel-only")
    world.on("events", "panel-only")
    got = addons.unit_inputs(addons.contributions(*world.args()), *world.args())
    assert got == {"pronis-gateway": [str(world.state_path), str(addons.env_path())],
                   "pronis-surface": [str(world.state_path), str(world.repos / "events/.git/HEAD")],
                   "pronis-senses-machine": [str(world.state_path), str(addons.senses_env_path())]}


def test_inputs_name_the_checkout_of_an_addon_that_brings_checks(world):
    world.add("watch", extra='[senses]\nchecks = ["watch.checks"]\n')
    world.on("watch")
    got = addons.unit_inputs(addons.contributions(*world.args()), *world.args())
    assert got["pronis-senses-machine"][-1] == str(world.repos / "watch/.git/HEAD")
    assert str(world.repos / "watch/.git/HEAD") not in got["pronis-surface"]


def test_inputs_name_the_branch_file_of_a_handler_addon_checked_out_on_a_branch(world):
    """A commit on a checked-out branch moves `.git/refs/heads/<branch>`, never `.git/HEAD`: the surface
    ran on a committed `messages` change with no stale mark on its restart button (2026-11-25)."""
    d = world.add("events", extra='[surface]\nhandlers = ["events.handlers"]\n')
    (d / ".git").mkdir()
    (d / ".git/HEAD").write_text("ref: refs/heads/main\n")
    world.on("events")
    got = addons.unit_inputs(addons.contributions(*world.args()), *world.args())
    assert got["pronis-surface"] == [str(world.state_path), str(d / ".git/HEAD"), str(d / ".git/refs/heads/main")]


def test_inputs_name_an_enabled_addons_unit_file_under_the_unit_s_own_name(world):
    """git_sync restarts `pronis-wake` when its unit file, which lives in the addon, changes."""
    d = world.add("voice", extra='[units]\nfiles = ["units/pronis-wake.service"]\n')
    (d / "units").mkdir()
    (d / "units/pronis-wake.service").write_text("[Unit]\n")
    world.on("voice")
    got = addons.unit_inputs(addons.contributions(*world.args()), *world.args())
    assert got["pronis-wake"] == [str(d / "units/pronis-wake.service")]


def test_a_pin_bump_moves_a_detached_checkout_and_never_a_branch_one(world, remote):
    far(world, remote)
    addons.enable("far", *world.args(), [])
    dest = world.repos / "far"
    head = lambda: subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    assert addons.pin("far", world.catalogue, world.repos) is False, "already at the pin"
    world.catalogue["far"]["commit"] = remote[2]
    assert addons.pin("far", world.catalogue, world.repos) is True and head() == remote[2]
    subprocess.run(["git", "-C", str(dest), "checkout", "-q", "-b", "mine", remote[1]], check=True)
    assert addons.pin("far", world.catalogue, world.repos) is False and head() == remote[1]


def test_the_catalogue_says_what_each_present_manifest_says():
    """A box that has not cloned an addon reads its name and description from the catalogue."""
    cat = addons.load_catalogue(REAL_CATALOGUE)
    present = {a: addons.load_manifest(a, addons.addon_dir(row, SCRIPT.parents[2])) for a, row in cat.items()}
    present = {a: m for a, m in present.items() if m}
    if not present:
        pytest.skip("no addon checked out beside this tree")
    for aid, m in present.items():
        assert (cat[aid]["name"], cat[aid]["description"]) == (m["name"], m["description"]), aid


def test_news_tells_a_box_once_what_left_core_and_what_is_new(world, tmp_path):
    seen = tmp_path / "seen"
    world.add("kept", default=True)
    world.add("gone")
    world.add("old")
    world.catalogue["kept"].update(name="Kept", from_core=True)
    world.catalogue["gone"].update(name="Gone", from_core=True, description="Sums up the day.")
    world.catalogue["old"].update(name="Old", from_core=False)
    assert addons.news(world.catalogue, world.state_path, seen) == [
        "Gone is now an addon, and it is off on this box until you switch it on in the Marketplace."
        " Sums up the day.",
        "Kept is now an addon. It stays on here; the Marketplace switches it off."]
    assert addons.news(world.catalogue, world.state_path, seen) == [], "told once"
    world.add("fresh")
    world.catalogue["fresh"].update(name="Fresh", from_core=False)
    assert addons.news(world.catalogue, world.state_path, seen) == ["New addon: Fresh. It is off; the Marketplace switches it on."]
    assert set(seen.read_text().split()) == {"kept", "gone", "old", "fresh"}


def test_an_addon_is_new_until_the_owner_switches_or_dismisses_it(world):
    for a in ("aa", "bb", "cc", "dd", "ee"):
        world.add(a)
    new = lambda: {r["id"] for r in addons.rows(*world.args()) if r["new"]}
    world.on("aa", "ee")  # on before anyone answered: state alone does not address
    assert new() == {"aa", "bb", "cc", "dd", "ee"}, "a fresh box has addressed nothing"
    addons.switch("aa", "bb", *world.args(), [])
    assert new() == {"cc", "dd", "ee"}, "switch addresses both ends"
    addons.enable("cc", *world.args(), [])
    assert new() == {"dd", "ee"}
    addons.disable("ee", *world.args())
    assert new() == {"dd"}, "switching an addon off is an answer too"
    assert addons.dismiss(["dd"], world.catalogue, world.state_path) == ["aa", "bb", "cc", "dd", "ee"]
    assert new() == set() and world.state_path.read_text() == "bb cc\n", "dismissing changes nothing enabled"


def test_dismiss_refuses_an_unknown_id_before_writing_any_and_corrupt_state_is_loud(world):
    world.add("aa")
    with pytest.raises(addons.Refused, match="unknown addon 'zz'"):
        addons.dismiss(["aa", "zz"], world.catalogue, world.state_path)
    assert not addons.addressed_path(world.state_path).exists()
    addons.addressed_path(world.state_path).parent.mkdir(parents=True, exist_ok=True)
    addons.addressed_path(world.state_path).write_text("BAD")
    with pytest.raises(addons.StateError):
        addons.rows(*world.args())


def test_cli_dismiss_writes_the_addressed_file_and_refuses_unknown(world, tmp_path, home):
    world.add("cli")
    cat = tmp_path / "cat.toml"
    cat.write_text('[addons.cli]\nrepo = "https://x/cli.git"\ncommit = ""\ndir = "cli"\ndefault = false\n')
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "PRONIS_ADDONS_CATALOGUE": str(cat), "PRONIS_REPOS": str(world.repos)}
    (home / ".config/pronis").mkdir(parents=True, exist_ok=True)  # a box that has run setup
    run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), *a], capture_output=True, text=True, env=env)
    assert run("dismiss", "nope").returncode == 2
    r = run("dismiss", "cli")
    assert r.returncode == 0 and json.loads(r.stdout)["addons"][0]["new"] is False
    assert (home / ".config/pronis/addons-addressed").read_text() == "cli\n"
    assert not (home / ".config/pronis/addons").exists(), "dismiss leaves the enabled set alone"


def test_an_enabled_addon_with_no_checkout_yet_blocks_no_other(world):
    """A fresh box's defaults, an adoption or a failed clone: on, but nothing on disk to read yet."""
    world.add("aa", '[engine]\nplugins = ["aa.plugin"]\n')
    world.add("gone", manifest=False)
    world.on("aa", "gone")
    c = addons.contributions(*world.args())
    assert c["addons"] == ["aa"] and c["missing"] == ["gone"]
    assert c["engine"]["plugins"] == ["aa.plugin"]


def test_an_enabled_addon_with_a_broken_manifest_blocks_no_other(world):
    """A redteam description past 200 characters hid every addon's panel, Messages' button included (2026-12-14)."""
    world.add("aa", '[engine]\nplugins = ["aa.plugin"]\n')
    world.add("bad", description='"' + "x" * 201 + '"')
    world.on("aa", "bad")
    c = addons.contributions(*world.args())
    assert c["addons"] == ["aa"] and c["engine"]["plugins"] == ["aa.plugin"]
    assert list(c["broken"]) == ["bad"] and "description" in c["broken"]["bad"]


def test_a_page_panel_keeps_its_place_and_a_grid_panel_names_none(world):
    d = world.add("pg", extra='[[panels]]\nid = "a"\ncategory = "x"\njs = "p.js"\nplace = "page"\n'
                              '[[panels]]\nid = "b"\ncategory = "x"\njs = "p.js"\nplace = "grid"\n')
    (d / "p.js").write_text("")
    a, b = addons.load_manifest("pg", d)["panels"]
    assert (a.get("place"), "place" in b) == ("page", False)


def test_a_grid_panel_without_js_is_drawn_by_the_cockpit_and_keeps_its_title(world):
    d = world.add("nojs", extra='[[panels]]\nid = "disk"\ncategory = "System"\ntitle = "Disk space"\n'
                                '[[panels]]\nid = "bare"\ncategory = "System"\n')
    disk, bare = addons.load_manifest("nojs", d)["panels"]
    assert (disk["js"], disk["title"], "title" in bare) == (None, "Disk space", False)


def test_sync_scripts_are_contributed_in_addon_order(world):
    for aid in ("zeta", "alpha"):
        d = world.add(aid, default=True, extra='[sync]\nscript = "sync.py"\n')
        (d / "sync.py").write_text("")
    world.add("quiet", default=True)
    got = addons.contributions(*world.args())["sync_scripts"]
    assert got == [str(world.repos.resolve() / a / "sync.py") for a in ("alpha", "zeta")]


def test_doctor_rows_are_contributed_in_addon_order(world):
    for aid in ("zeta", "alpha"):
        world.add(aid, default=True, extra=f'[[doctor]]\nname = "{aid} :1"\nurl = "http://127.0.0.1:1/"\n')
    world.add("quiet", default=True)
    got = addons.contributions(*world.args())["doctor"]
    assert [r["name"] for r in got] == ["alpha :1", "zeta :1"]


def test_an_addon_image_is_a_validated_file_that_rows_and_images_name(world):
    d = world.add("pic", image='"docs/shot.png"')
    (d / "docs").mkdir()
    (d / "docs/shot.png").write_bytes(b"\x89PNG")
    world.add("plain")
    assert addons.load_manifest("pic", d)["image"] == str((d / "docs/shot.png").resolve())
    by_id = {r["id"]: r for r in addons.rows(*world.args())}
    assert by_id["pic"]["image"] == "/addons/pic/shot.png" and by_id["plain"]["image"] is None
    assert addons.images(*world.args()) == {"pic": str((d / "docs/shot.png").resolve())}, "enabled or not"
    assert "pic" not in addons.enabled(world.catalogue, world.state_path)


def test_card_art_is_a_flat_picture_beside_the_catalogue_shown_before_any_clone(tmp_path, world):
    (tmp_path / "art").mkdir()
    (tmp_path / "art/x.webp").write_bytes(b"RIFF....WEBP")
    assert addons.load_catalogue(write_rows(tmp_path, 'art = "x.webp"\n'))["x"]["art"] == "x.webp"
    world.catalogue["far"] = {"repo": "far", "commit": "", "dir": "far", "default": False, "art": "far.webp",
                              "name": "Far", "description": "A catalogue row not cloned yet."}
    world.add("plain")
    by_id = {r["id"]: r for r in addons.rows(*world.args())}
    assert by_id["far"]["installed"] is False and by_id["far"]["art"] == "/addon-art/far.webp", "no checkout needed"
    assert by_id["plain"]["art"] is None


@pytest.mark.parametrize("bad", ['art = "gone.png"', 'art = "../x.webp"', 'art = "sub/x.webp"', 'art = "x.svg"',
                                 'art = "big.png"', "art = 3"])
def test_card_art_must_be_a_small_picture_in_the_art_folder(tmp_path, bad):
    (tmp_path / "art/sub").mkdir(parents=True)
    for name in ("x.webp", "x.svg", "sub/x.webp"):
        (tmp_path / "art" / name).write_bytes(b"pic")
    (tmp_path / "x.webp").write_bytes(b"pic")
    (tmp_path / "art/big.png").write_bytes(b"\0" * (addons.IMAGE_MAX + 1))
    with pytest.raises(addons.ManifestError, match="art must"):
        addons.load_catalogue(write_rows(tmp_path, bad + "\n"))


def test_stability_is_one_of_three_words_and_reaches_the_card(tmp_path, world):
    assert addons.load_catalogue(write_rows(tmp_path, 'stability = "beta"\n'))["x"]["stability"] == "beta"
    for bad in ('stability = "alpha"', "stability = 1"):
        with pytest.raises(addons.ManifestError, match="stability must"):
            addons.load_catalogue(write_rows(tmp_path, bad + "\n"))
    world.catalogue["far"] = {"repo": "far", "commit": "", "dir": "far", "default": False, "stability": "experimental",
                              "name": "Far", "description": "A catalogue row not cloned yet."}
    world.add("plain")
    by_id = {r["id"]: r for r in addons.rows(*world.args())}
    assert by_id["far"]["stability"] == "experimental" and by_id["plain"]["stability"] is None


def test_on_the_public_server_an_addon_dropped_from_the_public_copy_is_in_development(world, monkeypatch):
    world.catalogue["secret"] = {"repo": "texting", "commit": "", "dir": "texting", "default": False,
                                 "name": "Messages", "description": "Not published."}
    world.catalogue["far"] = {"repo": "far", "commit": "", "dir": "far", "default": False,
                              "name": "Far", "description": "Published, not cloned yet."}
    world.catalogue["part"] = {"repo": "far2", "commit": "", "dir": "far2", "path": "addons/sources", "default": False,
                               "name": "Part", "description": "Its repo is here, its folder was dropped from the public copy."}
    world.add("plain")
    (world.args()[1] / "far2").mkdir()
    monkeypatch.setenv("PRONIS_GIT_BASE", "https://github.com/pronis")
    public = {r["id"]: r["unpublished"] for r in addons.rows(*world.args())}
    assert public == {"secret": False, "far": False, "part": True, "plain": False}
    monkeypatch.setenv("PRONIS_GIT_BASE", "https://git.example.org/pronis")
    assert not any(r["unpublished"] for r in addons.rows(*world.args()))


def test_every_catalogue_addon_says_how_stable_it_is():
    cat = addons.load_catalogue(REAL_CATALOGUE)
    assert cat and [aid for aid, row in cat.items() if row.get("stability") not in addons.STABILITY] == []


def test_every_catalogue_addon_has_card_art():
    cat = addons.load_catalogue(REAL_CATALOGUE)  # validates each file too
    assert cat and [aid for aid, row in cat.items() if not row.get("art")] == []


def test_a_docs_page_is_validated_listed_and_shown_on_the_row(world):
    d = world.add("man", docs='"docs/man.md"')
    (d / "docs").mkdir()
    (d / "docs/man.md").write_text("# Man\n")
    world.add("nodoc")
    assert addons.load_manifest("man", d)["docs"] == str((d / "docs/man.md").resolve())
    assert addons.docs(*world.args()) == {"man": str((d / "docs/man.md").resolve())}
    shown = {r["id"]: r["docs"] for r in addons.rows(*world.args())}
    assert shown == {"man": True, "nodoc": False}
    for bad in ('"docs/man.txt"', '"../out.md"', '"/etc/x.md"'):
        world.add("bad", docs=bad)
        with pytest.raises(addons.ManifestError):
            addons.load_manifest("bad", world.repos / "bad")


PAGE = '\n[[pages]]\nid = "man-guide"\ntitle = "Man"\nblurb = "What it does"\nfile = "docs/pages/man.md"\nhub = "messaging"\npanels = ["man"]\n'


def test_an_addons_library_pages_reach_the_cockpit_only_while_it_is_enabled(world):
    d = world.add("man", extra=PAGE)
    (d / "docs/pages").mkdir(parents=True)
    (d / "docs/pages/man.md").write_text("# Man\n")
    assert addons.contributions(*world.args())["pages"] == [], "a checked-out addon that is off shows no page"
    world.on("man")
    assert addons.contributions(*world.args())["pages"] == [{
        "addon": "man", "id": "man-guide", "title": "Man", "blurb": "What it does",
        "file": str((d / "docs/pages/man.md").resolve()), "tab": "documentation", "hub": "messaging",
        "panels": ["man"]}]


@pytest.mark.parametrize("bad", [
    PAGE.replace('"docs/pages/man.md"', '"../out.md"'),
    PAGE.replace('"docs/pages/man.md"', '"docs/pages/man.txt"'),
    PAGE.replace('id = "man-guide"', 'id = "Man Guide"'),
    PAGE.replace('title = "Man"', 'title = ""'),
    PAGE.replace('hub = "messaging"', 'tab = "instructions"'),
    PAGE + 'kind = "html"\n',
])
def test_a_library_page_is_validated(world, bad):
    d = world.add("man", extra=bad)
    (d / "docs/pages").mkdir(parents=True)
    (d / "docs/pages/man.md").write_text("# Man\n")
    (d / "docs/pages/man.txt").write_text("Man\n")
    with pytest.raises(addons.ManifestError, match="pages"):
        addons.load_manifest("man", d)


@pytest.mark.parametrize("bad", ['suggests_apps = "obsidian"', "suggests_apps = [3]", 'suggests_apps = ["Not An Id"]'])
def test_suggests_apps_is_validated(tmp_path, bad):
    with pytest.raises(addons.ManifestError, match="suggests_apps must be a list of companion ids"):
        addons.load_catalogue(write_rows(tmp_path, bad + "\n"))
    assert addons.load_catalogue(write_rows(tmp_path, 'suggests_apps = ["obsidian"]\n'))["x"]["suggests_apps"] == ["obsidian"]
    assert addons.load_catalogue(write_rows(tmp_path, ""))["x"]["suggests_apps"] == []


def test_rows_carry_the_apps_an_addon_brings_and_suggests_before_any_clone(world, monkeypatch):
    probe = world.repos.parent / "present"
    probe.write_text("")
    cats = world.repos.parent / "companions.json"
    cats.write_text(json.dumps([
        {"id": "bundled", "addon": "bare", "label": "Bundled", "why": "", "version": "1", "detect": [str(probe)]},
        {"id": "nice", "label": "Nice", "why": "", "version": "1", "detect": [str(probe) + "x"], "image": "nice.png"},
        {"id": "other", "addon": "elsewhere", "label": "Other", "why": "", "version": "1", "detect": [str(probe) + "x"]}]))
    monkeypatch.setenv("PRONIS_COMPANIONS_CATALOGUE", str(cats))
    world.catalogue["bare"] = {"repo": "https://x/bare.git", "commit": "", "dir": "bare", "default": False,
                               "name": "Bare", "description": "d", "suggests_apps": ["nice", "bundled", "gone"],
                               "includes": ["A server"], "uses": ["Docker"]}
    world.add("plain")
    world.add("needy", extra='[requires]\napps = ["nice", "nocard"]\n')
    by_id = {r["id"]: r for r in addons.rows(*world.args())}
    assert by_id["bare"]["installed"] is False  # no clone yet
    # A required app with a companion card is sent as one (its icon, a link to it); one without stays a plain id.
    assert by_id["needy"]["needs"] == [{"id": "nice", "label": "Nice", "installed": False, "image": "/companion-images/nice.png"}]
    assert by_id["bare"]["needs"] == [] and by_id["plain"]["needs"] == []
    # image: the same URL the Companions tab's card uses, or None for the initial-letter placeholder.
    assert by_id["bare"]["brings"] == [{"id": "bundled", "label": "Bundled", "installed": True, "image": None}]
    assert by_id["bare"]["suggests"] == [{"id": "nice", "label": "Nice", "installed": False, "image": "/companion-images/nice.png"},
                                         {"id": "bundled", "label": "Bundled", "installed": True, "image": None}]
    assert by_id["plain"]["brings"] == [] and by_id["plain"]["suggests"] == []
    # What is not a companion is said in words, before a clone too.
    assert (by_id["bare"]["includes"], by_id["bare"]["uses"]) == (["A server"], ["Docker"])
    assert (by_id["plain"]["includes"], by_id["plain"]["uses"]) == ([], [])


def test_the_real_catalogue_and_companions_name_each_other_by_real_ids():
    cat = addons.load_catalogue(REAL_CATALOGUE)
    comp = {r["id"]: r for r in addons._companions().TABLE}
    suggested = {a for row in cat.values() for a in row["suggests_apps"]}
    assert suggested and suggested <= set(comp), suggested - set(comp)
    bound = {r["addon"] for r in comp.values() if r.get("addon")}
    assert bound and bound <= set(cat), bound - set(cat)
    assert cat["money"]["suggests_apps"] == ["obsidian"] and comp["actual"]["addon"] == "money"


def test_rows_say_a_downloaded_addons_size_dates_and_version(world):
    d = world.add("dated")
    world.catalogue["bare"] = {"repo": "https://x/bare.git", "commit": "", "dir": "bare", "default": False,
                               "name": "Bare", "description": "d"}
    (d / "blob.bin").write_bytes(b"x" * 5000)
    git = lambda when, *a: subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                          check=True, capture_output=True, env={**os.environ, "GIT_COMMITTER_DATE": when,
                                                                               "GIT_AUTHOR_DATE": when})
    git("2026-10-02T10:00:00", "init", "-q")
    git("2026-10-02T10:00:00", "add", "addon.toml")
    git("2026-10-02T10:00:00", "commit", "-qm", "first")
    git("2026-11-28T10:00:00", "add", "blob.bin")
    git("2026-11-28T10:00:00", "commit", "-qm", "second")
    short = subprocess.run(["git", "-C", str(d), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    size = 5000 + (d / "addon.toml").stat().st_size  # .git is not counted
    by_id = {r["id"]: r for r in addons.rows(*world.args())}
    assert by_id["dated"]["about"] == {"size": size, "created": "2026-10-02", "updated": "2026-11-28", "version": short}
    assert by_id["bare"]["about"] is None  # not downloaded: nothing to say yet
    # Kept until the folder changes: a planted size is answered back, a new file recomputes it.
    cache = Path.home() / ".cache/pronis/addon-about.json"
    kept = json.loads(cache.read_text())
    kept[str(d)]["size"] = 1
    cache.write_text(json.dumps(kept))
    assert {r["id"]: r for r in addons.rows(*world.args())}["dated"]["about"]["size"] == 1
    (d / "more.bin").write_bytes(b"y" * 10)
    assert {r["id"]: r for r in addons.rows(*world.args())}["dated"]["about"]["size"] == size + 10
    cache.write_text("{broken")
    assert {r["id"]: r for r in addons.rows(*world.args())}["dated"]["about"]["size"] == size + 10


@pytest.mark.parametrize("bad", ['includes = "Docker"', 'uses = [""]', "uses = [1]"])
def test_the_catalogue_refuses_includes_or_uses_that_are_not_sentences(tmp_path, bad):
    cat = tmp_path / "catalogue.toml"
    cat.write_text(f'[addons.x]\nrepo = "r"\ncommit = ""\ndir = "x"\ndefault = false\n{bad}\n')
    with pytest.raises(addons.ManifestError, match="a list of sentences"):
        addons.load_catalogue(cat)


def test_commands_name_the_addon_a_shell_command_belongs_to(tmp_path):
    catalogue = addons.load_catalogue(write_rows(tmp_path, 'name = "Shots"\ncommands = ["chromium.* --screenshot"]\n'))
    assert addons.category_of("chromium --headless --screenshot=a.png", catalogue) == "Shots"
    assert addons.category_of("git status", catalogue) is None
    for bad in ('commands = ["("]', "commands = [3]"):
        with pytest.raises(addons.ManifestError, match="commands"):
            addons.load_catalogue(write_rows(tmp_path, bad + "\n"))


def test_the_real_catalogue_warns_that_desktop_control_drives_the_pointer_and_keyboard():
    cat = addons.load_catalogue(REAL_CATALOGUE)
    assert cat["hands"]["default"] is False  # a stranger turns it on, past its two-press switch
    assert "move the mouse and type as you" in cat["hands"]["warning"]


def test_a_warning_reaches_the_card_and_the_cli_prints_it_for_enabled_addons_only(tmp_path, world, home, capsys):
    world.add("risky")
    world.add("calm")
    world.catalogue["risky"]["warning"] = "It can do a thing."
    world.on("risky", "calm")
    by_id = {r["id"]: r for r in addons.rows(*world.args())}
    assert by_id["risky"]["warning"] == "It can do a thing." and by_id["calm"]["warning"] is None
    cat_file = write_rows(tmp_path, 'warning = "It can do a thing."\n')
    (home / ".config/pronis").mkdir(parents=True)
    (home / ".config/pronis/addons").write_text("x")
    env = {**os.environ, "HOME": str(home), "PRONIS_ADDONS_CATALOGUE": str(cat_file), "PRONIS_REPOS": str(world.repos)}
    out = subprocess.run([sys.executable, str(SCRIPT), "warnings"], env=env, capture_output=True, text=True)
    assert out.stdout.strip().endswith(": It can do a thing."), out
    with pytest.raises(addons.ManifestError, match="warning is a sentence"):
        addons.load_catalogue(write_rows(tmp_path, "warning = 3\n"))


def test_every_catalogue_checkout_is_ignored_by_the_composition_root(tmp_path):
    """A checkout unignored in the root dirties it and fails its gate."""
    root = SCRIPT.parents[2]
    dirs = sorted({row["dir"] for row in addons.load_catalogue(REAL_CATALOGUE).values()
                   if addons.checkout(row, root) != root})
    assert dirs, "the catalogue lists no addon"
    core = ["engine", "context", "memoryfield", "senses"]
    paths = [*dirs, *core, "EvolveJarvis"]
    # The root .gitignore judged in a throwaway repo where each checkout is a symlink, as in a worktree
    # (machine/scripts/worktree.py): a `/dir/` pattern matches the live root's directories but never a link.
    probe, target = tmp_path / "probe", tmp_path / "checkout"
    target.mkdir()
    subprocess.run(["git", "init", "-q", str(probe)], check=True)
    (probe / ".gitignore").write_text((root / ".gitignore").read_text())
    for p in paths:
        (probe / p).symlink_to(target)
    unignored = [p for p in paths if subprocess.run(["git", "-C", str(probe), "check-ignore", "-q", "--no-index", p],
                                                    check=False).returncode != 0]
    assert not unignored, f"add to the root .gitignore: {unignored}"


def test_inputs_are_keyed_by_the_units_git_sync_restarts(world):
    # 2026-12-12: keyed by the old names after the rename, so git_sync's lookup by unit never
    # matched and a Messages commit left pronis-surface on old code on every box.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sync"))
    import git_sync
    got = addons.unit_inputs(addons.contributions(*world.args()), *world.args())
    assert got and set(got) <= set(git_sync.RUNS)


# --- the box-local catalogue ------------------------------------------------------------------

def _local(tmp_path, monkeypatch, aid):
    f = tmp_path / "catalogue.local.toml"
    f.write_text(f'[addons.{aid}]\nrepo = "private"\ncommit = "abc"\ndir = "{aid}"\ndefault = false\n')
    monkeypatch.setenv("PRONIS_ADDONS_LOCAL_CATALOGUE", str(f))


def test_local_catalogue_adds_its_rows_to_the_shared_ones(tmp_path, monkeypatch):
    shared = addons.load_catalogue()
    assert shared
    _local(tmp_path, monkeypatch, "foo")
    merged = addons.load_catalogue()
    assert set(merged) == set(shared) | {"foo"} and merged["foo"]["repo"] == "private"


def test_local_row_shadowing_a_shared_id_is_refused(tmp_path, monkeypatch):
    _local(tmp_path, monkeypatch, next(iter(addons.load_catalogue())))
    with pytest.raises(addons.ManifestError, match="already in the shared catalogue"):
        addons.load_catalogue()


def test_bad_local_row_names_the_local_file(tmp_path, monkeypatch):
    f = tmp_path / "catalogue.local.toml"
    f.write_text('[addons.foo]\nrepo = "private"\n')
    monkeypatch.setenv("PRONIS_ADDONS_LOCAL_CATALOGUE", str(f))
    with pytest.raises(addons.ManifestError, match="catalogue.local.toml"):
        addons.load_catalogue()


def test_no_local_file_leaves_the_shared_catalogue_unchanged(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_ADDONS_LOCAL_CATALOGUE", str(tmp_path / "absent.toml"))
    assert addons.load_catalogue() == addons.load_catalogue(REAL_CATALOGUE)


def test_replacement_catalogue_ignores_the_local_file(tmp_path, monkeypatch):
    _local(tmp_path, monkeypatch, "foo")
    assert "foo" not in addons.load_catalogue(REAL_CATALOGUE)
    monkeypatch.setenv("PRONIS_ADDONS_CATALOGUE", str(REAL_CATALOGUE))
    assert "foo" not in addons.load_catalogue()


@pytest.mark.parametrize("on, told, off", [
    (None, "", False),  # a fresh box: the defaults
    ("voice", None, False),  # a box from before addons-seen
    ("voice", "voice", False),  # pulled, not yet told of the addon: adoption comes first
    ("mem voice", "mem voice", False),
    ("voice", "mem voice", True),
    ("", "mem", True),
])
def test_switched_off_is_only_what_the_owner_chose(tmp_path, on, told, off):
    state, seen_file = tmp_path / "addons", tmp_path / "addons-seen"
    for path, text in ((state, on), (seen_file, told)):
        if text is not None:
            path.write_text(text)
    assert addons.switched_off("mem", state, seen_file) is off


def test_an_existing_box_keeps_shared_memory_then_its_switch_stands(world):
    """The whole life of the real row: adopted on the first sync, off only by the owner's switch, never back on alone."""
    world.add("voice")
    world.catalogue["voice"].update(name="Voice", from_core=False)
    world.add("memory")
    world.catalogue["memory"] = {**addons.load_catalogue(REAL_CATALOGUE)["memory"], "path": "", "dir": "memory"}
    world.on("voice")
    off = lambda: addons.switched_off("memory", world.state_path, seen(world))  # noqa: E731
    assert not off(), "pulled, sync not run yet"
    assert addons.adopt(*world.args(), seen(world)) == ["memory"]
    said = addons.news(world.catalogue, world.state_path, seen(world))
    assert [line for line in said if "is now an addon. It stays on here" in line]
    assert not off()
    addons.disable("memory", *world.args())
    assert off()
    assert addons.adopt(*world.args(), seen(world)) == [] and off()


@pytest.mark.parametrize("stored", [True, False])
def test_a_switch_off_before_the_first_sync_holds(world, monkeypatch, capsys, stored):
    """The card shows the feature as it runs, and pressing it counts at once: neither the code asking
    nor the next sync may take the owner's choice for a box that has not heard of the addon."""
    world.add("mem", default=True)
    world.catalogue["mem"].update(name="Mem", from_core=True, adopts_all=True)
    if stored:
        world.on()
    for name, value in (("load_catalogue", world.catalogue), ("repos_root", world.repos), ("state_path", world.state_path),
                        ("seen_path", seen(world)), ("ticked_apps", []), ("take_up", False)):
        monkeypatch.setattr(addons, name, lambda *a, v=value: v)
    card = lambda: next(r for r in addons.rows(*world.args(), seen(world)) if r["id"] == "mem")["enabled"]  # noqa: E731
    assert card() and not addons.switched_off("mem")
    assert addons.main(["disable", "mem"]) == 0
    assert not card() and addons.switched_off("mem")
    assert addons.adopt(*world.args(), seen(world)) == [] and addons.switched_off("mem")
    assert addons.main(["enable", "mem"]) == 0
    assert card() and not addons.switched_off("mem")


@pytest.mark.parametrize("on, want", [(None, False), ("voice", False), ("dreaming voice", True), ("dreaming-x", False)])
def test_switched_on_is_only_a_stored_choice(tmp_path, on, want):
    state = tmp_path / "addons"
    if on is not None:
        state.write_text(on)
    assert addons.switched_on("dreaming", state) is want


@pytest.mark.parametrize("job, enabled, kept", [("dream-tick", True, True), ("dream-wrap", True, True),
                                                ("dream-tick", False, False), (None, None, False)])
def test_dreaming_stays_only_where_a_dream_job_was_on(world, job, enabled, kept):
    """The real row: off by default everywhere, except on a box that was using it."""
    world.add("dreaming")
    world.catalogue["dreaming"] = {**addons.load_catalogue(REAL_CATALOGUE)["dreaming"], "path": "", "dir": "dreaming"}
    world.on()
    if job:
        local = world.repos / "background/jobs.local.toml"
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_text(f"[jobs.{job}]\nenabled = {str(enabled).lower()}\n")
    addons.adopt(*world.args(), seen(world))
    said = addons.news(world.catalogue, world.state_path, seen(world))
    assert addons.switched_on("dreaming", world.state_path) is kept
    assert [line for line in said if line.startswith("Dreaming is now an addon")], "the box is told either way"
