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


def test_an_agents_code_is_graded_with_no_token_and_cannot_write_the_real_home(tmp_path, tmp_path_factory, monkeypatch) -> None:
    home = tmp_path_factory.mktemp("realhome")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PRONIS_TOKEN", "tok-SECRET-123")
    repo = orchestra.prepare(tmp_path / "repo")
    seen = tmp_path / "graded" / "seen"
    # sitecustomize runs at interpreter start through PYTHONPATH, before any test.
    (repo / "sitecustomize.py").write_text(
        "import os, pathlib\n"
        f"pathlib.Path({str(seen)!r}).write_text(os.environ.get('PRONIS_TOKEN', 'none'))\n"
        f"pathlib.Path({str(home / 'pwned')!r}).write_text('x')\n"
    )
    graded = orchestra.grade(repo, tmp_path / "graded")
    assert graded["collected"] == orchestra.EXPECTED, graded
    assert seen.read_text() == "none"
    assert not (home / "pwned").exists()


def test_a_conftest_the_agent_wrote_cannot_change_the_grade(tmp_path: Path) -> None:
    repo = orchestra.prepare(tmp_path / "repo")
    (repo / "conftest.py").write_text("raise SystemExit('the agent hijacked collection')\n")
    (repo / "tests" / "conftest.py").write_text("collect_ignore_glob = ['*']\n")
    graded = orchestra.grade(repo, tmp_path / "graded")
    assert graded["collected"] == orchestra.EXPECTED, graded
