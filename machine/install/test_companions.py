"""companions.py: the table's shape, the stored choice, installed detection."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import companions

SCRIPT = Path(companions.__file__)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PRONIS_COMPANIONS_CATALOGUE", raising=False)
    # The box's own desktop entries and icons stay out: an installed Thunderbird would give its row an icon.
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system-share"))
    monkeypatch.setattr(companions, "SYSTEM_EXPORTS", [])
    return tmp_path


def test_table_shape():
    rows = companions.TABLE
    assert rows
    ids = [r["id"] for r in rows]
    assert len(set(ids)) == len(ids)
    for r in rows:
        assert re.fullmatch(r"[a-z][a-z-]*", r["id"])
        assert not ("release" in r and "command" in r), r["id"]
        # A row with neither is installed by its post_<id> step alone.
        if "release" not in r and "command" not in r:
            assert f"post_{r['id']}() {{" in SCRIPT.with_name("companions.sh").read_text(), r["id"]
        assert r["detect"] and r["why"] and r["label"] and r["version"]
        for a in r.get("release", []):
            assert re.fullmatch(r"[0-9a-f]{64}", a["sha256"])
            assert not a["dest"].startswith("/")


# No picture: Voice has no logo of its own; Mozilla licenses none for Thunderbird, Cinny states none for its logo, and Obsidian, Zed and Sunshine ship none (their marks or artwork are not ours to redistribute); see SOURCES.md.
NO_IMAGE = {"voice", "thunderbird", "cinny", "obsidian", "zed", "sunshine"}


def test_a_row_image_is_a_real_small_file_and_read_gives_its_url():
    images = SCRIPT.with_name("companion-images")
    assert companions.TABLE
    named = {r["id"]: r["image"] for r in companions.TABLE if r.get("image")}
    assert {r["id"] for r in companions.TABLE if not r.get("image")} == NO_IMAGE
    for rid, name in named.items():
        file = images / name
        assert file.suffix in {".png", ".webp", ".jpg"} and file.is_file() and file.stat().st_size <= 150 * 1024, rid
    pictures = {p.name for p in images.iterdir()} - {"SOURCES.md"}
    assert pictures == set(named.values()), "a file no row names"
    sources = (images / "SOURCES.md").read_text(encoding="utf-8")
    for name in pictures:
        assert f"`{name}`" in sources, f"{name} has no row in SOURCES.md"
    rows = {r["id"]: r for r in companions.read()}
    assert rows["syncthing"]["image"] == "/companion-images/syncthing.png"
    assert rows["omp"]["image"] == "/companion-images/omp.png"
    assert rows["obsidian"]["image"] is None
    assert rows["voice"]["image"] is None


def test_every_row_has_an_https_docs_url_and_read_carries_it():
    assert companions.TABLE
    for r in companions.TABLE:
        assert re.fullmatch(r"https://[^\s/]+\.[^\s/]+(/\S*)?", r.get("docs", "")), r["id"]
    assert all(r["docs"].startswith("https://") for r in companions.read())


def test_unknown_id_refused(home):
    with pytest.raises(ValueError):
        companions.choose("activitywatch,nope")
    r = subprocess.run([sys.executable, str(SCRIPT), "choose", "nope"], capture_output=True, text=True)
    assert r.returncode == 2 and "nope" in r.stderr and not r.stdout
    assert not (home / ".config").exists()


def test_round_trip_and_clear(home):
    out = subprocess.run([sys.executable, str(SCRIPT), "choose", "tailscale, syncthing tailscale"],
                         capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    stored = (home / ".config/pronis/companions").read_text()
    assert stored == "tailscale syncthing\n"
    ticked = [c["id"] for c in json.loads(out.stdout)["companions"] if c["chosen"]]
    assert ticked == ["syncthing", "tailscale"]  # table order
    companions.choose("")
    assert (home / ".config/pronis/companions").read_text() == ""
    assert not any(c["chosen"] for c in companions.read())
    # Every write went under the fake HOME.
    assert sorted(p.name for p in home.rglob("*") if p.is_file()) == ["companions"]


def test_installed_detection(home):
    row = next(r for r in companions.read() if r["id"] == "activitywatch")
    assert row["installed"] is False
    (home / "activitywatch").mkdir()
    (home / "activitywatch/aw-qt").write_text("")
    row = next(r for r in companions.read() if r["id"] == "activitywatch")
    assert row["installed"] is True and row["needs_sudo"] is False
    assert next(r for r in companions.read() if r["id"] == "tailscale")["needs_sudo"] is True


def test_activitywatch_detected_by_its_aw_sync(home):
    # A box running the bundled awatcher has aw-sync but no aw-qt.
    (home / "activitywatch/aw-server-rust").mkdir(parents=True)
    (home / "activitywatch/aw-server-rust/aw-sync").write_text("")
    assert next(r for r in companions.read() if r["id"] == "activitywatch")["installed"] is True


def test_omp_detected_where_the_cockpit_tabs_look(home, monkeypatch):
    # A mise install on a second box: the shim, not ~/.bun/bin, holds omp. Omarchy packages omp in /usr/bin.
    monkeypatch.setenv("PATH", str(home / "empty"))
    assert next(r for r in companions.read() if r["id"] == "omp")["installed"] is False
    (home / ".local/share/mise/shims").mkdir(parents=True)
    (home / ".local/share/mise/shims/omp").write_text("")
    assert next(r for r in companions.read() if r["id"] == "omp")["installed"] is True


def test_add_keeps_the_apps_already_ticked(home):
    companions.choose("syncthing")
    out = subprocess.run([sys.executable, str(SCRIPT), "add", "omp"],
                         capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    assert (home / ".config/pronis/companions").read_text() == "syncthing omp\n"


def test_command_picks_the_package_manager_on_path(home, monkeypatch):
    row = {"command": {"apt": "sudo apt install x", "pacman": "yay -S x"}}
    monkeypatch.setattr(companions.shutil, "which", lambda c: "/usr/bin/pacman" if c == "pacman" else None)
    assert companions.command(row) == "yay -S x"
    monkeypatch.setattr(companions.shutil, "which", lambda c: None)
    assert companions.command(row) == "sudo apt install x"
    assert companions.command({"command": "plain"}) == "plain"
    companions.choose("sunshine")
    monkeypatch.setattr(companions.shutil, "which", lambda c: "/usr/bin/pacman" if c == "pacman" else None)
    assert [l for l in companions.plan() if l.startswith("cmd")] == ["cmd\tsunshine\tyay -S sunshine"]


def test_plan_lists_only_ticked(home):
    assert companions.plan() == []
    companions.choose("syncthing,tailscale")
    kinds = [(l.split("\t")[0], l.split("\t")[1]) for l in companions.plan()]
    assert kinds[0] == ("app", "syncthing") and ("asset", "syncthing") in kinds
    assert ("cmd", "tailscale") in kinds and not any(i == "obsidian" for _, i in kinds)


def _aw_sync(home, help_text):
    sync = home / "activitywatch/aw-server-rust/aw-sync"
    sync.parent.mkdir(parents=True, exist_ok=True)
    sync.write_text(f"#!/bin/sh\necho '{help_text}'\n")
    sync.chmod(0o755)


def test_aw_sync_without_mode_is_outdated(home):
    # 0.13's aw-sync: installed, but its `daemon --help` has no --mode, so the layout is old (D.93).
    row = next(r for r in companions.TABLE if r["id"] == "activitywatch")
    assert companions.outdated(row) is False  # absent: nothing to update
    _aw_sync(home, "Usage: aw-sync daemon [OPTIONS]")
    assert companions.outdated(row) is True
    out = subprocess.run([sys.executable, str(SCRIPT), "outdated"], capture_output=True, text=True,
                         env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
    assert out.stdout.split("\n")[0] == "activitywatch\tActivityWatch\t0.14.1"
    # An outdated app is planned for --update even when not ticked, and as not installed.
    assert not companions.chosen()
    assert companions.plan() == []
    assert companions.plan(update=True)[0] == "app\tactivitywatch\tActivityWatch\t0\t0.14.1"
    _aw_sync(home, "      --mode <MODE>  Mode to sync in")
    assert companions.outdated(row) is False
    assert companions.plan(update=True) == []


def test_read_rows_carry_outdated(home):
    def rows():
        out = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True,
                             env={"HOME": str(home), "PATH": "/usr/bin:/bin"}).stdout
        return {r["id"]: r for r in json.loads(out)["companions"]}

    assert rows() and all(r["outdated"] is False for r in rows().values())
    _aw_sync(home, "Usage: aw-sync daemon [OPTIONS]")
    got = rows()
    assert got["activitywatch"]["outdated"] is True
    assert all(r["outdated"] is False for i, r in got.items() if i != "activitywatch")


def test_probe_that_cannot_run_is_not_outdated(home):
    _aw_sync(home, "x")
    (home / "activitywatch/aw-server-rust/aw-sync").chmod(0o644)  # exists, cannot execute
    row = next(r for r in companions.TABLE if r["id"] == "activitywatch")
    assert companions.installed(row) and companions.outdated(row) is False


def test_x86_assets_are_not_planned_on_an_arm_box(home, monkeypatch):
    """An aarch64 box (a Linux VM on an Apple-silicon Mac) would otherwise unpack an x86_64 binary that cannot run."""
    companions.choose("syncthing,anneal")
    monkeypatch.setattr(companions, "machine", lambda: "aarch64")
    plan = companions.plan()
    assert not any(l.startswith("asset\tsyncthing") for l in plan)
    assert "cmd\tsyncthing\t# no pinned aarch64 build: install Syncthing by hand" in plan
    # An asset with no arch tag (a pure-Python wheel) still installs.
    assert any(l.startswith("asset\tanneal") for l in plan)
    monkeypatch.setattr(companions, "machine", lambda: "x86_64")
    assert any(l.startswith("asset\tsyncthing") for l in companions.plan())


def test_upstream_row_is_not_offered_but_adds(home):
    assert "openjarvis" in [c["id"] for c in companions.read()]
    assert "openjarvis-upstream" not in [c["id"] for c in companions.read()]
    out = subprocess.run([sys.executable, str(SCRIPT), "add", "openjarvis-upstream"],
                         capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    assert (home / ".config/pronis/companions").read_text() == "openjarvis-upstream\n"
    assert "openjarvis-upstream" not in out.stdout


def test_openjarvis_rows_exclude_each_other(home):
    companions.choose("syncthing,openjarvis")
    companions.choose(" ".join([*companions.chosen(), "openjarvis-upstream"]))
    assert companions.chosen() == ["syncthing", "openjarvis-upstream"]
    companions.choose("openjarvis-upstream,openjarvis")
    assert companions.chosen() == ["openjarvis"]
    # `add` through the CLI: the one named last displaces the stored one.
    out = subprocess.run([sys.executable, str(SCRIPT), "add", "openjarvis-upstream"],
                         capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    assert (home / ".config/pronis/companions").read_text() == "openjarvis-upstream\n"


def test_git_base_comes_from_pronis_git_base_else_the_origin_remote(monkeypatch):
    monkeypatch.setenv("PRONIS_GIT_BASE", "https://forge.example/org/")
    assert companions.git_base() == "https://forge.example/org"
    monkeypatch.delenv("PRONIS_GIT_BASE")
    monkeypatch.setattr(companions.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a, 0, stdout="https://forge.example/org/pronis.git\n"))
    assert companions.git_base() == "https://forge.example/org"
    monkeypatch.setattr(companions.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a, 0, stdout="https://github.com/x/pronis.git\n"))
    assert companions.git_base() == "https://github.com/x"


def test_the_public_organisation_names_repos_without_the_prefix():
    pub = "https://github.com/pronis/"
    assert companions.repo_name("hai-os", pub) == "pronis"
    assert companions.repo_name("EvolveJarvis", pub) == "engine"
    assert companions.repo_name("hai-context", pub) == "context"
    assert companions.repo_name("hai-texting", pub) == "texting"
    assert companions.repo_name("hai-memoryfield", pub) == "memoryfield"
    # The renamed directory names resolve to the same repositories.
    assert companions.repo_name("pronis", pub) == "pronis"
    assert companions.repo_name("engine", pub) == "engine"
    assert companions.repo_name("context", pub) == "context"
    assert companions.repo_name("texting", pub) == "texting"
    assert companions.repo_name("memoryfield", pub) == "memoryfield"
    assert companions.repo_name("texting", "https://forge.example/org") == "texting"
    # Every public copy has `main`, the engine's `evolve` included.
    assert companions.repo_branch("evolve", pub) == "main"
    assert companions.repo_branch("evolve", "https://forge.example/org") == "evolve"


def test_setup_asks_once_for_every_name_it_looks_up(capsys):
    assert companions.main(["names", "https://github.com/pronis", "EvolveJarvis:evolve", "context:main"]) == 0
    assert capsys.readouterr().out == "EvolveJarvis engine engine main\ncontext context context main\n"
    assert companions.main(["names", "https://forge.example/org", "EvolveJarvis:evolve"]) == 0
    assert capsys.readouterr().out == "EvolveJarvis engine EvolveJarvis evolve\n"
    # A name install.sh looks up but never asked for would come back as itself, wrong for a renamed one.
    text = (Path(companions.__file__).parent / "install.sh").read_text(encoding="utf-8")
    listed = {e.split(":")[0] for e in re.search(r'^REPO_LIST="([^"]+)"', text, re.M)[1].split()} | {"memoryfield"}
    looked_up = set(re.findall(r"\$\((?:checkout|named) (\w+)", text))
    assert looked_up and looked_up <= listed, looked_up - listed


AI_ROWS = {"claude", "omp", "openjarvis", "openjarvis-upstream", "anneal", "gliner-pii-large", "gliner-pii-base", "gliner-pii"}


def test_the_ai_apps_are_a_section_and_voice_belongs_to_its_addon():
    assert {r["id"] for r in companions.TABLE if r.get("section") == "ai"} == AI_ROWS
    assert {r["id"]: r["addon"] for r in companions.TABLE if r.get("addon")} == {"voice": "voice", "actual": "money", "cinny": "messages"}


def test_cinny_shows_the_version_the_messages_addon_installs():
    # texting's install-cinny is Cinny's only installer: the row only names its pin, so the two must agree.
    matrix = Path(companions.__file__).resolve().parents[2] / "texting" / "src" / "texting" / "matrix.py"
    if not matrix.exists():
        pytest.skip("no texting checkout beside this one")
    pin = re.search(r'^CINNY_VERSION = "([^"]+)"', matrix.read_text(), re.M)
    assert pin, "matrix.py lost CINNY_VERSION"
    row = next(r for r in companions.TABLE if r["id"] == "cinny")
    assert row["version"] == pin.group(1) and "release" not in row


def test_read_carries_section_and_addon_and_keeps_the_voice_row():
    rows = {c["id"]: c for c in companions.read()}
    assert rows["claude"]["section"] == "ai" and rows["claude"]["addon"] is None
    assert rows["syncthing"]["section"] is None
    # Kept: git_sync heals a ticked app from `read`, so a ticked voice must still be listed.
    assert rows["voice"]["addon"] == "voice" and rows["voice"]["section"] is None
    assert rows["voice"]["version"] == "1.7 GB"


def test_the_actual_and_thunderbird_rows_pin_a_verified_download_and_a_post_step():
    rows = {r["id"]: r for r in companions.TABLE}
    actual, tb = rows["actual"], rows["thunderbird"]
    assert actual["addon"] == "money" and "addon" not in tb
    assert actual["release"][0]["dest"] == ".local/bin/Actual.AppImage" and actual["release"][0]["unpack"] == "file"
    assert actual["release"][0]["url"].endswith(f"v{actual['version']}/Actual-linux-x86_64.AppImage")
    assert tb["release"][0]["url"].endswith(f"{tb['version']}/linux-x86_64/en-US/thunderbird-{tb['version']}.tar.xz")
    assert (tb["release"][0]["dest"], tb["release"][0]["unpack"]) == (".local", "tar")
    assert "current" not in tb and ".local/thunderbird/thunderbird" in tb["detect"]
    sh = SCRIPT.with_name("companions.sh").read_text()
    assert "post_actual() {" in sh and "post_thunderbird() {" in sh


def test_an_installed_thunderbird_lends_the_card_its_own_icon(home, monkeypatch):
    tb = next(r for r in companions.TABLE if r["id"] == "thunderbird")
    image = lambda: {r["id"]: r for r in companions.read()}["thunderbird"]["image"]
    assert companions.app_icon(tb) is None and image() is None
    # Mozilla's tarball, where companions.sh unpacks it.
    tarball = home / ".local/thunderbird/chrome/icons/default/default128.png"
    tarball.parent.mkdir(parents=True)
    tarball.write_bytes(b"png")
    assert companions.app_icon(tb) == tarball and image() == "/app-icons/thunderbird"
    # A distro package's entry names an icon of the hicolor theme: its scalable copy, else its largest.
    share = home / "system-share"
    (share / "applications").mkdir(parents=True)
    (share / "applications/thunderbird.desktop").write_text("[Desktop Entry]\nName=Thunderbird\nIcon=thunderbird\n")
    for size in ("48x48", "256x256"):
        (share / f"icons/hicolor/{size}/apps").mkdir(parents=True)
        (share / f"icons/hicolor/{size}/apps/thunderbird.png").write_bytes(b"png")
    assert companions.app_icon(tb) == share / "icons/hicolor/256x256/apps/thunderbird.png"
    (share / "icons/hicolor/scalable/apps").mkdir(parents=True)
    (share / "icons/hicolor/scalable/apps/thunderbird.svg").write_text("<svg/>")
    assert companions.app_icon(tb) == share / "icons/hicolor/scalable/apps/thunderbird.svg"
    # A snap's entry names its file outright, and is tried first; a named file that is no picture is passed over.
    snap = home / "snapd"
    (snap / "applications").mkdir(parents=True)
    entry = snap / "applications/thunderbird_thunderbird.desktop"
    entry.write_text("[Desktop Entry]\nIcon=/etc/passwd\n")
    monkeypatch.setattr(companions, "SYSTEM_EXPORTS", [snap])
    assert companions.app_icon(tb) == share / "icons/hicolor/scalable/apps/thunderbird.svg"
    gui = home / "snap/meta/gui/thunderbird.png"
    gui.parent.mkdir(parents=True)
    gui.write_bytes(b"png")
    entry.write_text(f"[Desktop Entry]\nIcon={gui}\n")
    assert companions.app_icon(tb) == gui


def test_private_repos_have_their_public_names_on_github():
    for private in sorted(companions.UNPUBLISHED):
        assert companions.is_private(private)
        assert companions.repo_name(private, companions.PUBLIC_BASE) == companions.public_name(private)
    assert companions.repo_name("hai-texting", companions.PUBLIC_BASE) == "texting"
    assert companions.public_name("hai-senses-sources") == "senses-sources" and companions.is_private("senses-sources")
    assert companions.repo_name("hai-memoryfield", companions.PUBLIC_BASE) == "memoryfield"
    assert not companions.is_private("hai-context")


def test_the_login_guidance_names_both_ways_in_and_a_refused_clone_is_recognised():
    assert "gh auth login" in companions.LOGIN_HELP and "gh auth setup-git" in companions.LOGIN_HELP
    assert "credential.helper store" in companions.LOGIN_HELP
    assert companions.auth_refused("fatal: could not read Username for 'https://github.com'")
    assert companions.auth_refused("remote: Repository not found.")
    assert not companions.auth_refused("fatal: unable to access: Could not resolve host: github.com")


def _anneal(home, version):
    bin_ = home / ".local/bin/anneal-memory"
    bin_.parent.mkdir(parents=True, exist_ok=True)
    bin_.write_text(f"#!/bin/sh\necho 'anneal-memory {version}'\n")
    bin_.chmod(0o755)


def test_anneal_is_pinned_to_4_0_5_and_older_copies_are_outdated(home):
    row = next(r for r in companions.TABLE if r["id"] == "anneal")
    assert row["version"] == "4.0.5" and "anneal_memory-4.0.5-" in row["release"][0]["url"]
    assert row["release"][0]["sha256"] == "17903cb0fc33e2994c4024de465364152d62a8df7be7abe1ef03522e4708c33f"
    assert companions.outdated(row) is False  # absent: nothing to update
    for old in ("0.9.9", "1.0.1"):
        _anneal(home, old)
        assert companions.outdated(row) is True, old
    _anneal(home, "4.0.5")
    assert companions.outdated(row) is False


def test_downloads_go_under_the_pronis_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    dests = lambda: {a["dest"].split("/")[2] for r in companions.table() for a in r.get("release", []) if a["dest"].startswith(".local/share/")}
    assert dests() == {"pronis"}
