"""cells.py rebuilds a bench cell from context's exchange log, and reads nothing else."""

from __future__ import annotations

import json
import sqlite3

import pytest

import cells

PROMPT = "fix(serve): the worker names itself pronis-whisper in /proc/<pid>/comm\n\nmore text"


def _db(tmp_path, exchanges):
    path = tmp_path / "transcripts.sqlite3"
    db = sqlite3.connect(path)
    db.execute(
        "create table exchanges (id integer primary key, started_at text, finished_at text, method text, path text,"
        " upstream text, request_headers text, request_body blob, status integer, response_headers text,"
        " response_body blob, error text, concept_sources text, principal text)"
    )
    db.execute("create table cloud_calls (at text, session_key text, task text, purpose text, model text,"
               " status text, cost_usd real)")
    for started, finished, principal, upstream, body, response, *extra in exchanges:
        error, status = (extra + [None, 200])[:2]
        db.execute(
            "insert into exchanges (started_at, finished_at, principal, upstream, request_body, response_body, error,"
            " status) values (?, ?, ?, ?, ?, ?, ?, ?)",
            (started, finished, principal, upstream, json.dumps(body).encode(), response.encode(), error, status),
        )
    db.execute("insert into cloud_calls values ('2026-11-17T13:01:00+00:00', 's', 't', 'p', 'deepseek', 'ok', 0.0004)")
    db.execute("insert into cloud_calls values ('2026-11-17T09:00:00+00:00', 's', 't', 'p', 'deepseek', 'ok', 9.0)")
    db.commit()
    return path


def _call(call_id, name, args):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


CONVERSATION = [
    {"role": "system", "content": "You are a coding agent."},
    {"role": "user", "content": [{"type": "text", "text": PROMPT}]},
    {"role": "assistant", "content": None, "tool_calls": [_call("a", "read", {"path": "src/x.py"})]},
    {"role": "tool", "tool_call_id": "a", "content": "def f(): ..."},
    {"role": "assistant", "content": None, "tool_calls": [
        _call("b", "edit", {"path": "src/x.py", "old_string": "a", "new_string": "b"}),
        _call("c", "Patch", {"unified_diff": "--- a/tests/test_x.py\n+++ b/tests/test_x.py\n@@ -1 +1 @@\n-x\n+y\n"}),
    ]},
    {"role": "tool", "tool_call_id": "b", "content": "ok"},
    {"role": "tool", "tool_call_id": "c", "content": "Error: hunk #1 context mismatch"},
    {"role": "assistant", "content": None, "tool_calls": [_call("d", "run_shell_command", {"command": "./run_tests.sh"})]},
    {"role": "tool", "tool_call_id": "d", "content": "FAILED tests/test_x.py::t\n1 failed, 3 passed in 0.1s"},
    {"role": "assistant", "content": None, "tool_calls": [_call("e", "bash", {"command": "uv run ruff check src"})]},
    {"role": "tool", "tool_call_id": "e", "content": "All checks passed!"},
]

STREAM = (
    'data: {"choices":[{"delta":{"content":"All tests "}}]}\n\n'
    'data: {"choices":[{"delta":{"content":"pass."},"finish_reason":"stop"}]}\n\n'
    'data: {"choices":[],"usage":{"prompt_tokens":18021,"completion_tokens":112},'
    '"timings":{"prompt_ms":716.1,"predicted_ms":5281.2,"cache_n":17931}}\n\n'
    "data: [DONE]\n\n"
)

ROW = {"plan": "p", "variant": "little-coder", "turn_id": "6ed72ff2", "repeat": 0, "resolved": False,
       "grader": "fail-to-pass", "gate_failing": ["ruff src/x.py F821 #1"], "wall_clock_s": 300.0,
       "ts": "2026-11-17T13:02:00+00:00"}


def test_a_cell_is_rebuilt_from_its_own_calls_only(tmp_path):
    db = _db(tmp_path, [
        # the cell's first and last call
        ("2026-11-17T12:57:30+00:00", "2026-11-17T12:57:40+00:00", "gateway", "box", {"messages": CONVERSATION[:2]}, STREAM),
        ("2026-11-17T13:01:30+00:00", "2026-11-17T13:01:36+00:00", "gateway", "box", {"messages": CONVERSATION}, STREAM),
        # another job's call in the same minutes, and the same prompt long before: neither is the cell's
        ("2026-11-17T12:59:00+00:00", "2026-11-17T12:59:09+00:00", "gateway", "box",
         {"messages": [{"role": "user", "content": "someone else's request"}]}, STREAM),
        ("2026-11-17T09:00:00+00:00", "2026-11-17T09:00:09+00:00", "gateway", "box", {"messages": CONVERSATION}, STREAM),
        # a cloud subagent's call inside the window
        ("2026-11-17T13:00:00+00:00", "2026-11-17T13:00:20+00:00", "gateway", "https://openrouter.ai/api/v1#deepseek",
         {"messages": [{"role": "user", "content": "diagnose this"}]}, STREAM),
        # a cloud test writer's call: it carries the prompt, and a longer conversation, but is not the local run
        ("2026-11-17T12:58:00+00:00", "2026-11-17T12:58:20+00:00", "gateway", "https://openrouter.ai/api/v1#deepseek",
         {"messages": CONVERSATION + CONVERSATION[2:]}, STREAM),
    ])
    trace = cells.rebuild(ROW, PROMPT, db)
    assert trace["calls"] == 2 and trace["cloud_calls"] == 2 and trace["cloud_cost_usd"] == 0.0004
    assert trace["call_seconds"] == 16.0
    assert [t["kind"] for t in trace["tools"]] == ["read", "edit", "edit", "test", "lint"]
    assert trace["files_edited"] == ["src/x.py", "tests/test_x.py"] and trace["test_files_edited"] == ["tests/test_x.py"]
    assert trace["tool_errors"] == 1
    assert (trace["test_runs"], trace["lint_runs"]) == (1, 1)
    assert trace["last_test"] == "1 failed, 3 passed"
    assert trace["final_text"] == "All tests pass."
    assert (trace["max_prompt_tokens"], trace["prefill_s"], trace["generate_s"]) == (18021, 1.4, 10.6)
    assert trace["gate_failing"] == 1 and trace["resolved"] is False
    # 17931 of 18021 prompt tokens came from the cache on both calls; one other request reached the box mid-cell.
    assert (trace["cache_hit_calls"], trace["other_calls"]) == (2, 1)


def test_another_jobs_calls_on_the_box_and_a_lost_cache_are_counted(tmp_path):
    """Run K, 2026-11-19: a classify job's call between every agent call evicted the one KV slot."""
    cold = STREAM.replace('"cache_n":17931', '"cache_n":0')
    db = _db(tmp_path, [
        ("2026-11-17T12:57:30+00:00", "2026-11-17T12:57:40+00:00", "gateway", "box", {"messages": CONVERSATION[:2]}, cold),
        ("2026-11-17T12:58:00+00:00", "2026-11-17T12:58:05+00:00", "scheduler", "box",
         {"messages": [{"role": "user", "content": "classify this"}]}, STREAM),
        ("2026-11-17T13:01:30+00:00", "2026-11-17T13:01:36+00:00", "gateway", "box", {"messages": CONVERSATION}, cold),
        # after the cell's last call: the next cell's neighbour, not this cell's
        ("2026-11-17T13:01:50+00:00", "2026-11-17T13:01:55+00:00", "scheduler", "box",
         {"messages": [{"role": "user", "content": "classify that"}]}, STREAM),
    ])
    trace = cells.rebuild(ROW, PROMPT, db)
    assert trace["calls"] == 2 and (trace["cache_hit_calls"], trace["other_calls"]) == (0, 1)
    assert trace["other_held_s"] == 10.0  # both held the box 5 s inside the cell's clock


def test_a_guests_calls_on_the_box_are_counted_though_never_stored(tmp_path):
    """2026-11-20: a guest's coding agent on the lent Tiiny ran beside run M. The door stores no
    guest chat as an exchange, only its counts in `guest_usage`, so the cell looked clean."""
    cold = STREAM.replace('"cache_n":17931', '"cache_n":0')
    db = _db(tmp_path, [
        ("2026-11-17T12:57:30+00:00", "2026-11-17T12:57:40+00:00", "gateway", "box", {"messages": CONVERSATION[:2]}, cold),
        ("2026-11-17T13:01:30+00:00", "2026-11-17T13:01:36+00:00", "gateway", "box", {"messages": CONVERSATION}, cold),
    ])
    con = sqlite3.connect(db)
    con.execute("create table guest_usage (day text, at text, login text, model text, prompt_tokens integer,"
                " completion_tokens integer)")
    con.executemany("insert into guest_usage values ('2026-11-17', ?, 'friend@github', 'Qwen', 9, 9)",
                    [("2026-11-17T12:59:00+00:00",), ("2026-11-17T13:00:00+00:00",),
                     ("2026-11-17T13:01:50+00:00",)])  # the last one after the cell's last call
    con.commit()
    con.close()
    trace = cells.rebuild(ROW, PROMPT, db)
    assert trace["calls"] == 2 and (trace["cache_hit_calls"], trace["other_calls"]) == (0, 2)
    assert trace["other_held_s"] == 90.0  # all three inside the cell's clock, 30 s each


def test_a_cell_with_no_stored_call_says_so(tmp_path):
    db = _db(tmp_path, [])
    trace = cells.rebuild(ROW, PROMPT, db)
    assert trace["calls"] == 0 and trace["tools"] == [] and trace["final_text"] is None


def test_the_main_conversation_is_the_longest_call_not_the_last(tmp_path):
    """omp sends side calls carrying the prompt (a session title) after the main loop's last one."""
    db = _db(tmp_path, [
        ("2026-11-17T13:01:30+00:00", "2026-11-17T13:01:36+00:00", "gateway", "box", {"messages": CONVERSATION}, STREAM),
        ("2026-11-17T13:01:50+00:00", "2026-11-17T13:01:51+00:00", "gateway", "box", {"messages": CONVERSATION[:2]},
         'data: {"choices":[{"delta":{"content":"A title"}}]}\n\n'),
    ])
    trace = cells.rebuild(ROW, PROMPT, db)
    assert trace["calls"] == 2 and trace["test_runs"] == 1 and trace["final_text"] == "All tests pass."


def test_a_tool_call_streamed_in_pieces_is_one_call(tmp_path):
    """A cell cut off mid-call ends on a streamed tool call: name first, arguments in fragments."""
    streamed = (
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"z","type":"function",'
        '"function":{"name":"bash","arguments":""}}]}}]}\n\n'
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"{\\"command\\": "}}]}}]}\n\n'
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"\\"pytest -q\\"}"}}]}}]}\n\n'
        "data: [DONE]\n\n"
    )
    db = _db(tmp_path, [("2026-11-17T13:01:30+00:00", "2026-11-17T13:01:36+00:00", "gateway", "box",
                         {"messages": CONVERSATION}, streamed)])
    trace = cells.rebuild(ROW, PROMPT, db)
    assert [t["kind"] for t in trace["tools"]] == ["read", "edit", "edit", "test", "lint", "test"]
    assert trace["tools"][-1] == {"kind": "test", "name": "bash", "what": "pytest -q"}


def test_a_local_test_writer_is_read_apart_from_the_agent_it_hands_to(tmp_path):
    """`test_by` on a local tier: both sessions carry the goal on the same box, and the writer's can be
    the longer one; its calls are its own trace, never taken for the agent's run."""
    import candidate

    writer = [CONVERSATION[0], {"role": "user", "content": candidate.TEST_FIRST_PROMPT.format(goal=PROMPT)},
              {"role": "assistant", "content": None, "tool_calls": [_call("w", "write", {"path": "notes.md"})]},
              {"role": "tool", "tool_call_id": "w", "content": "ok"}] * 3
    db = _db(tmp_path, [
        ("2026-11-17T12:58:00+00:00", "2026-11-17T12:58:20+00:00", "gateway", "box", {"messages": writer}, STREAM),
        ("2026-11-17T13:01:30+00:00", "2026-11-17T13:01:36+00:00", "gateway", "box", {"messages": CONVERSATION}, STREAM),
    ])
    trace = cells.rebuild(ROW, PROMPT, db)
    assert trace["calls"] == 1 and trace["test_runs"] == 1 and "notes.md" not in trace["files_edited"]
    assert trace["writer"]["calls"] == 1 and trace["writer"]["files_edited"] == ["notes.md"]
    assert trace["writer"]["test_files_edited"] == [] and trace["writer"]["final_text"] == "All tests pass."
    assert trace["other_calls"] == 0


def test_a_cell_with_no_test_writer_has_none(tmp_path):
    db = _db(tmp_path, [
        ("2026-11-17T13:01:30+00:00", "2026-11-17T13:01:36+00:00", "gateway", "box", {"messages": CONVERSATION}, STREAM),
    ])
    assert cells.rebuild(ROW, PROMPT, db)["writer"] is None


def test_the_test_command_a_told_agent_is_given_counts_as_a_test_run():
    """`agent_context` hands an omp agent `python3 /opt/pronis-tests.py <files>`, not pytest by name."""
    import candidate

    assert cells._kind("bash", {"command": f"cd /repo && python3 {candidate._coder().SANDBOX_TESTS} tests/test_x.py"}) == "test"


def test_a_row_that_records_its_start_is_read_from_it_not_from_its_graded_time(tmp_path):
    """`ts` is written after grading, so `ts - wall_clock_s` starts late by the grading time: in 128
    of 209 published cells a call carrying the task came before it. A long grade puts a cell's own
    first calls outside the window, and the 30-second slack can reach an earlier cell's calls."""
    db = _db(tmp_path, [
        # a cell graded for 90 s: its first call comes 90 s before `ts - wall_clock_s`
        ("2026-11-17T12:55:30+00:00", "2026-11-17T12:55:40+00:00", "gateway", "box", {"messages": CONVERSATION[:2]}, STREAM),
        # the previous cell on the same task, 15 s before a 20-second cell graded in 5 s
        ("2026-11-17T13:01:20+00:00", "2026-11-17T13:01:26+00:00", "gateway", "box", {"messages": CONVERSATION}, STREAM),
    ])
    long_grade = {**ROW, "wall_clock_s": 300.0, "ts": "2026-11-17T13:02:00+00:00"}
    late = cells.rebuild(long_grade, PROMPT, db)  # misses its own call, takes the later cell's
    assert (late["calls"], len(late["tools"])) == (1, 5)
    timed = cells.rebuild({**long_grade, "started_at": "2026-11-17T12:55:30+00:00"}, PROMPT, db)
    assert (timed["calls"], timed["tools"]) == (1, [])
    no_call = {**ROW, "wall_clock_s": 20.0, "ts": "2026-11-17T13:02:00+00:00"}
    assert cells.rebuild(no_call, PROMPT, db)["calls"] == 1  # the previous cell's call, taken as its own
    assert cells.rebuild({**no_call, "started_at": "2026-11-17T13:01:35+00:00"}, PROMPT, db)["calls"] == 0


def test_a_call_the_owners_request_cut_is_counted_as_the_cells_own(tmp_path):
    """Run R, 2026-11-28: context cuts a background call when the owner asks the box something
    (owner_first); omp read "retry in a minute" as the end, and the cell stopped after 20 s to 8 min."""
    db = _db(tmp_path, [
        ("2026-11-17T12:57:30+00:00", "2026-11-17T12:57:40+00:00", "gateway", "box", {"messages": CONVERSATION[:2]}, STREAM),
        ("2026-11-17T12:58:00+00:00", "2026-11-17T12:58:01+00:00", "gateway", "box", {"messages": CONVERSATION},
         "", "owner_first"),
        # a peer session's call cut the same way is not this cell's
        ("2026-11-17T12:59:00+00:00", "2026-11-17T12:59:01+00:00", "evals", "box",
         {"messages": [{"role": "user", "content": "hi"}]}, "", "owner_first"),
    ])
    assert cells.rebuild(ROW, PROMPT, db)["cut_calls"] == 1
    (tmp_path / "clean").mkdir()
    assert cells.rebuild(ROW, PROMPT, _db(tmp_path / "clean", []))["cut_calls"] == 0


def test_a_call_refused_because_the_model_was_swapped_out_is_counted_as_the_cells_own(tmp_path):
    """Run R's reruns, 2026-11-28: the Tiiny's model was swapped while they ran, so every call got 404
    "is not loaded" and each cell ended in 3 s with no edit, graded as a failure of the model."""
    unloaded = '{"error":{"message":"\\"Qwen\\" is not loaded.","type":"model_not_found","code":404}}'
    db = _db(tmp_path, [
        ("2026-11-17T12:58:00+00:00", "2026-11-17T12:58:01+00:00", "gateway", "box", {"messages": CONVERSATION},
         unloaded, None, 404),
        # a peer's refused call is not this cell's
        ("2026-11-17T12:59:00+00:00", "2026-11-17T12:59:01+00:00", "evals", "box",
         {"messages": [{"role": "user", "content": "hi"}]}, unloaded, None, 404),
    ])
    assert cells.rebuild(ROW, PROMPT, db)["unloaded_calls"] == 1
    (tmp_path / "clean").mkdir()
    assert cells.rebuild(ROW, PROMPT, _db(tmp_path / "clean", []))["unloaded_calls"] == 0


def test_a_cell_whose_text_is_gone_is_refused_not_read_as_an_idle_run(tmp_path):
    """Past the trim-model-log job's days context empties a call's bodies; a GET never had one."""
    call = ("2026-11-17T12:57:30+00:00", "2026-11-17T12:57:40+00:00", "gateway", "box", {"messages": CONVERSATION}, STREAM)
    db = _db(tmp_path, [call, call])
    con = sqlite3.connect(db)
    con.execute("update exchanges set method = case id when 1 then 'GET' else 'POST' end")
    con.execute("update exchanges set request_body = x'' where id = 1")
    con.commit()
    assert cells.rebuild(ROW, PROMPT, db)["calls"] == 1
    con.execute("update exchanges set request_body = x'', response_body = x'' where id = 2")
    con.commit()
    with pytest.raises(SystemExit, match="no longer keeps the text"):
        cells.rebuild(ROW, PROMPT, db)
