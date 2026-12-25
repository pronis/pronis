"""`new.py`: a box-local panel addon, from one command to an enabled panel the cockpit lists."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import addons  # noqa: E402
import new  # noqa: E402


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PRONIS_REPOS", str(tmp_path / "repos"))
    monkeypatch.setenv("PRONIS_ADDONS_LOCAL_CATALOGUE", str(tmp_path / "home/.config/pronis/catalogue.local.toml"))
    monkeypatch.delenv("PRONIS_ADDONS_CATALOGUE", raising=False)
    (tmp_path / "repos").mkdir()
    return tmp_path


def test_a_new_panel_addon_is_a_committed_repo_with_a_local_row_and_enables(box):
    local = Path(addons.local_catalogue_path())
    local.parent.mkdir(parents=True)
    local.write_text('# mine\n[addons.other]\nrepo = "other"\ncommit = ""\ndir = "other"\ndefault = false\n')
    out = new.new("disk-space", "Disk space", "System")
    folder = Path(out["folder"])
    assert out["files"] == ["addon.toml", "disk_space.py"]
    assert subprocess.run(["git", "-C", str(folder), "status", "--porcelain"], capture_output=True,
                          text=True, check=True).stdout == ""
    cat = addons.load_catalogue()
    assert cat["disk-space"]["commit"] == "" and "other" in cat and local.read_text().startswith("# mine\n")
    state = addons.state_path()
    addons.enable("disk-space", cat, addons.repos_root(), state, [])
    panels = addons.contributions(cat, addons.repos_root(), state)["panels"]
    assert [(p["addon"], p["id"], p["js"], p["title"]) for p in panels] == [
        ("disk-space", "disk-space", None, "Disk space")]
    assert (folder / "disk_space.py").read_text().count('@panel("disk-space")') == 1


@pytest.mark.parametrize("aid,why", [("Disk", "lowercase"), ("backup", "already has"), ("taken", "already exists")])
def test_a_refused_id_writes_nothing(box, aid, why):
    (box / "repos/taken").mkdir()
    with pytest.raises(addons.Refused, match=why):
        new.new(aid, "T", "System")
    assert not Path(addons.local_catalogue_path()).exists()
    assert sorted(p.name for p in (box / "repos").iterdir()) == ["taken"]
