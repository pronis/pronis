"""The declared list flags a change to a control, and stays quiet otherwise."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from security_surfaces import ROOT, declared, prefix_for, touched

SCRIPT = Path(__file__).resolve().with_name("security_surfaces.py")


def test_the_list_is_populated_and_its_named_surfaces_exist():
    # Assert the population before anything about its contents: a subset over an
    # empty list passes and proves nothing (CLAUDE.md).
    globs = declared()
    assert len(globs) > 10, globs
    # Every non-glob entry names a file that is actually here, or the list is
    # protecting a path that moved.
    concrete = [g for g in globs if "*" not in g and not g.startswith(".conductor")]
    assert concrete
    assert [g for g in concrete if not (ROOT / g).is_file()] == []


def test_a_diff_touching_a_declared_path_is_flagged():
    # The egress fence's keyword-only filter argument lives in scroll.py, and the
    # names come back repo-relative from a diff taken inside hai-context.
    hits = touched(
        ["src/hai_context/scroll.py", "README.md"],
        prefix_for(ROOT / "hai-context"),
    )
    assert hits == ["hai-context/src/hai_context/scroll.py"]


def test_a_diff_touching_nothing_declared_is_quiet():
    assert touched(["src/hai_context/refine.py", "tests/test_refine.py"],
                   prefix_for(ROOT / "hai-context")) == []


def test_a_glob_does_not_cross_a_directory_separator():
    # `machine/policy/*` must not swallow machine/contracts/ or a nested dir.
    assert touched(["machine/policy/hooks_policy.py"]) == ["machine/policy/hooks_policy.py"]
    assert touched(["machine/policy/nested/deep.py"], patterns=["machine/policy/*"]) == []


def test_the_standalone_invocation_conductor_would_call():
    # The seam the batch report uses: names on stdin, one line out, exit 1.
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "-C", str(ROOT / "hai-hands"), "-"],
        input="src/hai_hands/blocklist.py\ndocs/notes.md\n",
        capture_output=True, text=True,
    )
    assert r.returncode == 1, r
    assert r.stdout.strip() == (
        "security surfaces touched: hai-hands/src/hai_hands/blocklist.py"
    )

    quiet = subprocess.run(
        [sys.executable, str(SCRIPT), "-C", str(ROOT / "hai-hands"), "-"],
        input="docs/notes.md\n", capture_output=True, text=True,
    )
    assert quiet.returncode == 0, quiet
    assert quiet.stdout == ""
