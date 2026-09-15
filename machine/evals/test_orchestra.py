"""The coding-lane benchmark's grader, proven before any arm's score is believed."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import orchestra  # noqa: E402


def test_the_grader_fails_the_untouched_fixture_and_passes_the_reference(tmp_path: Path) -> None:
    report = orchestra.selfcheck(tmp_path)
    # Population first: a grader that collected nothing would "fail nothing" too.
    assert report["untouched"]["collected"] == orchestra.EXPECTED
    assert report["untouched"]["failed"] > 0
    assert report["reference"]["passed"] == orchestra.EXPECTED
    assert report["ok"]


def test_the_hidden_suite_is_not_in_the_tree_an_agent_works_on(tmp_path: Path) -> None:
    repo = orchestra.prepare(tmp_path / "repo")
    assert not list(repo.rglob(orchestra.HIDDEN.name))
    assert not list(repo.rglob("ledger_solution"))
