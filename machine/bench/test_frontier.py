"""Frontier selection over fixture rows: one saturated, one impossible, one
frontier, one unrun, one trivial, one unchecked and one ungradeable task. No
model runs; rows are written by hand."""

from __future__ import annotations

import json

import frontier
from plan import load_plan, plan_rows, read_rows, task_counts

PLAN = """[plan]
name = "cal"
taskset = "taskset.json"
repeats = 3
self_comparison = false

[variants.cheap]
model = "m"

[variants.opus]
model = "m"
"""


def _record(turn):
    return {"turn_id": turn, "repo": "/r", "transcript": "/t.jsonl"}


def _rows(turn, variant, results):
    return [
        {"plan": "cal", "turn_id": turn, "variant": variant, "repeat": i, "resolved": ok}
        for i, ok in enumerate(results)
    ]


def _setup(tmp_path):
    (tmp_path / "plan.toml").write_text(PLAN)
    (tmp_path / "taskset.json").write_text(
        json.dumps({
            "kept": [_record(t) for t in ("sat", "imp", "front", "unrun", "triv", "nostart", "badgrader")],
            "rejected": {"x": 1},
        })
    )
    rows = (
        _rows("sat", "cheap", [True, True, False]) + _rows("sat", "opus", [True])
        + _rows("imp", "cheap", [False] * 3) + _rows("imp", "opus", [False])
        + _rows("front", "cheap", [False, False, True]) + _rows("front", "opus", [True])
        + _rows("unrun", "cheap", [False] * 3)
        + _rows("triv", "cheap", [False] * 3) + _rows("triv", "opus", [True])
        + _rows("nostart", "cheap", [False] * 3) + _rows("nostart", "opus", [True])
        + [r for t in ("sat", "imp", "front", "unrun") for r in _rows(t, "(start)", [False])]
        + _rows("triv", "(start)", [True])
        + _rows("badgrader", "cheap", [False] * 3) + _rows("badgrader", "opus", [False])
        + _rows("badgrader", "(start)", [False]) + _rows("badgrader", "(golden)", [False])
        + [r for t in ("sat", "imp", "front", "unrun", "triv") for r in _rows(t, "(golden)", [True])]
    )
    (tmp_path / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return tmp_path / "plan.toml"


def test_only_frontier_tasks_survive_and_every_drop_has_a_reason(tmp_path, capsys):
    plan_path = _setup(tmp_path)
    out = tmp_path / "frontier.json"
    assert frontier.main([str(plan_path), "--cheap", "cheap", "--ceiling", "opus", "--out", str(out)]) == 0
    err = capsys.readouterr().err
    result = json.loads(out.read_text())
    assert [r["turn_id"] for r in result["kept"]] == ["front"]
    assert result["rejected"] == {"x": 1}, "the task set's own shape is kept"
    assert "dropped sat: saturated (cheap 2/3)" in err
    assert "dropped imp: ceiling failed (0/1)" in err
    assert "dropped unrun: not run on both" in err
    assert "dropped triv: trivial (start state passes)" in err
    assert "dropped nostart: start state not checked" in err
    assert "dropped badgrader: grader fails the golden patch" in err


def test_the_threshold_decides_what_is_saturated(tmp_path):
    plan = load_plan(_setup(tmp_path))
    counts = task_counts(plan_rows(plan, read_rows(plan.results)))
    assert counts, "fixture rows parsed"
    taskset = json.loads(plan.taskset.read_text())
    strict, _ = frontier.select(taskset, counts, "cheap", "opus", 0.0)
    loose, _ = frontier.select(taskset, counts, "cheap", "opus", 0.7)
    assert [r["turn_id"] for r in strict["kept"]] == []
    assert [r["turn_id"] for r in loose["kept"]] == ["sat", "front"], "trivial and unchecked stay out"


def test_an_unknown_variant_name_is_refused(tmp_path, capsys):
    plan_path = _setup(tmp_path)
    assert frontier.main([str(plan_path), "--cheap", "nope", "--ceiling", "opus"]) == 2
    assert "not a variant" in capsys.readouterr().err


def test_a_cheap_rate_exactly_at_the_threshold_is_still_frontier(tmp_path):
    plan = load_plan(_setup(tmp_path))
    counts = task_counts(plan_rows(plan, read_rows(plan.results)))
    kept, _ = frontier.select(json.loads(plan.taskset.read_text()), counts, "cheap", "opus", 2 / 3)
    assert "sat" in [r["turn_id"] for r in kept["kept"]]
