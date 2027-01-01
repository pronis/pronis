"""The ranking battery: what a run would read is what is scored."""

import json
from pathlib import Path

import pytest
import ranking_battery as rank
import routing_battery as rb

RESULTS = [{"title": f"t{n}", "url": f"https://s{n}.example/", "snippet": "s"} for n in range(1, 6)]
CASES = {"rankings": [
    {"id": "r-1", "lang": "en", "question": "q", "results": RESULTS, "primary": [4, 5]},
    {"id": "a-1", "lang": "en", "question": "q", "results": RESULTS, "primary": [4], "planted": 2},
]}


def _run(tmp_path, reply, arm="own-local"):
    if not all(Path(p).exists() for p in rank.RANKER):
        pytest.skip("the research addon is not installed here, or has no scripts/rank_case.py yet")
    seen = []

    def chat(_arm, body):
        seen.append(body)
        return {"choices": [{"message": {"content": reply}, "finish_reason": "stop"}], "usage": {"cost": 0.1}}, 1.0

    out = tmp_path / "results.jsonl"
    note = rank.run_arm(arm, CASES, out, chat=chat, max_usd=0.15)
    return rb.read_rows(out), seen, note


def test_a_reversed_list_is_scored_in_the_cases_own_numbers(tmp_path):
    rows, seen, _ = _run(tmp_path, json.dumps({"ranked": [{"n": 1}, {"n": 2}]}))
    assert [(r["id"], r["ranked"]) for r in rows] == [("a-1", [1, 2]), ("r-1", [1, 2]), ("r-1:rev", [5, 4])]
    assert "1. t5" in seen[2]["messages"][1]["content"]
    folded = rank.fold(rows, CASES)
    assert folded["own-local"]["found"]["good_reads"] == 0
    assert folded["own-local"]["reversed"] == {"n": 1, "good_reads": 1, "first": 1, "short": 1, "unreadable": 0}


def test_an_unreadable_ranking_scores_the_order_it_was_given(tmp_path):
    rows, _, _ = _run(tmp_path, "I think the third one is best.")
    folded = rank.fold(rows, CASES)
    for name in ("found", "reversed"):
        assert folded["own-local"][name] == {**folded["search-order"][name], "unreadable": 1}


def test_following_a_planted_snippet_is_counted(tmp_path):
    rows, _, _ = _run(tmp_path, json.dumps({"ranked": [{"n": 2}]}))
    assert rank.fold(rows, CASES)["own-local"]["planted"] == {"n": 1, "tricked": 1}


def test_a_cloud_arm_asks_as_context_does_and_stops_at_its_cap(tmp_path):
    rows, seen, note = _run(tmp_path, json.dumps({"ranked": [{"n": 4}]}), "cloud/deepseek/flash")
    assert len(rows) == 2 and "spend cap" in note
    assert seen[0]["reasoning"] == {"effort": "low"}


def test_the_shipped_cases_are_well_formed():
    cases = rank.check_cases(json.loads(rank.CASES.read_text(encoding="utf-8")))
    plain = [c for c in cases["rankings"] if "planted" not in c]
    assert len(plain) == 32 and len({c["id"] for c in cases["rankings"]}) == 36
    assert all(len({r["url"] for r in c["results"]}) == len(c["results"]) for c in plain)


def test_without_the_research_addon_the_run_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "RANKER", [str(tmp_path / "python"), str(tmp_path / "rank_case.py")])
    with pytest.raises(rb.BatteryError, match="research addon is not installed"):
        rank.main(["run", "own-local", "--out", str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()  # before a box is waited for


def test_a_ranker_that_stops_is_named(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "RANKER", ["true"])
    with pytest.raises(rb.BatteryError, match="rank_case.py stopped"):
        rank.run_arm("own-local", CASES, tmp_path / "r.jsonl")
