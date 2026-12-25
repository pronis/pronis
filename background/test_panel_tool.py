"""`panel_new`: Talk starts a box-local panel, the lane writes it, code's check decides what lands."""

from __future__ import annotations

import functools
import subprocess
from pathlib import Path

import pytest

from background import coder, panel_tool, plugin  # noqa: E402


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PRONIS_REPOS", str(tmp_path / "repos"))
    monkeypatch.setenv("PRONIS_ADDONS_LOCAL_CATALOGUE", str(tmp_path / "home/.config/pronis/catalogue.local.toml"))
    monkeypatch.delenv("PRONIS_ADDONS_CATALOGUE", raising=False)
    (tmp_path / "repos").mkdir()
    return tmp_path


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


def test_the_lane_is_handed_the_cockpit_panel_skill_and_the_check_command(box, monkeypatch):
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
    assert "free GB on /" in seen["plan"][0] and "panelcheck.py ." in seen["plan"][0]
    assert seen["folder"] == box / "repos/disk"
