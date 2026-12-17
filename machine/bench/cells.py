"""Rebuild each bench cell's conversation from context's exchange log, to see why it passed or failed.

context stores every request and reply it serves (`transcripts.sqlite3`, table `exchanges`),
so a cell's whole run is already on disk: its calls fall between the row's `ts - wall_clock_s` and
`ts`, under the principal the bench ran as, and one of their user messages holds the task prompt.
Each call carries the conversation so far, so the last one plus its reply is the whole run. Only
rows carrying the prompt are read; another job's request in the same minutes is never opened past
that check, and another principal's request is counted by its time only, never opened, and so is a guest's call (`guest_usage`,
its counts alone; the door stores no guest chat): one between the cell's calls on the model box evicts the agent's KV cache (`cache_hit_calls`, `other_calls`), and the time they held the box is time the agent waited (`other_held_s`). Cloud calls (the `helped` tier's scout, a test-first variant's writer) are counted, not read.

    python cells.py <plan.toml> [<plan.toml> ...] [--db PATH] [--out DIR]

Writes `<out>/<plan>/<variant>/<turn>-r<repeat>.json` per cell and prints one table row per cell.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from openjarvis.core.pronis import home as pronis_home
from typing import Any

from candidate import TEST_FIRST_PROMPT
from reconstruct import is_golden_test

DB = pronis_home("share") / "context/transcripts.sqlite3"
#: Seconds before the cell's start and after its end still searched: a cell's clock starts after
#: its copy is checked out, and the row is written after the grade.
SLACK_BEFORE, SLACK_AFTER = 30, 5
GUEST_CALL_S = 30.0  # a guest agent's call on the Tiiny, 2026-11-20: 10 to 40 s
TEST_RE = re.compile(r"pytest|run_tests|pronis-tests|unittest|conductor-check|cargo test|npm test")
LINT_RE = re.compile(r"\bruff\b|flake8|pylint|mypy|conductor-check")
OUTCOME_RE = re.compile(r"(\d+ failed(?:, \d+ passed)?|\d+ passed(?:, \d+ failed)?|\d+ errors?)(?= in |\b)")
PATH_KEYS = ("path", "file_path", "filePath", "absolute_path")
#: What only a `test_by` writer's prompt says: on a local tier its session shares the goal and the box.
WRITER_MARKER = TEST_FIRST_PROMPT.split("\n\n")[1].splitlines()[0]


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""


def _marker(prompt: str) -> str:
    """The prompt's first line: what every harness passes through unchanged."""
    return prompt.strip().splitlines()[0][:80] if prompt.strip() else ""


def _reply(raw: bytes | str | None) -> tuple[str, list, dict, dict]:
    """(text, tool calls, usage, timings) of a stored reply, streamed or not."""
    raw = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else (raw or "")
    text, calls, usage, timings = [], {}, {}, {}
    chunks = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")] or [raw]
    for chunk in chunks:
        if not chunk or chunk == "[DONE]":
            continue
        try:
            data = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        usage, timings = data.get("usage") or usage, data.get("timings") or timings
        for choice in data.get("choices") or []:
            part = choice.get("delta") or choice.get("message") or {}
            text.append(part.get("content") or "")
            # A streamed call comes in pieces sharing an index: the name first, the arguments in fragments.
            for piece in part.get("tool_calls") or []:
                key = piece.get("index", len(calls))
                call = calls.setdefault(key, {"id": piece.get("id"), "function": {"name": "", "arguments": ""}})
                call["id"] = call["id"] or piece.get("id")
                function = piece.get("function") or {}
                call["function"]["name"] += function.get("name") or ""
                call["function"]["arguments"] += function.get("arguments") or ""
    return "".join(text), list(calls.values()), usage, timings


def _kind(name: str, args: dict) -> str:
    command = str(args.get("command") or args.get("cmd") or "")
    if command:
        return "test" if TEST_RE.search(command) else "lint" if LINT_RE.search(command) else "shell"
    low = name.lower()
    if "unified_diff" in args or any(word in low for word in ("edit", "replace", "write", "patch")):
        return "edit"
    if any(word in low for word in ("read", "view", "cat")):
        return "read"
    if any(word in low for word in ("grep", "glob", "find", "search", "ls")):
        return "search"
    return "task" if low in ("task", "dispatch") else "other"


def _edited(args: dict) -> list[str]:
    if "unified_diff" in args:
        return re.findall(r"^\+\+\+ (?:b/)?(\S+)", str(args["unified_diff"]), re.MULTILINE)
    return [str(args[key]) for key in PATH_KEYS if args.get(key)][:1]


def rebuild(row: dict, prompt: str, db: Path, principal: str = "gateway") -> dict:
    """One cell's trace: what the agent did, what it saw, and what it claimed."""
    wall = timedelta(seconds=float(row.get("wall_clock_s") or 0))
    if row.get("started_at"):
        begin = datetime.fromisoformat(row["started_at"])
        end, start = begin + wall, begin
    else:
        # A row from before `started_at` (2026-11-28): `ts` is written after grading, so the clock
        # is placed late by the grading time; the slack takes back a cell's first calls when the
        # grade was short, and misses them when it was long.
        end = datetime.fromisoformat(row["ts"])
        begin = end - wall
        start = begin - timedelta(seconds=SLACK_BEFORE)
    window = (start.isoformat(), (end + timedelta(seconds=SLACK_AFTER)).isoformat())
    marker = _marker(prompt)
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "select started_at, finished_at, upstream, request_body, response_body, principal, error, status"
            " from exchanges"
            " where started_at between ? and ? order by id", window,
        ).fetchall()
        dropped = con.execute("select count(*) from exchanges where started_at between ? and ? and principal = ?"
                              " and method = 'POST' and length(request_body) = 0", (*window, principal)).fetchone()[0]
        cost = con.execute("select coalesce(sum(cost_usd), 0) from cloud_calls where at between ? and ?",
                           window).fetchone()[0]
        # The door stores no guest chat as an exchange, only its counts and when it ended.
        try:
            guests = [at for (at,) in con.execute("select at from guest_usage where at between ? and ?", window)]
        except sqlite3.OperationalError:  # a database from before the guest door
            guests = []
    finally:
        con.close()
    if dropped:
        # Read on, the cell would come out as a run that made no calls.
        raise SystemExit(f"{row.get('turn_id')}: context no longer keeps the text of these calls"
                         " (the Background panel's trim-model-log job); rebuild a bench's cells before its days run out")
    calls, writer, cloud, seconds, prefill, generate, max_prompt, lengths, cut, unloaded = [], [], 0, 0.0, 0.0, 0.0, 0, 0, 0, 0
    # Another request on the model box between the cell's calls: with one KV slot it evicts the
    # agent's cache, and every later call prefills its whole conversation again.
    mine, others, cache_hits = [], list(guests), 0
    # How long other callers held the box inside the cell: the agent waited that long at its gate.
    # shortcut: a guest's call has no start time, so it counts GUEST_CALL_S; upgrade when the door
    # stores one.
    held = GUEST_CALL_S * sum(1 for at in guests if begin.isoformat() < at < end.isoformat())

    def hold(started: str, finished: str | None) -> float:
        a, b = max(datetime.fromisoformat(started), begin), min(datetime.fromisoformat(finished or started), end)
        return max(0.0, (b - a).total_seconds())
    for started, finished, upstream, request, response, who, error, status in rows:
        cloud_call = "openrouter" in (upstream or "")
        if who != principal:
            if not cloud_call:
                others.append(started)  # counted by its time alone, never opened
                held += hold(started, finished)
            continue
        try:
            messages = json.loads(request).get("messages") or []
        except (json.JSONDecodeError, TypeError, AttributeError):
            messages = []
        ours = any(
            marker and marker in _text(m.get("content")) for m in messages if m.get("role") == "user")
        if cloud_call:
            # A cloud call (a helper, a test writer) is counted, never taken for the local agent's run.
            cloud += 1
            continue
        if not ours:
            if not cloud_call:
                others.append(started)
                held += hold(started, finished)
            continue
        mine.append(started)
        # context cut it for the owner's request (owner_first): the agent may read that as the end
        cut += error == "owner_first"
        # the box answered 404 "is not loaded": its model was swapped out under the run (owner_swap)
        unloaded += status == 404
        if any(WRITER_MARKER in _text(m.get("content")) for m in messages if m.get("role") == "user"):
            writer.append((messages, response))
            continue
        _, _, usage, timings = _reply(response)
        cache_hits += int(timings.get("cache_n") or 0) > 0
        calls.append((messages, response))
        if started and finished:
            seconds += (datetime.fromisoformat(finished) - datetime.fromisoformat(started)).total_seconds()
        prefill += float(timings.get("prompt_ms") or 0) / 1000
        generate += float(timings.get("predicted_ms") or 0) / 1000
        max_prompt = max(max_prompt, int(usage.get("prompt_tokens") or 0))
        lengths += '"finish_reason":"length"' in (response.decode("utf-8", "replace")
                                                    if isinstance(response, bytes) else str(response or ""))
    trace: dict[str, Any] = {key: row.get(key) for key in ("plan", "variant", "turn_id", "repeat", "resolved", "grader",
                                           "wall_clock_s", "file_overlap_recall")}
    trace["gate_failing"] = len(row.get("gate_failing") or [])
    trace.update(calls=len(calls), cloud_calls=cloud, cloud_cost_usd=round(cost, 6), call_seconds=round(seconds, 1),
                 prefill_s=round(prefill, 1), generate_s=round(generate, 1), max_prompt_tokens=max_prompt,
                 length_stops=lengths, cache_hit_calls=cache_hits, cut_calls=cut, unloaded_calls=unloaded,
                 other_calls=sum(1 for s in others if mine and min(mine) < s < max(mine)),
                 other_held_s=round(held, 1),
                 writer={"calls": len(writer), **_read(writer)} if writer else None)
    trace.update(_read(calls))
    return trace


def _read(calls: list) -> dict[str, Any]:
    """What one session did, read from its longest conversation (omp also sends side calls, such as a
    title, carrying the prompt): its tools, edits, test and lint runs, last test result and final text."""
    out: dict[str, Any] = {"tools": [], "files_edited": [], "test_files_edited": [], "tool_errors": 0,
                           "test_runs": 0, "lint_runs": 0, "last_test": None, "final_text": None}
    if not calls:
        return out
    messages, response = max(calls, key=lambda call: len(call[0]))
    final_text, final_calls, _, _ = _reply(response)
    results = {m.get("tool_call_id"): _text(m.get("content")) for m in messages if m.get("role") == "tool"}
    assistant_calls = [c for m in messages if m.get("role") == "assistant" for c in m.get("tool_calls") or []]
    for call in assistant_calls + final_calls:
        name = call.get("function", {}).get("name", "")
        try:
            args = json.loads(call.get("function", {}).get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        args = args if isinstance(args, dict) else {}  # a model's arguments can be any JSON value
        kind = _kind(name, args)
        result = results.get(call.get("id"), "")
        out["tools"].append({"kind": kind, "name": name,
                             "what": str(args.get("command") or next(iter(_edited(args)), "") or "")[:160]})
        if kind == "edit":
            for path in _edited(args):
                if path not in out["files_edited"]:
                    out["files_edited"].append(path)
        if re.search(r"^\s*error\b|\berror:", result[:300], re.IGNORECASE):
            out["tool_errors"] += 1
        if kind in ("test", "lint"):
            out[f"{kind}_runs"] += 1
        if kind == "test" and (found := OUTCOME_RE.findall(result)):
            out["last_test"] = found[-1]
    out["test_files_edited"] = [p for p in out["files_edited"] if is_golden_test(p)]
    out["final_text"] = final_text.strip()[-600:] or None
    return out


def _prompts(plan) -> dict[str, str]:
    """Each task's prompt as the cell got it: the task set's own, else its commit's subject."""
    import plan as plans

    out = {}
    for task in plans.load_tasks(plan.taskset):
        prompt = task.prompt or subprocess.run(["git", "-C", str(task.repo), "log", "-1", "--format=%s", task.turn_id],
                                               capture_output=True, text=True, check=False).stdout
        out[task.turn_id] = prompt
    return out


def main(argv: list[str] | None = None) -> int:
    import plan as plans

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plans", nargs="+", type=Path)
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    seen = set()
    for path in args.plans:
        plan = plans.load_plan(path)
        prompts = _prompts(plan)
        out = args.out or plan.results.parent / "cells"
        for row in plans.plan_rows(plan, plans.read_rows(plan.results)):
            if row["variant"].startswith("(") or plans.cell(row) in seen:
                continue
            seen.add(plans.cell(row))
            trace = rebuild(row, prompts.get(row["turn_id"], ""), args.db)
            target = out / plan.name / row["variant"] / f"{row['turn_id'][:7]}-r{row.get('repeat', 0)}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(trace, indent=1))
            kinds = [t["kind"] for t in trace["tools"]]
            print("\t".join(str(x) for x in (
                plan.name, row["variant"], row["turn_id"][:7], "PASS" if row["resolved"] else "fail",
                round(row["wall_clock_s"]), trace["calls"], kinds.count("edit"), trace["test_runs"],
                trace["lint_runs"], trace["last_test"], len(trace["test_files_edited"]), trace["tool_errors"],
                trace["gate_failing"], trace["max_prompt_tokens"], trace["prefill_s"], trace["generate_s"],
                trace["cloud_calls"], trace["length_stops"], trace["cache_hit_calls"], trace["other_calls"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
