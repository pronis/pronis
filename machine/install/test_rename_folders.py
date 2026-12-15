"""rename_folders.py on a box laid out with the old names, then with the new ones (chunk 8.1a, D.180)."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import rename_folders

SCRIPT = Path(rename_folders.__file__)


def key(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def checkout(path: Path) -> Path:
    (path / ".git").mkdir(parents=True)
    return path


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A box as install.sh left it before the rename: `hai-os` holding the engine and two sidecars,
    a venv with an absolute shebang, a unit linked by its absolute path, Claude Code's project
    memory and local config keyed by the old paths."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    root = checkout(home / "GitHub" / "hai-os")
    for name in ("EvolveJarvis", "hai-surface", "hai-memoryfield"):
        checkout(root / name)
    (root / "photos").mkdir()  # not a checkout: stays
    venv = root / "hai-surface" / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "hai-surface").write_text(f"#!{venv / 'python'}\n")
    units = home / ".config" / "systemd" / "user"
    units.mkdir(parents=True)
    (root / "machine").mkdir()
    (root / "machine" / "x.service").write_text("[Unit]\n")
    (units / "x.service").symlink_to(root / "machine" / "x.service")
    projects = home / ".claude" / "projects"
    for path in (root, root / "hai-surface"):
        (projects / key(path) / "memory").mkdir(parents=True)
    (home / ".claude.json").write_text(json.dumps({"projects": {
        str(root): {"mcpServers": {"hai-memory": {"command": "x"}}},
        str(root / "hai-surface"): {"mcpServers": {}},
    }, "other": 1}))
    return root


def test_a_box_with_the_old_names_gets_the_github_names_and_every_old_path_still_works(box):
    home = Path(os.environ["HOME"])
    old_shebang = (box / "hai-surface" / ".venv" / "bin" / "hai-surface").read_text()[2:].strip()
    lines = rename_folders.run(box)

    new = box.parent / "pronis"
    assert lines, "the first run renames"
    assert sorted(p.name for p in new.iterdir() if not p.is_symlink()) == [
        ".git", "engine", "machine", "memoryfield", "photos", "surface"]
    for old, real in (("EvolveJarvis", "engine"), ("hai-surface", "surface"), ("hai-memoryfield", "memoryfield")):
        assert os.readlink(new / old) == real
    assert os.readlink(box) == "pronis"
    # What names the old path keeps reaching the same files.
    assert Path(old_shebang).parent.resolve() == (new / "surface" / ".venv" / "bin").resolve()
    assert (home / ".config/systemd/user/x.service").read_text() == "[Unit]\n"
    # Claude Code keys a project by its real path, which is now the new one.
    projects = home / ".claude" / "projects"
    assert (projects / key(new) / "memory").is_dir()
    assert (projects / key(new / "surface") / "memory").is_dir()
    assert os.readlink(projects / key(new)) == key(box)
    config = json.loads((home / ".claude.json").read_text())
    assert config["projects"][str(new)] == config["projects"][str(box)]
    assert config["projects"][str(new / "surface")] == {"mcpServers": {}}
    assert config["other"] == 1


def test_a_second_run_changes_nothing(box):
    rename_folders.run(box)
    new = box.parent / "pronis"
    before = sorted((str(p), p.is_symlink()) for p in new.parent.rglob("*"))
    assert rename_folders.run(new) == []
    assert rename_folders.run(box) == []  # through the old name too
    assert sorted((str(p), p.is_symlink()) for p in new.parent.rglob("*")) == before


def test_a_fresh_clone_named_pronis_renames_only_its_sidecars(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = checkout(tmp_path / "pronis")
    checkout(root / "hai-context")
    rename_folders.run(root)
    assert (root / "context" / ".git").is_dir() and os.readlink(root / "hai-context") == "context"
    assert not (tmp_path / "hai-os").exists()


def test_a_root_under_another_name_keeps_it(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = checkout(tmp_path / "box")
    checkout(root / "hai-voice")
    rename_folders.run(root)
    assert root.is_dir() and not root.is_symlink() and (root / "voice").is_dir()


def test_a_name_taken_by_a_real_folder_on_both_sides_is_reported_and_left(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = checkout(tmp_path / "box")
    checkout(root / "hai-voice")
    (root / "voice").mkdir()
    (root / "voice" / "notes.md").write_text("someone's\n")
    lines = rename_folders.run(root)
    assert any("hai-voice" in line and "left" in line for line in lines)
    assert not (root / "hai-voice").is_symlink() and not (root / "voice" / ".git").exists()
    assert (root / "voice" / "notes.md").read_text() == "someone's\n"


def test_dry_run_changes_nothing(box):
    lines = rename_folders.run(box, dry_run=True)
    assert any("would rename" in line for line in lines)
    assert box.is_dir() and not box.is_symlink() and (box / "hai-surface").is_dir()
    assert not (box / "hai-surface").is_symlink()


def test_the_command_line_renames_the_root_it_is_given(box):
    done = subprocess.run([sys.executable, str(SCRIPT), str(box)], capture_output=True, text=True,
                          env={**os.environ}, check=True)
    assert "pronis" in done.stdout and (box.parent / "pronis" / "engine").is_dir()


def test_the_engine_notes_syncthing_brought_under_the_new_name_join_the_checkout(tmp_path, monkeypatch):
    """The other box renamed first: Syncthing (machine/sync/pronis.stignore) made `engine/` here with only
    its carried notes, and took them out of `EvolveJarvis/`. They go back into the checkout, which is renamed."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = checkout(tmp_path / "box")
    checkout(root / "EvolveJarvis")
    (root / "engine").mkdir()
    (root / "engine" / "PROGRESS.md").write_text("from the other box\n")
    rename_folders.run(root)
    assert "!/engine/PROGRESS.md" in rename_folders.STIGNORE.read_text()
    assert (root / "engine" / ".git").is_dir() and os.readlink(root / "EvolveJarvis") == "engine"
    assert (root / "engine" / "PROGRESS.md").read_text() == "from the other box\n"
