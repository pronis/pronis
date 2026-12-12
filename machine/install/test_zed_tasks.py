"""Zed's cockpit tasks land in tasks.json beside the owner's own, once, and never over a file
this cannot read."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zed_tasks  # noqa: E402


@pytest.fixture
def zed(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "zed").mkdir()
    return tmp_path / "zed" / "tasks.json"


def labels(path: Path) -> list[str]:
    return [t["label"] for t in json.loads(path.read_text())]


def test_a_fresh_file_gets_the_three_tasks(zed):
    zed_tasks.main()
    assert labels(zed) == [t["label"] for t in zed_tasks.TASKS] and len(zed_tasks.TASKS) == 3
    for task in zed_tasks.TASKS:
        assert task["args"][:2] == ["-m", "surface.terminals.project_tab"]
        assert task["args"][-1] == "$ZED_WORKTREE_ROOT"


def test_the_owners_tasks_stay_and_a_rerun_changes_nothing(zed):
    zed.write_text('// Static tasks configuration.\n[\n  {"label": "make", "command": "make"},\n'
                   f'  {{"label": "{zed_tasks.PREFIX}an old one", "command": "x"}},\n'
                   '  {"label": "HAI: an earlier run", "command": "x"}\n]\n')
    zed_tasks.main()
    first = zed.read_text()
    zed_tasks.main()
    assert zed.read_text() == first
    assert labels(zed) == ["make"] + [t["label"] for t in zed_tasks.TASKS]


def test_a_file_it_cannot_read_is_left_alone(zed, capsys):
    zed.write_text('[{"label": "make", "command": "make",},]\n')
    zed_tasks.main()
    assert zed.read_text() == '[{"label": "make", "command": "make",},]\n'
    assert "left as it is" in capsys.readouterr().out


def test_no_zed_no_file(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    zed_tasks.main()
    assert not (tmp_path / "zed").exists()
