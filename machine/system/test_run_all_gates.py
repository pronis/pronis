"""The all-gates runner: does it tell a green repo from a red one, and does its
repo list still come from the map rather than a copy that can rot.

Every gate here is a two-line shell script in a tmp dir. Running the real gates
would take minutes and would test those suites, not this runner.
"""

from __future__ import annotations

import stat

import pytest
import run_all_gates as rag
import system_map as sm


def make_repo(root, name: str, body: str | None, *, executable: bool = True):
    """A fake repo with an optional `.conductor-check`."""
    repo = root / name
    repo.mkdir()
    if body is None:
        return repo
    gate = repo / ".conductor-check"
    gate.write_text(body)
    if executable:
        gate.chmod(gate.stat().st_mode | stat.S_IXUSR)
    return repo


def test_a_passing_gate_is_ok_and_its_last_line_is_the_verdict(tmp_path):
    make_repo(tmp_path, "green", "#!/bin/sh\necho noise\necho 'OK: pytest machine'\n")
    status, _, verdict = rag.run_gate("green", 60, github=tmp_path)
    assert status == rag.OK
    assert verdict == "OK: pytest machine"


def test_a_failing_gate_is_reported_failed_with_its_own_message(tmp_path):
    make_repo(tmp_path, "red", "#!/bin/sh\necho 'FAIL: 3 tests failed'\nexit 1\n")
    status, _, verdict = rag.run_gate("red", 60, github=tmp_path)
    assert status == rag.FAILED
    assert verdict == "FAIL: 3 tests failed"


def test_a_crashed_gate_still_yields_a_verdict_from_stderr(tmp_path):
    make_repo(tmp_path, "crashed", "#!/bin/sh\necho 'boom' >&2\nexit 2\n")
    status, _, verdict = rag.run_gate("crashed", 60, github=tmp_path)
    assert status == rag.FAILED
    assert verdict == "boom"


def test_a_repo_that_is_not_checked_out_is_absent_not_failed(tmp_path):
    status, _, verdict = rag.run_gate("never-cloned", 60, github=tmp_path)
    assert status == rag.ABSENT
    assert "not checked out" in verdict


def test_a_repo_without_a_gate_is_absent(tmp_path):
    make_repo(tmp_path, "ungated", None)
    status, _, _ = rag.run_gate("ungated", 60, github=tmp_path)
    assert status == rag.ABSENT


def test_a_gate_that_is_present_but_not_executable_fails_rather_than_skipping(tmp_path):
    # conductor would fail the task on this, so silently skipping the repo would
    # report a green composition while one repo was never checked at all.
    make_repo(tmp_path, "blocked", "#!/bin/sh\nexit 0\n", executable=False)
    status, _, verdict = rag.run_gate("blocked", 60, github=tmp_path)
    assert status == rag.FAILED
    assert "not executable" in verdict


def test_a_hanging_gate_times_out_instead_of_hanging_the_run(tmp_path):
    make_repo(tmp_path, "hangs", "#!/bin/sh\nsleep 30\n")
    status, _, verdict = rag.run_gate("hangs", 1, github=tmp_path)
    assert status == rag.TIMEOUT
    assert "within 1s" in verdict


def test_the_display_is_stripped_the_way_every_conductor_check_strips_it(tmp_path, monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    make_repo(tmp_path, "looks", "#!/bin/sh\necho \"display=[${DISPLAY-}][${WAYLAND_DISPLAY-}]\"\n")
    _, _, verdict = rag.run_gate("looks", 60, github=tmp_path)
    assert verdict == "display=[][]"


def test_the_repo_list_is_derived_from_the_map_not_a_second_copy():
    # The point of deriving it: a component added to SYSTEM.md is picked up with no
    # edit here. Asserting against the map rather than a literal list is what keeps
    # that true — a hardcoded expectation would pass while the runner went stale.
    from_map = []
    for component in sm.components():
        if component.root not in from_map:
            from_map.append(component.root)
    addons = [row["dir"] for row in rag.load_catalogue().values() if row["dir"] not in from_map
              and f"hai-{row['dir']}" not in from_map]
    assert rag.gate_repos() == from_map + addons
    assert from_map, "SYSTEM.md named no components at all"


def test_every_catalogue_addon_repo_is_gated():
    # An addon is not in SYSTEM.md's map, so the map alone left prospects and money ungated.
    dirs = {row["dir"] for row in rag.load_catalogue().values()}
    assert {"prospects", "money", "texting"} <= dirs
    gated = set(rag.gate_repos())
    assert all(d in gated or f"hai-{d}" in gated for d in dirs)


@pytest.mark.parametrize(
    "text, expected",
    [("a\nb\n\n", "b"), ("   \n  last  \n", "last"), ("", ""), ("\n\n", "")],
)
def test_the_verdict_is_the_last_non_empty_line(text, expected):
    assert rag.last_line(text) == expected
