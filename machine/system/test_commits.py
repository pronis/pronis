"""`commits.recent()` and `commits.show()` against throwaway git repos laid out like the composition."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import commits

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin", "HOME": "/nonexistent"}


def git(cwd: Path, *args: str, date: str = "") -> str:
    env = {**ENV, **({"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date} if date else {})}
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True, env=env).stdout.strip()


def commit(repo: Path, path: str, subject: str, date: str = "") -> str:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(subject)
    git(repo, "add", path)
    git(repo, "commit", "-m", subject, date=date)
    return git(repo, "rev-parse", "--short=12", "HEAD")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A root checkout named `root` (as on a box) with two sidecars inside it."""
    top = tmp_path / "root"
    for repo in (top, top / "hai-surface", top / "EvolveJarvis"):
        repo.mkdir(parents=True, exist_ok=True)
        git(repo, "init", "-q", "-b", "main")
    return top


def test_lists_every_repo_newest_first_with_labelled_fields(root: Path) -> None:
    commit(root, "a.txt", "root change")
    commit(root / "hai-surface", "src/jarvis_live.py", "surface change")
    commit(root / "EvolveJarvis", "b.py", "engine change")
    text = commits.recent(root=root)
    rows = [line for line in text.splitlines() if line.startswith("- ")]
    assert len(rows) == 3
    assert {r.split("| repo ")[1].split(" |")[0] for r in rows} == {"hai-os", "hai-surface",
                                                                    "EvolveJarvis"}
    assert all("| commit " in r and "| files changed 1 |" in r and "subject: " in r for r in rows)


def test_order_is_by_date_across_repos(root: Path) -> None:
    commit(root, "a", "older", date="2026-11-10T10:00:00+00:00")
    commit(root / "hai-surface", "b", "newer", date="2026-11-11T10:00:00+00:00")
    text = commits.recent(days=90, root=root)
    assert text.index("newer") < text.index("older")


def test_repo_filter_and_unknown_repo(root: Path) -> None:
    commit(root, "a", "root change")
    commit(root / "hai-surface", "b", "surface change")
    only = commits.recent(repo="hai-surface", root=root)
    assert "surface change" in only and "root change" not in only
    wrong = commits.recent(repo="nope", root=root)
    assert wrong.startswith("No repository is named 'nope'") and "hai-surface" in wrong


def test_path_filter_finds_commits_touching_a_file(root: Path) -> None:
    commit(root / "hai-surface", "src/hai_surface/jarvis_live.py", "touches live")
    commit(root / "hai-surface", "docs/x.md", "touches docs")
    text = commits.recent(path="jarvis_live", root=root)
    assert "touches live" in text and "touches docs" not in text


def test_empty_result_is_stated_outright(root: Path) -> None:
    commit(root, "a", "ancient", date="2020-01-01T10:00:00+00:00")
    text = commits.recent(days=3, root=root)
    assert text.startswith("No commits in any of the 3 repositories in the last 3 days.")


def test_count_caps_the_list_and_says_more_may_exist(root: Path) -> None:
    for i in range(4):
        commit(root, f"f{i}", f"change {i}")
    text = commits.recent(count=2, root=root)
    assert sum(line.startswith("- ") for line in text.splitlines()) == 2
    assert "Older commits may exist" in text


def test_show_reads_one_commit_and_cuts_a_long_diff(root: Path, monkeypatch) -> None:
    monkeypatch.setattr(commits, "DIFF_MAX_CHARS", 50)
    sha = commit(root / "hai-surface", "src/x.py", "the fix\n\nwhy it broke")
    text = commits.show(sha[:7], root=root)
    assert "repo: hai-surface" in text and "the fix" in text and "why it broke" in text
    assert "src/x.py" in text and "(diff cut here:" in text


def test_show_rejects_a_non_sha_and_states_a_missing_one(root: Path) -> None:
    commit(root, "a", "x")
    assert "is not a commit id" in commits.show("HEAD; rm -rf /", root=root)
    assert "is not a commit id" in commits.show("--all", root=root)
    assert commits.show("deadbeef", root=root) == "No commit deadbeef in any repository."
