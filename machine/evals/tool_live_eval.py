"""Can the running engine's model use each tool for real: tool_choice_eval's cases, live.

`tool_choice_eval.py` scores which tool the model picks first, against stubs. This
sends the same `CASES` as real chat turns to the engine on `:8000` (whatever model
`/v1/info` names, the Tiiny when `any-local` routes there), so each tool runs against
the connected accounts, and records per case: the tools called, whether each run
succeeded, and whether the first one is a right pick.

    engine/.venv/bin/python machine/evals/tool_live_eval.py [--only CASE ...] [--out raw.json]

Only cases whose right tools all leave the accounts unchanged run: a case that
could add an event, write a draft, move, bin or save a file is skipped (`WRITES`),
so a run never touches the owner's mail, calendar or Drive beyond reading. A chat
check reads statuses only (pronis CLAUDE.md): nothing here prints or stores a reply
or a tool result, only tool names, success flags, reply length and timings. The
`evals` token is read in-process (`chat_turn.py`), so no long-term memory is written.

Exit code: the number of cases where a tool call failed (the model could not use
the tool). A wrong first pick is reported, not counted: the owner's engine offers
tools the staff app does not (`today` answers "what's on my calendar today").
Run it when the model box is idle: every case evicts its cache for anyone else.

First run (2026-11-24, a 35B-A3B on a model box, about 29 tools offered): 2 to 3.5 minutes
a case; a search for something that does not exist is retried 5 to 7 times, 7 to 9 minutes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from openjarvis.core.pronis import home as pronis_home

import chat_turn
import tool_choice_eval as tc

#: Tools that change an account or the box when they run; their cases never go live.
WRITES = frozenset(
    {
        "calendar_add_event",
        "gmail_draft",
        "gmail_move",
        "gdrive_bin",
        "gdrive_save",
        "gdocs_append",
        "document_write",
    }
)


def live_cases(cases=tc.CASES) -> list[tc.Case]:
    """The cases safe to run against real accounts: no right tool among them writes."""
    return [c for c in cases if not WRITES.intersection(c.expect)]


@dataclass
class LiveResult:
    case: str
    expect: tuple[str, ...]
    called: list[str] = field(default_factory=list)
    succeeded: list[bool] = field(default_factory=list)
    reply_chars: int = 0
    seconds: float = 0.0
    error: str = ""

    @property
    def first(self) -> str | None:
        return tc.first_tool(self.called)

    @property
    def tool_failed(self) -> bool:
        return bool(self.error) or not all(self.succeeded)

    @property
    def picked_right(self) -> bool:
        return tc.score(self.first, self.expect)


def read_stream(lines, result: LiveResult) -> None:
    """Fold an engine SSE stream into `result`: tool names and outcomes, reply length."""
    event = ""
    for raw in lines:
        line = raw.decode() if isinstance(raw, bytes) else raw
        line = line.strip()
        if line.startswith("event:"):
            event = line[6:].strip()
            continue
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            payload = json.loads(data)
        except ValueError:
            continue
        if "choices" in payload:
            for choice in payload["choices"]:
                result.reply_chars += len(choice.get("delta", {}).get("content") or "")
            continue
        if event == "tool_call_start" and payload.get("tool"):
            result.called.append(payload["tool"])
        elif event == "tool_call_end" and payload.get("tool"):
            result.succeeded.append(payload.get("success") in (True, "true"))


def engine_up(token: str, wait_s: float = 300.0) -> bool:
    """Wait for the engine to answer: a sync tick restarts it mid-run (2026-11-24, 21 cases lost)."""
    deadline = time.monotonic() + wait_s
    while True:
        try:
            chat_turn._open("/v1/info", token).close()
            return True
        except OSError:
            if time.monotonic() > deadline:
                return False
            time.sleep(10)


def run_case(case: tc.Case, token: str, model: str) -> LiveResult:
    result = LiveResult(case.name, case.expect)
    body = {
        "model": model,
        "stream": True,
        "messages": [{"role": "user", "content": case.text}],
    }
    start = time.monotonic()
    try:
        with chat_turn._open("/v1/chat/completions", token, body) as response:
            read_stream(response, result)
    except Exception as exc:  # noqa: BLE001  the engine failing is a result, not a crash
        result.error = type(exc).__name__
    result.seconds = round(time.monotonic() - start, 1)
    if len(result.succeeded) < len(result.called) and not result.error:
        result.error = "a tool call never ended"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--only", action="append", help="run only these cases")
    parser.add_argument("--out", type=Path, help="write the per-case results as JSON")
    args = parser.parse_args(argv)
    cases = [c for c in live_cases() if not args.only or c.name in args.only]
    assert cases, "no case to run"
    token = (pronis_home("config") / "tokens/evals").read_text().strip()
    model = json.load(chat_turn._open("/v1/info", token)).get("model") or "own-local"
    print(f"model: {model}, {len(cases)} cases", flush=True)
    results = []
    for case in cases:
        if not engine_up(token):
            print(f"engine on :8000 unreachable for 5 min; stopped before {case.name}")
            return len(cases) - len(results) + sum(r.tool_failed for r in results)
        res = run_case(case, token, model)
        results.append(res)
        print(
            f"{case.name:15} {'FAILED' if res.tool_failed else 'ran   '} "
            f"{'pick-ok' if res.picked_right else 'pick-off'} "
            f"called={','.join(res.called) or 'none':40} "
            f"expect={'|'.join(res.expect) or 'none':40} {res.seconds:5.1f}s {res.error}",
            flush=True,
        )
    failed = sum(r.tool_failed for r in results)
    print(
        f"{len(results)} cases: {failed} with a failed tool call, "
        f"{sum(r.picked_right for r in results)} picked a right tool first"
    )
    if args.out:
        rows = [asdict(r) | {"first": r.first} for r in results]
        args.out.write_text(json.dumps({"model": model, "results": rows}, indent=1))
    return failed


if __name__ == "__main__":
    sys.exit(main())
