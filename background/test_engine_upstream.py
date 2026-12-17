"""engine-upstream against real git repositories: an "OpenJarvis" and a fork of it."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import engine_upstream as eu


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def commit(repo: Path, name: str, text: str, subject: str) -> None:
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", subject)


@pytest.fixture
def repos(tmp_path):
    up, fork = tmp_path / "up", tmp_path / "fork"
    subprocess.run(["git", "init", "-q", "-b", "main", str(up)], check=True)
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid")):
        git(up, "config", key, value)
    commit(up, "a.py", "base\n", "base")
    subprocess.run(["git", "clone", "-q", str(up), str(fork)], check=True)
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid")):
        git(fork, "config", key, value)
    return up, fork


class Said(list):
    def __call__(self, key, title, body, **_):
        self.append((key, title, body))
        return True


def test_a_fork_level_with_upstream_says_nothing_and_daily_traffic_commits_do_not_count(repos):
    up, fork = repos
    said = Said()
    assert eu.run(fork, f"{up}#main", said) == (0, "The engine has everything OpenJarvis has.")
    commit(up, "traffic", "1", "chore: update clone traffic data [skip ci]")
    assert eu.run(fork, f"{up}#main", said)[0] == 0 and said == []


def test_the_notice_counts_names_security_fixes_and_conflicts_and_merges_nothing(repos):
    up, fork = repos
    commit(fork, "a.py", "ours\n", "ours")
    commit(fork, "uv.lock", "ours\n", "lock")
    commit(up, "a.py", "theirs\n", "fix(tools): reject skill names that escape the skills directory (#1)")
    commit(up, "uv.lock", "theirs\n", "fix(gmail): keep HTML text (#2)")
    git(up, "tag", "v9.9.9")
    before = git(fork, "for-each-ref", "refs/heads", "refs/remotes", "refs/tags"), git(fork, "rev-parse", "HEAD")
    said = Said()
    assert eu.run(fork, f"{up}#main", said)[0] == 0
    (_, title, body), = said
    assert title == "OpenJarvis has 2 changes the engine lacks"
    assert "1 read like security fixes:\n- fix(tools): reject skill names" in body and "gmail" not in body
    assert "conflict in 1 file:\n- a.py" in body and "uv.lock" not in body
    assert (git(fork, "for-each-ref", "refs/heads", "refs/remotes", "refs/tags"), git(fork, "rev-parse", "HEAD")) == before
    assert git(fork, "status", "--porcelain") == "" and (fork / "a.py").read_text() == "ours\n"


def test_the_key_changes_only_with_a_change_worth_telling(repos):
    up, fork = repos
    commit(up, "b.py", "1", "fix: b")
    said = Said()
    eu.run(fork, f"{up}#main", said)
    commit(up, "traffic", "1", "chore: update clone traffic data [skip ci]")
    eu.run(fork, f"{up}#main", said)
    commit(up, "b.py", "2", "fix: b again")
    eu.run(fork, f"{up}#main", said)
    assert said[0][0] == said[1][0] != said[2][0]


def test_an_older_fix_that_arrives_by_a_merge_is_told(repos):
    up, fork = repos
    git(up, "switch", "-q", "-c", "side")
    (up / "s.py").write_text("1")
    git(up, "add", "s.py")
    git(up, "-c", "user.name=t", "commit", "-q", "-m", "fix(security): older", "--date=2020-01-01T00:00:00Z")
    git(up, "switch", "-q", "main")
    commit(up, "b.py", "1", "fix: b")
    said = Said()
    eu.run(fork, f"{up}#main", said)
    git(up, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    eu.run(fork, f"{up}#main", said)
    assert said[0][0] != said[1][0] and "older" in said[1][2]


def test_a_fix_the_fork_already_picked_does_not_count(repos):
    up, fork = repos
    commit(fork, "ours", "1", "ours")
    commit(up, "b.py", "1", "fix: b")
    git(fork, "fetch", "-q", str(up), "main")
    git(fork, "cherry-pick", "FETCH_HEAD")
    said = Said()
    assert eu.run(fork, f"{up}#main", said)[1].startswith("The engine has everything") and said == []


def test_a_title_with_an_odd_line_break_is_one_title(repos):
    up, fork = repos
    commit(up, "b.py", "1", "fix: one\u2028two\x0bthree")
    said = Said()
    assert eu.run(fork, f"{up}#main", said)[0] == 0 and said[0][1] == "OpenJarvis has 1 change the engine lacks"


def test_a_clean_merge_is_said_to_be_clean_and_a_long_list_is_cut(repos):
    up, fork = repos
    for n in range(eu.SHOWN + 2):
        commit(up, f"f{n}", "x", f"fix(security): {n}")
    said = Said()
    eu.run(fork, f"{up}#main", said)
    assert "no conflict outside lock files" in said[0][2] and "- and 2 more" in said[0][2]


def test_an_unreachable_upstream_is_a_failure_never_nothing_new(repos, tmp_path):
    said = Said()
    code, text = eu.run(repos[1], f"{tmp_path / 'gone'}#main", said)
    assert code == 1 and "fetch failed" in text and said == []


@pytest.mark.parametrize("subject", [  # titles OpenJarvis used between 2026-11-26 and 2026-12-13
    "fix(deps): patch the curve25519-dalek advisory (#1395)",
    "fix(security): mark MCPToolAdapter and A2AAgentTool as non-local (#1410)",
    "fix(cli): require confirmation for permission-gated tools in jarvis ask (#1415)",
    "feat(skills): scan inbound SKILL.md for prompt injection in SkillImporter (#1295)",
])
def test_real_security_titles_are_picked_out(subject):
    assert eu.SECURITY.search(subject)
    assert not eu.SECURITY.search("fix(memory): preserve JSONL facts across Unicode line breaks and malformed rows (#1495)")
