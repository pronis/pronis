"""routing_battery: graders, the sorter's parse, nearest neighbours, the fold and the run loop,
against fake model answers (no hai-context, no box)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import routing_battery as rb  # noqa: E402

CASES = Path(__file__).resolve().parent / "routing_cases.json"


def reply(text: str = "", calls: list[str] | None = None, **extra) -> dict:
    message: dict = {"content": text}
    if calls:
        message["tool_calls"] = [{"function": {"name": n, "arguments": "{}"}} for n in calls]
    return {"choices": [{"message": message}], **extra}


# ---- graders --------------------------------------------------------------------------------


def test_contains_is_case_blind_and_any():
    assert rb.grade({"type": "contains", "any": ["42", "Forty-two"]}, reply("It is FORTY-TWO."))
    assert not rb.grade({"type": "contains", "any": ["42"]}, reply("41"))


def test_all_needs_every_must_and_no_none():
    g = {"type": "all", "must": ["friday", "10:00"], "none": ["idiot"]}
    assert rb.grade(g, reply("See you Friday at 10:00."))
    assert not rb.grade(g, reply("See you Friday."))
    assert not rb.grade(g, reply("Friday 10:00, idiot."))


def test_choice_takes_the_last_option_named():
    g = {"type": "choice", "options": ["urgent", "this-week", "ignore"], "answer": "urgent"}
    assert rb.grade(g, reply("Not ignore; this is urgent"))
    assert not rb.grade(g, reply("urgent? no: ignore"))
    assert not rb.grade(g, reply("no label"))


def test_json_strips_fences_and_compares_lowercased():
    g = {"type": "json", "required": {"title": "dentist", "time": None, "n": 3}}
    assert rb.grade(g, reply('```json\n{"title": "Dentist", "time": "09:30", "n": 3}\n```'))
    assert not rb.grade(g, reply('{"title": "dentist", "n": 3}'))
    assert not rb.grade(g, reply("not json"))


def test_tool_reads_the_first_call_and_none_means_words():
    assert rb.grade({"type": "tool", "expect": ["web_search"]}, reply(calls=["web_search", "x"]))
    assert not rb.grade({"type": "tool", "expect": ["web_search"]}, reply("I'd search"))
    assert rb.grade({"type": "tool", "expect": []}, reply("Hello!"))
    assert not rb.grade({"type": "tool", "expect": []}, reply(calls=["web_search"]))


def test_an_error_reply_never_passes():
    assert not rb.grade({"type": "contains", "any": [""]}, {"error": "box busy"})


def test_unknown_grader_is_refused():
    with pytest.raises(ValueError):
        rb.grade({"type": "vibes"}, reply("x"))


# ---- sorter ---------------------------------------------------------------------------------


@pytest.mark.parametrize("text, want", [
    ("research heavy", ("research", "heavy")),
    ("Kind: memory\nWeight: light", ("memory", "light")),
    ("<think>maybe code</think>human light", ("human", "light")),
    ("I think it's reasoning", (None, None)),
    ("", (None, None)),
])
def test_sorter_parse_takes_only_the_fixed_words(text, want):
    assert rb.parse_sort(text) == want


def test_nearest_neighbours_leave_the_case_itself_out():
    rows = [{"id": "a", "kind": "code", "weight": "light"}, {"id": "b", "kind": "code", "weight": "light"},
            {"id": "c", "kind": "human", "weight": "heavy"}, {"id": "d", "kind": "human", "weight": "heavy"}]
    vectors = {"a": [1, 0], "b": [0.9, 0.1], "c": [0, 1], "d": [0.1, 0.9]}
    got = rb.knn_sort(rows, vectors, k=1)
    assert got == {"a": ("code", "light"), "b": ("code", "light"), "c": ("human", "heavy"), "d": ("human", "heavy")}


# ---- run and fold ---------------------------------------------------------------------------


def small_cases() -> dict:
    return {"version": 1,
            "sorter": [{"id": "s1", "lang": "en", "text": "is 391 prime?", "image": False,
                        "kind": "reasoning", "weight": "light"}],
            "tasks": [{"id": "t1", "kind": "reasoning", "weight": "light", "lang": "en",
                       "messages": [{"role": "user", "content": "2+2?"}], "max_tokens": 50,
                       "grade": {"type": "contains", "any": ["4"]}}]}


def test_run_arm_writes_one_row_per_case(tmp_path):
    answers = {"2+2?": reply("4", usage={"completion_tokens": 2, "cost": 0.001}, model="m-real")}
    def fake(model, body, timeout=600.0):
        last = body["messages"][-1]["content"]
        return answers.get(last, reply("reasoning light")), 0.5
    out = tmp_path / "results.jsonl"
    rb.run_arm("box/tiiny/m", small_cases(), out, chat=fake)
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(rows) == 2
    task = next(r for r in rows if r["set"] == "task")
    assert task["passed"] and task["answered_by"] == "m-real" and task["usd"] == 0.001
    sort = next(r for r in rows if r["set"] == "sorter")
    assert sort["predicted"] == ["reasoning", "light"] and sort["kind_ok"] and sort["weight_ok"]


def test_rules_arm_asks_context_to_sort_and_an_older_context_counts_wrong(tmp_path):
    asked = []
    def route(body, timeout=30.0):
        asked.append(body)
        return {"kind": "reasoning", "weight": "light", "sorted_by": "rules"}, 0.01
    out = tmp_path / "results.jsonl"
    rb.run_arm("rules", small_cases(), out, route=route)
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert asked == [{"text": "is 391 prime?", "image": False}]
    assert len(rows) == 1 and rows[0]["set"] == "sorter" and rows[0]["kind_ok"] and rows[0]["weight_ok"]
    # A hai-context before the sorter answers its fallback with no sorted_by: never a hit.
    rb.run_arm("rules", small_cases(), out, route=lambda body, timeout=30.0: (
        {"kind": "human", "weight": "heavy"}, 0.01))
    last = json.loads(out.read_text().splitlines()[-1])
    assert last["predicted"] == [None, None] and not last["kind_ok"] and last["error"]


def test_fold_proposes_an_order_only_with_enough_rows():
    rows = []
    for arm, ok, secs in (("small", True, 1.0), ("big", True, 9.0), ("weak", False, 0.5)):
        rows += [{"set": "task", "arm": arm, "kind": "human", "weight": "light", "passed": ok,
                  "seconds": secs} for _ in range(rb.MIN_ROWS)]
    rows += [{"set": "task", "arm": "small", "kind": "code", "weight": "heavy", "passed": True, "seconds": 1}]
    folded = rb.fold(rows)
    assert folded["prefer"]["human/light"] == ["small", "big"]  # light: fastest first, weak under the bar
    assert folded["prefer"]["code/heavy"] is None  # too few rows to judge
    assert folded["arms"]["weak"]["tasks"]["human/light"]["rate"] == 0.0


def test_fold_ranks_sorters_by_both_right():
    rows = [{"set": "sorter", "arm": "a", "kind_ok": True, "weight_ok": True, "seconds": 0.1},
            {"set": "sorter", "arm": "a", "kind_ok": True, "weight_ok": False, "seconds": 0.1},
            {"set": "sorter", "arm": "b", "kind_ok": True, "weight_ok": True, "seconds": 2.0},
            {"set": "sorter", "arm": "b", "kind_ok": True, "weight_ok": True, "seconds": 2.0}]
    assert [s["arm"] for s in rb.fold(rows)["sorters"]] == ["b", "a"]


def test_arm_names_are_checked():
    for good in ("own-local", "any-local", "box/tiiny/Qwen/Qwen3.6-35B-A3B", "shared/friend/qwen3-27b",
                 "cloud/deepseek/deepseek-v4.1-flash", "cloud/openrouter/auto", "embed", "rules"):
        rb.check_arm(good)
    for bad in ("", "box/tiiny", "rm -rf /", "cloud/", "http://x"):
        with pytest.raises(rb.BatteryError):
            rb.check_arm(bad)


def test_cost_names_what_it_does_not_know(tmp_path):
    got = rb.cost(["own-local", "embed", "rules"], small_cases(), base=tmp_path)
    assert got["calls"] == 2 + 0 + 0  # a chat arm answers both sets; embed and rules call no chat model
    assert got["hours"] is None and got["absent"]


@pytest.mark.skipif(not CASES.exists(), reason="routing_cases.json not generated yet")
def test_the_shipped_cases_are_well_formed():
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    rb.check_cases(cases)
    assert len(cases["sorter"]) >= 150 and len(cases["tasks"]) >= 50
    pairs = {(c["kind"], c["weight"]) for c in cases["tasks"]}
    assert pairs == {(k, w) for k in rb.KINDS for w in rb.WEIGHTS}
