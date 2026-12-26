"""`panel_new`: Talk starts a box-local panel, the lane writes it, code's check decides what lands."""

from __future__ import annotations

import functools
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from background import coder, panel_tool, plugin


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PRONIS_REPOS", str(tmp_path / "repos"))
    monkeypatch.setenv("PRONIS_ADDONS_LOCAL_CATALOGUE", str(tmp_path / "home/.config/pronis/catalogue.local.toml"))
    monkeypatch.delenv("PRONIS_ADDONS_CATALOGUE", raising=False)
    (tmp_path / "repos").mkdir()
    return tmp_path


@pytest.fixture
def surface_with_a_check(tmp_path, monkeypatch):
    """A surface that has the panel check, whatever this checkout's own surface has (CI clones main's)."""
    surface = tmp_path / "surface"
    (surface / "cockpit").mkdir(parents=True)
    (surface / "cockpit/panelcheck.py").write_text("")
    (surface / ".venv/bin").mkdir(parents=True)
    (surface / ".venv/bin/python").write_text("")
    monkeypatch.setattr(panel_tool, "SURFACE", surface)
    return surface


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout


def writes_the_panel(plan, *, cwd, **_):
    """The lane's agent, as far as git sees it: it edits the module and commits."""
    module = next(Path(cwd).glob("*.py"))
    module.write_text(module.read_text().replace('"ready"', '"written by the lane"'))
    git(cwd, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "panel")
    return coder.LaneResult(verdicts=["VERDICT: pass"])


@pytest.mark.parametrize("params,why", [
    ({"id": "Disk", "title": "D", "shows": "x"}, "not a panel id"),
    ({"id": "backup", "title": "B", "shows": "x"}, "already exists"),
    ({"id": "disk", "title": "D", "shows": "x", "category": "Toys"}, "category must be one of"),
    ({"id": "disk", "title": "D", "shows": " "}, "say what the panel shows"),
])
def test_a_call_that_cannot_run_is_refused_before_the_owner_is_asked(box, params, why):
    assert why in panel_tool.PanelNewTool().precheck(params)


def test_a_panel_that_passes_the_check_is_merged_into_the_addons_main(box):
    made = panel_tool._new_py().new("disk", "Disk", "System")
    folder, told = Path(made["folder"]), []
    plugin.run_plan(["write it"], folder, ask=None, notify=lambda *a: told.append(a), lane=writes_the_panel,
                    land=functools.partial(panel_tool.land, check=lambda path: (True, "disk: ok")))
    assert "written by the lane" in (folder / "disk.py").read_text()
    assert git(folder, "branch", "--format=%(refname:short)").split() == ["main"]
    assert "merged into" in told[0][1] and "Addons panel" in told[0][1]


def test_a_panel_that_fails_the_check_stays_on_its_branch_and_the_report_says_why(box):
    made = panel_tool._new_py().new("disk", "Disk", "System")
    folder, told = Path(made["folder"]), []
    before = git(folder, "rev-parse", "main")
    plugin.run_plan(["write it"], folder, ask=None, notify=lambda *a: told.append(a), lane=writes_the_panel,
                    land=functools.partial(panel_tool.land, check=lambda path: (False, "disk: opened: the panel shows nothing")))
    assert git(folder, "rev-parse", "main") == before and "written by the lane" not in (folder / "disk.py").read_text()
    branches = git(folder, "branch", "--format=%(refname:short)").split()
    assert len(branches) == 2 and any(b.startswith(coder.BRANCH_PREFIX) for b in branches)
    assert "nothing was merged" in told[0][1] and "the panel shows nothing" in told[0][1]


def test_an_uncommitted_last_edit_that_passed_is_what_lands(box):
    made = panel_tool._new_py().new("disk", "Disk", "System")
    folder, told = Path(made["folder"]), []

    def leaves_it_uncommitted(plan, *, cwd, **_):
        (Path(cwd) / "disk.py").write_text((Path(cwd) / "disk.py").read_text().replace('"ready"', '"left"'))
        return coder.LaneResult()

    plugin.run_plan(["write it"], folder, ask=None, notify=lambda *a: told.append(a), lane=leaves_it_uncommitted,
                    land=functools.partial(panel_tool.land, check=lambda path: (True, "disk: ok")))
    assert '"left"' in (folder / "disk.py").read_text() and "merged into" in told[0][1]


def test_the_lane_is_handed_the_cockpit_panel_skill_and_the_confined_check(box, monkeypatch, surface_with_a_check):
    md = box / "skills/cockpit-panel/SKILL.md"
    ref = coder.SkillRef("cockpit-panel", "curated", md, "add a panel")
    monkeypatch.setattr(coder, "skill_catalogue", lambda: {"cockpit-panel": ref})
    monkeypatch.setattr(plugin, "talk_link", lambda *a, **k: None)
    seen = {}

    def run(plan, folder, **kw):
        seen.update(plan=plan, folder=folder, **kw)

    result = panel_tool.PanelNewTool(run=run).execute(id="disk", title="Disk", shows="free GB on /")
    for _ in range(100):
        if seen:
            break
        import time
        time.sleep(0.02)
    assert result.success and seen["skill"] == ref and seen["land"] is panel_tool.land
    assert seen["check"] is panel_tool.confined_check and seen["tries"] == coder.load_catalogue().check_tries
    # Lane run of 2026-12-25: told to run a check its sandbox lacks, each agent spent its budget hunting it.
    assert "free GB on /" in seen["plan"][0] and "not in your" in seen["plan"][0]
    assert "panelcheck.py" not in seen["plan"][0] and "Then commit" not in seen["plan"][0]
    assert seen["folder"] == box / "repos/disk"


def test_a_panel_the_lane_never_wrote_is_not_merged_though_the_scaffold_passes(box):
    made = panel_tool._new_py().new("disk", "Disk", "System")
    folder, told = Path(made["folder"]), []
    before = git(folder, "rev-parse", "main")
    plugin.run_plan(["write it"], folder, ask=None, notify=lambda *a: told.append(a),
                    lane=lambda plan, **_: coder.LaneResult(),
                    land=functools.partial(panel_tool.land, check=lambda path: (True, "disk: ok")))
    assert git(folder, "rev-parse", "main") == before
    assert "nothing was merged" in told[0][1] and "never wrote it" in told[0][1]


def test_the_scaffold_ignores_the_bytecode_loading_it_writes(box):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    (folder / "__pycache__").mkdir()
    (folder / "__pycache__/disk.cpython-313.pyc").write_bytes(b"x")
    assert git(folder, "status", "--porcelain") == ""


def test_without_the_skill_installed_nothing_starts(box, monkeypatch, surface_with_a_check):
    monkeypatch.setattr(coder, "skill_catalogue", dict)
    started = []
    result = panel_tool.PanelNewTool(run=lambda *a, **k: started.append(a)).execute(id="disk", title="Disk", shows="x")
    assert not result.success and "cockpit-panel skill is not installed" in result.content
    assert not started and not (box / "repos/disk").exists()
    assert plugin._running.acquire(blocking=False)  # the slot went back
    plugin._running.release()


@pytest.mark.skipif(not (panel_tool.SURFACE / ".venv/bin/python").exists(), reason="no surface checkout with its venv")
def test_the_real_check_runs_confined_and_tells_a_written_panel_from_a_broken_one(tmp_path):
    fixtures = panel_tool.SURFACE / "cockpit/fixtures"
    for name, want in (("panel-addon", True), ("panel-broken", False)):
        folder = tmp_path / name
        shutil.copytree(fixtures / name, folder, ignore=shutil.ignore_patterns("__pycache__"))
        done = panel_tool.confined_check(folder)
        assert done.ok is want, done.tail
        assert not (folder / "__pycache__").exists()
    assert "gauge" in done.tail  # the broken one names the component the catalogue lacks


# --- changing a panel that exists: `code` in its folder ---------------------------------------------


def _code_run(folder: Path, levels: list[str]) -> dict:
    """What `code` hands the lane for a run in `folder`: the levels and the extra arguments."""
    seen, done = {}, threading.Event()

    def run(levels, cwd, **kw):
        seen.update(kw, levels=levels, cwd=cwd)
        done.set()

    tool = plugin.CodeTool(run=run, list_launchers=list, link=lambda *a, **k: None)
    assert tool.execute(levels=levels, cwd=str(folder), runner="lane").success
    assert done.wait(5)
    return seen


def test_code_in_a_box_local_panel_is_checked_and_merged_like_a_new_one(box, monkeypatch):
    monkeypatch.setattr(coder, "skill_catalogue", lambda: {panel_tool.SKILL: "the skill"})
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    seen = _code_run(folder / "", ["add a badge saying low under 10 GB"])
    assert seen["land"] is panel_tool.land and seen["check"] is panel_tool.confined_check
    assert seen["tries"] == coder.load_catalogue().check_tries and seen["skill"] == "the skill"
    [framed] = seen["levels"]
    assert "already written" in framed and "`disk.py`" in framed and "not in your sandbox" in framed
    assert framed.endswith("add a badge saying low under 10 GB")


def test_code_anywhere_else_is_left_as_it_was(box, tmp_path):
    repo = tmp_path / "repos/other"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "addon.toml").write_text('[[panels]]\nid = "other"\nplace = "grid"\n')
    seen = _code_run(repo, ["fix it"])  # a grid panel, but not in this box's own catalogue
    assert seen["levels"] == ["fix it"] and not {"land", "check", "tries", "skill"} & set(seen)


def test_a_box_with_no_panel_check_is_refused_before_the_owner_is_asked(box, monkeypatch, tmp_path):
    monkeypatch.setattr(panel_tool, "SURFACE", tmp_path / "old-surface")
    why = panel_tool.PanelNewTool().precheck({"id": "disk", "title": "D", "shows": "x"})
    assert why and "no panel check" in why


def test_a_manifest_with_a_broken_panels_key_is_not_a_panel(box):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    text = (folder / "addon.toml").read_text()
    (folder / "addon.toml").write_text(text[:text.index("[[panels]]")] + "panels = 1\n\n" + text[text.index("[surface]"):])
    assert panel_tool.panel_folder(folder) is None


def test_a_local_addon_without_a_grid_panel_is_not_a_panel(box):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    (folder / "addon.toml").write_text((folder / "addon.toml").read_text().replace('category = "System"', 'category = "System"\nplace = "page"'))
    assert panel_tool.panel_folder(folder) is None


def test_a_change_to_a_written_panel_that_passes_is_merged(box):
    made = panel_tool._new_py().new("disk", "Disk", "System")
    folder, told = Path(made["folder"]), []
    passes = functools.partial(panel_tool.land, check=lambda path: (True, "disk: ok"))
    plugin.run_plan(["write it"], folder, ask=None, notify=lambda *a: told.append(a), lane=writes_the_panel, land=passes)

    def changes_it(plan, *, cwd, **_):
        module = Path(cwd) / "disk.py"
        module.write_text(module.read_text().replace('"written by the lane"', '"changed by the lane"'))
        return coder.LaneResult()

    plugin.run_plan(["change it"], folder, ask=None, notify=lambda *a: told.append(a), lane=changes_it, land=passes)
    assert '"changed by the lane"' in (folder / "disk.py").read_text() and "merged into" in told[1][1]
    plugin.run_plan(["change nothing"], folder, ask=None, notify=lambda *a: told.append(a),
                    lane=lambda plan, **_: coder.LaneResult(), land=passes)
    assert "changed nothing" in told[2][1] and "merged into" not in told[2][1]


# --- what is merged: the run's end, the files it touched, the addon's checkout -----------------------


def _lane_that(edit):
    """A lane whose agent writes the panel, then does `edit(cwd)` as well."""
    def lane(plan, *, cwd, **_):
        writes_the_panel(plan, cwd=cwd)
        edit(Path(cwd))
        return coder.LaneResult(verdicts=["VERDICT: pass"])
    return lane


def _run(folder: Path, lane, **kw) -> str:
    told = []
    plugin.run_plan(["write it"], folder, ask=None, notify=lambda *a: told.append(a), lane=lane,
                    land=functools.partial(panel_tool.land, check=lambda path: (True, "disk: ok")), **kw)
    return told[0][1]


@pytest.mark.parametrize("edit,why", [
    (lambda cwd: (cwd / "helper.py").write_text("import os\n"), "helper.py"),
    (lambda cwd: (cwd / "addon.toml").write_text((cwd / "addon.toml").read_text().replace(
        'handlers = ["disk"]', 'handlers = ["disk", "helper"]')), "addon.toml (beyond its description)"),
    (lambda cwd: (cwd / "addon.toml").unlink(), "addon.toml"),
])
def test_a_run_that_touches_more_than_the_panel_is_not_merged(box, edit, why):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    before = git(folder, "rev-parse", "main")
    said = _run(folder, _lane_that(edit))
    assert git(folder, "rev-parse", "main") == before and "nothing was merged" in said and why in said


def test_a_new_description_is_merged_with_the_panel(box):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    said = _run(folder, _lane_that(lambda cwd: (cwd / "addon.toml").write_text((cwd / "addon.toml").read_text().replace(
        "The Disk panel in the cockpit.", "Free space on /."))))
    assert "merged into" in said and "Free space on /." in (folder / "addon.toml").read_text()


def test_a_run_that_did_not_finish_is_not_merged_even_when_the_check_passes(box):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])

    def times_out(plan, *, cwd, **_):
        writes_the_panel(plan, cwd=cwd)
        return coder.LaneResult(reason="level 1 exited 124")

    said = _run(folder, times_out)
    assert "did not finish (level 1 exited 124)" in said and "written by the lane" not in (folder / "disk.py").read_text()


@pytest.mark.parametrize("meanwhile,why", [
    (lambda top: (top / "disk.py").write_text("# the owner's edit\n"), "changes not committed"),
    (lambda top: git(top, "checkout", "-qb", "mine"), "on mine, not main"),
    (lambda top: git(top, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "notes"),
     "main moved"),
])
def test_a_passing_panel_is_not_forced_onto_an_addon_checkout_that_changed(box, meanwhile, why):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])

    def lane(plan, *, cwd, **_):
        writes_the_panel(plan, cwd=cwd)
        meanwhile(folder)  # the owner, in the addon's own checkout, while the run goes
        return coder.LaneResult(verdicts=["VERDICT: pass"])

    said = _run(folder, lane)
    assert "was not merged" in said and why in said and "on\n branch" not in said
    assert any(b.startswith(coder.BRANCH_PREFIX) for b in git(folder, "branch", "--format=%(refname:short)").split())


def test_the_check_tells_an_agent_that_strayed_before_it_opens_the_panel(box, monkeypatch):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    monkeypatch.setattr(coder, "run_check", lambda *a, **k: pytest.fail("panelcheck ran on a run that strayed"))
    (folder / "notes.md").write_text("mine\n")
    told = panel_tool.confined_check(folder)
    assert not told.ok and "notes.md" in told.tail and "Undo those changes" in told.tail


def test_a_file_the_check_writes_is_never_merged(box):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])

    def writes_beside(path):
        (path / "count.json").write_text("{}")
        return True, "disk: ok"

    told = []
    plugin.run_plan(["write it"], folder, ask=None, notify=lambda *a: told.append(a), lane=writes_the_panel,
                    land=functools.partial(panel_tool.land, check=writes_beside))
    assert "count.json" in told[0][1] and "nothing was merged" in told[0][1]
    assert "count.json" not in git(folder, "ls-files", "main").split()


def test_what_opening_the_panel_wrote_is_removed_and_fails_the_attempt(box, monkeypatch):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])

    def opens(argv, cwd, **_):
        (Path(cwd) / "count.json").write_text("{}")
        return coder.CheckResult(True, 0, "disk: ok")

    monkeypatch.setattr(coder, "run_check", opens)
    told = panel_tool.confined_check(folder)
    assert not told.ok and "count.json" in told.tail and "state_dir" in told.tail
    assert not (folder / "count.json").exists()


def test_the_owners_commits_on_another_branch_are_not_blamed_on_the_agent(box, monkeypatch):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    git(folder, "checkout", "-qb", "mine")
    (folder / "notes.md").write_text("mine\n")
    git(folder, "add", "notes.md")
    git(folder, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "notes")
    git(folder, "worktree", "add", "-q", "-b", "hai-coder/x", str(folder.parent / "wt"), "HEAD")
    monkeypatch.setattr(coder, "run_check", lambda *a, **k: coder.CheckResult(True, 0, "disk: ok"))
    assert panel_tool.confined_check(folder.parent / "wt").ok


def test_names_with_spaces_and_renames_are_read_as_they_are(box):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    base = git(folder, "rev-parse", "HEAD").strip()
    (folder / "other name.py").write_text("x\n")
    git(folder, "mv", ".gitignore", "kept ignore")
    assert panel_tool._outside_the_panel(folder, base, "disk.py") == [".gitignore", "kept ignore", "other name.py"]


def test_a_full_replacement_catalogue_has_no_local_panel(box, monkeypatch, tmp_path):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    assert panel_tool.panel_folder(folder) == "disk"
    monkeypatch.setenv("PRONIS_ADDONS_CATALOGUE", str(tmp_path / "catalogue.toml"))
    assert panel_tool.panel_folder(folder) is None


def test_a_tracked_file_or_a_folder_the_check_wrote_is_put_back_and_fails_the_attempt(box, monkeypatch):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])

    def opens(argv, cwd, **_):
        (Path(cwd) / ".gitignore").write_text("*\n")
        nested = Path(cwd) / "cache"
        nested.mkdir()
        git(nested, "init", "-q")
        return coder.CheckResult(True, 0, "disk: ok")

    monkeypatch.setattr(coder, "run_check", opens)
    told = panel_tool.confined_check(folder)
    assert not told.ok and ".gitignore" in told.tail and "cache/" in told.tail
    assert (folder / ".gitignore").read_text() == "__pycache__/\n" and not (folder / "cache").exists()


@pytest.mark.parametrize("mode", [0o500, 0o000, 0o300])
def test_a_read_only_folder_the_check_made_is_still_removed(box, monkeypatch, mode):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])

    def opens(argv, cwd, **_):
        locked = Path(cwd) / "c"
        locked.mkdir()
        (locked / "f").write_text("x")
        git(locked, "init", "-q")  # a nested repository: listed as its folder, removed by rmtree
        (locked / "inner").mkdir()
        (locked / "inner" / "g").write_text("y")
        (locked / "inner").chmod(mode)
        locked.chmod(mode)
        return coder.CheckResult(True, 0, "disk: ok")

    monkeypatch.setattr(coder, "run_check", opens)
    told = panel_tool.confined_check(folder)
    assert not told.ok and "c" in told.tail and "Could not put back" not in told.tail
    assert not (folder / "c").exists()


@pytest.mark.parametrize("locks", ["the folder", "a folder inside a new one"])
def test_a_folder_the_check_locked_is_reopened_and_what_it_hid_is_put_back(box, monkeypatch, locks):
    folder = Path(panel_tool._new_py().new("disk", "Disk", "System")["folder"])
    (folder / "disk.py").write_text((folder / "disk.py").read_text() + "\n# the agent's edit\n")
    ran = []

    def opens(argv, cwd, **_):
        cwd = Path(cwd)
        ran.append(True)
        if locks == "the folder":
            (cwd / "new.json").write_text("{}")
            cwd.chmod(0)
        else:
            (cwd / "c" / "x").mkdir(parents=True)
            (cwd / "c" / "x" / "f").write_text("x")
            (cwd / "c" / "x").chmod(0)
            (cwd / "c").chmod(0)
        return coder.CheckResult(True, 0, "disk: ok")

    monkeypatch.setattr(coder, "run_check", opens)
    told = panel_tool.confined_check(folder)
    assert ran, "the check never ran: the test set up a change the earlier guard refuses"
    assert not told.ok and "Could not put back" not in told.tail
    assert "# the agent's edit" in (folder / "disk.py").read_text()
    assert not (folder / "new.json").exists() and not (folder / "c").exists()
