"""The repository run: filter, critic fallback, the network cut, the verdict, the proposal."""

from __future__ import annotations

import json
import subprocess
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "machine" / "bench"))
import scout  # noqa: E402
from sandbox import bwrap_argv  # noqa: E402

NOW = datetime(2026, 10, 12, tzinfo=timezone.utc)


def repo(name, **over):
    row = {
        "full_name": f"o/{name}", "name": name, "description": "d", "stargazers_count": 500,
        "license": {"spdx_id": "MIT"}, "pushed_at": "2026-09-01T00:00:00Z", "language": "Python",
        "topics": [], "archived": False, "fork": False, "html_url": f"https://github.com/o/{name}",
        "clone_url": f"https://github.com/o/{name}.git",
    }
    row.update(over)
    return row


def test_filter_drops_archived_forked_unlicensed_stale_and_small():
    rows = [
        repo("good"), repo("arch", archived=True), repo("fork", fork=True),
        repo("nolic", license=None), repo("old", pushed_at="2024-01-01T00:00:00Z"),
        repo("tiny", stargazers_count=3),
    ]
    assert [r["full_name"] for r in scout.keep(rows, NOW, min_stars=20, max_age_days=548)] == ["o/good"]


def test_critic_failure_falls_back_to_stars(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(scout, "ask_critic", boom)
    ranked, error = scout.rank([repo("a", stargazers_count=30), repo("b", stargazers_count=90)], "x", "r1")
    assert [r["full_name"] for r in ranked] == ["o/b", "o/a"]
    assert "down" in error


def test_critic_answer_is_limited_to_the_candidates(monkeypatch):
    answer = json.dumps({"ranked": [{"full_name": "o/ghost", "why": "?", "ecosystem": "go"},
                                    {"full_name": "o/a", "why": "fits", "ecosystem": "python"}]})
    monkeypatch.setattr(scout, "ask_critic", lambda *a, **k: answer)
    ranked, error = scout.rank([repo("a"), repo("b")], "x", "r1")
    assert error is None and [(r["full_name"], r["why"]) for r in ranked] == [("o/a", "fits")]


def test_the_critic_sees_a_bounded_listing_whatever_a_repository_says_about_itself(monkeypatch):
    seen = []
    monkeypatch.setattr(scout, "ask_critic", lambda prompt, run_id: seen.append(prompt) or '{"ranked": []}')
    scout.rank([repo("huge", description="\u53cd" * 400_000, topics=[f"t{i}" for i in range(500)])], "x", "r1")
    assert len(seen[0]) < 2_000
    assert "\\u53cd" not in seen[0], "CJK text is sent as itself, not six bytes a character"


def test_search_terms_splits_facets_caps_three_and_strips_hard_filters(monkeypatch):
    monkeypatch.setattr(scout, "ask_critic",
                        lambda prompt, run_id: "penetration testing topic:recon\nosint reconnaissance\nextra\nfourth")
    qs = scout.search_terms("a penetration testing and osint tool", "r1")
    # One query per line; topic:/archived: stripped; at most MAX_QUERIES, so "fourth" is dropped.
    assert qs == [
        "penetration testing archived:false fork:false",
        "osint reconnaissance archived:false fork:false",
        "extra archived:false fork:false",
    ]


def test_search_terms_falls_back_to_the_literal_query(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(scout, "ask_critic", boom)
    assert scout.search_terms("convert HTML to Markdown in Python", "r1") == \
        ["convert html markdown python archived:false fork:false"]
    monkeypatch.setattr(scout, "ask_critic", lambda *a, **k: "   \n ")
    assert scout.search_terms("convert HTML to Markdown in Python", "r1") == \
        ["convert html markdown python archived:false fork:false"]


@pytest.fixture
def world(monkeypatch, tmp_path):
    """No network, no clone, no bwrap: a recorded fake of each, and the real argv builder."""
    calls = []
    state = types.SimpleNamespace(calls=calls, passes=True)
    monkeypatch.setenv("PRONIS_PROPOSALS_DIR", str(tmp_path / "proposals"))
    monkeypatch.setattr(scout, "github_search", lambda q, token: [repo("a"), repo("b")])
    monkeypatch.setattr(scout, "ask_critic", lambda *a, **k: json.dumps(
        {"ranked": [{"full_name": "o/a", "why": "fits", "ecosystem": "python"}]}))

    def clone(url, dest):
        (dest).mkdir(parents=True)
        (dest / "pyproject.toml").write_text("")
    monkeypatch.setattr(scout, "clone", clone)

    def fake_run(cmd, repo_copy, egress_allowlist=(), **kw):
        # The real argv builder runs, so a refused mount fails the test too.
        calls.append(bwrap_argv(cmd, repo_copy, egress_allowlist, env=kw.get("env"), ro_binds=kw.get("ro_binds", ())))
        code = 0 if state.passes else 1
        return subprocess.CompletedProcess(cmd, code, "out", "")
    monkeypatch.setattr(scout, "bwrap_run", fake_run)
    return state


def run(tmp_path, **kw):
    return scout.scout("html to markdown", run_dir=tmp_path / "run", max_repos=1, **kw)


def test_install_has_network_and_test_has_none(world, tmp_path):
    result = run(tmp_path, propose=False)
    install, test = world.calls
    assert "--unshare-net" not in install and "--unshare-net" in test
    assert result["candidates"][0]["install"]["ok"] and result["candidates"][0]["test"]["ok"]


def test_failing_tests_end_in_none_and_build(world, tmp_path):
    world.passes = False
    result = run(tmp_path, propose=True)
    assert (result["verdict"], result["next"]) == ("none", "build")
    assert not (tmp_path / "proposals").exists()


def test_adopt_proposes_one_pending_code_page(world, tmp_path):
    result = run(tmp_path, propose=True)
    assert result["verdict"] == "adopt" and result["adopted"] == "o/a"
    files = list((tmp_path / "proposals").glob("*.json"))
    assert len(files) == 1
    record = json.loads(files[0].read_text())
    assert record["state"] == "pending" and record["kind"] == "repo"
    page = record["change"]["page"]
    assert page["category"] == "code/github-repo" and "https://github.com/o/a" in page["content"]
    assert set(page) <= {"title", "content", "category", "provenance", "source"}
    assert json.loads((tmp_path / "run" / "result.json").read_text())["verdict"] == "adopt"


def test_unknown_ecosystem_runs_nothing(world, tmp_path, monkeypatch):
    monkeypatch.setattr(scout, "clone", lambda url, dest: dest.mkdir(parents=True))
    result = run(tmp_path, propose=False)
    assert world.calls == [] and result["verdict"] == "none"
    assert result["candidates"][0]["note"] == "no test runner"
