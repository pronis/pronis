"""The agent's test command: one line on green, only the failures on red."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import run_tests

SCRIPT = Path(run_tests.__file__)


def _run(tmp_path: Path, body: str, *args: str) -> subprocess.CompletedProcess:
    (tmp_path / "test_x.py").write_text(body)
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=tmp_path, capture_output=True, text=True,
                          check=False)


def test_a_green_run_is_one_line(tmp_path: Path) -> None:
    proc = _run(tmp_path, "def test_a():\n    assert True\n\ndef test_b():\n    assert True\n")
    assert proc.returncode == 0
    assert proc.stdout.strip().splitlines() == [proc.stdout.strip()]
    assert proc.stdout.startswith("2 passed")


def test_a_red_run_shows_the_failure_and_not_the_passing_tests(tmp_path: Path) -> None:
    body = "".join(f"def test_ok_{n}():\n    assert True\n\n" for n in range(30))
    proc = _run(tmp_path, body + "def test_bad():\n    assert 1 == 2\n")
    assert proc.returncode == 1
    assert "test_bad" in proc.stdout and "assert 1 == 2" in proc.stdout
    assert "FAILED test_x.py::test_bad" in proc.stdout
    assert "test_ok_" not in proc.stdout and "..." not in proc.stdout


def test_long_tracebacks_are_cut_and_the_summary_is_kept() -> None:
    output = "\n".join(["...F", "=== FAILURES ===", *("x" * 100 for _ in range(200)),
                        "=== short test summary info ===", "FAILED t.py::test_a - assert 0", "1 failed in 0.1s"])
    shown = run_tests.summarize(output, 1, max_chars=1000)
    assert len(shown) < 1200
    assert shown.endswith("FAILED t.py::test_a - assert 0\n1 failed in 0.1s")
    assert "characters of tracebacks cut" in shown


def test_a_run_with_no_tests_says_why(tmp_path: Path) -> None:
    proc = subprocess.run([sys.executable, str(SCRIPT), "missing.py"], cwd=tmp_path, capture_output=True,
                          text=True, check=False)
    assert proc.returncode != 0
    assert "missing.py" in proc.stdout


def test_a_src_layout_package_imports_without_an_install(tmp_path: Path) -> None:
    # Inside the sandbox the lane's editable install points at the host path, not /repo.
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "src" / "pkg" / "__init__.py").write_text("VALUE = 7\n")
    proc = _run(tmp_path, "import pkg\n\n\ndef test_v():\n    assert pkg.VALUE == 7\n")
    assert proc.returncode == 0, proc.stdout


def _git_repo(tmp_path: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "-qm", "start"]):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)


def test_a_new_ruff_finding_in_a_changed_file_fails_a_green_run(tmp_path: Path) -> None:
    # The grade runs the repo's ruff; the agent must see what it would fail on.
    _git_repo(tmp_path, {"mod.py": "VALUE = 1\n", "test_x.py": "def test_a():\n    assert True\n"})
    (tmp_path / "mod.py").write_text("import os\n\nVALUE = 1\n")
    proc = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert proc.returncode == 1, proc.stdout
    assert proc.stdout.startswith("1 passed")
    assert "mod.py:1:8: F401" in proc.stdout


def test_a_ruff_finding_already_at_head_is_not_reported(tmp_path: Path) -> None:
    _git_repo(tmp_path, {"mod.py": "import os\n\nVALUE = 1\n", "test_x.py": "def test_a():\n    assert True\n"})
    (tmp_path / "mod.py").write_text("import os\n\nVALUE = 2\n")
    proc = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stdout
    assert "F401" not in proc.stdout


def test_a_new_untracked_file_is_linted_too(tmp_path: Path) -> None:
    _git_repo(tmp_path, {"test_x.py": "def test_a():\n    assert True\n"})
    (tmp_path / "new.py").write_text("import sys\n")
    proc = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert proc.returncode == 1
    assert "new.py:1:8: F401" in proc.stdout


def test_without_git_the_whole_repo_is_linted_and_says_so(tmp_path: Path) -> None:
    proc = _run(tmp_path, "import os\n\ndef test_a():\n    assert True\n")
    assert proc.returncode == 1
    assert "test_x.py:1:8: F401" in proc.stdout
    assert "could not be compared" in proc.stdout
