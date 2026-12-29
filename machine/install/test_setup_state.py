"""The setup check the cockpit's banner reads: what it calls done, and the pin.

Two jobs. The first is the check itself, run against a fake root and a fake
home so a box mid-build and a finished one are both reachable from a test. The
second is the pin: every list here is a restatement of one in `install.sh`,
and a restatement that drifts turns the banner into a confident lie — so each
list is read back out of the script it came from.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import migrate_pronis  # noqa: E402
import rename_folders  # noqa: E402
import setup_state  # noqa: E402

INSTALL_SH = Path(__file__).resolve().parent / "install.sh"
UNITS = Path(__file__).resolve().parents[1] / "boot/units"
PENDING = setup_state.rename_folders.pending


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A fake box with nothing installed: an empty root and an empty home."""
    root = tmp_path / "pronis"
    (root / "machine/boot/units").mkdir(parents=True)
    for unit in UNITS.iterdir():  # the files and the old-name links beside them, as the checkout has them
        if unit.name.startswith("."):  # an untracked leftover (a sandbox's .claude/), never a unit
            continue
        if unit.is_symlink():
            (root / "machine/boot/units" / unit.name).symlink_to(os.readlink(unit))
        else:
            (root / "machine/boot/units" / unit.name).write_text(unit.read_text())
    home = tmp_path / "home"
    (home / ".config").mkdir(parents=True)
    monkeypatch.setenv("PRONIS_TOKEN_DIR", str(home / ".config/pronis/tokens"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("OPENJARVIS_HOME", str(home / ".openjarvis"))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    # HOME as well as `Path.home`: `expanduser()` reads the environment, so a
    # `~/.openjarvis` left unscrubbed lets this suite grade the owner's own
    # box — the same leak `test_install.py`'s fixtures were once fixed for.
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    # The folder-names step reads this box's checkouts; its own test turns it back on.
    monkeypatch.setattr(setup_state.rename_folders, "pending", lambda root: [])
    # The restart dry run reads this box's live units; its own test feeds it lines.
    monkeypatch.setattr(setup_state.git_sync, "_restart_units", lambda root, dry_run: [])
    # Nor this box's tmux and units, nor a real install.sh: a test that wants a run stands in its own.
    monkeypatch.setattr(setup_state.git_sync, "setup_running", lambda: False)
    monkeypatch.setattr(setup_state.git_sync, "_spawn_setup", lambda root, line: pytest.fail("install.sh started"))
    monkeypatch.setattr(setup_state.git_sync, "systemctl", lambda *args: subprocess.CompletedProcess(args, 1))
    # Nor this box's cockpit tmux socket, which the terminals step looks for (plan F5).
    monkeypatch.setenv("TMUX_TMPDIR", str(tmp_path / "tmux"))
    return root


def install_everything(root: Path) -> None:
    """What a finished `install.sh` leaves behind, minus the model backend."""
    for repo in setup_state.REPOS:
        (root / repo / ".venv/bin").mkdir(parents=True)
        (root / repo / ".venv/bin/python").write_text("")
    tokens = Path(setup_state.os.environ["PRONIS_TOKEN_DIR"])
    tokens.mkdir(parents=True)
    for principal in setup_state.PRINCIPALS:
        (tokens / principal).write_text("deadbeef")
    migrate_pronis.run(Path.home(), systemctl=lambda *args: 3)  # an installed box has its folders under the pronis name
    units = Path(setup_state.os.environ["XDG_CONFIG_HOME"]) / "systemd/user"
    units.mkdir(parents=True)
    for unit in (root / "machine/boot/units").iterdir():  # as machine/boot/install.sh links them
        (units / unit.name).symlink_to(os.readlink(unit) if unit.is_symlink() else unit)
    config = Path(setup_state.os.environ["OPENJARVIS_HOME"]) / "config.toml"
    config.parent.mkdir(parents=True)
    # Every key the setup card could add, added the way it adds them.
    text = ""
    for key in setup_state.engine_config.keys(setup_state.engine_config.Dial.ASSISTANT):
        text = setup_state.engine_config.add(text, key, "test")
    config.write_text(text)


def test_an_empty_box_is_not_done(box):
    state = setup_state.read(str(box))
    assert state["done"] is False
    by_id = {s["id"]: s for s in state["steps"]}
    assert [s for s in by_id if not by_id[s]["ok"]] == [
        "repositories", "dependencies", "tokens", "units", "engine", "model", "memoryfield",
        "companions", "addons",
    ]
    assert by_id["tokens"]["missing"] == list(setup_state.PRINCIPALS)
    assert by_id["engine"]["missing"] == ["the file itself"]


def test_an_installed_box_is_done_without_a_model(box):
    install_everything(box)
    state = setup_state.read(str(box))
    by_id = {s["id"]: s for s in state["steps"]}
    # The model is the seventh step and `install.sh` never spends its 2.9 GB:
    # it is reported, with the command that would, and holds nothing open.
    assert by_id["model"]["ok"] is False
    assert by_id["model"]["blocking"] is False
    assert by_id["model"]["fix"].endswith("machine/install/model-backend.sh")
    # Optional, so listed but quiet: it never opens the card by itself (owner, 2026-12-09).
    assert by_id["model"]["quiet"] is True
    assert by_id["memoryfield"]["blocking"] is False
    assert state["done"] is True
    assert all(s["ok"] for s in state["steps"] if s["blocking"])


def test_a_model_turned_off_on_this_box_is_not_short(box):
    """docs/models.md's off switch: the doctor already read it, the setup step still
    said "no model behind the proxy" on a box whose owner removed the model (2026-12-09)."""
    install_everything(box)
    switch = Path(setup_state.MODEL_OFF_SWITCH).expanduser()
    switch.parent.mkdir(parents=True)
    switch.write_text("[Unit]\nConditionPathExists=/nonexistent/pronis-local-model-off\n", encoding="utf-8")
    model = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "model")
    assert model["ok"] is True and model["fix"] is None
    assert model["detail"] == f"turned off on this box: {switch} exists"


def test_the_model_off_switch_is_the_one_the_doctor_reads():
    doctor = (Path(__file__).resolve().parents[1] / "doctor/doctor.py").read_text(encoding="utf-8")
    assert f'off_switch="{setup_state.MODEL_OFF_SWITCH}"' in doctor


def test_a_config_missing_one_section_is_not_done(box):
    install_everything(box)
    config = Path(setup_state.os.environ["OPENJARVIS_HOME"]) / "config.toml"
    config.write_text(config.read_text().replace("require_auth = true", ""))
    state = setup_state.read(str(box))
    engine = next(s for s in state["steps"] if s["id"] == "engine")
    assert engine["missing"] == ["require_auth"]
    # The same key, as the option the setup card ticks.
    assert [o["id"] for o in engine["options"]] == ["require_auth"]
    # The cost, not the pattern: the banner says what an absent line buys.
    assert "answer an approval" in engine["detail"]
    assert state["done"] is False


def test_the_script_runs_and_prints_one_json_object(tmp_path):
    # Its own HOME: on this box's state the setup step starts a real install.sh (2026-12-09).
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")} | {"HOME": str(tmp_path)}
    proc = subprocess.run(
        [sys.executable, str(Path(setup_state.__file__))],
        capture_output=True, text=True, check=True, env=env,
    )
    assert setup_state.json.loads(proc.stdout)["steps"]


# -- the pin ----------------------------------------------------------------


def test_the_principals_and_repos_are_install_sh_s_own():
    text = INSTALL_SH.read_text()
    principals = re.search(r'^PRINCIPALS="([^"]+)"', text, re.MULTILINE)
    assert principals and principals.group(1).split() == list(setup_state.PRINCIPALS)
    repos = re.search(r'^REPO_LIST="([^"]+)"', text, re.MULTILINE | re.DOTALL)
    assert repos
    named = [entry.split(":")[0] for entry in repos.group(1).split()]
    assert named == list(setup_state.REPOS)


def test_an_enabled_addons_setup_steps_join_the_card_and_a_broken_one_leaves_a_short_row(box, tmp_path, monkeypatch):
    good = tmp_path / "good/setup_steps.py"
    good.parent.mkdir()
    good.write_text("def steps(root):\n    return [{'id': 'stand-in', 'ok': True, 'blocking': False, 'root': str(root)}]\n")
    bad = tmp_path / "bad/setup_steps.py"
    bad.parent.mkdir()
    bad.write_text("def steps(root):\n    raise RuntimeError('boom')\n")

    class Addons:
        ManifestError = StateError = ValueError

        @staticmethod
        def load_catalogue():
            return {}

        @staticmethod
        def state_path():
            return tmp_path / "state"

        @staticmethod
        def contributions(*_):
            return {"setup_steps": [str(good), str(bad)]}

    monkeypatch.setattr(setup_state, "_addons_module", lambda: Addons)
    rows = setup_state._addon_steps(box)
    assert rows[0] == {"id": "stand-in", "ok": True, "blocking": False, "root": str(box)}
    assert rows[1]["id"] == "addon-bad" and rows[1]["ok"] is False and rows[1]["blocking"] is False
    assert "boom" in rows[1]["detail"]


def test_without_a_messages_addon_the_card_has_no_messages_step(box):
    install_everything(box)
    assert "messages" not in [s["id"] for s in setup_state.read(str(box))["steps"]]
    assert setup_state.read(str(box))["done"] is True


def test_companions_never_block_and_name_what_is_ticked_but_missing(box):
    install_everything(box)
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "companions")
    assert step["options"] and step["blocking"] is False
    # Asked once, so the card offers the apps; never a fix before anything is ticked.
    assert step["missing"] == ["a choice"] and step["fix"] is None

    setup_state.companions.choose("")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "companions")
    assert step["ok"] is True and step["chosen"] == [] and step["fix"] is None

    setup_state.companions.choose("activitywatch")
    state = setup_state.read(str(box))
    step = next(s for s in state["steps"] if s["id"] == "companions")
    assert step["missing"] == ["ActivityWatch"] and step["chosen"] == ["activitywatch"]
    assert step["fix"].endswith("machine/install/companions.sh")
    assert state["done"] is True


def test_companions_ask_nothing_when_every_app_is_already_there(box, monkeypatch):
    rows = setup_state.companions.read()
    assert rows
    monkeypatch.setattr(setup_state.companions, "read",
                        lambda: [{**r, "installed": True} for r in rows])
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "companions")
    assert step["ok"] is True and step["missing"] == []


def test_new_addons_list_only_the_unaddressed_and_never_block(box):
    install_everything(box)
    addons = setup_state._addons_module()
    cat = addons.load_catalogue()
    assert cat
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "addons")
    assert step["blocking"] is False and step["ok"] is False
    assert [o["id"] for o in step["options"]] == sorted(cat)
    assert {"id", "name", "description", "enabled", "installed"} == set(step["options"][0])
    first, rest = sorted(cat)[0], sorted(cat)[1:]
    addons.dismiss([first], cat, addons.state_path())
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "addons")
    assert [o["id"] for o in step["options"]] == rest
    addons.dismiss(rest, cat, addons.state_path())
    state = setup_state.read(str(box))
    step = next(s for s in state["steps"] if s["id"] == "addons")
    assert step["ok"] is True and step["options"] == [] and state["done"] is True


def test_a_corrupt_addressed_file_leaves_the_addons_step_short_with_the_reason(box):
    addons = setup_state._addons_module()
    path = addons.addressed_path(addons.state_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("BAD")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "addons")
    assert step["ok"] is False and step["missing"] == ["the addons check"] and "BAD" in step["detail"]


def _checkout(path: Path, remote: str) -> None:
    (path / ".git").mkdir(parents=True)
    (path / ".git/config").write_text(f'[core]\n\tbare = false\n[remote "{remote}"]\n\turl = https://example.invalid/x.git\n')


def test_a_folder_under_its_old_name_is_offered_the_rename_and_blocks_the_card(box, monkeypatch):
    monkeypatch.setattr(setup_state.rename_folders, "pending", PENDING)
    install_everything(box)
    root = box.rename(box.parent / "hai-os")  # a box whose folders still carry their old names
    _checkout(root, "origin")
    for name in ("surface", "context"):
        (root / name).rename(root / f"hai-{name}")
        _checkout(root / f"hai-{name}", "origin")
    state = setup_state.read(str(root))
    names = {s["id"]: s for s in state["steps"]}["names"]
    assert names["label"] == "folder names" and names["blocking"] is True and state["done"] is False
    assert names["missing"] == ["hai-context", "hai-os", "hai-surface"]
    assert names["fix"] == "machine/install/install.sh"
    assert "hai-context becomes context" in names["detail"]
    # Renamed by the run the card starts: nothing left to offer.
    rename_folders.run(root)
    state = setup_state.read(str(box.parent / "pronis"))
    names = {s["id"]: s for s in state["steps"]}["names"]
    assert names["ok"] is True and state["done"] is True and "GitHub name" in names["detail"]


def test_a_box_that_ran_the_searxng_step_is_offered_the_container_rename(box, monkeypatch):
    monkeypatch.setattr(setup_state.rename_runtime.shutil, "which", lambda name: "/usr/bin/docker")
    install_everything(box)
    env = Path.home() / ".config/hai/searxng/env"
    env.parent.mkdir(parents=True)
    env.write_text("SEARXNG_SECRET=x\n")
    names = {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]
    assert names["ok"] is False and "hai-searxng takes the name searxng" in names["missing"][0]
    (env.parent.parent / "containers-renamed").write_text("")
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]["ok"] is True


def test_a_box_whose_cockpit_tmux_is_on_the_old_socket_is_told_its_terminals_close_once(box, monkeypatch):
    """Plan F5: named on the card before the run that ends the old server, and only once the surface
    checkout restores the tabs under their new names."""
    install_everything(box)
    folder = Path(os.environ["TMUX_TMPDIR"]) / f"tmux-{os.getuid()}"
    folder.mkdir(parents=True)
    (folder / "hai").write_text("")  # a file check only: the card never asks tmux
    monkeypatch.setattr(setup_state.rename_runtime, "_surface_reads_new_socket", lambda root: False)
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]["ok"] is True
    monkeypatch.setattr(setup_state.rename_runtime, "_surface_reads_new_socket", lambda root: root == box)
    names = {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]
    assert names["ok"] is False and "terminals close once" in names["missing"][0]
    (folder / "hai").unlink()
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]["ok"] is True


def test_a_box_with_folders_under_the_hai_name_is_offered_their_rename(box):
    install_everything(box)
    home = Path.home()
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]["ok"] is True
    (home / ".cache/hai").unlink()  # the box as it was before the step: the old name is a real folder
    (home / ".cache/pronis").rename(home / ".cache/hai")
    (home / ".local/state/pronis/migrated-1").unlink()
    state = setup_state.read(str(box))
    names = {s["id"]: s for s in state["steps"]}["names"]
    assert names["missing"] == ["~/.cache/hai"] and names["blocking"] is True and state["done"] is False
    assert "~/.cache/hai" in names["detail"] and names["fix"] == "machine/install/install.sh"
    migrate_pronis.run(home, systemctl=lambda *args: 3)
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]["ok"] is True


def test_a_fetched_update_is_a_short_step_naming_its_titles_and_never_blocks(box, tmp_path, monkeypatch):
    """git_sync fetches code and leaves it for Update (D.192); the card says what waits.
    A checkout with commits of its own is held back for a pull request, not counted here."""
    monkeypatch.setattr(setup_state.git_sync, "SETTINGS", tmp_path / "sync.toml")

    def git(cwd, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              cwd=cwd, check=True, capture_output=True, text=True).stdout

    server = tmp_path / "context.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(server))
    for name in ("context", "surface"):
        git(tmp_path, "clone", "-q", str(server), str(box / name))
    git(box / "context", "commit", "-q", "--allow-empty", "-m", "first")
    git(box / "context", "push", "-q", "origin", "main")
    git(box / "surface", "pull", "-q")
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["updates"]["ok"] is True

    git(box / "context", "commit", "-q", "--allow-empty", "-m", "the card shows this title")
    git(box / "context", "push", "-q", "origin", "main")
    git(box / "surface", "fetch", "-q")
    git(box / "context", "reset", "-q", "--hard", "HEAD~1")
    git(box / "context", "commit", "-q", "--allow-empty", "-m", "a commit of this box's own")

    state = setup_state.read(str(box))
    step = {s["id"]: s for s in state["steps"]}["updates"]
    assert step["ok"] is False and step["blocking"] is False
    assert step["missing"] == ["surface"]
    assert step["titles"] == ["surface: the card shows this title"]
    assert step["detail"] == "1 update(s) waiting in surface; Update takes them"
    assert step["quiet"] is False
    assert state["auto_update"] is False
    (tmp_path / "sync.toml").write_text("auto_update = true\n")
    state = setup_state.read(str(box))
    assert state["auto_update"] is True
    assert ({s["id"]: s for s in state["steps"]}["updates"]["detail"]
            == "1 update(s) waiting in surface; the next sync takes them by itself")
    # Update automatically means no card for updates: the step is listed, quiet (owner, 2026-12-09).
    assert {s["id"]: s for s in state["steps"]}["updates"]["quiet"] is True
    # A failing tick never takes them: the card says so instead of promising it (2026-12-09).
    monkeypatch.setattr(setup_state.git_sync, "systemctl", lambda *args: subprocess.CompletedProcess(args, 0))
    assert ({s["id"]: s for s in setup_state.read(str(box))["steps"]}["updates"]["detail"]
            == "1 update(s) waiting in surface; the sync failed on its last run "
               "(journalctl --user -u pronis-git-sync); Update takes them")
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["updates"]["quiet"] is False


def test_an_update_blocked_by_an_uncommitted_edit_names_it_instead_of_promising_the_sync(box, tmp_path, monkeypatch):
    """git_sync skips a checkout whose uncommitted edit touches a file an incoming commit changes;
    the card promised "the next sync takes them" for that checkout while every pass skipped it (2026-12-13)."""
    monkeypatch.setattr(setup_state.git_sync, "SETTINGS", tmp_path / "sync.toml")
    (tmp_path / "sync.toml").write_text("auto_update = true\n")

    def git(cwd, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              cwd=cwd, check=True, capture_output=True, text=True).stdout

    server = tmp_path / "surface.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(server))
    for name in ("upstream", "surface"):
        git(tmp_path, "clone", "-q", str(server), str(box / name))
    (box / "upstream/health.js").write_text("one\n")
    (box / "upstream/other.js").write_text("one\n")
    git(box / "upstream", "add", ".")
    git(box / "upstream", "commit", "-q", "-m", "first")
    git(box / "upstream", "push", "-q", "origin", "main")
    git(box / "surface", "pull", "-q")
    (box / "upstream/health.js").write_text("two\n")
    git(box / "upstream", "commit", "-q", "-am", "incoming")
    git(box / "upstream", "push", "-q", "origin", "main")
    git(box / "surface", "fetch", "-q")

    # An edit to a file no incoming commit touches rides across the pull: the promise holds.
    (box / "surface/other.js").write_text("mine\n")
    step = {s["id"]: s for s in setup_state.read(str(box))["steps"]}["updates"]
    assert step["detail"] == "1 update(s) waiting in surface; the next sync takes them by itself"

    (box / "surface/health.js").write_text("mine\n")
    step = {s["id"]: s for s in setup_state.read(str(box))["steps"]}["updates"]
    edited = setup_state.git_sync.last_edited(box / "surface", ["health.js"])
    assert edited.startswith(" (last edited ")
    assert step["detail"] == ("1 update(s) waiting in surface; the sync skips surface until its uncommitted "
                              f"edits{edited} to health.js are committed or put away")
    # An agent at work commits within the hour: the card opens only for an edit left lying (owner, 2026-12-15).
    notices = tmp_path / "notices.json"
    monkeypatch.setattr(setup_state.git_sync.notify, "STATE_FILE", notices)

    def quiet(first_seen, key="git_sync:surface:edits"):
        notices.write_text(json.dumps({key: {"first_seen": first_seen}}))
        return {s["id"]: s for s in setup_state.read(str(box))["steps"]}["updates"]["quiet"]

    late = setup_state.git_sync.EDITS_GRACE_S + 60
    assert quiet(time.time()) is True
    assert quiet(time.time() - late) is False
    assert quiet(time.time() - late, "git_sync:context:edits") is True
    notices.unlink()  # no sync has met the edit yet
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["updates"]["quiet"] is True


def test_a_restart_waiting_on_work_says_which_and_why(box, monkeypatch):
    """A deferred restart was only in the journal: the card showed every step done while the cockpit
    ran old code behind a coding run (2026-12-08). The lines are git_sync's dry run, as it prints them."""
    monkeypatch.setattr(setup_state.git_sync, "_restart_units", lambda root, dry_run: [
        "pronis-surface: would restart — addons changed since it started; would cut off: a coding goal is running",
        "pronis-gateway: would restart — engine changed since it started",
    ])
    step = {s["id"]: s for s in setup_state.read(str(box))["steps"]}["restarts"]
    assert step["ok"] is False and step["blocking"] is False
    assert step["missing"] == ["pronis-surface", "pronis-gateway"]
    assert step["detail"] == ("pronis-surface waits: a coding goal is running; "
                              "pronis-gateway restarts on the next sync; the restart button restarts them now and cuts that work off")
    monkeypatch.setattr(setup_state.git_sync, "_restart_units", lambda root, dry_run: [
        "pronis-gateway: would restart — engine changed since it started"])
    step = {s["id"]: s for s in setup_state.read(str(box))["steps"]}["restarts"]
    assert step["detail"] == "pronis-gateway restarts on the next sync; the restart button restarts them now"
    assert step["quiet"] is False
    # A box that updates itself gets no card for a restart the sync does by itself (owner, 2026-12-09).
    monkeypatch.setattr(setup_state.git_sync, "auto_update", lambda: True)
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["restarts"]["quiet"] is True


def test_an_update_that_changed_setup_is_a_blocking_step_until_run_setup_stamps_it(box, monkeypatch):
    """Update pulls code; a pull touching what install.sh runs needs Run setup before its restarts (D.192).
    No stamp (a box set up before install.sh wrote one) counts as set up."""
    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              cwd=box, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "set up")
    step = lambda: {s["id"]: s for s in setup_state.read(str(box))["steps"]}["setup"]  # noqa: E731
    assert step()["ok"] is True
    stamp = Path.home() / ".local/state/pronis/setup-head"
    stamp.parent.mkdir(parents=True)
    stamp.write_text(git("rev-parse", "HEAD") + "\n")
    (box / "machine/install").mkdir(parents=True)
    (box / "machine/install/install.sh").write_text("echo new step\n")
    git("add", "machine/install/install.sh")
    git("commit", "-q", "-m", "a new step")

    state = setup_state.read(str(box))
    assert step()["ok"] is False and step()["blocking"] is True and state["done"] is False
    assert step()["missing"] == ["a new step"]
    assert step()["detail"] == "this update changed setup (a new step): Run setup to finish it"
    # The sync started install.sh by itself for this commit (D.193): the card says so while it runs,
    # and asks for Run setup once it ended without finishing.
    (stamp.parent / "setup-attempt").write_text(git("rev-parse", "HEAD") + "\n")
    monkeypatch.setattr(setup_state.git_sync, "setup_running", lambda: True)
    assert step()["ok"] is False
    assert step()["detail"] == "this update changed setup (a new step): setup is running by itself"
    assert step()["quiet"] is False  # Update automatically is off here: the card still opens
    monkeypatch.setattr(setup_state.git_sync, "setup_running", lambda: False)
    assert step()["detail"] == ("this update changed setup (a new step): the setup run it started by itself"
                                " did not finish; Run setup to finish it")
    stamp.write_text(git("rev-parse", "HEAD") + "\n")
    assert step()["ok"] is True


def test_a_box_that_takes_updates_starts_a_waiting_setup_change_when_the_card_reads_it(box, tmp_path, monkeypatch):
    """With the tick on, setup started by itself only in the daily sync after a pull: a setup change already on
    disk (a commit made on this box, the tick turned on while one waited) sat behind "Run setup" (2026-12-08)."""
    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              cwd=box, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "set up")
    stamp = Path.home() / ".local/state/pronis/setup-head"
    stamp.parent.mkdir(parents=True)
    stamp.write_text(git("rev-parse", "HEAD") + "\n")
    (box / "machine/install").mkdir(parents=True)
    (box / "machine/install/install.sh").write_text("echo new step\n")
    git("add", "machine/install/install.sh")
    git("commit", "-q", "-m", "a new step")
    monkeypatch.setattr(setup_state.git_sync, "SETTINGS", tmp_path / "sync.toml")
    started = []
    monkeypatch.setattr(setup_state.git_sync, "_spawn_setup", lambda root, line: started.append(root))
    step = lambda: {s["id"]: s for s in setup_state.read(str(box))["steps"]}["setup"]  # noqa: E731

    assert step()["detail"] == "this update changed setup (a new step): Run setup to finish it"
    assert started == []
    (tmp_path / "sync.toml").write_text("auto_update = true\n")
    monkeypatch.setattr(setup_state.git_sync, "setup_running", lambda: bool(started))
    assert step()["detail"] == "this update changed setup (a new step): setup is running by itself"
    # Running by itself on a box that updates itself: listed, no card (owner, 2026-12-09).
    assert step()["quiet"] is True
    assert step()["detail"] == "this update changed setup (a new step): setup is running by itself"
    assert started == [box]  # once per root commit, however often the card reads


def test_saved_browser_site_settings_start_setup_by_itself_once_per_settings(box, monkeypatch, capsys):
    """Switching the browser site on (or a new domain) in the Sharing panel waited for a Run setup press
    nothing asked for (owner, 2026-12-21): its save starts install.sh, once per saved settings, Update automatically or not."""
    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              cwd=box, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "set up")
    monkeypatch.setenv("PRONIS_REPOS", str(box))
    started = []
    running = [False]

    def spawn(root, line):
        started.append(root)
        running[0] = True
    monkeypatch.setattr(setup_state.git_sync, "_spawn_setup", spawn)
    monkeypatch.setattr(setup_state.git_sync, "setup_running", lambda: running[0])

    def ask(key):
        assert setup_state.main(["web-setup", key]) == 0
        return json.loads(capsys.readouterr().out)["setup"]

    assert ask("abcd1234") == "running" and started == [box]
    assert ask("abcd1234") == "running" and started == [box]  # never a second run beside the first
    running[0] = False
    assert ask("abcd1234") == "failed" and started == [box]  # the run ended and the site is still not applied
    assert ask("beef5678") == "running" and started == [box, box]  # settings saved again: one more try
    assert setup_state.main(["web-setup", "x;y"]) == 2
    # A code update waiting on the same commit still starts its own run: the web run's attempt is not the commit's.
    assert setup_state.git_sync.setup_started_for(box) is False
    # ...and its record never erases the web run's, nor the web run's its: the two never retrigger each other.
    running[0] = False
    monkeypatch.setattr(setup_state.git_sync, "_spawn_setup", lambda root, line: None)
    setup_state.git_sync.setup_by_itself(box, ["a code update"])
    assert setup_state.git_sync.setup_started_for(box) is True
    assert ask("beef5678") == "failed" and started == [box, box]
    assert setup_state.git_sync.setup_started_for(box) is True
    # A new commit is no reason to retry settings whose run already failed: only a new save is.
    git("commit", "-q", "--allow-empty", "-m", "an unrelated commit")
    assert ask("beef5678") == "failed" and started == [box, box]


def test_the_cards_tick_writes_the_setting_the_sync_reads(box, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(setup_state.git_sync, "SETTINGS", tmp_path / "pronis/sync.toml")
    monkeypatch.setenv("PRONIS_REPOS", str(box))
    assert setup_state.main(["auto-update", "on"]) == 0
    assert setup_state.git_sync.auto_update() is True
    assert '"auto_update": true' in capsys.readouterr().out
    assert setup_state.main(["auto-update", "off"]) == 0
    assert setup_state.git_sync.auto_update() is False
    assert setup_state.main(["auto-update", "maybe"]) == 2


def test_a_box_whose_engine_config_lists_the_old_plugin_names_is_offered_the_rename(box, monkeypatch):
    import rename_runtime

    install_everything(box)
    (box / "senses/src/senses").mkdir(parents=True, exist_ok=True)  # senses past its package rename
    monkeypatch.setattr(rename_runtime, "ROOT", box)
    config = setup_state.engine_config_path()
    text = config.read_text()
    assert '"senses.plugin"' in text  # the card's own key lists the plain names
    config.write_text(text.replace('"senses.plugin"', '"hai_senses.plugin"'))
    names = {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]
    assert names["ok"] is False and "hai_senses.plugin" in names["missing"][0] and "plain names" in names["missing"][0]
    assert "Run setup renames them in place" in names["detail"]
    rename_runtime.run(config)
    assert {s["id"]: s for s in setup_state.read(str(box))["steps"]}["names"]["ok"] is True


def test_the_shared_memoryfield_step_says_when_shared_memory_is_off(box, monkeypatch):
    (box / "memoryfield/.git").mkdir(parents=True, exist_ok=True)
    detail = lambda: setup_state._shared_memoryfield(Path(box))["detail"]  # noqa: E731
    assert detail() == "learned pages shared between boxes"
    monkeypatch.setattr(setup_state, "switched_off", lambda aid: aid == "memory")
    switch = box / "context/src/context/pronis.py"
    switch.parent.mkdir(parents=True, exist_ok=True)
    assert "still sends" not in detail(), "a missing context sends nothing"
    switch.write_text("def env(name): ...\n")
    assert "still sends learned pages" in detail(), "a context from before the switch"
    switch.write_text("def addon_off(addon): ...\n")
    assert detail() == "Shared memory is off: learned pages stay on your own boxes"
